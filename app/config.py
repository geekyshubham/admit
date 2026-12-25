from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    log_level: str = "INFO"

    directory_base_url: str = "https://hospital-directory.onrender.com"
    directory_timeout_seconds: float = 30
    directory_connect_timeout_seconds: float = 10
    directory_wake_timeout_seconds: float = 90
    directory_awake_for_seconds: float = 60
    directory_max_concurrency: int = Field(default=20, ge=1)
    directory_max_attempts: int = Field(default=3, ge=1)
    directory_backoff_base_seconds: float = 0.5
    directory_backoff_max_seconds: float = 8
    directory_cache_seconds: float = 5
    directory_max_response_bytes: int = 5 * 1024 * 1024

    max_rows: int = Field(default=20, ge=1)
    max_upload_bytes: int = 256 * 1024
    upload_timeout_seconds: float = 20
    max_active_batches: int = Field(default=10, ge=1)
    max_active_batches_per_client: int = Field(default=3, ge=1)
    max_stored_batches: int = Field(default=500, ge=1)
    batch_ttl_seconds: float = 24 * 60 * 60
    sync_wait_seconds: float = 90
    create_rounds: int = Field(default=3, ge=1)
    reconcile_settle_seconds: float = 6
    shutdown_grace_seconds: float = 25

    client_ip_header: str | None = None
    rate_limit_import_per_minute: int = Field(default=10, ge=1)
    rate_limit_validate_per_minute: int = Field(default=60, ge=1)
    rate_limit_read_per_minute: int = Field(default=240, ge=1)


@lru_cache
def get_settings() -> Settings:
    return Settings()
