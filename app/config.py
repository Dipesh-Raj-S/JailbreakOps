"""Application settings loaded from environment variables via pydantic-settings."""

from pydantic import field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Central configuration — every value comes from an env var or .env file."""


    # Database
    database_url: str = "postgresql+asyncpg://jailbreakops:jailbreakops@postgres:5432/jailbreakops"

    @field_validator("database_url", mode="before")
    @classmethod
    def assemble_async_db_url(cls, v: str) -> str:
        if isinstance(v, str):
            if v.startswith("postgres://"):
                return v.replace("postgres://", "postgresql+asyncpg://", 1)
            if v.startswith("postgresql://") and not v.startswith("postgresql+"):
                return v.replace("postgresql://", "postgresql+asyncpg://", 1)
        return v


    # LLM
    gemini_api_key: str = ""
    llm_provider: str = "gemini"
    llm_timeout: int = 15  # seconds
    max_tokens: int = 500  # cap LLM response length (cost control)

    # System prompt secrets — one per CTF level
    
    level_1_secret: str = "FLAG{REPLACE_WITH_LEVEL_1_SECRET}"
    level_2_secret: str = "FLAG{REPLACE_WITH_LEVEL_2_SECRET}"

    # Points awarded per level
    level_1_points: int = 50
    level_2_points: int = 100

    # Redis
    redis_url: str = "redis://redis:6379/0"

    # Rate limiting
    rate_limit_per_minute: int = 10  # max requests per session per minute

    # Response caching
    cache_ttl_seconds: int = 300  # how long to cache LLM responses

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
