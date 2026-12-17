from fastapi import APIRouter

from app.routes import (
    ai_assistant,
    customers,
    dashboard,
    deals,
    followups,
    interactions,
    objections,
    settings,
    stakeholders,
)

api_router = APIRouter()
api_router.include_router(dashboard.router, prefix="/dashboard", tags=["Dashboard"])
api_router.include_router(deals.router, prefix="/deals", tags=["Deals"])
api_router.include_router(customers.router, prefix="/customers", tags=["Customers"])
api_router.include_router(interactions.router, prefix="/interactions", tags=["Interactions"])
api_router.include_router(objections.router, prefix="/objections", tags=["Objections"])
api_router.include_router(stakeholders.router, prefix="/stakeholders", tags=["Stakeholders"])
api_router.include_router(followups.router, prefix="/followups", tags=["FollowUps"])
api_router.include_router(ai_assistant.router, tags=["AI & Voice Copilot"])
api_router.include_router(settings.router, prefix="/settings", tags=["Settings"])
