from pathlib import Path
from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BASE_DIR / ".env"


PLACEHOLDER_KEYS = {
    "",
    "your_new_gemini_api_key",
    "your_new_hindsight_api_key",
    "paste_new_gemini_api_key_here",
    "paste_new_hindsight_api_key_here",
    "paste_groq_api_key_here",
    "your_gemini_api_key",
    "your_hindsight_api_key",
    "your-api-key",
}

PLACEHOLDER_MODELS = {
    "",
    "your_supported_gemini_model",
}


def is_valid_configured_key(val: Optional[str]) -> bool:
    if not val:
        return False
    clean = val.strip()
    return bool(clean) and clean.lower() not in PLACEHOLDER_KEYS


class Settings(BaseSettings):
    app_name: str = "Deal Intelligence Agent"
    database_url: str = f"sqlite:///{(BASE_DIR / 'deal_intelligence.db').as_posix()}"
    cors_origins: str = "http://127.0.0.1:8000,http://localhost:8000,http://127.0.0.1:5173,http://localhost:5173"

    demo_mode: bool = False
    ai_provider: str = "auto"  # auto | gemini | groq | demo | openai
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_base_url: str = "https://api.openai.com/v1"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = "openai/gpt-oss-120b"

    hindsight_api_key: str = ""
    hindsight_base_url: str = "https://api.hindsight.ai"

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    def resolved_gemini_model(self) -> str:
        clean = (self.gemini_model or "").strip()
        if clean.lower() in PLACEHOLDER_MODELS:
            return "gemini-2.5-flash"
        return clean

    def gemini_configured(self) -> bool:
        return is_valid_configured_key(self.gemini_api_key)

    def groq_configured(self) -> bool:
        return is_valid_configured_key(self.groq_api_key)

    def hindsight_configured(self) -> bool:
        return is_valid_configured_key(self.hindsight_api_key)

    def resolved_provider(self) -> str:
        if self.demo_mode:
            return "demo"
        provider = (self.ai_provider or "auto").strip().lower()
        if provider == "demo":
            return "demo"
        if provider == "gemini":
            if self.gemini_configured():
                return "gemini"
            return "groq" if self.groq_configured() else "demo"
        if provider == "groq":
            return "groq" if self.groq_configured() else "demo"
        if provider == "openai":
            return "openai" if is_valid_configured_key(self.openai_api_key) else "demo"
        # auto: prioritize Gemini as primary engine, with Groq fallback
        if self.gemini_configured():
            return "gemini"
        if self.groq_configured():
            return "groq"
        if is_valid_configured_key(self.openai_api_key):
            return "openai"
        return "demo"

    def validate_startup(self) -> dict:
        warnings: list[str] = []
        if not self.gemini_configured():
            warnings.append(
                "GEMINI_API_KEY is not configured in backend/.env. "
                "Running AI Intelligence, Chatbot, and Voice Assistant in clearly labelled Demo Intelligence Mode."
            )
        if not self.hindsight_configured():
            warnings.append(
                "HINDSIGHT_API_KEY is not configured in backend/.env. "
                "Using persistent SQLite memory fallback until a Hindsight API key is provided."
            )
        if not self.hindsight_base_url or not self.hindsight_base_url.startswith(("http://", "https://")):
            warnings.append(
                "HINDSIGHT_BASE_URL must start with http:// or https:// (expected https://api.hindsight.ai)."
            )
        return {
            "gemini_configured": self.gemini_configured(),
            "hindsight_configured": self.hindsight_configured(),
            "resolved_provider": self.resolved_provider(),
            "warnings": warnings,
        }

    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def masked_key(self, key: Optional[str]) -> str:
        if not is_valid_configured_key(key):
            return ""
        clean = key.strip()
        if len(clean) <= 8:
            return "*" * len(clean)
        return f"{clean[:4]}...{clean[-4:]}"


settings = Settings()
