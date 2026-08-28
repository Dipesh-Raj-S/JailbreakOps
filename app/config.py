"""Application settings loaded from environment variables via pydantic-settings."""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Central configuration — every value comes from an env var or .env file."""

    # Database
    database_url: str = "postgresql+asyncpg://jailbreakops:jailbreakops@postgres:5432/jailbreakops"

    # LLM
    gemini_api_key: str = ""
    llm_provider: str = "gemini"
    llm_timeout: int = 15  # seconds
    max_tokens: int = 500  # cap LLM response length (cost control)

    # System prompt secrets — one per CTF level
    system_prompt_secret: str = "FLAG{y0u_f0und_th3_s3cr3t}"  # legacy, kept for compat
    level_1_secret: str = "FLAG{l3v3l_0n3_ez_m0d3}"
    level_2_secret: str = "FLAG{h4rd3r_th4n_y0u_th1nk}"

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
