from collections import defaultdict
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.entities import Deal, DealMemory, FollowUp, Interaction, Objection
from app.services.deal_intelligence import generate_workspace_insights

router = APIRouter()

STAGE_ORDER = [
    "Lead",
    "Qualification",
    "Proposal",
    "Negotiation",
    "Closed Won",
    "Closed Lost",
]


@router.get("")
def get_dashboard(db: Session = Depends(get_db)):
    deals = db.query(Deal).all()
    active_deals = [d for d in deals if d.stage not in ("Closed Won", "Closed Lost")]
    won_deals = [d for d in deals if d.stage == "Closed Won"]
    lost_deals = [d for d in deals if d.stage == "Closed Lost"]
    at_risk_deals = [d for d in active_deals if d.risk_status in ("High", "Medium")]

    total_pipeline_value = sum(d.value for d in active_deals)
    stage_weights = {
        "Lead": 0.15,
        "Qualification": 0.35,
        "Proposal": 0.60,
        "Negotiation": 0.80,
        "Closed Won": 1.0,
        "Closed Lost": 0.0,
    }
    expected_revenue = sum(d.value * stage_weights.get(d.stage, 0.3) for d in active_deals) + sum(d.value for d in won_deals)

    # Sales pipeline & stage distribution
    stage_buckets = {s: {"stage": s, "count": 0, "value": 0.0} for s in STAGE_ORDER}
    for d in deals:
        b = stage_buckets.setdefault(d.stage, {"stage": d.stage, "count": 0, "value": 0.0})
        b["count"] += 1
        b["value"] += float(d.value or 0.0)
    pipeline_chart = list(stage_buckets.values())

    # Monthly revenue / expected close by YYYY-MM
    monthly_map: dict[str, dict[str, float]] = defaultdict(lambda: {"won": 0.0, "pipeline": 0.0})
    for d in deals:
        month_key = (d.expected_closing_date or "2026-12")[:7]
        if len(month_key) != 7 or "-" not in month_key:
            month_key = "Unscheduled"
        if d.stage == "Closed Won":
            monthly_map[month_key]["won"] += float(d.value or 0.0)
        elif d.stage != "Closed Lost":
            monthly_map[month_key]["pipeline"] += float(d.value or 0.0)
    monthly_revenue = [
        {"month": k, "won": v["won"], "expected": v["pipeline"]}
        for k, v in sorted(monthly_map.items())
    ]

    # Won vs Lost
    won_vs_lost = [
        {"name": "Closed Won", "count": len(won_deals), "value": sum(d.value for d in won_deals)},
        {"name": "Closed Lost", "count": len(lost_deals), "value": sum(d.value for d in lost_deals)},
        {"name": "Active Pipeline", "count": len(active_deals), "value": total_pipeline_value},
    ]

    # Deal risk distribution (across active deals)
    risk_counts = {"Low": 0, "Medium": 0, "High": 0}
    for d in active_deals:
        risk_counts[d.risk_status] = risk_counts.get(d.risk_status, 0) + 1
    risk_distribution = [
        {"risk": k, "count": v}
        for k, v in risk_counts.items()
    ]

    recent_interactions = (
        db.query(Interaction)
        .order_by(Interaction.interaction_date.desc(), Interaction.id.desc())
        .limit(6)
        .all()
    )
    upcoming_followups = (
        db.query(FollowUp)
        .filter(FollowUp.status != "Completed")
        .order_by(FollowUp.due_date.asc())
        .limit(6)
        .all()
    )

    hindsight_synced_count = db.query(DealMemory).filter(DealMemory.hindsight_synced.is_(True)).count()
    total_memories = db.query(DealMemory).count()

    return {
        "kpis": {
            "total_active_deals": len(active_deals),
            "won_deals": len(won_deals),
            "lost_deals": len(lost_deals),
            "deals_at_risk": len(at_risk_deals),
            "total_pipeline_value": total_pipeline_value,
            "expected_revenue": round(expected_revenue, 2),
            "total_memories": total_memories,
            "hindsight_synced_memories": hindsight_synced_count,
            "unresolved_objections": db.query(Objection).filter(Objection.resolution_status != "Resolved").count(),
        },
        "charts": {
            "sales_pipeline": pipeline_chart,
            "monthly_revenue": monthly_revenue,
            "deal_stage_distribution": [p for p in pipeline_chart if p["count"] > 0],
            "won_vs_lost": won_vs_lost,
            "deal_risk_distribution": risk_distribution,
        },
        "recent_interactions": [
            {
                "id": i.id,
                "deal_id": i.deal_id,
                "deal_name": i.deal.name if i.deal else "",
                "company_name": i.deal.company_name if i.deal else "",
                "interaction_type": i.interaction_type,
                "interaction_date": i.interaction_date,
                "summary": i.summary,
                "sentiment": i.sentiment,
            }
            for i in recent_interactions
        ],
        "upcoming_followups": [
            {
                "id": f.id,
                "deal_id": f.deal_id,
                "deal_name": f.deal.name if f.deal else "",
                "company_name": f.deal.company_name if f.deal else "",
                "title": f.title,
                "due_date": f.due_date,
                "priority": f.priority,
                "status": f.status,
            }
            for f in upcoming_followups
        ],
        "ai_insights": generate_workspace_insights(db),
    }
