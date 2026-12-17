from datetime import date, datetime
from typing import Any
from sqlalchemy.orm import Session

from app.models.entities import Deal, DealMemory, FollowUp, Interaction, Objection
from app.services.memory_service import build_deal_memory_context


def _parse_date(date_str: str) -> date | None:
    if not date_str:
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(date_str[:10], fmt).date()
        except ValueError:
            continue
    return None


def recalculate_deal_risk(db: Session, deal: Deal) -> tuple[int, str, str]:
    """Calculate transparent deal risk score (0-100), status, and factual explanation from DB records."""
    if deal.stage == "Closed Won":
        deal.risk_score = 5
        deal.risk_status = "Low"
        deal.risk_reason = "Deal closed won; no active pipeline risk."
        return deal.risk_score, deal.risk_status, deal.risk_reason

    if deal.stage == "Closed Lost":
        deal.risk_score = 95
        deal.risk_status = "High"
        deal.risk_reason = "Deal closed lost; retained for historical intelligence."
        return deal.risk_score, deal.risk_status, deal.risk_reason

    score = 10
    reasons: list[str] = []

    unresolved_objs = (
        db.query(Objection)
        .filter(Objection.deal_id == deal.id, Objection.resolution_status != "Resolved")
        .all()
    )
    if unresolved_objs:
        score += min(36, len(unresolved_objs) * 18)
        cats = ", ".join(sorted({o.category for o in unresolved_objs}))
        reasons.append(f"{len(unresolved_objs)} unresolved objection(s) ({cats})")

    pricing_memories = (
        db.query(DealMemory)
        .filter(DealMemory.deal_id == deal.id, DealMemory.memory_type == "pricing")
        .count()
    )
    if pricing_memories > 0 and any(o.category == "Pricing / Budget" for o in unresolved_objs):
        score += 12
        reasons.append("Unresolved pricing/budget sensitivity recorded in memory")

    competitor_memories = (
        db.query(DealMemory)
        .filter(DealMemory.deal_id == deal.id, DealMemory.memory_type == "competitor")
        .count()
    )
    if (deal.competitors and deal.competitors.strip()) or competitor_memories > 0:
        score += 15
        comp_label = deal.competitors.strip() if deal.competitors and deal.competitors.strip() else "unnamed competitor"
        reasons.append(f"Active competitor threat ({comp_label})")

    interactions = (
        db.query(Interaction)
        .filter(Interaction.deal_id == deal.id)
        .order_by(Interaction.interaction_date.desc())
        .all()
    )
    today = date.today()
    if not interactions:
        score += 20
        reasons.append("No recorded customer interactions yet")
    else:
        latest_dt = _parse_date(interactions[0].interaction_date)
        if latest_dt:
            days_since = (today - latest_dt).days
            if days_since > 14:
                score += 18
                reasons.append(f"No customer interaction in {days_since} days")

    pending_followups = (
        db.query(FollowUp)
        .filter(FollowUp.deal_id == deal.id, FollowUp.status != "Completed")
        .all()
    )
    overdue = [f for f in pending_followups if (_parse_date(f.due_date) or today) < today]
    if overdue:
        score += min(20, len(overdue) * 10)
        reasons.append(f"{len(overdue)} overdue follow-up(s)")

    score = max(5, min(98, score))
    if score >= 60:
        status = "High"
    elif score >= 35:
        status = "Medium"
    else:
        status = "Low"

    deal.risk_score = score
    deal.risk_status = status
    deal.risk_reason = "; ".join(reasons) if reasons else "Healthy engagement cadence with no unresolved blockers."
    return score, status, deal.risk_reason


def find_similar_deals(db: Session, deal: Deal, limit: int = 3) -> list[dict[str, Any]]:
    """Find historical deals (especially Closed Won/Lost) with matching objections, competitors, or stage."""
    others = db.query(Deal).filter(Deal.id != deal.id).all()
    current_objs = {
        o.category
        for o in db.query(Objection).filter(Objection.deal_id == deal.id).all()
    }
    current_comps = {
        c.strip().lower()
        for c in (deal.competitors or "").split(",")
        if c.strip()
    }
    current_mem_types = {
        m.memory_type
        for m in db.query(DealMemory).filter(DealMemory.deal_id == deal.id).all()
    }

    scored: list[tuple[int, dict[str, Any]]] = []
    for other in others:
        match_score = 0
        match_reasons: list[str] = []

        other_objs = db.query(Objection).filter(Objection.deal_id == other.id).all()
        other_obj_cats = {o.category for o in other_objs}
        shared_objs = current_objs.intersection(other_obj_cats)
        if shared_objs:
            match_score += len(shared_objs) * 30
            match_reasons.append(f"Shared objection(s): {', '.join(sorted(shared_objs))}")

        other_comps = {c.strip().lower() for c in (other.competitors or "").split(",") if c.strip()}
        shared_comps = current_comps.intersection(other_comps)
        if shared_comps:
            match_score += len(shared_comps) * 25
            match_reasons.append(f"Same competitor: {', '.join(sorted(shared_comps))}")

        other_mems = db.query(DealMemory).filter(DealMemory.deal_id == other.id).all()
        if "pricing" in current_mem_types and any(m.memory_type == "pricing" for m in other_mems):
            match_score += 20
            match_reasons.append("Similar pricing sensitivity")

        if other.stage in ("Closed Won", "Closed Lost"):
            match_score += 10  # Prefer historical closed outcomes for learning

        if match_score > 0:
            winning = [m.content for m in other_mems if m.memory_type == "winning_strategy"]
            failed = [m.content for m in other_mems if m.memory_type == "failed_approach"]
            resolved_approaches = [o.successful_approach for o in other_objs if o.successful_approach]
            scored.append((
                match_score,
                {
                    "deal_id": other.id,
                    "deal_name": other.name,
                    "company_name": other.company_name,
                    "stage": other.stage,
                    "value": other.value,
                    "similarity_score": min(99, match_score),
                    "match_reasons": match_reasons,
                    "winning_strategies": winning + resolved_approaches,
                    "failed_approaches": failed,
                },
            ))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [item[1] for item in scored[:limit]]


def generate_pre_call_briefing(db: Session, deal: Deal) -> dict[str, Any]:
    """Generate the 11-section PREPARE FOR MY CALL briefing strictly grounded in SQLite memory."""
    ctx = build_deal_memory_context(db, deal)
    customer = ctx["customer"]
    interactions = ctx["interactions"]
    by_type = ctx["memories_by_type"]
    objections = ctx["objections"]
    stakeholders = ctx["stakeholders"]
    followups = ctx["followups"]
    similar = find_similar_deals(db, deal, limit=2)

    customer_background = (
        f"{deal.customer_name} at {deal.company_name}"
        + (f" ({customer.industry}, {customer.location})" if customer and (customer.industry or customer.location) else "")
        + (f". Contact: {deal.customer_email or customer.email}" if (deal.customer_email or (customer and customer.email)) else "")
        + (f". Preferences: {customer.preferences}" if customer and customer.preferences else "")
    )

    company_info = (
        f"Company: {deal.company_name}. Deal: {deal.name} valued at ${deal.value:,.0f} "
        f"in stage '{deal.stage}' (Expected close: {deal.expected_closing_date or 'Not set'}). "
        f"Risk: {deal.risk_status} ({deal.risk_score}/100)."
        + (f" Notes: {customer.notes}" if customer and customer.notes else "")
    )

    previous_conversations = [
        f"[{i.interaction_date}] ({i.interaction_type} - {i.sentiment}): {i.summary}"
        for i in interactions
    ]

    previously_raised_objections = [
        f"[{o.resolution_status}] {o.category}: {o.description} (Raised {o.date_raised})"
        for o in objections
    ]

    competitors_mentioned = []
    if deal.competitors:
        competitors_mentioned.append(f"Tracked competitors: {deal.competitors}")
    for m in by_type.get("competitor", []):
        competitors_mentioned.append(f"{m.title}: {m.content}")

    pricing_discussions = [f"{m.title}: {m.content}" for m in by_type.get("pricing", [])]
    if not pricing_discussions:
        pricing_discussions = [
            f"{m.title}: {m.content}"
            for m in by_type.get("proposal", [])
            if "pric" in m.content.lower() or "cost" in m.content.lower()
        ]

    unresolved_concerns = [
        f"{o.category}: {o.description}"
        for o in objections
        if o.resolution_status != "Resolved"
    ]
    for s in stakeholders:
        if s.concerns:
            unresolved_concerns.append(f"Stakeholder {s.name} ({s.role}): {s.concerns}")

    successful_approaches = [m.content for m in by_type.get("winning_strategy", [])]
    for sim in similar:
        if sim["stage"] == "Closed Won":
            for strat in sim["winning_strategies"]:
                successful_approaches.append(f"From won deal '{sim['deal_name']}': {strat}")

    unsuccessful_approaches = [m.content for m in by_type.get("failed_approach", [])]
    for sim in similar:
        if sim["stage"] == "Closed Lost":
            for fail in sim["failed_approaches"]:
                unsuccessful_approaches.append(f"From lost deal '{sim['deal_name']}': {fail}")

    talking_points: list[str] = []
    if pricing_discussions or any(o.category == "Pricing / Budget" for o in objections):
        talking_points.append("Present flexible/phased pricing options tied directly to measurable ROI and TCO.")
    if competitors_mentioned:
        talking_points.append(f"Differentiate product value clearly against {deal.competitors or 'the mentioned competitor'}, highlighting faster onboarding and lower total cost.")
    for pref in by_type.get("preference", []):
        talking_points.append(f"Address customer preference: {pref.content}")
    for s in stakeholders:
        if s.concerns:
            talking_points.append(f"Prepare executive reassurance for {s.name} ({s.role}) regarding: {s.concerns}")
    if not talking_points:
        talking_points.append("Confirm decision criteria, timeline, and key stakeholders before advancing stage.")

    next_actions: list[str] = []
    for fu in followups:
        if fu.status != "Completed":
            next_actions.append(f"[{fu.priority}] {fu.title} (Due {fu.due_date})")
    if any(o.category == "Pricing / Budget" and o.resolution_status != "Resolved" for o in objections):
        next_actions.append("Send a customized flexible pricing proposal with tiered rollout options.")
    if any(o.resolution_status != "Resolved" for o in objections):
        next_actions.append("Walk through each unresolved objection and document customer agreement.")
    if not next_actions:
        next_actions.append(f"Confirm next milestone to move '{deal.name}' from {deal.stage} toward closure.")

    summary = (
        f"Pre-call briefing for {deal.name} ({deal.company_name}): "
        f"{len(interactions)} recorded interaction(s), {len(unresolved_concerns)} unresolved concern(s), "
        f"and {deal.risk_status} risk ({deal.risk_score}/100). "
        + (f"Primary focus: {talking_points[0]}" if talking_points else "")
    )

    sections = {
        "deal_id": deal.id,
        "deal_name": deal.name,
        "customer_background": customer_background,
        "company_information": company_info,
        "previous_conversations": previous_conversations or ["No previous conversations recorded yet."],
        "previously_raised_objections": previously_raised_objections or ["No objections recorded yet."],
        "competitors_mentioned": competitors_mentioned or ["No competitors mentioned in stored records."],
        "pricing_discussions": pricing_discussions or ["No pricing discussions recorded yet."],
        "unresolved_customer_concerns": unresolved_concerns or ["No unresolved concerns currently flagged."],
        "successful_previous_approaches": successful_approaches or ["No successful approach patterns recorded yet."],
        "unsuccessful_previous_approaches": unsuccessful_approaches or ["No failed approach warnings recorded yet."],
        "suggested_talking_points": talking_points,
        "recommended_next_actions": next_actions,
        "meeting_preparation_summary": summary,
    }

    md_lines = [
        f"# PREPARE FOR MY CALL: {deal.name} ({deal.company_name})",
        f"**Summary:** {summary}",
        "",
        "## 1. Customer Background",
        customer_background,
        "",
        "## 2. Company Information",
        company_info,
        "",
        "## 3. Previous Conversations",
        *[f"- {x}" for x in sections["previous_conversations"]],
        "",
        "## 4. Previously Raised Objections",
        *[f"- {x}" for x in sections["previously_raised_objections"]],
        "",
        "## 5. Competitors Mentioned",
        *[f"- {x}" for x in sections["competitors_mentioned"]],
        "",
        "## 6. Pricing Discussions",
        *[f"- {x}" for x in sections["pricing_discussions"]],
        "",
        "## 7. Unresolved Customer Concerns",
        *[f"- {x}" for x in sections["unresolved_customer_concerns"]],
        "",
        "## 8. Successful Previous Approaches",
        *[f"- {x}" for x in sections["successful_previous_approaches"]],
        "",
        "## 9. Unsuccessful Previous Approaches",
        *[f"- {x}" for x in sections["unsuccessful_previous_approaches"]],
        "",
        "## 10. Suggested Talking Points",
        *[f"- {x}" for x in sections["suggested_talking_points"]],
        "",
        "## 11. Recommended Next Actions",
        *[f"- {x}" for x in sections["recommended_next_actions"]],
    ]
    sections["formatted_markdown"] = "\n".join(md_lines)
    return sections


def generate_deal_analysis(db: Session, deal: Deal) -> dict[str, Any]:
    """Generate complete AI Deal Intelligence report grounded in SQLite records."""
    recalculate_deal_risk(db, deal)
    ctx = build_deal_memory_context(db, deal)
    interactions = ctx["interactions"]
    by_type = ctx["memories_by_type"]
    objections = ctx["objections"]
    stakeholders = ctx["stakeholders"]
    similar = find_similar_deals(db, deal, limit=3)

    # Customer interest assessment
    sentiments = [i.sentiment for i in interactions]
    if "Positive" in sentiments or any("interested" in i.summary.lower() for i in interactions):
        interest = "Moderate to High — recorded interactions indicate active customer interest alongside commercial evaluation."
    elif not interactions:
        interest = "Unknown — no interactions recorded yet."
    else:
        interest = "Cautious — customer has raised concerns that require active resolution."

    unresolved = [o for o in objections if o.resolution_status != "Resolved"]
    pricing_items = [m.content for m in by_type.get("pricing", [])]
    competitor_items = [m.content for m in by_type.get("competitor", [])]
    pref_items = [m.content for m in by_type.get("preference", [])]

    strategies: list[str] = []
    objection_handling: list[dict[str, str]] = []
    for o in unresolved:
        if o.category == "Pricing / Budget":
            strategies.append("Structure a flexible/phased pricing proposal with milestone-based billing and an ROI payback breakdown.")
            objection_handling.append({
                "objection": o.description,
                "category": o.category,
                "recommended_response": "Acknowledge budget constraints, propose a modular or quarterly ramp pricing model, and quantify 6-month ROI versus manual workflows.",
            })
        elif o.category == "Competitor Lock-in":
            strategies.append(f"Build a side-by-side value matrix against {deal.competitors or 'the incumbent competitor'} focusing on migration speed and AI deal memory.")
            objection_handling.append({
                "objection": o.description,
                "category": o.category,
                "recommended_response": "Highlight lower total cost of ownership, zero-friction data migration, and capabilities competitors lack.",
            })
        else:
            strategies.append(f"Directly address '{o.category}' before advancing to the next stage.")
            objection_handling.append({
                "objection": o.description,
                "category": o.category,
                "recommended_response": f"Schedule a targeted working session with relevant stakeholders to resolve: {o.description}",
            })

    for sim in similar:
        if sim["stage"] == "Closed Won" and sim["winning_strategies"]:
            strategies.append(f"Apply winning tactic from '{sim['deal_name']}': {sim['winning_strategies'][0]}")

    if not strategies:
        strategies.append("Maintain weekly executive alignment and confirm mutual close plan milestones.")

    # Smart Follow-up Message grounded in actual latest interaction & concerns
    latest_summary = interactions[-1].summary if interactions else "our recent conversation"
    concern_phrase = unresolved[0].category.lower() if unresolved else "your key evaluation goals"
    if pricing_items or any("flexible pricing" in p.lower() for p in pref_items):
        followup_msg = (
            f"Hi {deal.customer_name},\n\n"
            f"Thank you for sharing your candid feedback during our recent discussions regarding {deal.name}. "
            f"Based on your interest in moving forward and your request for a flexible pricing model, "
            f"I have put together a tailored, phased pricing proposal that delivers strong ROI compared with {deal.competitors or 'alternative options'}.\n\n"
            f"Would Thursday work for a 20-minute walkthrough with your team?\n\nBest regards,\n{deal.sales_rep}"
        )
    else:
        followup_msg = (
            f"Hi {deal.customer_name},\n\n"
            f"Following up on {latest_summary[:120]}. I wanted to share a quick recap addressing {concern_phrase} "
            f"and confirm our next steps for {deal.company_name}.\n\n"
            f"Let me know your availability this week.\n\nBest regards,\n{deal.sales_rep}"
        )

    next_actions = []
    if pricing_items:
        next_actions.append("Prepare and present a customized flexible pricing proposal.")
    if deal.competitors or competitor_items:
        next_actions.append(f"Share competitive value comparison highlighting advantages over {deal.competitors or 'the competitor'}.")
    if stakeholders:
        next_actions.append(f"Engage key stakeholders ({', '.join(s.name for s in stakeholders[:3])}) ahead of closing date {deal.expected_closing_date or 'TBD'}.")
    if not next_actions:
        next_actions.append("Log next discovery/demo call and confirm mutual action plan.")

    return {
        "deal_id": deal.id,
        "deal_name": deal.name,
        "company_name": deal.company_name,
        "stage": deal.stage,
        "value": deal.value,
        "customer_interest": interest,
        "main_objections": [{"id": o.id, "category": o.category, "description": o.description, "status": o.resolution_status} for o in objections],
        "competitor_threats": competitor_items or ([f"Listed competitor: {deal.competitors}"] if deal.competitors else []),
        "stakeholder_concerns": [f"{s.name} ({s.role}): {s.concerns}" for s in stakeholders if s.concerns],
        "pricing_concerns": pricing_items,
        "deal_progress": f"Stage: {deal.stage} | {len(interactions)} interaction(s) | {len(ctx['memories'])} persistent memory record(s)",
        "risk_score": deal.risk_score,
        "risk_status": deal.risk_status,
        "risk_explanation": deal.risk_reason,
        "personalized_strategies": strategies,
        "suggested_next_actions": next_actions,
        "recommended_followup_message": followup_msg,
        "objection_handling_suggestions": objection_handling,
        "similar_deals": similar,
    }


def generate_workspace_insights(db: Session) -> list[dict[str, str]]:
    """Generate factual, data-backed AI insights across all deals in SQLite."""
    deals = db.query(Deal).all()
    active_deals = [d for d in deals if d.stage not in ("Closed Won", "Closed Lost")]
    won_deals = [d for d in deals if d.stage == "Closed Won"]
    lost_deals = [d for d in deals if d.stage == "Closed Lost"]

    insights: list[dict[str, str]] = []

    pricing_unresolved_deal_ids = {
        o.deal_id
        for o in db.query(Objection)
        .filter(Objection.category == "Pricing / Budget", Objection.resolution_status != "Resolved")
        .all()
    }
    active_pricing_risk = [d for d in active_deals if d.id in pricing_unresolved_deal_ids]
    if active_pricing_risk:
        names = ", ".join(d.company_name for d in active_pricing_risk[:3])
        insights.append({
            "type": "warning",
            "title": f"{len(active_pricing_risk)} active deal(s) have unresolved pricing objections",
            "description": f"Deals with {names} show pricing resistance. Consider preparing flexible pricing tiers or ROI calculators before the next call.",
        })

    comp_deals = [d for d in active_deals if d.competitors and d.competitors.strip()]
    if comp_deals:
        insights.append({
            "type": "competitor",
            "title": f"{len(comp_deals)} active deal(s) involve competitor evaluations",
            "description": f"Competitors tracked in active negotiations ({', '.join(sorted({d.competitors for d in comp_deals})[:3])}). Review battlecards in AI Intelligence.",
        })

    high_risk = [d for d in active_deals if d.risk_status == "High"]
    if high_risk:
        insights.append({
            "type": "risk",
            "title": f"{len(high_risk)} active deal(s) flagged as High Risk",
            "description": f"Highest risk: {high_risk[0].name} ({high_risk[0].risk_score}/100) — {high_risk[0].risk_reason}",
        })

    if won_deals or lost_deals:
        avg_won_interactions = (
            sum(db.query(Interaction).filter(Interaction.deal_id == d.id).count() for d in won_deals) / len(won_deals)
            if won_deals else 0
        )
        avg_lost_interactions = (
            sum(db.query(Interaction).filter(Interaction.deal_id == d.id).count() for d in lost_deals) / len(lost_deals)
            if lost_deals else 0
        )
        insights.append({
            "type": "pattern",
            "title": "Historical Win/Loss Engagement Pattern",
            "description": (
                f"Closed Won deals average {avg_won_interactions:.1f} recorded interactions vs "
                f"{avg_lost_interactions:.1f} for Closed Lost deals. Proactive objection resolution correlates with higher win rates."
            ),
        })

    return insights
