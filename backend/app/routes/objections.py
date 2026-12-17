from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.entities import Deal, Objection
from app.schemas.schemas import ObjectionCreate, ObjectionOut, ObjectionUpdate
from app.services.ai_service import analyze_objections_with_ai
from app.services.deal_intelligence import recalculate_deal_risk

router = APIRouter()


def _serialize_objection(o: Objection) -> dict:
    return {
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
        "deal_name": o.deal.name if o.deal else "",
        "customer_name": o.deal.customer_name if o.deal else "",
        "company_name": o.deal.company_name if o.deal else "",
        "created_at": o.created_at,
    }


@router.get("/analytics")
def objection_analytics(db: Session = Depends(get_db)):
    return analyze_objections_with_ai(db)


@router.get("", response_model=list[ObjectionOut])
def list_objections(
    deal_id: Optional[int] = Query(default=None),
    category: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    q = db.query(Objection)
    if deal_id:
        q = q.filter(Objection.deal_id == deal_id)
    if category and category != "All":
        q = q.filter(Objection.category == category)
    if status and status != "All":
        q = q.filter(Objection.resolution_status == status)
    items = q.order_by(Objection.date_raised.desc(), Objection.id.desc()).all()
    return [_serialize_objection(o) for o in items]


@router.post("", response_model=ObjectionOut, status_code=201)
def create_objection(payload: ObjectionCreate, db: Session = Depends(get_db)):
    deal = db.query(Deal).filter(Deal.id == payload.deal_id).first()
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")
    obj = Objection(
        **payload.model_dump(exclude={"customer_id"}),
        customer_id=payload.customer_id or deal.customer_id,
    )
    db.add(obj)
    db.flush()
    recalculate_deal_risk(db, deal)
    db.commit()
    db.refresh(obj)
    return _serialize_objection(obj)


@router.put("/{objection_id}", response_model=ObjectionOut)
def update_objection(objection_id: int, payload: ObjectionUpdate, db: Session = Depends(get_db)):
    obj = db.query(Objection).filter(Objection.id == objection_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail="Objection not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(obj, k, v)
    deal = db.query(Deal).filter(Deal.id == obj.deal_id).first()
    if deal:
        recalculate_deal_risk(db, deal)
    db.commit()
    db.refresh(obj)
    return _serialize_objection(obj)


@router.delete("/{objection_id}")
def delete_objection(objection_id: int, db: Session = Depends(get_db)):
    obj = db.query(Objection).filter(Objection.id == objection_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail="Objection not found")
    deal = db.query(Deal).filter(Deal.id == obj.deal_id).first()
    db.delete(obj)
    db.flush()
    if deal:
        recalculate_deal_risk(db, deal)
    db.commit()
    return {"deleted": True, "objection_id": objection_id}
