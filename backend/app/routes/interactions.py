import json
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.entities import Deal, Interaction
from app.schemas.schemas import InteractionCreate, InteractionOut, InteractionUpdate
from app.services.ai_service import extract_interaction_insights_with_gemini
from app.services.deal_intelligence import recalculate_deal_risk
from app.services.memory_service import process_interaction_memory

router = APIRouter()


def _serialize_interaction(i: Interaction) -> dict:
    try:
        parsed = json.loads(i.extracted_insights_json or "{}")
    except Exception:
        parsed = {}
    return {
        "id": i.id,
        "deal_id": i.deal_id,
        "customer_id": i.customer_id,
        "interaction_type": i.interaction_type,
        "interaction_date": i.interaction_date,
        "summary": i.summary,
        "raw_notes": i.raw_notes,
        "sentiment": i.sentiment,
        "extracted_insights_json": i.extracted_insights_json,
        "extracted_insights": parsed,
        "memory_sync": parsed.get("_memory_sync", {}),
        "deal_name": i.deal.name if i.deal else "",
        "customer_name": i.deal.customer_name if i.deal else "",
        "company_name": i.deal.company_name if i.deal else "",
        "created_at": i.created_at,
    }


@router.get("", response_model=list[InteractionOut])
def list_interactions(
    deal_id: Optional[int] = Query(default=None),
    customer_id: Optional[int] = Query(default=None),
    interaction_type: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    q = db.query(Interaction)
    if deal_id:
        q = q.filter(Interaction.deal_id == deal_id)
    if customer_id:
        q = q.filter(Interaction.customer_id == customer_id)
    if interaction_type and interaction_type != "All":
        q = q.filter(Interaction.interaction_type == interaction_type)
    if search and search.strip():
        like = f"%{search.strip()}%"
        q = q.filter((Interaction.summary.ilike(like)) | (Interaction.raw_notes.ilike(like)))

    items = q.order_by(Interaction.interaction_date.desc(), Interaction.id.desc()).all()
    return [_serialize_interaction(i) for i in items]


@router.post("", response_model=InteractionOut, status_code=201)
def create_interaction(payload: InteractionCreate, db: Session = Depends(get_db)):
    deal = db.query(Deal).filter(Deal.id == payload.deal_id).first()
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")

    interaction = Interaction(
        deal_id=deal.id,
        customer_id=payload.customer_id or deal.customer_id,
        interaction_type=payload.interaction_type,
        interaction_date=payload.interaction_date,
        summary=payload.summary,
        raw_notes=payload.raw_notes,
        sentiment=payload.sentiment,
    )
    db.add(interaction)
    db.flush()

    combined = payload.summary if not payload.raw_notes else f"{payload.summary}. {payload.raw_notes}"
    ai_insights = extract_interaction_insights_with_gemini(
        combined,
        deal_name=deal.name,
        company_name=deal.company_name,
        competitors=deal.competitors or "",
    )
    process_interaction_memory(db, interaction, deal, ai_insights=ai_insights, sync_hindsight=True)
    recalculate_deal_risk(db, deal)

    db.commit()
    db.refresh(interaction)
    return _serialize_interaction(interaction)


@router.put("/{interaction_id}", response_model=InteractionOut)
def update_interaction(interaction_id: int, payload: InteractionUpdate, db: Session = Depends(get_db)):
    interaction = db.query(Interaction).filter(Interaction.id == interaction_id).first()
    if not interaction:
        raise HTTPException(status_code=404, detail="Interaction not found")

    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(interaction, k, v)

    deal = db.query(Deal).filter(Deal.id == interaction.deal_id).first()
    if deal:
        combined = interaction.summary if not interaction.raw_notes else f"{interaction.summary}. {interaction.raw_notes}"
        ai_insights = extract_interaction_insights_with_gemini(
            combined,
            deal_name=deal.name,
            company_name=deal.company_name,
            competitors=deal.competitors or "",
        )
        process_interaction_memory(db, interaction, deal, ai_insights=ai_insights, sync_hindsight=True)
        recalculate_deal_risk(db, deal)

    db.commit()
    db.refresh(interaction)
    return _serialize_interaction(interaction)


@router.delete("/{interaction_id}")
def delete_interaction(interaction_id: int, db: Session = Depends(get_db)):
    interaction = db.query(Interaction).filter(Interaction.id == interaction_id).first()
    if not interaction:
        raise HTTPException(status_code=404, detail="Interaction not found")
    deal = db.query(Deal).filter(Deal.id == interaction.deal_id).first()
    db.delete(interaction)
    db.flush()
    if deal:
        recalculate_deal_risk(db, deal)
    db.commit()
    return {"deleted": True, "interaction_id": interaction_id}
