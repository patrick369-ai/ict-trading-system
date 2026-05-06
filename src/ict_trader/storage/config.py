"""StorageConfig — Pydantic settings for the storage layer.

Per ``docs/m2/storage_layer_contract.md`` §9.1:

- Single instance, single connection pool.
- ``database_url`` (asyncpg-driver URL) takes precedence; otherwise the
  config assembles a URL from ``host`` / ``port`` / ``database`` / ``user`` /
  ``password``.
- Password is env-only; yaml plain text is rejected via the ``!env`` tag
  contract enforced by ``from_yaml`` (no plaintext fallback).
- ``extra="forbid"`` so silent unknown keys cannot creep in.

``from_yaml`` (added in INN-EXEC-A3) loads the new PG-only shape from
``config/system.yaml``; the legacy ``type: sqlite`` shape fails fast with
an actionable error message. Pool / alembic sub-blocks are flattened
into the top-level :class:`StorageConfig` fields so the SQLAlchemy
engine factory sees a single shape.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import yaml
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

_TOP_LEVEL_FIELDS: frozenset[str] = frozenset(
    {
        "type",
        "host",
        "port",
        "database",
        "user",
        "password",
        "database_url",
    }
)


class _EnvSafeLoader(yaml.SafeLoader):
    """SafeLoader extension that resolves ``!env VAR`` to ``os.environ[VAR]``.

    Empty / unset env vars resolve to ``None`` (rather than the empty
    string) so downstream Pydantic validation can distinguish "secret
    not provided" from "secret provided but empty". This matches the
    ``.env.example`` placeholders for ``POSTGRES_PASSWORD`` and
    ``DATABASE_URL``, which ship empty until an operator fills them in.
    """


def _env_constructor(loader: yaml.Loader, node: yaml.Node) -> str | None:
    if not isinstance(node, yaml.ScalarNode):
        raise yaml.YAMLError("!env tag requires a scalar variable name")
    var_name = loader.construct_scalar(node)
    raw = os.environ.get(var_name)
    if raw is None or raw == "":
        return None
    return raw


_EnvSafeLoader.add_constructor("!env", _env_constructor)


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

    @classmethod
    def from_yaml(cls, path: str | Path) -> StorageConfig:
        """Load :class:`StorageConfig` from ``config/system.yaml``.

        Per spec §9.1 the storage block lives at ``system.storage`` and
        carries nested ``pool`` and ``alembic`` sub-blocks; ``from_yaml``
        flattens them into the top-level fields and rejects the legacy
        ``type: sqlite`` shape with an actionable error message (no
        silent fallback per spec §10.3 acceptance).

        ``!env VAR`` tags are resolved against ``os.environ`` via
        :class:`_EnvSafeLoader`; empty / unset env vars resolve to
        ``None`` so the existing
        ``model_validator(_require_password_or_url)`` raises a clear
        error when neither ``password`` nor ``database_url`` is provided.
        """

        yaml_path = Path(path)
        if not yaml_path.exists():
            raise FileNotFoundError(f"storage config not found: {yaml_path}")

        with yaml_path.open(encoding="utf-8") as fh:
            document = yaml.load(fh, Loader=_EnvSafeLoader)

        if not isinstance(document, Mapping):
            raise ValueError(
                f"{yaml_path}: expected a mapping at the top level",
            )

        block = cls._extract_storage_block(document, source=str(yaml_path))
        return cls._from_block(block, source=str(yaml_path))

    @classmethod
    def _extract_storage_block(
        cls, document: Mapping[str, Any], *, source: str
    ) -> Mapping[str, Any]:
        system_block = document.get("system")
        if isinstance(system_block, Mapping) and "storage" in system_block:
            block = system_block["storage"]
        elif "storage" in document:
            block = document["storage"]
        else:
            raise ValueError(
                f"{source}: missing 'system.storage' (or 'storage') block",
            )

        if not isinstance(block, Mapping):
            raise ValueError(
                f"{source}: 'storage' block must be a mapping (got {type(block).__name__})",
            )
        return block

    @classmethod
    def _from_block(
        cls, block: Mapping[str, Any], *, source: str
    ) -> StorageConfig:
        type_ = block.get("type")
        if type_ == "sqlite":
            raise ValueError(
                f"{source}: storage.type='sqlite' is no longer supported. "
                "Migrate to the PostgreSQL shape per "
                "docs/m2/storage_layer_contract.md §9.1 — "
                "set type=postgresql + host/port/database/user + "
                "password: !env POSTGRES_PASSWORD "
                "(or database_url: !env DATABASE_URL).",
            )
        if type_ != "postgresql":
            raise ValueError(
                f"{source}: storage.type must be 'postgresql' "
                f"(got {type_!r}); see storage_layer_contract.md §9.1",
            )

        kwargs: dict[str, Any] = {}
        for key in _TOP_LEVEL_FIELDS:
            if key in block:
                kwargs[key] = block[key]

        pool = block.get("pool")
        if pool is not None:
            if not isinstance(pool, Mapping):
                raise ValueError(
                    f"{source}: storage.pool must be a mapping",
                )
            for pool_key in ("pool_size", "max_overflow", "pool_timeout", "pool_recycle"):
                if pool_key in pool:
                    kwargs[pool_key] = pool[pool_key]

        alembic = block.get("alembic")
        if alembic is not None:
            if not isinstance(alembic, Mapping):
                raise ValueError(
                    f"{source}: storage.alembic must be a mapping",
                )
            if "head_revision_required" in alembic:
                kwargs["head_revision_required"] = alembic["head_revision_required"]

        unknown = (
            set(block.keys())
            - _TOP_LEVEL_FIELDS
            - {"pool", "alembic"}
        )
        if unknown:
            raise ValueError(
                f"{source}: unknown storage field(s): {sorted(unknown)!r}; "
                f"see storage_layer_contract.md §9.1 for the locked shape",
            )

        return cls(**kwargs)


__all__ = ["StorageConfig"]
