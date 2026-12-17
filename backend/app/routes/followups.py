from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.entities import Deal, FollowUp
from app.schemas.schemas import FollowUpCreate, FollowUpOut, FollowUpUpdate
from app.services.deal_intelligence import recalculate_deal_risk

router = APIRouter()


def _serialize_followup(f: FollowUp) -> dict:
    return {
        "id": f.id,
        "deal_id": f.deal_id,
        "customer_id": f.customer_id,
        "title": f.title,
        "due_date": f.due_date,
        "status": f.status,
        "priority": f.priority,
        "suggested_message": f.suggested_message,
        "notes": f.notes,
        "deal_name": f.deal.name if f.deal else "",
        "customer_name": f.deal.customer_name if f.deal else "",
        "company_name": f.deal.company_name if f.deal else "",
        "created_at": f.created_at,
    }


@router.get("", response_model=list[FollowUpOut])
def list_followups(deal_id: Optional[int] = Query(default=None), status: Optional[str] = Query(default=None), db: Session = Depends(get_db)):
    q = db.query(FollowUp)
    if deal_id:
        q = q.filter(FollowUp.deal_id == deal_id)
    if status and status != "All":
        q = q.filter(FollowUp.status == status)
    items = q.order_by(FollowUp.due_date.asc()).all()
    return [_serialize_followup(f) for f in items]


@router.post("", response_model=FollowUpOut, status_code=201)
def create_followup(payload: FollowUpCreate, db: Session = Depends(get_db)):
    deal = db.query(Deal).filter(Deal.id == payload.deal_id).first()
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")
    fu = FollowUp(
        **payload.model_dump(exclude={"customer_id"}),
        customer_id=payload.customer_id or deal.customer_id,
    )
    db.add(fu)
    db.flush()
    recalculate_deal_risk(db, deal)
    db.commit()
    db.refresh(fu)
    return _serialize_followup(fu)


@router.put("/{followup_id}", response_model=FollowUpOut)
def update_followup(followup_id: int, payload: FollowUpUpdate, db: Session = Depends(get_db)):
    fu = db.query(FollowUp).filter(FollowUp.id == followup_id).first()
    if not fu:
        raise HTTPException(status_code=404, detail="FollowUp not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(fu, k, v)
    deal = db.query(Deal).filter(Deal.id == fu.deal_id).first()
    if deal:
        recalculate_deal_risk(db, deal)
    db.commit()
    db.refresh(fu)
    return _serialize_followup(fu)


@router.delete("/{followup_id}")
def delete_followup(followup_id: int, db: Session = Depends(get_db)):
    fu = db.query(FollowUp).filter(FollowUp.id == followup_id).first()
    if not fu:
        raise HTTPException(status_code=404, detail="FollowUp not found")
    deal = db.query(Deal).filter(Deal.id == fu.deal_id).first()
    db.delete(fu)
    db.flush()
    if deal:
        recalculate_deal_risk(db, deal)
    db.commit()
    return {"deleted": True, "followup_id": followup_id}
