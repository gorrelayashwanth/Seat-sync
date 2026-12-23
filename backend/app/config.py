"""Settings read from backend/.env (or the process environment)."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str = f"sqlite:///{(BACKEND_DIR / 'seatsync.db').as_posix()}"
    session_secret: str = "change-me-session-secret"
    session_max_age_seconds: int = 2 * 60 * 60
    cookie_secure: bool = False  # set true behind HTTPS

    # Demo staff accounts (created by the seed script)
    examcell_email: str = "examcell@example.com"
    examcell_password: str = "ExamCell@123"
    controller_email: str = "controller@example.com"
    controller_password: str = "Controller@123"

    # Registration portal integration
    portal_webhook_secret: str = "dev-webhook-secret"
    portal_base_url: str = "http://127.0.0.1:8100"
    portal_api_key: str = "dev-portal-key"
    webhook_max_age_seconds: int = 300

    # Agent
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-5-5"
    anthropic_fallbacks: bool = True
    force_offline_agent: bool = False

    # Solver
    solver_time_limit_seconds: float = 20.0
    solver_seed: int = 7

    # Demo switches
    demo_allow_emergency_any_day: bool = True
    student_lock_attempts: int = 5
    student_lock_minutes: int = 5


@lru_cache
def get_settings() -> Settings:
    return Settings()
