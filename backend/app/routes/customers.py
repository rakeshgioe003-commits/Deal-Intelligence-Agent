from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.entities import Customer, Deal, DealMemory, Interaction
from app.schemas.schemas import CustomerCreate, CustomerOut, CustomerUpdate

router = APIRouter()


def _serialize_customer(db: Session, c: Customer) -> dict:
    deals = db.query(Deal).filter(Deal.customer_id == c.id).all()
    interactions_count = db.query(Interaction).filter(Interaction.customer_id == c.id).count()
    return {
        "id": c.id,
        "name": c.name,
        "company_name": c.company_name,
        "email": c.email,
        "phone": c.phone,
        "industry": c.industry,
        "location": c.location,
        "preferences": c.preferences,
        "notes": c.notes,
        "created_at": c.created_at,
        "updated_at": c.updated_at,
        "deal_count": len(deals),
        "total_deal_value": sum(d.value for d in deals),
        "interaction_count": interactions_count,
    }


@router.get("", response_model=list[CustomerOut])
def list_customers(search: Optional[str] = Query(default=None), db: Session = Depends(get_db)):
    q = db.query(Customer)
    if search and search.strip():
        like = f"%{search.strip()}%"
        q = q.filter(
            (Customer.name.ilike(like))
            | (Customer.company_name.ilike(like))
            | (Customer.industry.ilike(like))
            | (Customer.email.ilike(like))
        )
    customers = q.order_by(Customer.updated_at.desc()).all()
    return [_serialize_customer(db, c) for c in customers]


@router.post("", response_model=CustomerOut, status_code=201)
def create_customer(payload: CustomerCreate, db: Session = Depends(get_db)):
    customer = Customer(**payload.model_dump())
    db.add(customer)
    db.commit()
    db.refresh(customer)
    return _serialize_customer(db, customer)


@router.get("/{customer_id}")
def get_customer_profile(customer_id: int, db: Session = Depends(get_db)):
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    deals = db.query(Deal).filter(Deal.customer_id == customer.id).order_by(Deal.updated_at.desc()).all()
    interactions = (
        db.query(Interaction)
        .filter(Interaction.customer_id == customer.id)
        .order_by(Interaction.interaction_date.desc(), Interaction.id.desc())
        .all()
    )
    memories = (
        db.query(DealMemory)
        .filter(DealMemory.customer_id == customer.id)
        .order_by(DealMemory.id.desc())
        .all()
    )

    data = _serialize_customer(db, customer)
    data["deals"] = [
        {
            "id": d.id,
            "name": d.name,
            "value": d.value,
            "stage": d.stage,
            "risk_status": d.risk_status,
            "risk_score": d.risk_score,
            "expected_closing_date": d.expected_closing_date,
        }
        for d in deals
    ]
    data["stakeholders"] = [
        {
            "id": s.id,
            "name": s.name,
            "role": s.role,
            "email": s.email,
            "influence_level": s.influence_level,
            "sentiment": s.sentiment,
            "concerns": s.concerns,
            "preferences": s.preferences,
            "deal_id": s.deal_id,
        }
        for s in customer.stakeholders
    ]
    data["interactions"] = [
        {
            "id": i.id,
            "deal_id": i.deal_id,
            "deal_name": i.deal.name if i.deal else "",
            "interaction_type": i.interaction_type,
            "interaction_date": i.interaction_date,
            "summary": i.summary,
            "raw_notes": i.raw_notes,
            "sentiment": i.sentiment,
        }
        for i in interactions
    ]
    data["memories"] = [
        {
            "id": m.id,
            "memory_type": m.memory_type,
            "title": m.title,
            "content": m.content,
            "hindsight_synced": m.hindsight_synced,
            "created_at": m.created_at,
        }
        for m in memories
    ]
    return data


@router.put("/{customer_id}", response_model=CustomerOut)
def update_customer(customer_id: int, payload: CustomerUpdate, db: Session = Depends(get_db)):
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(customer, k, v)
    db.commit()
    db.refresh(customer)
    return _serialize_customer(db, customer)


@router.delete("/{customer_id}")
def delete_customer(customer_id: int, db: Session = Depends(get_db)):
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    db.delete(customer)
    db.commit()
    return {"deleted": True, "customer_id": customer_id}
