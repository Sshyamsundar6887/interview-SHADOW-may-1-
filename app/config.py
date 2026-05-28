"""
Application configuration via pydantic-settings.
Reads from .env automatically.
"""

from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    """Central configuration for the AI Interview Shadow backend."""

    # ── APIs ────────────────────────────────────────────────────
    GROQ_API_KEY: str = "gsk-your-key-here"
    COHERE_API_KEY: str = "your-cohere-key-here"
    
    # Models
    MODEL_TRANSCRIBE: str = "whisper-large-v3"
    MODEL_CHAT: str = "llama-3.1-8b-instant"
    MODEL_EMBED: str = "embed-english-v3.0"

    # ── Audio Processing ────────────────────────────────────────
    BUFFER_DURATION_SECONDS: int = 5
    SAMPLE_RATE: int = 16000

    # ── App ─────────────────────────────────────────────────────
    APP_NAME: str = "AI Interview Shadow"
    DEBUG: bool = True

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache()
def get_settings() -> Settings:
    """Cached settings singleton."""
    return Settings()
