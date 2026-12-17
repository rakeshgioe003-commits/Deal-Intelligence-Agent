import re
from typing import Any
from sqlalchemy.orm import Session

from app.services.ai_service import generate_chat_response


def format_for_speech(text: str) -> str:
    """Clean markdown formatting so browser SpeechSynthesis reads the response naturally."""
    if not text:
        return ""
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"^#{1,6}\s*", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^\s*[-*•]\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^>\s*", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\n{2,}", ". ", cleaned)
    cleaned = re.sub(r"\n+", ". ", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip()


def process_voice_query(
    db: Session,
    *,
    transcript: str,
    deal_id: int | None = None,
    conversation_id: int | None = None,
    language: str = "en-US",
) -> dict[str, Any]:
    """
    Process a voice transcript through the shared AI Brain (Gemini + Hindsight + SQLite)
    and return both rich display markdown and clean spoken_summary for Web Speech API TTS.
    """
    result = generate_chat_response(
        db,
        message=transcript,
        deal_id=deal_id,
        conversation_id=conversation_id,
        channel="voice",
        language=language,
    )
    result["spoken_summary"] = format_for_speech(result["reply"])
    return result
