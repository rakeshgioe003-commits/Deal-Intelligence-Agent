import json
import logging
import re
from typing import Any
from sqlalchemy.orm import Session

from app.config import settings
from app.models.entities import (
    AIConversation,
    AIMessage,
    Customer,
    Deal,
    FollowUp,
    Interaction,
    Objection,
)
from app.services.deal_intelligence import (
    generate_deal_analysis,
    generate_pre_call_briefing,
    recalculate_deal_risk,
)
from app.services.memory_service import (
    build_deal_memory_context,
    recall_from_hindsight,
)

logger = logging.getLogger(__name__)


def _get_gemini_client():
    if not settings.gemini_configured():
        return None
    from google import genai

    return genai.Client(api_key=settings.gemini_api_key.strip())


def _get_groq_client():
    if not settings.groq_configured():
        return None
    from openai import OpenAI

    return OpenAI(
        api_key=settings.groq_api_key.strip(),
        base_url=settings.groq_base_url.strip(),
    )


def _strip_json_fences(raw: str) -> str:
    cleaned = (raw or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _is_rate_limit_or_quota_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(tok in msg for tok in ("429", "resource_exhausted", "rate limit", "quota", "too many requests"))


def _generate_with_gemini_and_groq_fallback(
    *,
    prompt: str,
    system_instruction: str | None = None,
    history_messages: list[AIMessage] | None = None,
    context_text: str | None = None,
    temperature: float = 0.25,
    json_mode: bool = False,
) -> str:
    """
    Primary: Google Gemini (google-genai).
    Automatic fallback: Groq (OpenAI-compatible client with openai/gpt-oss-120b)
    if Gemini returns 429 quota/rate-limit or fails, preserving the exact same
    system prompt and trimming conversation history to the last 12 messages.
    """
    provider = settings.resolved_provider()
    trimmed_history = list(history_messages or [])[-12:]

    gemini_error: Exception | None = None
    if provider == "gemini":
        try:
            from google.genai import types

            client = _get_gemini_client()
            if client is None:
                raise ValueError("Gemini client is not configured.")

            cfg_kwargs: dict[str, Any] = {"temperature": temperature}
            if system_instruction:
                cfg_kwargs["system_instruction"] = system_instruction
            if json_mode:
                cfg_kwargs["response_mime_type"] = "application/json"

            gemini_prompt = prompt
            if context_text is not None:
                history_block = "\n".join(
                    f"{m.role.upper()}: {m.content}" for m in trimmed_history
                )
                gemini_prompt = (
                    f"RETRIEVED MEMORY & CRM CONTEXT:\n{context_text}\n\n"
                    + (f"CONVERSATION HISTORY:\n{history_block}\n\n" if history_block else "")
                    + f"SALES REP QUESTION:\n{prompt}"
                )

            resp = client.models.generate_content(
                model=settings.resolved_gemini_model(),
                contents=gemini_prompt,
                config=types.GenerateContentConfig(**cfg_kwargs),
            )
            text = (getattr(resp, "text", "") or "").strip()
            if not text:
                raise ValueError("Empty response returned from Gemini.")
            return text
        except Exception as exc:
            gemini_error = exc
            if _is_rate_limit_or_quota_error(exc):
                logger.warning("Gemini returned quota/429 error; falling back to Groq: %s", exc)
            else:
                logger.warning("Gemini request failed; attempting Groq fallback: %s", exc)

    if provider in ("gemini", "groq") and settings.groq_configured():
        groq_client = _get_groq_client()
        if groq_client is None:
            raise gemini_error or ValueError("Groq client is not configured.")

        messages: list[dict[str, str]] = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})

        if context_text is not None:
            # Keep context concise enough for Groq's 8,000 TPM free tier alongside 12 history turns
            safe_context = context_text[:10000]
            messages.append({
                "role": "system",
                "content": f"RETRIEVED MEMORY & CRM CONTEXT:\n{safe_context}",
            })
            for m in trimmed_history:
                role = "assistant" if m.role == "assistant" else "user"
                messages.append({"role": role, "content": (m.content or "")[:1500]})
            messages.append({"role": "user", "content": prompt})
        else:
            messages.append({"role": "user", "content": prompt[:12000]})

        req_kwargs: dict[str, Any] = {
            "model": settings.groq_model,
            "messages": messages,
            "temperature": temperature,
        }
        if json_mode:
            req_kwargs["response_format"] = {"type": "json_object"}

        try:
            resp = groq_client.chat.completions.create(**req_kwargs)
        except Exception as first_exc:
            if json_mode:
                # Retry once without response_format in case model rejects json_object parameter
                req_kwargs.pop("response_format", None)
                resp = groq_client.chat.completions.create(**req_kwargs)
            else:
                raise first_exc

        text = (resp.choices[0].message.content or "").strip() if resp.choices else ""
        if not text:
            raise ValueError("Empty response returned from Groq.")
        return text

    if gemini_error is not None:
        raise gemini_error
    raise ValueError("No live AI provider configured.")


def test_gemini_connection() -> dict[str, Any]:
    """Validate Gemini API connectivity using the official google-genai SDK."""
    if not settings.gemini_configured():
        return {
            "connected": False,
            "status": "not_configured",
            "model": settings.resolved_gemini_model(),
            "message": "GEMINI_API_KEY is missing or placeholder in backend/.env. Using Demo Intelligence Mode.",
        }
    try:
        client = _get_gemini_client()
        model_name = settings.resolved_gemini_model()
        resp = client.models.generate_content(
            model=model_name,
            contents="Reply with OK.",
        )
        text = (getattr(resp, "text", "") or "").strip()
        return {
            "connected": True,
            "status": "connected",
            "model": model_name,
            "message": f"Connected to Gemini ({model_name}): {text[:40] or 'OK'}",
        }
    except Exception as exc:
        return {
            "connected": False,
            "status": "error",
            "model": settings.resolved_gemini_model(),
            "message": f"Gemini connection failed: {exc}",
        }


def extract_interaction_insights_with_gemini(
    text: str,
    deal_name: str,
    company_name: str,
    competitors: str = "",
) -> dict[str, Any] | None:
    """Use primary AI (Gemini) with Groq fallback to extract structured sales memory from an interaction note."""
    if settings.resolved_provider() not in ("gemini", "groq"):
        return None

    try:
        prompt = (
            "You are a B2B sales intelligence analyst. Extract structured facts from this customer interaction.\n"
            f"Deal: {deal_name} | Company: {company_name} | Known Competitors: {competitors or 'None'}\n"
            f"Interaction Text:\n{text}\n\n"
            "Return ONLY valid JSON with keys:\n"
            "- objections: array of {category, description, importance} (category one of: Pricing / Budget, Competitor Lock-in, Timing / Delay, Management Approval, Missing Features, General Concern)\n"
            "- pricing_concerns: array of concise strings\n"
            "- competitors: array of competitor names mentioned\n"
            "- preferences: array of customer preferences or commercial requests\n"
            "- stakeholder_notes: array of stakeholder concerns or roles\n"
            "- proposals: array of proposal or pricing model mentions\n"
            "- winning_signals: array of positive signals or approaches that worked\n"
            "- failed_signals: array of approaches that failed or stalled\n"
            "- sentiment: one of Positive, Neutral, Cautious, Negative\n"
            "Do not invent facts not present in the interaction text."
        )
        raw = _generate_with_gemini_and_groq_fallback(
            prompt=prompt,
            temperature=0.1,
            json_mode=True,
        )
        parsed = json.loads(_strip_json_fences(raw))
        if isinstance(parsed, dict):
            return parsed
    except Exception as exc:
        logger.warning("AI interaction extraction failed, falling back to deterministic extractor: %s", exc)
    return None


def _resolve_target_deal(
    db: Session,
    message: str,
    deal_id: int | None,
    conversation: AIConversation | None,
) -> Deal | None:
    if deal_id:
        found = db.query(Deal).filter(Deal.id == deal_id).first()
        if found:
            return found

    msg_lower = (message or "").lower()
    deals = db.query(Deal).order_by(Deal.updated_at.desc()).all()

    # Match company name or deal name or customer name explicitly mentioned in message
    for d in deals:
        candidates = [d.company_name, d.name, d.customer_name]
        for c in candidates:
            c_clean = (c or "").strip().lower()
            if len(c_clean) >= 3 and c_clean in msg_lower:
                return d

    # Match significant tokens (e.g., "ABC" for "ABC Technologies")
    for d in deals:
        company_tokens = [t for t in re.split(r"\s+", (d.company_name or "").lower()) if len(t) >= 3 and t not in {"inc", "ltd", "llc", "corp", "technologies", "tech", "solutions", "systems", "group"}]
        for tok in company_tokens:
            if re.search(rf"\b{re.escape(tok)}\b", msg_lower):
                return d

    # Fall back to conversation's bound deal or most recent message deal_id
    if conversation:
        if conversation.deal_id:
            found = db.query(Deal).filter(Deal.id == conversation.deal_id).first()
            if found:
                return found
        recent_msg = (
            db.query(AIMessage)
            .filter(AIMessage.conversation_id == conversation.id, AIMessage.deal_id.isnot(None))
            .order_by(AIMessage.id.desc())
            .first()
        )
        if recent_msg and recent_msg.deal_id:
            found = db.query(Deal).filter(Deal.id == recent_msg.deal_id).first()
            if found:
                return found

    # If user says "this customer" or "this deal" without prior conversation deal, check most recently updated interaction
    if any(p in msg_lower for p in ["this customer", "this deal", "the customer", "last customer", "next meeting", "what should i do next"]):
        latest_inter = db.query(Interaction).order_by(Interaction.id.desc()).first()
        if latest_inter:
            return db.query(Deal).filter(Deal.id == latest_inter.deal_id).first()

    return None


def _build_deal_context_text(db: Session, deal: Deal, hindsight_result: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    ctx = build_deal_memory_context(db, deal)
    sources: list[dict[str, Any]] = []

    lines = [
        f"DEAL PROFILE: {deal.name} | Company: {deal.company_name} | Customer: {deal.customer_name}",
        f"Stage: {deal.stage} | Value: ${deal.value:,.0f} | Expected Close: {deal.expected_closing_date or 'TBD'}",
        f"Owner: {deal.sales_rep} | Competitors: {deal.competitors or 'None recorded'}",
        f"Risk: {deal.risk_status} ({deal.risk_score}/100) — {deal.risk_reason}",
    ]
    if ctx["customer"]:
        cust = ctx["customer"]
        lines.append(
            f"CUSTOMER PROFILE: {cust.name} ({cust.company_name}), Industry: {cust.industry or 'N/A'}, "
            f"Preferences: {cust.preferences or 'None'}, Notes: {cust.notes or 'None'}"
        )

    if hindsight_result.get("memories"):
        lines.append("\nHINDSIGHT LONG-TERM MEMORIES:")
        for hm in hindsight_result["memories"][:8]:
            lines.append(f"- [{hm.get('type', 'memory')}] {hm['text']}")
            sources.append({
                "source": "Hindsight AI",
                "type": hm.get("type", "memory"),
                "title": f"Hindsight Bank ({hm.get('bank_id', '')})",
                "snippet": hm["text"][:180],
            })

    if hindsight_result.get("reflection"):
        lines.append(f"\nHINDSIGHT REFLECTION:\n{hindsight_result['reflection']}")

    if ctx["interactions"]:
        lines.append("\nRECORDED INTERACTIONS (chronological):")
        for inter in ctx["interactions"]:
            lines.append(
                f"- [{inter.interaction_date}] ({inter.interaction_type}, Sentiment: {inter.sentiment}): "
                f"{inter.summary}" + (f" | Notes: {inter.raw_notes}" if inter.raw_notes else "")
            )
            sources.append({
                "source": "SQLite Interaction",
                "type": inter.interaction_type,
                "title": f"{inter.interaction_type} ({inter.interaction_date})",
                "snippet": inter.summary[:180],
            })

    if ctx["memories"]:
        lines.append("\nSTRUCTURED DEAL MEMORIES (SQLite):")
        for mem in ctx["memories"][-12:]:
            sync_tag = "Hindsight+SQLite" if mem.hindsight_synced else "SQLite"
            lines.append(f"- [{mem.memory_type} | {sync_tag}] {mem.title}: {mem.content}")

    if ctx["objections"]:
        lines.append("\nOBJECTIONS:")
        for obj in ctx["objections"]:
            lines.append(
                f"- [{obj.resolution_status}] {obj.category} ({obj.date_raised}): {obj.description}"
                + (f" | Successful approach: {obj.successful_approach}" if obj.successful_approach else "")
            )
            sources.append({
                "source": "Objection Tracker",
                "type": obj.category,
                "title": f"{obj.category} ({obj.resolution_status})",
                "snippet": obj.description[:180],
            })

    if ctx["stakeholders"]:
        lines.append("\nSTAKEHOLDERS:")
        for st in ctx["stakeholders"]:
            lines.append(f"- {st.name} ({st.role}, Influence: {st.influence_level}, Sentiment: {st.sentiment}): Concerns={st.concerns or 'None'}; Preferences={st.preferences or 'None'}")

    if ctx["followups"]:
        lines.append("\nFOLLOW-UPS:")
        for fu in ctx["followups"]:
            lines.append(f"- [{fu.status} | {fu.priority}] {fu.title} (Due: {fu.due_date})")

    return "\n".join(lines), sources


def _build_workspace_context_text(db: Session) -> tuple[str, list[dict[str, Any]]]:
    deals = db.query(Deal).order_by(Deal.value.desc()).all()
    followups = db.query(FollowUp).filter(FollowUp.status != "Completed").order_by(FollowUp.due_date.asc()).all()
    interactions = db.query(Interaction).order_by(Interaction.interaction_date.desc(), Interaction.id.desc()).limit(6).all()
    sources: list[dict[str, Any]] = []

    lines = ["WORKSPACE PIPELINE SNAPSHOT:"]
    for d in deals:
        lines.append(
            f"- Deal #{d.id}: {d.name} | Company: {d.company_name} | Customer: {d.customer_name} | "
            f"Stage: {d.stage} | Value: ${d.value:,.0f} | Risk: {d.risk_status} ({d.risk_score}/100) | "
            f"Competitors: {d.competitors or 'None'} | Risk Reason: {d.risk_reason}"
        )
        sources.append({
            "source": "Deal Pipeline",
            "type": d.stage,
            "title": f"{d.name} ({d.company_name})",
            "snippet": f"${d.value:,.0f} • {d.risk_status} risk",
        })

    if followups:
        lines.append("\nPENDING FOLLOW-UPS:")
        for fu in followups[:8]:
            d_name = fu.deal.company_name if fu.deal else f"Deal #{fu.deal_id}"
            lines.append(f"- [{fu.priority}] {d_name}: {fu.title} (Due {fu.due_date})")

    if interactions:
        lines.append("\nRECENT INTERACTIONS:")
        for inter in interactions:
            c_name = inter.deal.company_name if inter.deal else f"Deal #{inter.deal_id}"
            lines.append(f"- [{inter.interaction_date}] {c_name} ({inter.interaction_type}): {inter.summary}")

    return "\n".join(lines), sources


def _generate_demo_response(
    db: Session,
    message: str,
    deal: Deal | None,
    hindsight_result: dict[str, Any],
    history_messages: list[AIMessage],
) -> tuple[str, list[str]]:
    """
    Deterministic, 100% grounded Demo Intelligence response when GEMINI_API_KEY is not configured.
    Never fabricates facts; synthesizes directly from retrieved Hindsight/SQLite memories.
    """
    msg = (message or "").strip().lower()

    # Portfolio / multi-deal queries when user didn't ask about a specific deal
    if any(k in msg for k in ["summarize all", "active deals", "my pipeline", "all my active"]):
        active = db.query(Deal).filter(Deal.stage.notin_(["Closed Won", "Closed Lost"])).order_by(Deal.value.desc()).all()
        if not active:
            return "You currently have no active deals in the pipeline.", ["Add a new deal to begin tracking"]
        total_val = sum(d.value for d in active)
        bullets = [
            f"- **{d.name}** ({d.company_name}) — ${d.value:,.0f} | Stage: {d.stage} | Risk: {d.risk_status} ({d.risk_score}/100)"
            + (f" | Competitors: {d.competitors}" if d.competitors else "")
            for d in active
        ]
        return (
            f"You have **{len(active)} active deal(s)** totaling **${total_val:,.0f}** in pipeline value:\n\n"
            + "\n".join(bullets),
            ["Which deals are at risk?", "Which customers need follow-up?"],
        )

    if any(k in msg for k in ["at risk", "immediate attention", "risky deals", "highest risk"]):
        at_risk = (
            db.query(Deal)
            .filter(Deal.stage.notin_(["Closed Won", "Closed Lost"]), Deal.risk_status.in_(["High", "Medium"]))
            .order_by(Deal.risk_score.desc())
            .all()
        )
        if not at_risk:
            return "No active deals are currently flagged as Medium or High risk.", ["Summarize all my active deals."]
        lines = [
            f"- **{d.name}** ({d.company_name}) — **{d.risk_status} Risk ({d.risk_score}/100)**: {d.risk_reason}"
            for d in at_risk
        ]
        return (
            f"**{len(at_risk)} active deal(s)** need attention:\n\n" + "\n".join(lines),
            [f"Prepare me for my next meeting with {at_risk[0].company_name}", "What should I do next?"],
        )

    if any(k in msg for k in ["need follow-up", "need followup", "pending follow", "upcoming follow"]):
        pending = db.query(FollowUp).filter(FollowUp.status != "Completed").order_by(FollowUp.due_date.asc()).all()
        if not pending:
            return "All recorded follow-ups are currently completed.", ["Summarize all my active deals."]
        lines = [
            f"- **{fu.deal.company_name if fu.deal else 'Deal'}** ({fu.priority}): {fu.title} — Due `{fu.due_date}`"
            for fu in pending[:8]
        ]
        return (
            f"**{len(pending)} follow-up(s)** are pending:\n\n" + "\n".join(lines),
            ["Which deals are at risk?", "What should I do next?"],
        )

    # Deal-specific grounded intelligence
    if not deal:
        return (
            "Please select a deal or mention a customer/company name (for example, ask about a specific company or say 'Summarize all my active deals').",
            ["Summarize all my active deals.", "Which deals are at risk?", "Which customers need follow-up?"],
        )

    ctx = build_deal_memory_context(db, deal)
    interactions = ctx["interactions"]
    objections = ctx["objections"]
    by_type = ctx["memories_by_type"]
    followups = ctx["followups"]
    stakeholders = ctx["stakeholders"]
    hm_texts = [m["text"] for m in hindsight_result.get("memories", [])]

    all_text_corpus = " ".join(
        [i.summary + " " + (i.raw_notes or "") for i in interactions]
        + [o.description for o in objections]
        + hm_texts
    ).lower()

    has_expensive = any(k in all_text_corpus for k in ["expensive", "too costly", "high price", "budget", "cost"])
    has_competitor = bool(deal.competitors) or any(k in all_text_corpus for k in ["competitor", "alternative vendor", "rival"])
    has_flexible = any(k in all_text_corpus for k in ["flexible pricing", "flexible model", "phased", "payment plan"])

    # "What are this customer's main concerns?" or general concern summary
    if any(k in msg for k in ["main concern", "concerns", "what happened", "tell me about", "summary", "last customer meeting", "last meeting"]):
        if not interactions and not objections:
            return (
                f"No customer interactions or concerns have been recorded yet for **{deal.name}** ({deal.company_name}). Record a meeting or call to build persistent deal memory.",
                ["Log an interaction for this deal", "Which deals are at risk?"],
            )

        if has_expensive and has_competitor and has_flexible:
            comp_str = deal.competitors if deal.competitors else "a competitor"
            reply = (
                f"The customer previously expressed pricing concerns compared with {comp_str} "
                f"and later requested a flexible pricing model.\n\n"
                f"**Stored Memory Evidence ({deal.company_name} — {deal.name}):**\n"
                + "\n".join(f"- [{i.interaction_date}] ({i.interaction_type}): {i.summary}" for i in interactions[-4:])
            )
            return reply, ["What should I do next?", "Prepare me for my next meeting."]

        if "last" in msg and "meeting" in msg:
            meetings = [i for i in interactions if i.interaction_type.lower() == "meeting"]
            target = meetings[-1] if meetings else interactions[-1]
            return (
                f"In the latest recorded {target.interaction_type.lower()} for **{deal.company_name}** on **{target.interaction_date}** "
                f"(Sentiment: {target.sentiment}):\n\n> {target.summary}"
                + (f"\n\n**Notes:** {target.raw_notes}" if target.raw_notes else ""),
                ["What objections did this customer raise?", "What should I do next?"],
            )

        parts = [f"Here is the persistent memory summary for **{deal.name}** ({deal.company_name}, Stage: {deal.stage}, Value: ${deal.value:,.0f}):"]
        if interactions:
            parts.append("**Recent Conversations:**\n" + "\n".join(f"- [{i.interaction_date}] {i.summary}" for i in interactions[-4:]))
        if objections:
            parts.append("**Recorded Objections:**\n" + "\n".join(f"- [{o.resolution_status}] {o.category}: {o.description}" for o in objections))
        if deal.competitors:
            parts.append(f"**Competitors Mentioned:** {deal.competitors}")
        return "\n\n".join(parts), ["What should I do next?", "Prepare me for my next meeting."]

    # Objections
    if any(k in msg for k in ["objection", "last objection", "pushback"]):
        if not objections:
            return f"No objections have been recorded for **{deal.name}** ({deal.company_name}).", ["What should I do next?"]
        latest = objections[0]
        others = "\n".join(f"- [{o.resolution_status}] **{o.category}** ({o.date_raised}): {o.description}" for o in objections)
        return (
            f"The most recent objection raised for **{deal.company_name}** ({latest.date_raised}) is **{latest.category}** ({latest.resolution_status}):\n"
            f"> {latest.description}\n\n**All Tracked Objections:**\n{others}",
            ["What should I do next?", "Prepare me for my next meeting."],
        )

    # Competitors
    if any(k in msg for k in ["competitor", "competing", "alternative"]):
        comp_mems = by_type.get("competitor", [])
        if not deal.competitors and not comp_mems and not has_competitor:
            return f"No competitors have been mentioned yet in stored records for **{deal.company_name}**.", ["What objections did this customer raise?"]
        comp_label = deal.competitors or "an unnamed competitor"
        details = "\n".join(f"- {m.title}: {m.content}" for m in comp_mems)
        return (
            f"**{deal.company_name}** has referenced **{comp_label}** during evaluations.\n"
            + (f"\n**Stored Memory Context:**\n{details}" if details else ""),
            ["What pricing did we discuss?", "What should I do next?"],
        )

    # Pricing
    if any(k in msg for k in ["pricing", "price", "cost", "budget", "expensive"]):
        pricing_mems = by_type.get("pricing", [])
        pref_mems = [m for m in by_type.get("preference", []) if "pric" in m.content.lower() or "flexible" in m.content.lower()]
        if not pricing_mems and not pref_mems and not has_expensive:
            return f"No pricing discussions are currently stored for **{deal.company_name}**.", ["What should I do next?"]
        items = "\n".join(f"- {m.title}: {m.content}" for m in (pricing_mems + pref_mems))
        return (
            f"**Pricing & Commercial Memory for {deal.company_name}:**\n{items}",
            ["What should I do next?", "Prepare me for my next meeting."],
        )

    # Pre-call briefing
    if any(k in msg for k in ["prepare", "pre-call", "next meeting", "briefing", "what should i discuss"]):
        brief = generate_pre_call_briefing(db, deal)
        tp = "\n".join(f"- {p}" for p in brief["suggested_talking_points"][:4])
        na = "\n".join(f"- {a}" for a in brief["recommended_next_actions"][:4])
        return (
            f"**Pre-Call Intelligence for {deal.name} ({deal.company_name}):**\n"
            f"{brief['meeting_preparation_summary']}\n\n"
            f"**Suggested Talking Points:**\n{tp}\n\n"
            f"**Recommended Next Actions:**\n{na}",
            ["What should I do next?", "What objections did this customer raise?"],
        )

    # Next steps / recommendations (also covers follow-up after discussing concerns!)
    if any(k in msg for k in ["what should i do", "next step", "next action", "recommend", "strategy", "do next"]):
        analysis = generate_deal_analysis(db, deal)
        if (has_expensive or has_flexible) and has_competitor:
            comp_label = deal.competitors if deal.competitors else "the competitor"
            lead = (
                f"Consider preparing a flexible pricing proposal and explaining the value of your product compared with {comp_label}."
            )
        elif has_flexible or has_expensive:
            lead = "Consider preparing a flexible, phased pricing proposal backed by a clear ROI breakdown."
        else:
            lead = analysis["suggested_next_actions"][0] if analysis["suggested_next_actions"] else "Confirm next milestone with key stakeholders."

        actions = "\n".join(f"- {a}" for a in analysis["suggested_next_actions"])
        strats = "\n".join(f"- {s}" for s in analysis["personalized_strategies"][:3])
        return (
            f"{lead}\n\n**Recommended Next Actions ({deal.company_name}):**\n{actions}\n\n"
            f"**Grounded Strategy Rationale:**\n{strats}",
            ["Prepare me for my next meeting.", "What are this customer's main concerns?"],
        )

    # Fallback: grounded summary of deal memory
    recent_inter = interactions[-1].summary if interactions else "No interactions recorded yet."
    return (
        f"Based on stored memory for **{deal.name}** ({deal.company_name}, {deal.stage}, ${deal.value:,.0f}):\n"
        f"- **Latest Interaction:** {recent_inter}\n"
        f"- **Risk Status:** {deal.risk_status} ({deal.risk_score}/100) — {deal.risk_reason}\n"
        f"- **Unresolved Objections:** {sum(1 for o in objections if o.resolution_status != 'Resolved')}\n"
        f"- **Stakeholders Tracked:** {len(stakeholders)} | **Pending Follow-ups:** {sum(1 for f in followups if f.status != 'Completed')}",
        ["What are this customer's main concerns?", "What should I do next?", "Prepare me for my next meeting."],
    )


def generate_chat_response(
    db: Session,
    *,
    message: str,
    deal_id: int | None = None,
    conversation_id: int | None = None,
    channel: str = "chat",
    language: str = "en-US",
) -> dict[str, Any]:
    """
    SHARED AI BRAIN: Powers both AI Chat Assistant and Voice Sales Copilot.
    Retrieves Hindsight AI long-term memory + SQLite deal records + conversation history,
    then generates a grounded response via Google Gemini (or labelled Demo Mode fallback).
    """
    clean_message = (message or "").strip()
    if not clean_message:
        raise ValueError("Message cannot be empty.")

    conversation: AIConversation | None = None
    if conversation_id:
        conversation = db.query(AIConversation).filter(AIConversation.id == conversation_id).first()

    target_deal = _resolve_target_deal(db, clean_message, deal_id, conversation)

    if conversation is None:
        title_prefix = "Voice Copilot" if channel == "voice" else "Deal Copilot"
        title_suffix = target_deal.company_name if target_deal else "Workspace"
        conversation = AIConversation(
            deal_id=target_deal.id if target_deal else None,
            channel=channel,
            title=f"{title_prefix}: {title_suffix}",
        )
        db.add(conversation)
        db.flush()
    elif target_deal and not conversation.deal_id:
        conversation.deal_id = target_deal.id

    # Load prior conversation turns BEFORE inserting current user message (trimmed to last 12 for token limit)
    history_messages = (
        db.query(AIMessage)
        .filter(AIMessage.conversation_id == conversation.id)
        .order_by(AIMessage.id.asc())
        .all()
    )[-12:]

    # Save user message and commit immediately so SQLite write locks are not held during external API calls
    user_msg = AIMessage(
        conversation_id=conversation.id,
        role="user",
        content=clean_message,
        mode=settings.resolved_provider(),
        channel=channel,
        deal_id=target_deal.id if target_deal else None,
        sources_json="[]",
    )
    db.add(user_msg)
    db.commit()

    # Retrieve persistent memories from Hindsight + SQLite
    hindsight_result = {"used": False, "memories": [], "reflection": "", "error": ""}
    if target_deal:
        hindsight_result = recall_from_hindsight(
            query=clean_message,
            deal_id=target_deal.id,
            customer_id=target_deal.customer_id,
        )
        context_text, sources = _build_deal_context_text(db, target_deal, hindsight_result)
    else:
        context_text, sources = _build_workspace_context_text(db)

    hindsight_used = bool(hindsight_result.get("used") and hindsight_result.get("memories"))
    memory_backend = "hindsight+sqlite" if hindsight_used else "sqlite-fallback"

    provider = settings.resolved_provider()
    reply = ""
    mode_used = provider
    suggested_followups: list[str] = []

    if provider in ("gemini", "groq"):
        try:
            voice_instruction = (
                "The user is interacting via the Voice Assistant. Keep the answer concise, natural to speak aloud (2-4 sentences unless more detail is requested), and avoid heavy markdown tables."
                if channel == "voice"
                else "Provide a clear, structured, actionable response."
            )
            lang_instruction = (
                "Respond in Telugu (te-IN) if appropriate, or clearly using simple terms."
                if language.lower().startswith("te")
                else f"Respond in English ({language})."
            )
            system_instruction = (
                "You are Deal Intelligence Agent, an intelligent AI Sales & Revenue Copilot powered by persistent memory.\n"
                "RULES:\n"
                "1. Ground EVERY claim strictly in the retrieved Hindsight memories and SQLite CRM records provided below.\n"
                "2. Never fabricate meetings, pricing numbers, competitor names, or historical facts that are not in the context.\n"
                "3. If information is missing from memory, state clearly what is not recorded.\n"
                "4. Explain your recommendations clearly based on past objections, pricing discussions, and competitor threats.\n"
                f"5. {voice_instruction}\n"
                f"6. {lang_instruction}"
            )
            reply = _generate_with_gemini_and_groq_fallback(
                prompt=clean_message,
                system_instruction=system_instruction,
                history_messages=history_messages,
                context_text=context_text,
                temperature=0.25,
                json_mode=False,
            )
            mode_used = "ai"
            suggested_followups = (
                ["What should I do next?", "Prepare me for my next meeting.", "What objections did this customer raise?"]
                if target_deal
                else ["Which deals are at risk?", "Which customers need follow-up?"]
            )
        except Exception as exc:
            logger.warning("Primary and fallback AI providers unavailable, using Demo Mode: %s", exc)
            reply, suggested_followups = _generate_demo_response(
                db, clean_message, target_deal, hindsight_result, history_messages
            )
            reply = f"[Demo Fallback — AI unavailable: {exc}]\n\n{reply}"
            mode_used = "demo-fallback"
    else:
        reply, suggested_followups = _generate_demo_response(
            db, clean_message, target_deal, hindsight_result, history_messages
        )
        mode_used = "demo"

    assistant_msg = AIMessage(
        conversation_id=conversation.id,
        role="assistant",
        content=reply,
        mode=mode_used,
        channel=channel,
        deal_id=target_deal.id if target_deal else None,
        sources_json=json.dumps(sources[:8]),
    )
    db.add(assistant_msg)
    db.commit()
    db.refresh(assistant_msg)

    return {
        "conversation_id": conversation.id,
        "message_id": assistant_msg.id,
        "reply": reply,
        "mode": mode_used,
        "memory_backend": memory_backend,
        "hindsight_used": hindsight_used,
        "deal_id": target_deal.id if target_deal else None,
        "deal_name": f"{target_deal.name} ({target_deal.company_name})" if target_deal else None,
        "sources": sources[:8],
        "suggested_followups": suggested_followups,
    }


def enhance_pre_call_briefing(db: Session, deal: Deal) -> dict[str, Any]:
    """Generate PREPARE FOR MY CALL briefing grounded in Hindsight + SQLite, enhanced by Gemini when configured."""
    base = generate_pre_call_briefing(db, deal)
    hindsight_res = recall_from_hindsight(
        query=f"Prepare for next sales call with {deal.company_name} ({deal.customer_name}) on {deal.name}. Summarize conversations, objections, pricing, competitors, and winning approaches.",
        deal_id=deal.id,
        customer_id=deal.customer_id,
    )
    base["hindsight_used"] = bool(hindsight_res.get("used") and hindsight_res.get("memories"))
    base["mode"] = "demo"

    if settings.resolved_provider() in ("gemini", "groq"):
        try:
            context_text, _ = _build_deal_context_text(db, deal, hindsight_res)
            prompt = (
                "Generate a crisp executive 'meeting_preparation_summary', 4 'suggested_talking_points', "
                "and 4 'recommended_next_actions' for this sales call based strictly on the provided memories.\n"
                "Return ONLY JSON with keys: meeting_preparation_summary (string), suggested_talking_points (array of strings), recommended_next_actions (array of strings).\n\n"
                f"{context_text}"
            )
            raw = _generate_with_gemini_and_groq_fallback(
                prompt=prompt,
                temperature=0.2,
                json_mode=True,
            )
            parsed = json.loads(_strip_json_fences(raw))
            if parsed.get("meeting_preparation_summary"):
                base["meeting_preparation_summary"] = parsed["meeting_preparation_summary"]
            if parsed.get("suggested_talking_points"):
                base["suggested_talking_points"] = parsed["suggested_talking_points"]
            if parsed.get("recommended_next_actions"):
                base["recommended_next_actions"] = parsed["recommended_next_actions"]
            base["mode"] = "ai"
        except Exception as exc:
            logger.warning("AI pre-call enhancement failed, using grounded SQLite briefing: %s", exc)
    return base


def enhance_deal_analysis(db: Session, deal: Deal) -> dict[str, Any]:
    """Generate Deal Intelligence report with Hindsight memory + Gemini when configured."""
    analysis = generate_deal_analysis(db, deal)
    hindsight_res = recall_from_hindsight(
        query=f"Deal risks, objections, pricing, competitors, and next best actions for {deal.company_name} ({deal.name})",
        deal_id=deal.id,
        customer_id=deal.customer_id,
    )
    analysis["hindsight_used"] = bool(hindsight_res.get("used") and hindsight_res.get("memories"))
    analysis["hindsight_memories"] = hindsight_res.get("memories", [])[:6]
    analysis["mode"] = "demo"

    if settings.resolved_provider() in ("gemini", "groq"):
        try:
            context_text, _ = _build_deal_context_text(db, deal, hindsight_res)
            prompt = (
                "Analyze this sales deal strictly from the retrieved context and return ONLY JSON with:\n"
                "- customer_interest: string\n"
                "- risk_explanation: string\n"
                "- personalized_strategies: array of 3-4 strings\n"
                "- suggested_next_actions: array of 3-4 strings\n"
                "- recommended_followup_message: string (ready-to-send email)\n\n"
                f"{context_text}"
            )
            raw = _generate_with_gemini_and_groq_fallback(
                prompt=prompt,
                temperature=0.25,
                json_mode=True,
            )
            parsed = json.loads(_strip_json_fences(raw))
            for k in ("customer_interest", "risk_explanation", "personalized_strategies", "suggested_next_actions", "recommended_followup_message"):
                if parsed.get(k):
                    analysis[k] = parsed[k]
            analysis["mode"] = "ai"
        except Exception as exc:
            logger.warning("AI deal analysis failed, using grounded SQLite analysis: %s", exc)
    return analysis


def analyze_objections_with_ai(db: Session) -> dict[str, Any]:
    """Aggregate objection analytics and generate AI pattern recommendations."""
    objections = db.query(Objection).order_by(Objection.date_raised.desc(), Objection.id.desc()).all()
    by_category: dict[str, dict[str, Any]] = {}
    for obj in objections:
        entry = by_category.setdefault(
            obj.category,
            {"category": obj.category, "total": 0, "resolved": 0, "unresolved": 0, "successful_approaches": []},
        )
        entry["total"] += 1
        if obj.resolution_status == "Resolved":
            entry["resolved"] += 1
        else:
            entry["unresolved"] += 1
        if obj.successful_approach and obj.successful_approach not in entry["successful_approaches"]:
            entry["successful_approaches"].append(obj.successful_approach)

    patterns = list(by_category.values())
    patterns.sort(key=lambda x: x["total"], reverse=True)

    recommendations: list[dict[str, str]] = []
    for p in patterns:
        cat = p["category"]
        if p["successful_approaches"]:
            rec = p["successful_approaches"][0]
        elif cat == "Pricing / Budget":
            rec = "Offer phased/flexible pricing tiers tied to ROI payback milestones and executive TCO comparison."
        elif cat == "Competitor Lock-in":
            rec = "Present a migration blueprint, total-cost comparison, and unique AI memory capabilities."
        elif cat == "Management Approval":
            rec = "Equip your champion with a 1-page CFO business case and security/ROI proof points."
        elif cat == "Missing Features":
            rec = "Demo workaround APIs, share roadmap commitments, and validate must-have vs nice-to-have scope."
        else:
            rec = "Align on a mutual action plan with clear evaluation criteria and target dates."

        recommendations.append({
            "category": cat,
            "count": str(p["total"]),
            "unresolved": str(p["unresolved"]),
            "recommended_response": rec,
        })

    ai_summary = (
        f"Tracked {len(objections)} total objection(s) across {len(patterns)} categories. "
        + (f"Top recurring objection: {patterns[0]['category']} ({patterns[0]['total']} occurrences)." if patterns else "")
    )
    mode = "demo"

    if settings.resolved_provider() in ("gemini", "groq") and objections:
        try:
            obj_lines = "\n".join(
                f"- [{o.resolution_status}] {o.category}: {o.description} (Success: {o.successful_approach or 'N/A'})"
                for o in objections[:20]
            )
            text = _generate_with_gemini_and_groq_fallback(
                prompt=(
                    "Summarize key objection patterns and winning counter-strategies in 2-3 sentences based strictly on these CRM objections:\n"
                    + obj_lines
                ),
                temperature=0.2,
                json_mode=False,
            )
            if text:
                ai_summary = text
                mode = "ai"
        except Exception as exc:
            logger.warning("AI objection summary failed: %s", exc)

    return {
        "total_objections": len(objections),
        "resolved_count": sum(1 for o in objections if o.resolution_status == "Resolved"),
        "unresolved_count": sum(1 for o in objections if o.resolution_status != "Resolved"),
        "by_category": patterns,
        "recommendations": recommendations,
        "ai_summary": ai_summary,
        "mode": mode,
    }
