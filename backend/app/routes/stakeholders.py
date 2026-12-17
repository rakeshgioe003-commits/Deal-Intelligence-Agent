from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.entities import Stakeholder
from app.schemas.schemas import StakeholderCreate, StakeholderOut, StakeholderUpdate

router = APIRouter()


@router.get("", response_model=list[StakeholderOut])
def list_stakeholders(
    deal_id: Optional[int] = Query(default=None),
    customer_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    q = db.query(Stakeholder)
    if deal_id:
        q = q.filter(Stakeholder.deal_id == deal_id)
    if customer_id:
        q = q.filter(Stakeholder.customer_id == customer_id)
    return q.order_by(Stakeholder.id.desc()).all()


@router.post("", response_model=StakeholderOut, status_code=201)
def create_stakeholder(payload: StakeholderCreate, db: Session = Depends(get_db)):
    st = Stakeholder(**payload.model_dump())
    db.add(st)
    db.commit()
    db.refresh(st)
    return st


@router.put("/{stakeholder_id}", response_model=StakeholderOut)
def update_stakeholder(stakeholder_id: int, payload: StakeholderUpdate, db: Session = Depends(get_db)):
    st = db.query(Stakeholder).filter(Stakeholder.id == stakeholder_id).first()
    if not st:
        raise HTTPException(status_code=404, detail="Stakeholder not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(st, k, v)
    db.commit()
    db.refresh(st)
    return st


@router.delete("/{stakeholder_id}")
def delete_stakeholder(stakeholder_id: int, db: Session = Depends(get_db)):
    st = db.query(Stakeholder).filter(Stakeholder.id == stakeholder_id).first()
    if not st:
        raise HTTPException(status_code=404, detail="Stakeholder not found")
    db.delete(st)
    db.commit()
    return {"deleted": True, "stakeholder_id": stakeholder_id}
