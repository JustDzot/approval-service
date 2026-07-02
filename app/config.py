"""Application settings, loaded from environment variables.

Only non-secret configuration lives here. There are no external secrets in
this service (auth is a local stub), but the pattern is kept so that a real
auth/DB credential source can be dropped in later without leaking anything
into logs (see app/logging_config.py).
"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # SQLite by default for zero-setup local runs; point this at Postgres in docker-compose.
    database_url: str = "sqlite:///./approval_service.db"

    # Service metadata
    service_name: str = "approval-service"
    log_level: str = "INFO"

    # Pagination
    default_page_size: int = 20
    max_page_size: int = 100


@lru_cache
def get_settings() -> Settings:
    return Settings()
