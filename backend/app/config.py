from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    # backend/.env wins; the repo-root .env is a fallback so either location works locally.
    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env"),
        extra="ignore",
        env_ignore_empty=True,  # a copied .env.example leaves blank values: use the defaults for those
    )

    deepgram_api_key: SecretStr
    gemini_api_key: SecretStr
    groq_api_key: SecretStr | None = None

    # Defaults checked against provider docs on 2026-12-24; override in .env.
    fast_model: str = "gemini-3.5-flash-lite"
    # 3.8 Flash timed out or was overloaded on every report in testing (2026-12-25).
    feedback_model: str = "gemini-3.5-flash-lite"
    fallback_model: str = "openai/gpt-oss-120b"
    # Turn check on Groq. 20B missed veiled self-harm hints in testing (2026-12-25), so 120B.
    check_fallback_model: str = "openai/gpt-oss-120b"
    stt_model: str = "nova-3"
    margaret_voice: str = "aura-2-theia-en"
    trainer_voice: str = "aura-2-hyperion-en"  # always Deepgram

    # Margaret's voice provider. Deepgram by default, to save Cartesia's 20,000 free monthly credits.
    tts_provider: Literal["deepgram", "cartesia"] = "deepgram"
    cartesia_api_key: SecretStr | None = None
    cartesia_voice_id: str = "8634bd27-0acf-4056-b014-4fea0385ed9e"  # Suzanne (en-AU), chosen 2026-12-24
    cartesia_model: str = "sonic-3.6"  # checked 2026-12-24
    cartesia_version: str = "2026-08-14"  # Cartesia-Version header, checked 2026-12-24
    cartesia_speed: float = Field(0.9, ge=0.6, le=1.5)  # 1.0 is normal; Cartesia allows 0.6-1.5
    # Credit warnings (credits.py). Deepgram's starting credit is the base for its percentage.
    deepgram_credit_usd: float = 200.0
    cartesia_monthly_credits: int = 20000  # free plan
    cartesia_low_credit_fallback: bool = True  # at 5% Cartesia credit left, Margaret moves to Deepgram
    # Use from before or outside this app's own count (e.g. development), subtracted as well.
    cartesia_credits_used: int = Field(0, ge=0)
    deepgram_usd_used: float = Field(0.0, ge=0)
    # Our own counts, kept across restarts. Git-ignored. Render's free disk is wiped on deploy and spin-down.
    credit_counts_file: Path = BACKEND_DIR / "credit_counts.json"
    max_turns_per_day: int = Field(200, ge=0)  # whole app; 60 an hour per IP is fixed in usage.py
    allowed_origins: str = "http://localhost:3000"

    @property
    def origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
