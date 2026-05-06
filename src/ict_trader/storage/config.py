"""StorageConfig — Pydantic settings for the storage layer.

Per ``docs/m2/storage_layer_contract.md`` §9.1:

- Single instance, single connection pool.
- ``database_url`` (asyncpg-driver URL) takes precedence; otherwise the
  config assembles a URL from ``host`` / ``port`` / ``database`` / ``user`` /
  ``password``.
- Password is env-only; yaml plain text is rejected by INN-EXEC-A3 once the
  yaml block migrates to the new shape.
- ``extra="forbid"`` so silent unknown keys cannot creep in.

This module is part of INN-EXEC-A1 (storage A1). The yaml integration into
``config/system.yaml`` is INN-EXEC-A3 scope; this module exposes the shape
that A3 will load from yaml + env.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_HOST = "localhost"
DEFAULT_PORT = 5432
DEFAULT_DATABASE = "ict_trader"
DEFAULT_USER = "ict_trader"
DEFAULT_POOL_SIZE = 5
DEFAULT_MAX_OVERFLOW = 10
DEFAULT_POOL_TIMEOUT_SECONDS = 30
DEFAULT_POOL_RECYCLE_SECONDS = 1800


class StorageConfig(BaseSettings):
    """Storage layer connection + pool configuration.

    Field semantics are locked by ``storage_layer_contract.md`` §9.1.
    """

    model_config = SettingsConfigDict(
        env_prefix="ICT_STORAGE_",
        extra="forbid",
        case_sensitive=False,
    )

    type: Literal["postgresql"] = "postgresql"

    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    database: str = DEFAULT_DATABASE
    user: str = DEFAULT_USER
    password: SecretStr | None = None

    database_url: SecretStr | None = None

    pool_size: int = DEFAULT_POOL_SIZE
    max_overflow: int = DEFAULT_MAX_OVERFLOW
    pool_timeout: int = DEFAULT_POOL_TIMEOUT_SECONDS
    pool_recycle: int = DEFAULT_POOL_RECYCLE_SECONDS

    head_revision_required: bool = Field(default=True)

    @model_validator(mode="after")
    def _require_password_or_url(self) -> StorageConfig:
        if self.database_url is None and self.password is None:
            raise ValueError(
                "StorageConfig requires either database_url or password to be set",
            )
        return self

    def resolved_database_url(self) -> str:
        """Return the asyncpg-driver URL.

        Precedence:
            1. ``database_url`` if set (allows cloud / managed PG override).
            2. Otherwise ``postgresql+asyncpg://user:password@host:port/database``.
        """
        if self.database_url is not None:
            url = self.database_url.get_secret_value()
            if not url:
                raise ValueError("database_url is set but empty")
            return url
        if self.password is None:
            raise ValueError("password is required to assemble a database URL")
        password = self.password.get_secret_value()
        return (
            f"postgresql+asyncpg://{self.user}:{password}"
            f"@{self.host}:{self.port}/{self.database}"
        )

    def sync_database_url(self) -> str:
        """Return a synchronous (psycopg2-style) URL.

        Useful for tooling that does not speak async (Alembic offline mode,
        migration roundtrip helpers, ``pg_dump`` parity checks). The async
        variant remains the production driver path.
        """
        url = self.resolved_database_url()
        return url.replace("postgresql+asyncpg://", "postgresql://", 1)


__all__ = ["StorageConfig"]
