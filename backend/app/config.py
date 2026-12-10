from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

WORKSHOP_DEMO_URL = "http://127.0.0.1:8765/case/guide"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GHOSTQA_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://ghostqa:ghostqa@localhost:5432/ghostqa"
    groq_api_key: SecretStr = SecretStr("")
    routine_model: str = "openai/gpt-oss-20b"
    complex_model: str = "openai/gpt-oss-120b"
    allowed_hosts: list[str] = Field(default_factory=list)
    dev_loopback: bool = False
    allow_workshop_loopback: bool = False
    dev_streamlit_origins: list[str] = Field(default_factory=list)
    max_requests: int = Field(24, ge=1, le=150)
    max_tokens: int = Field(32000, ge=1500)
    model_timeout: float = Field(25, gt=0, le=120)
    artifacts: Path = Path("artifacts")
    cors_origins: list[str] = ["http://localhost:5173"]
    concurrency: int = Field(2, ge=1, le=5)
    demo_only: bool = False
    demo_allow_ai: bool = False
    demo_daily_runs: int = Field(20, ge=1, le=1000)
