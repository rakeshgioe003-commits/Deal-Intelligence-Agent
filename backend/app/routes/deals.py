import json
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.entities import Customer, Deal, DealMemory, FollowUp, Interaction, Objection
from app.schemas.schemas import DealCreate, DealDetailOut, DealOut, DealUpdate
from app.services.ai_service import enhance_deal_analysis, enhance_pre_call_briefing
from app.services.deal_intelligence import find_similar_deals, recalculate_deal_risk

router = APIRouter()


def _serialize_deal(db: Session, d: Deal) -> dict:
    return {
        "id": d.id,
        "name": d.name,
        "customer_id": d.customer_id,
        "customer_name": d.customer_name,
        "company_name": d.company_name,
        "customer_email": d.customer_email,
        "phone_number": d.phone_number,
        "value": d.value,
        "stage": d.stage,
        "expected_closing_date": d.expected_closing_date,
        "sales_rep": d.sales_rep,
        "competitors": d.competitors,
        "notes": d.notes,
        "risk_status": d.risk_status,
        "risk_score": d.risk_score,
        "risk_reason": d.risk_reason,
        "interaction_count": db.query(Interaction).filter(Interaction.deal_id == d.id).count(),
        "memory_count": db.query(DealMemory).filter(DealMemory.deal_id == d.id).count(),
        "unresolved_objections": db.query(Objection).filter(Objection.deal_id == d.id, Objection.resolution_status != "Resolved").count(),
        "created_at": d.created_at,
        "updated_at": d.updated_at,
    }


@router.get("", response_model=list[DealOut])
def list_deals(
    search: Optional[str] = Query(default=None),
    stage: Optional[str] = Query(default=None),
    risk_status: Optional[str] = Query(default=None),
    sort_by: str = Query(default="updated_at"),
    sort_dir: str = Query(default="desc"),
    db: Session = Depends(get_db),
):
    q = db.query(Deal)
    if search and search.strip():
        like = f"%{search.strip()}%"
        q = q.filter(
            (Deal.name.ilike(like))
            | (Deal.company_name.ilike(like))
            | (Deal.customer_name.ilike(like))
            | (Deal.competitors.ilike(like))
        )
    if stage and stage != "All":
        q = q.filter(Deal.stage == stage)
    if risk_status and risk_status != "All":
        q = q.filter(Deal.risk_status == risk_status)

    sort_col = {
        "value": Deal.value,
        "name": Deal.name,
        "risk_score": Deal.risk_score,
        "expected_closing_date": Deal.expected_closing_date,
        "created_at": Deal.created_at,
        "updated_at": Deal.updated_at,
    }.get(sort_by, Deal.updated_at)

    q = q.order_by(sort_col.asc() if sort_dir.lower() == "asc" else sort_col.desc())
    return [_serialize_deal(db, d) for d in q.all()]


@router.post("", response_model=DealOut, status_code=201)
def create_deal(payload: DealCreate, db: Session = Depends(get_db)):
    customer_id = payload.customer_id
    if not customer_id:
        existing_customer = (
            db.query(Customer)
            .filter(Customer.company_name.ilike(payload.company_name.strip()))
            .first()
        )
        if existing_customer:
            customer_id = existing_customer.id
        else:
            new_cust = Customer(
                name=payload.customer_name,
                company_name=payload.company_name,
                email=payload.customer_email,
                phone=payload.phone_number,
            )
            db.add(new_cust)
            db.flush()
            customer_id = new_cust.id

    deal = Deal(
        **payload.model_dump(exclude={"customer_id"}),
        customer_id=customer_id,
    )
    db.add(deal)
    db.flush()
    recalculate_deal_risk(db, deal)
    db.commit()
    db.refresh(deal)
    return _serialize_deal(db, deal)


@router.get("/{deal_id}", response_model=DealDetailOut)
def get_deal(deal_id: int, db: Session = Depends(get_db)):
    deal = db.query(Deal).filter(Deal.id == deal_id).first()
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")

    base = _serialize_deal(db, deal)
    interactions_out = []
    for i in sorted(deal.interactions, key=lambda x: (x.interaction_date, x.id), reverse=True):
        try:
            parsed = json.loads(i.extracted_insights_json or "{}")
        except Exception:
            parsed = {}
        interactions_out.append({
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
            "deal_name": deal.name,
            "customer_name": deal.customer_name,
            "company_name": deal.company_name,
            "created_at": i.created_at,
        })

    objections_out = [
        {
            "id": o.id,
            "deal_id": o.deal_id,
            "customer_id": o.customer_id,
            "interaction_id": o.interaction_id,
            "category": o.category,
            "description": o.description,
            "date_raised": o.date_raised,
            "resolution_status": o.resolution_status,
            "previous_responses": o.previous_responses,
            "successful_approach": o.successful_approach,
            "deal_name": deal.name,
            "customer_name": deal.customer_name,
            "company_name": deal.company_name,
            "created_at": o.created_at,
        }
        for o in sorted(deal.objections, key=lambda x: (x.date_raised, x.id), reverse=True)
    ]

    followups_out = [
        {
            "id": f.id,
            "deal_id": f.deal_id,
            "customer_id": f.customer_id,
            "title": f.title,
            "due_date": f.due_date,
            "status": f.status,
            "priority": f.priority,
            "suggested_message": f.suggested_message,
            "notes": f.notes,
            "deal_name": deal.name,
            "customer_name": deal.customer_name,
            "company_name": deal.company_name,
            "created_at": f.created_at,
        }
        for f in sorted(deal.followups, key=lambda x: x.due_date)
    ]

    base["interactions"] = interactions_out
    base["memories"] = sorted(deal.memories, key=lambda x: x.id, reverse=True)
    base["objections"] = objections_out
    base["stakeholders"] = deal.stakeholders
    base["followups"] = followups_out
    base["recommendations"] = deal.recommendations
    return base


@router.put("/{deal_id}", response_model=DealOut)
def update_deal(deal_id: int, payload: DealUpdate, db: Session = Depends(get_db)):
    deal = db.query(Deal).filter(Deal.id == deal_id).first()
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(deal, k, v)
    recalculate_deal_risk(db, deal)
    db.commit()
    db.refresh(deal)
    return _serialize_deal(db, deal)


@router.delete("/{deal_id}")
def delete_deal(deal_id: int, db: Session = Depends(get_db)):
    deal = db.query(Deal).filter(Deal.id == deal_id).first()
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")
    db.delete(deal)
    db.commit()
    return {"deleted": True, "deal_id": deal_id}


@router.post("/{deal_id}/analyze")
def analyze_deal(deal_id: int, db: Session = Depends(get_db)):
    deal = db.query(Deal).filter(Deal.id == deal_id).first()
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")
    result = enhance_deal_analysis(db, deal)
    db.commit()
    return result


@router.post("/{deal_id}/pre-call-briefing")
def pre_call_briefing(deal_id: int, db: Session = Depends(get_db)):
    deal = db.query(Deal).filter(Deal.id == deal_id).first()
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")
    return enhance_pre_call_briefing(db, deal)


@router.get("/{deal_id}/similar")
def similar_deals(deal_id: int, db: Session = Depends(get_db)):
    deal = db.query(Deal).filter(Deal.id == deal_id).first()
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")
    return {"deal_id": deal_id, "similar_deals": find_similar_deals(db, deal, limit=4)}
