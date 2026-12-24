from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    # backend/.env wins; the repo-root .env is a fallback so either location works locally.
    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env"),
        extra="ignore",
    )

    deepgram_api_key: SecretStr
    gemini_api_key: SecretStr
    groq_api_key: SecretStr | None = None

    # Defaults checked against provider docs on 2026-12-24; override in .env.
    fast_model: str = "gemini-3.5-flash-lite"
    feedback_model: str = "gemini-3.8-flash"
    fallback_model: str = "openai/gpt-oss-120b"
    stt_model: str = "nova-3"
    margaret_voice: str = "aura-2-theia-en"
    trainer_voice: str = "aura-2-hyperion-en"
    allowed_origins: str = "http://localhost:3000"

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
