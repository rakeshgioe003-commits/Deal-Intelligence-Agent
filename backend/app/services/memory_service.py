import asyncio
import json
import logging
import re
import time
from typing import Any
from sqlalchemy.orm import Session

from app.config import settings
from app.models.entities import (
    Customer,
    Deal,
    DealMemory,
    FollowUp,
    Interaction,
    Objection,
    Stakeholder,
)

logger = logging.getLogger(__name__)

KNOWN_COMPETITORS = [
    "Salesforce",
    "HubSpot",
    "Zoho",
    "Pipedrive",
    "Clari",
    "Gong",
    "Freshsales",
    "Dynamics 365",
    "ApexCRM",
    "NexaCloud",
    "VeloScale",
    "PulseAI",
]


def deal_bank_id(deal_id: int) -> str:
    return f"deal-{deal_id}"


def customer_bank_id(customer_id: int) -> str:
    return f"customer-{customer_id}"


HINDSIGHT_TIMEOUT_SECONDS = 4.0


def _create_hindsight_client():
    if not settings.hindsight_configured():
        return None
    from hindsight_client import Hindsight

    return Hindsight(
        base_url=settings.hindsight_base_url.rstrip("/"),
        api_key=settings.hindsight_api_key.strip(),
        timeout=HINDSIGHT_TIMEOUT_SECONDS,
        max_attempts=1,
    )


def _close_hindsight_client(client) -> None:
    if client is None:
        return
    try:
        asyncio.get_running_loop()
        client.close()
    except RuntimeError:
        try:
            asyncio.run(client.aclose())
        except Exception:
            try:
                client.close()
            except Exception:
                pass
    except Exception:
        pass


def retain_to_hindsight(
    *,
    deal: Deal,
    content: str,
    context: str,
    document_id: str,
    tags: list[str],
    metadata: dict[str, str],
    timestamp: str | None = None,
) -> dict[str, Any]:
    """
    Persist a memory item to Hindsight AI using official hindsight-client SDK.
    Never claims success unless Hindsight confirms retain().
    """
    if not settings.hindsight_configured():
        return {
            "synced": False,
            "backend": "sqlite-fallback",
            "bank_id": deal_bank_id(deal.id),
            "error": "HINDSIGHT_API_KEY is not configured; stored in SQLite fallback.",
        }

    client = None
    started = time.monotonic()
    try:
        client = _create_hindsight_client()
        d_bank = deal_bank_id(deal.id)
        try:
            client.create_bank(
                bank_id=d_bank,
                name=f"Deal: {deal.name} ({deal.company_name})",
                mission="Store and recall customer interactions, pricing discussions, objections, competitor mentions, and negotiation history for this sales deal.",
            )
        except Exception as bank_exc:
            if time.monotonic() - started >= HINDSIGHT_TIMEOUT_SECONDS:
                raise TimeoutError(f"Hindsight create_bank exceeded {HINDSIGHT_TIMEOUT_SECONDS}s") from bank_exc
            # Bank may already exist or auto-create on retain; retain() below is the source of truth.

        res = client.retain(
            bank_id=d_bank,
            content=content,
            timestamp=timestamp,
            context=context,
            document_id=document_id,
            metadata=metadata,
            tags=tags,
        )
        synced = bool(getattr(res, "success", True))

        # Also mirror customer-level memory into stable customer bank if time budget remains
        if deal.customer_id and (time.monotonic() - started) < (HINDSIGHT_TIMEOUT_SECONDS * 0.75):
            c_bank = customer_bank_id(deal.customer_id)
            try:
                client.create_bank(
                    bank_id=c_bank,
                    name=f"Customer: {deal.customer_name} ({deal.company_name})",
                    mission="Maintain persistent long-term customer preferences, stakeholder concerns, and historical conversations.",
                )
            except Exception:
                pass
            if (time.monotonic() - started) < HINDSIGHT_TIMEOUT_SECONDS:
                try:
                    client.retain(
                        bank_id=c_bank,
                        content=content,
                        timestamp=timestamp,
                        context=context,
                        document_id=f"{document_id}-cust",
                        metadata=metadata,
                        tags=tags + [f"deal:{deal.id}"],
                    )
                except Exception as cust_exc:
                    logger.warning("Hindsight customer bank retain warning: %s", cust_exc)

        return {
            "synced": synced,
            "backend": "hindsight+sqlite" if synced else "sqlite-fallback",
            "bank_id": d_bank,
            "error": "" if synced else "Hindsight retain returned success=False.",
        }
    except Exception as exc:
        logger.warning("Hindsight retain failed for deal %s: %s", deal.id, exc)
        return {
            "synced": False,
            "backend": "sqlite-fallback",
            "bank_id": deal_bank_id(deal.id),
            "error": str(exc),
        }
    finally:
        _close_hindsight_client(client)


def recall_from_hindsight(
    *,
    query: str,
    deal_id: int | None = None,
    customer_id: int | None = None,
    max_tokens: int = 2048,
) -> dict[str, Any]:
    """Retrieve persistent memories from Hindsight AI via recall()."""
    if not settings.hindsight_configured():
        return {
            "used": False,
            "memories": [],
            "reflection": "",
            "error": "HINDSIGHT_API_KEY is not configured.",
        }

    bank_ids: list[str] = []
    if deal_id:
        bank_ids.append(deal_bank_id(deal_id))
    if customer_id:
        bank_ids.append(customer_bank_id(customer_id))
    if not bank_ids:
        return {"used": False, "memories": [], "reflection": "", "error": "No target deal or customer bank specified."}

    client = None
    collected: list[dict[str, Any]] = []
    seen_texts: set[str] = set()
    errors: list[str] = []
    started = time.monotonic()

    try:
        client = _create_hindsight_client()
        for bank in bank_ids:
            if (time.monotonic() - started) >= HINDSIGHT_TIMEOUT_SECONDS:
                errors.append(f"Hindsight recall skipped after {HINDSIGHT_TIMEOUT_SECONDS}s timeout")
                break
            try:
                resp = client.recall(bank_id=bank, query=query, max_tokens=max_tokens)
                for item in getattr(resp, "results", []) or []:
                    text = (getattr(item, "text", "") or "").strip()
                    if text and text not in seen_texts:
                        seen_texts.add(text)
                        collected.append({
                            "id": getattr(item, "id", ""),
                            "bank_id": bank,
                            "type": getattr(item, "type", "memory") or "memory",
                            "text": text,
                            "context": getattr(item, "context", "") or "",
                            "tags": getattr(item, "tags", []) or [],
                            "source": "hindsight",
                        })
            except Exception as exc:
                errors.append(f"{bank}: {exc}")
                # Immediately skip remaining Hindsight requests when Hindsight is slow or unreachable
                break

        reflection_text = ""
        if deal_id and collected and (time.monotonic() - started) < (HINDSIGHT_TIMEOUT_SECONDS * 0.5):
            try:
                ref = client.reflect(bank_id=deal_bank_id(deal_id), query=query)
                reflection_text = (getattr(ref, "text", "") or "").strip()
            except Exception:
                reflection_text = ""

        return {
            "used": len(collected) > 0,
            "memories": collected,
            "reflection": reflection_text,
            "error": "; ".join(errors),
        }
    except Exception as exc:
        logger.warning("Hindsight recall failed: %s", exc)
        return {"used": False, "memories": [], "reflection": "", "error": str(exc)}
    finally:
        _close_hindsight_client(client)


def test_hindsight_connection() -> dict[str, Any]:
    """Verify Hindsight API connectivity using get_version / banks."""
    if not settings.hindsight_configured():
        return {
            "connected": False,
            "status": "not_configured",
            "message": "HINDSIGHT_API_KEY is missing or placeholder in backend/.env. Using SQLite fallback.",
        }
    client = None
    try:
        client = _create_hindsight_client()
        version = client.get_version()
        return {
            "connected": True,
            "status": "connected",
            "message": f"Connected to Hindsight at {settings.hindsight_base_url} (version: {version})",
        }
    except Exception as exc:
        return {
            "connected": False,
            "status": "error",
            "message": f"Hindsight connection failed: {exc}",
        }
    finally:
        _close_hindsight_client(client)


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def extract_insights_from_text(text: str, deal_competitors: str = "") -> dict[str, Any]:
    """Deterministically extract structured deal memory signals from interaction text."""
    clean_text = (text or "").strip()
    lower = clean_text.lower()
    sentences = _split_sentences(clean_text)

    objections: list[dict[str, str]] = []
    pricing_concerns: list[str] = []
    competitors: list[str] = []
    preferences: list[str] = []
    stakeholder_notes: list[str] = []
    proposals: list[str] = []
    winning_signals: list[str] = []
    failed_signals: list[str] = []

    # Collect known competitor names + deal-configured competitors
    candidate_competitors = list(KNOWN_COMPETITORS)
    if deal_competitors:
        for c in re.split(r"[,;/]+", deal_competitors):
            c_clean = c.strip()
            if c_clean and c_clean not in candidate_competitors:
                candidate_competitors.append(c_clean)

    for comp in candidate_competitors:
        if re.search(rf"\b{re.escape(comp.lower())}\b", lower):
            if comp not in competitors:
                competitors.append(comp)

    # Generic competitor mention if no named competitor matched
    if not competitors and any(kw in lower for kw in ["competitor", "competing", "alternative vendor", "other vendor", "rival"]):
        competitors.append("Competitor (unnamed)")

    # Pricing & commercial detection
    pricing_keywords = [
        "expensive",
        "price",
        "pricing",
        "cost",
        "budget",
        "discount",
        "flexible pricing",
        "payment terms",
        "roi",
        "quote",
        "tier",
        "$",
        "cheaper",
    ]
    for s in sentences:
        s_lower = s.lower()
        if any(kw in s_lower for kw in pricing_keywords):
            pricing_concerns.append(s)

    # Objection detection
    if any(kw in lower for kw in ["expensive", "too costly", "over budget", "budget constraint", "cheaper", "price is high", "cost too much"]):
        objections.append({
            "category": "Pricing / Budget",
            "description": next((s for s in sentences if any(k in s.lower() for k in ["expensive", "cost", "budget", "price", "cheaper"])), clean_text),
            "importance": "High",
        })
    elif any(kw in lower for kw in ["flexible pricing", "custom pricing", "payment plan", "discount"]) and not any(o["category"] == "Pricing / Budget" for o in objections):
        objections.append({
            "category": "Pricing / Budget",
            "description": next((s for s in sentences if any(k in s.lower() for k in ["pricing", "discount", "payment"])), clean_text),
            "importance": "Medium",
        })

    if any(kw in lower for kw in ["already using", "competitor", "switching cost", "locked in", "incumbent"]) or any(c != "Competitor (unnamed)" and c.lower() in lower for c in competitors):
        comp_sentence = next(
            (s for s in sentences if any(k in s.lower() for k in ["competitor", "already using", "switching", "alternative"]) or any(c.lower() in s.lower() for c in competitors)),
            clean_text,
        )
        if any(k in lower for k in ["already using", "compared with", "cheaper", "locked in", "prefer", "considering", "competitor"]):
            objections.append({
                "category": "Competitor Lock-in",
                "description": comp_sentence,
                "importance": "High",
            })

    if any(kw in lower for kw in ["need more time", "next quarter", "delay", "postpone", "not ready", "freeze", "timeline"]):
        objections.append({
            "category": "Timing / Delay",
            "description": next((s for s in sentences if any(k in s.lower() for k in ["time", "quarter", "delay", "postpone", "freeze", "timeline"])), clean_text),
            "importance": "Medium",
        })

    if any(kw in lower for kw in ["approval", "cfo", "board", "vp ", "procurement", "legal", "management", "sign-off"]):
        objections.append({
            "category": "Management Approval",
            "description": next((s for s in sentences if any(k in s.lower() for k in ["approval", "cfo", "board", "vp", "procurement", "legal", "management"])), clean_text),
            "importance": "Medium",
        })

    if any(kw in lower for kw in ["missing feature", "additional feature", "integration", "sso", "api", "security", "compliance", "soc2", "gdpr", "custom report"]):
        objections.append({
            "category": "Missing Features",
            "description": next((s for s in sentences if any(k in s.lower() for k in ["feature", "integration", "sso", "api", "security", "compliance", "custom"])), clean_text),
            "importance": "High",
        })

    # Customer preferences
    pref_keywords = ["wants", "prefers", "flexible", "phased", "pilot", "monthly", "annual", "trial", "demo", "interested in", "requested"]
    for s in sentences:
        if any(kw in s.lower() for kw in pref_keywords):
            preferences.append(s)

    # Stakeholder concerns
    stake_keywords = ["cfo", "cto", "vp", "director", "stakeholder", "team", "procurement", "it ", "security team", "finance"]
    for s in sentences:
        if any(kw in s.lower() for kw in stake_keywords):
            stakeholder_notes.append(s)

    # Proposals
    if any(kw in lower for kw in ["proposal", "quote", "tier", "package", "contract", "sow", "pricing model"]):
        for s in sentences:
            if any(kw in s.lower() for kw in ["proposal", "quote", "tier", "package", "contract", "sow", "pricing model"]):
                proposals.append(s)

    # Winning vs failed signals
    if any(kw in lower for kw in ["worked well", "responded positively", "loved", "agreed", "excited", "interested", "approved", "champion"]):
        for s in sentences:
            if any(kw in s.lower() for kw in ["worked well", "responded positively", "loved", "agreed", "excited", "interested", "approved", "champion"]):
                winning_signals.append(s)

    if any(kw in lower for kw in ["did not resonate", "rejected", "pushed back", "stalled", "failed", "unresponsive", "cold"]):
        for s in sentences:
            if any(kw in s.lower() for kw in ["did not resonate", "rejected", "pushed back", "stalled", "failed", "unresponsive", "cold"]):
                failed_signals.append(s)

    # Sentiment scoring
    pos_hits = sum(1 for k in ["interested", "excited", "positive", "agreed", "loved", "great", "good", "ready", "approved", "progress"] if k in lower)
    neg_hits = sum(1 for k in ["expensive", "rejected", "concerned", "worried", "stalled", "delay", "problem", "failed", "pushback", "lost", "cancel"] if k in lower)
    if pos_hits > neg_hits:
        sentiment = "Positive"
    elif neg_hits > pos_hits:
        sentiment = "Cautious" if "interested" in lower else "Negative"
    else:
        sentiment = "Neutral"

    return {
        "objections": objections,
        "pricing_concerns": pricing_concerns,
        "competitors": competitors,
        "preferences": preferences,
        "stakeholder_notes": stakeholder_notes,
        "proposals": proposals,
        "winning_signals": winning_signals,
        "failed_signals": failed_signals,
        "sentiment": sentiment,
    }


def _merge_insights(base: dict[str, Any], extra: dict[str, Any] | None) -> dict[str, Any]:
    if not extra:
        return base
    merged = {k: list(v) if isinstance(v, list) else v for k, v in base.items()}
    for list_key in ("pricing_concerns", "competitors", "preferences", "stakeholder_notes", "proposals", "winning_signals", "failed_signals"):
        existing_lower = {str(x).strip().lower() for x in merged.get(list_key, [])}
        for item in extra.get(list_key, []) or []:
            item_str = str(item).strip()
            if item_str and item_str.lower() not in existing_lower:
                merged.setdefault(list_key, []).append(item_str)
                existing_lower.add(item_str.lower())

    existing_objs = {(o.get("category", "").lower(), o.get("description", "").lower()) for o in merged.get("objections", [])}
    for obj in extra.get("objections", []) or []:
        if isinstance(obj, dict) and obj.get("description"):
            cat = str(obj.get("category") or "General Concern").strip()
            desc = str(obj.get("description")).strip()
            if (cat.lower(), desc.lower()) not in existing_objs:
                merged.setdefault("objections", []).append({
                    "category": cat,
                    "description": desc,
                    "importance": str(obj.get("importance") or "High"),
                })
                existing_objs.add((cat.lower(), desc.lower()))

    if extra.get("sentiment") and merged.get("sentiment") == "Neutral":
        merged["sentiment"] = str(extra["sentiment"])
    return merged


def process_interaction_memory(
    db: Session,
    interaction: Interaction,
    deal: Deal,
    ai_insights: dict[str, Any] | None = None,
    sync_hindsight: bool = True,
) -> dict[str, Any]:
    """Extract structured insights from an interaction and persist them to SQLite + Hindsight AI."""
    combined_text = interaction.summary
    if interaction.raw_notes:
        combined_text = f"{interaction.summary}. {interaction.raw_notes}"

    det_insights = extract_insights_from_text(combined_text, deal.competitors or "")
    insights = _merge_insights(det_insights, ai_insights)
    if not interaction.sentiment or interaction.sentiment == "Neutral":
        interaction.sentiment = insights["sentiment"]

    # Sync to Hindsight AI long-term memory (only reports synced=True if API call succeeds)
    if sync_hindsight:
        hindsight_content = (
            f"Deal: {deal.name} | Company: {deal.company_name} | Customer: {deal.customer_name} | "
            f"Stage: {deal.stage} | Value: ${deal.value:,.0f}\n"
            f"Interaction Type: {interaction.interaction_type} on {interaction.interaction_date} "
            f"(Sentiment: {interaction.sentiment})\n"
            f"Summary: {interaction.summary}\n"
            + (f"Notes: {interaction.raw_notes}\n" if interaction.raw_notes else "")
            + (f"Competitors: {', '.join(insights['competitors'])}\n" if insights["competitors"] else "")
            + (f"Pricing Concerns: {'; '.join(insights['pricing_concerns'])}\n" if insights["pricing_concerns"] else "")
            + (f"Objections: {'; '.join(o['category'] + ': ' + o['description'] for o in insights['objections'])}\n" if insights["objections"] else "")
            + (f"Customer Preferences: {'; '.join(insights['preferences'])}\n" if insights["preferences"] else "")
        )
        sync_status = retain_to_hindsight(
            deal=deal,
            content=hindsight_content,
            context=f"{interaction.interaction_type} interaction for {deal.company_name} ({deal.name})",
            document_id=f"deal-{deal.id}-interaction-{interaction.id}",
            tags=[
                f"deal:{deal.id}",
                f"company:{deal.company_name}",
                f"type:{interaction.interaction_type.lower()}",
                *(["pricing"] if insights["pricing_concerns"] else []),
                *(["objection"] if insights["objections"] else []),
                *(["competitor"] if insights["competitors"] else []),
            ],
            metadata={
                "deal_id": str(deal.id),
                "customer_id": str(deal.customer_id or ""),
                "company_name": deal.company_name,
                "deal_name": deal.name,
                "interaction_id": str(interaction.id),
                "interaction_date": interaction.interaction_date,
                "interaction_type": interaction.interaction_type,
            },
            timestamp=interaction.interaction_date if len(interaction.interaction_date) >= 10 else None,
        )
    else:
        sync_status = {
            "synced": False,
            "backend": "sqlite-fallback",
            "bank_id": deal_bank_id(deal.id),
            "error": "Hindsight sync skipped.",
        }

    # Remove old auto-extracted memories tied to this interaction (clean idempotent updates)
    db.query(DealMemory).filter(DealMemory.source_interaction_id == interaction.id).delete()

    def _add_memory(memory_type: str, title: str, content: str, tags: str, importance: str = "Medium"):
        db.add(DealMemory(
            deal_id=deal.id,
            customer_id=deal.customer_id,
            source_interaction_id=interaction.id,
            memory_type=memory_type,
            title=title,
            content=content,
            tags=tags,
            importance=importance,
            hindsight_synced=bool(sync_status["synced"]),
            hindsight_bank_id=sync_status["bank_id"],
            hindsight_error=sync_status["error"],
        ))

    # Always store a structured conversation/meeting summary memory
    mem_type = "meeting_summary" if interaction.interaction_type.lower() == "meeting" else "conversation"
    _add_memory(
        mem_type,
        f"{interaction.interaction_type} ({interaction.interaction_date})",
        interaction.summary,
        interaction.interaction_type.lower(),
        "Medium",
    )

    for p in insights["pricing_concerns"]:
        _add_memory("pricing", f"Pricing Discussion ({interaction.interaction_date})", p, "pricing,commercial", "High")

    named_comps = [c for c in insights["competitors"] if c != "Competitor (unnamed)"]
    if named_comps:
        existing = [x.strip() for x in (deal.competitors or "").split(",") if x.strip()]
        for nc in named_comps:
            if nc.lower() not in [e.lower() for e in existing]:
                existing.append(nc)
        deal.competitors = ", ".join(existing)

    if insights["competitors"]:
        _add_memory(
            "competitor",
            f"Competitor Mention ({', '.join(insights['competitors'])})",
            interaction.summary,
            ",".join(insights["competitors"]),
            "High",
        )

    for pref in insights["preferences"]:
        _add_memory("preference", f"Customer Preference ({interaction.interaction_date})", pref, "preference", "Medium")

    for sn in insights["stakeholder_notes"]:
        _add_memory("stakeholder", f"Stakeholder Context ({interaction.interaction_date})", sn, "stakeholder", "Medium")

    for prop in insights["proposals"]:
        _add_memory("proposal", f"Proposal / Commercial Model ({interaction.interaction_date})", prop, "proposal", "Medium")

    for win in insights.get("winning_signals", []):
        _add_memory("winning_strategy", f"Winning Signal ({interaction.interaction_date})", win, "winning", "Medium")

    for fail in insights.get("failed_signals", []):
        _add_memory("failed_approach", f"Failed / Stalled Signal ({interaction.interaction_date})", fail, "failed", "Medium")

    existing_objs = db.query(Objection).filter(Objection.interaction_id == interaction.id).all()
    if not existing_objs:
        for obj in insights["objections"]:
            _add_memory(
                "objection",
                f"Objection: {obj['category']}",
                obj["description"],
                obj["category"].lower(),
                obj.get("importance", "High"),
            )
            db.add(Objection(
                deal_id=deal.id,
                customer_id=deal.customer_id,
                interaction_id=interaction.id,
                category=obj["category"],
                description=obj["description"],
                date_raised=interaction.interaction_date,
                resolution_status="Unresolved",
                previous_responses="",
                successful_approach="",
            ))
    else:
        for obj in insights["objections"]:
            _add_memory(
                "objection",
                f"Objection: {obj['category']}",
                obj["description"],
                obj["category"].lower(),
                obj.get("importance", "High"),
            )

    insights["_memory_sync"] = sync_status
    interaction.extracted_insights_json = json.dumps(insights)
    db.flush()
    return insights


def build_deal_memory_context(db: Session, deal: Deal) -> dict[str, Any]:
    """Retrieve complete persistent memory snapshot for a deal from SQLite."""
    interactions = (
        db.query(Interaction)
        .filter(Interaction.deal_id == deal.id)
        .order_by(Interaction.interaction_date.asc(), Interaction.id.asc())
        .all()
    )
    memories = (
        db.query(DealMemory)
        .filter(DealMemory.deal_id == deal.id)
        .order_by(DealMemory.created_at.asc(), DealMemory.id.asc())
        .all()
    )
    objections = (
        db.query(Objection)
        .filter(Objection.deal_id == deal.id)
        .order_by(Objection.date_raised.desc(), Objection.id.desc())
        .all()
    )
    if deal.customer_id is not None:
        stakeholders = (
            db.query(Stakeholder)
            .filter((Stakeholder.deal_id == deal.id) | (Stakeholder.customer_id == deal.customer_id))
            .all()
        )
    else:
        stakeholders = db.query(Stakeholder).filter(Stakeholder.deal_id == deal.id).all()
    followups = (
        db.query(FollowUp)
        .filter(FollowUp.deal_id == deal.id)
        .order_by(FollowUp.due_date.asc())
        .all()
    )

    by_type: dict[str, list[DealMemory]] = {}
    for m in memories:
        by_type.setdefault(m.memory_type, []).append(m)

    return {
        "deal": deal,
        "customer": deal.customer,
        "interactions": interactions,
        "memories": memories,
        "memories_by_type": by_type,
        "objections": objections,
        "stakeholders": stakeholders,
        "followups": followups,
    }
