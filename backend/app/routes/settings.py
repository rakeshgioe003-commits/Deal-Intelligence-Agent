from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import ENV_FILE, settings
from app.database.session import get_db
from app.models.entities import User
from app.schemas.schemas import SettingsOut, SettingsUpdate, UserOut, UserUpdate
from app.services.ai_service import test_gemini_connection
from app.services.memory_service import test_hindsight_connection

router = APIRouter()


def _persist_env_updates(updates: dict[str, str]) -> None:
    lines: list[str] = []
    if ENV_FILE.exists():
        lines = ENV_FILE.read_text(encoding="utf-8").splitlines()

    existing_map: dict[str, int] = {}
    for idx, line in enumerate(lines):
        if "=" in line and not line.strip().startswith("#"):
            k = line.split("=", 1)[0].strip()
            existing_map[k] = idx

    for key, val in updates.items():
        new_line = f"{key}={val}"
        if key in existing_map:
            lines[existing_map[key]] = new_line
        else:
            lines.append(new_line)

    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _get_or_create_user(db: Session) -> User:
    user = db.query(User).first()
    if not user:
        user = User(
            name="Alex Rivera",
            email="alex.rivera@dealintel.ai",
            role="Senior Enterprise Account Executive",
            workspace_name="Enterprise Revenue Workspace",
            avatar_initials="AR",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    return user


def _build_settings_out(db: Session) -> SettingsOut:
    user = _get_or_create_user(db)
    validation = settings.validate_startup()
    return SettingsOut(
        demo_mode=settings.demo_mode,
        ai_provider=settings.ai_provider,
        resolved_provider=settings.resolved_provider(),
        openai_configured=bool(settings.openai_api_key.strip()),
        openai_key_masked=settings.masked_key(settings.openai_api_key),
        openai_model=settings.openai_model,
        openai_base_url=settings.openai_base_url,
        gemini_configured=settings.gemini_configured(),
        gemini_key_masked=settings.masked_key(settings.gemini_api_key),
        gemini_model=settings.resolved_gemini_model(),
        hindsight_configured=settings.hindsight_configured(),
        hindsight_key_masked=settings.masked_key(settings.hindsight_api_key),
        hindsight_base_url=settings.hindsight_base_url,
        startup_warnings=validation["warnings"],
        user=UserOut.model_validate(user),
    )


@router.get("", response_model=SettingsOut)
def get_settings(db: Session = Depends(get_db)):
    return _build_settings_out(db)


@router.put("", response_model=SettingsOut)
def update_settings(payload: SettingsUpdate, db: Session = Depends(get_db)):
    env_updates: dict[str, str] = {}
    if payload.demo_mode is not None:
        settings.demo_mode = bool(payload.demo_mode)
        env_updates["DEMO_MODE"] = "true" if settings.demo_mode else "false"
    if payload.ai_provider is not None:
        settings.ai_provider = payload.ai_provider.strip()
        env_updates["AI_PROVIDER"] = settings.ai_provider
    if payload.gemini_model is not None and payload.gemini_model.strip():
        settings.gemini_model = payload.gemini_model.strip()
        env_updates["GEMINI_MODEL"] = settings.gemini_model
    if payload.gemini_api_key is not None and payload.gemini_api_key.strip():
        settings.gemini_api_key = payload.gemini_api_key.strip()
        env_updates["GEMINI_API_KEY"] = settings.gemini_api_key
    if payload.hindsight_base_url is not None and payload.hindsight_base_url.strip():
        settings.hindsight_base_url = payload.hindsight_base_url.strip()
        env_updates["HINDSIGHT_BASE_URL"] = settings.hindsight_base_url
    if payload.hindsight_api_key is not None and payload.hindsight_api_key.strip():
        settings.hindsight_api_key = payload.hindsight_api_key.strip()
        env_updates["HINDSIGHT_API_KEY"] = settings.hindsight_api_key
    if payload.openai_api_key is not None and payload.openai_api_key.strip():
        settings.openai_api_key = payload.openai_api_key.strip()
        env_updates["OPENAI_API_KEY"] = settings.openai_api_key
    if payload.openai_model is not None and payload.openai_model.strip():
        settings.openai_model = payload.openai_model.strip()
        env_updates["OPENAI_MODEL"] = settings.openai_model
    if payload.openai_base_url is not None and payload.openai_base_url.strip():
        settings.openai_base_url = payload.openai_base_url.strip()
        env_updates["OPENAI_BASE_URL"] = settings.openai_base_url

    if env_updates:
        _persist_env_updates(env_updates)

    return _build_settings_out(db)


@router.put("/user", response_model=UserOut)
def update_user_profile(payload: UserUpdate, db: Session = Depends(get_db)):
    user = _get_or_create_user(db)
    for k, v in payload.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(user, k, v)
    if payload.name:
        parts = [p[0].upper() for p in payload.name.strip().split() if p]
        user.avatar_initials = "".join(parts[:2]) or "AR"
    db.commit()
    db.refresh(user)
    return user


@router.post("/test")
def test_connections():
    return {
        "gemini": test_gemini_connection(),
        "hindsight": test_hindsight_connection(),
    }
