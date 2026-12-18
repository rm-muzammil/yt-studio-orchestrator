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
    media_sandbox_image: str = Field(default="mcp-sandbox-media:latest")
    media_memory_limit: str = Field(default="768m")
    media_cpu_limit: str = Field(default="1.0")
    media_pids_limit: int = Field(default=128, ge=16, le=512)
    rag_eval_base_url: str = Field(default="http://localhost:8080")
    rag_eval_gate_path: str = Field(default="/v1/evaluate")
    mcp_sandbox_base_url: str = Field(default="http://localhost:8090")
    cra_gateway_base_url: str = Field(default="http://localhost:8095")
    cra_admin_api_key: str = Field(default="dev-admin-key-change-in-prod")
    yt_upload_private_slug: str = Field(default="upload-yt-private")
    yt_publish_public_slug: str = Field(default="publish-yt-public")
    http_timeout_seconds: float = Field(default=30.0, gt=0.0, le=300.0)
    default_max_cost_usd_longform: float = Field(default=1.25, gt=0.0)
    default_max_tokens_longform: int = Field(default=45_000, ge=1_000)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
