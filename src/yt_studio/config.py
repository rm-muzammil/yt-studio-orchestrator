from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development")
    media_jobs_root: str = Field(default="/mnt/d/media-jobs")
    rag_eval_base_url: str = Field(default="http://localhost:8080")
    mcp_sandbox_base_url: str = Field(default="http://localhost:8090")
    cra_gateway_base_url: str = Field(default="http://localhost:8095")
    default_max_cost_usd_longform: float = Field(default=1.25, gt=0.0)
    default_max_tokens_longform: int = Field(default=45_000, ge=1_000)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
