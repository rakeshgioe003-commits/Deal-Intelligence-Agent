import json
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import settings
from app.database.session import get_db
from app.models.entities import AIConversation, AIMessage, Deal, DealMemory
from app.schemas.schemas import AIConversationOut, ChatRequest, ChatResponse
from app.services.ai_service import generate_chat_response
from app.services.memory_service import recall_from_hindsight
from app.services.voice_service import process_voice_query

router = APIRouter()


class VoiceQueryRequest(BaseModel):
    transcript: str
    deal_id: Optional[int] = None
    conversation_id: Optional[int] = None
    language: str = "en-US"


@router.post("/chat", response_model=ChatResponse)
def chat_with_copilot(payload: ChatRequest, db: Session = Depends(get_db)):
    try:
        return generate_chat_response(
            db,
            message=payload.message,
            deal_id=payload.deal_id,
            conversation_id=payload.conversation_id,
            channel=payload.channel or "chat",
            language=payload.language or "en-US",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/voice/query", response_model=ChatResponse)
def voice_query(payload: VoiceQueryRequest, db: Session = Depends(get_db)):
    try:
        return process_voice_query(
            db,
            transcript=payload.transcript,
            deal_id=payload.deal_id,
            conversation_id=payload.conversation_id,
            language=payload.language or "en-US",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/conversations", response_model=list[AIConversationOut])
def list_conversations(channel: Optional[str] = Query(default=None), db: Session = Depends(get_db)):
    q = db.query(AIConversation)
    if channel:
        q = q.filter(AIConversation.channel == channel)
    convs = q.order_by(AIConversation.updated_at.desc(), AIConversation.id.desc()).all()
    out = []
    for c in convs:
        msgs = []
        for m in sorted(c.messages, key=lambda x: x.id):
            try:
                sources = json.loads(m.sources_json or "[]")
            except Exception:
                sources = []
            msgs.append({
                "id": m.id,
                "conversation_id": m.conversation_id,
                "role": m.role,
                "content": m.content,
                "mode": m.mode,
                "channel": m.channel,
                "deal_id": m.deal_id,
                "sources": sources,
                "created_at": m.created_at,
            })
        out.append({
            "id": c.id,
            "deal_id": c.deal_id,
            "channel": c.channel,
            "title": c.title,
            "created_at": c.created_at,
            "updated_at": c.updated_at,
            "messages": msgs,
        })
    return out


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: int, db: Session = Depends(get_db)):
    conv = db.query(AIConversation).filter(AIConversation.id == conversation_id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    db.delete(conv)
    db.commit()
    return {"deleted": True, "conversation_id": conversation_id}


@router.get("/memory/status")
def memory_status(db: Session = Depends(get_db)):
    total_memories = db.query(DealMemory).count()
    hindsight_synced = db.query(DealMemory).filter(DealMemory.hindsight_synced.is_(True)).count()
    return {
        "hindsight_configured": settings.hindsight_configured(),
        "hindsight_base_url": settings.hindsight_base_url,
        "gemini_configured": settings.gemini_configured(),
        "gemini_model": settings.gemini_model,
        "resolved_provider": settings.resolved_provider(),
        "total_sqlite_memories": total_memories,
        "hindsight_synced_memories": hindsight_synced,
    }


@router.get("/memory/recall")
def recall_memory(
    query: str = Query(...),
    deal_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    customer_id = None
    if deal_id:
        deal = db.query(Deal).filter(Deal.id == deal_id).first()
        if deal:
            customer_id = deal.customer_id
    hs = recall_from_hindsight(query=query, deal_id=deal_id, customer_id=customer_id)
    sqlite_q = db.query(DealMemory)
    if deal_id:
        sqlite_q = sqlite_q.filter(DealMemory.deal_id == deal_id)
    sqlite_items = sqlite_q.order_by(DealMemory.id.desc()).limit(15).all()
    return {
        "hindsight": hs,
        "sqlite_memories": [
            {
                "id": m.id,
                "deal_id": m.deal_id,
                "memory_type": m.memory_type,
                "title": m.title,
                "content": m.content,
                "hindsight_synced": m.hindsight_synced,
                "hindsight_bank_id": m.hindsight_bank_id,
                "hindsight_error": m.hindsight_error,
            }
            for m in sqlite_items
        ],
    }
