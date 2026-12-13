"""Settings loaded from the repo-root .env. The key never appears in logs."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]
ENV_FILE = ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = ""
    # Listening. Measured on 9 mixed and short clips (Tamil, Telugu, Marathi, Gujarati, Hindi, Kannada) x2, with the
    # number-word and language safety nets on: 3.8-flash and 3.7-flash got every day and language right (2.5 s and
    # 2.2 s). 3.6-flash (1.85 s) and 3.5-flash (1.65 s) dropped the day on the Gujarati clip. 3.5-flash-lite is worse.
    gemini_model: str = "gemini-3.7-flash"
    gemini_thinking_budget: int = 0  # models that reject a thinking budget are retried without it
    # Gemini speaks the reply. "edge" keeps the old Microsoft voice as the only voice.
    gemini_tts_model: str = "gemini-3.8-flash-lite-tts"
    # Chosen by scoring Kore, Puck, Zephyr, Aoede, Leda, Sulafat on en/hi/ta/gu (see the notes in the PR).
    gemini_tts_voice: str = "Leda"
    # Hands-free live voice. gemini-3.8-live listed for this key but did not speak after a tool call.
    gemini_live_model: str = "gemini-3.1-flash-live-preview"
    tts_engine: str = "gemini"
    gemini_tts_rpm: int = 8  # stay under the key's per-minute cap (10 on Tier 1)
    database_url: str = "postgresql://refill:refill@localhost:5432/refill"
    books_mode: str = "mock"
    log_level: str = "INFO"
    session_idle_minutes: int = 30
    manager_code: str = "desk-4821"
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    signup_notify_email: str = "vaibhavshemoym@gmail.com"
    google_places_api_key: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
