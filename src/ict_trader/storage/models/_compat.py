"""Cross-dialect column type helpers for the storage layer.

Production runs on PostgreSQL with JSONB / TIMESTAMPTZ / NUMERIC. Unit
tests use SQLite in-memory (per spec §7.1) which lacks these types.

These helpers fall back to neutral SQLAlchemy types on SQLite so the ORM
declarations remain importable without a live PG instance.
"""

from __future__ import annotations

import uuid

from sqlalchemy import CHAR, JSON, TypeDecorator
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.types import TypeEngine

JSONB_VARIANT: TypeEngine[object] = JSONB().with_variant(JSON(), "sqlite")


class GUID(TypeDecorator[uuid.UUID]):
    """Platform-independent UUID type.

    Stores as ``UUID`` on PostgreSQL, as ``CHAR(32)`` (hex) on SQLite. The
    ORM-facing value is always ``uuid.UUID``.
    """

    impl = CHAR
    cache_ok = True

    def load_dialect_impl(self, dialect: object) -> TypeEngine[object]:
        if getattr(dialect, "name", None) == "postgresql":
            descriptor = dialect.type_descriptor(PG_UUID(as_uuid=True))  # type: ignore[attr-defined]
        else:
            descriptor = dialect.type_descriptor(CHAR(32))  # type: ignore[attr-defined]
        return descriptor  # type: ignore[no-any-return]

    def process_bind_param(
        self,
        value: uuid.UUID | str | None,
        dialect: object,
    ) -> str | uuid.UUID | None:
        if value is None:
            return None
        if getattr(dialect, "name", None) == "postgresql":
            if isinstance(value, uuid.UUID):
                return value
            return uuid.UUID(str(value))
        if isinstance(value, uuid.UUID):
            return value.hex
        return uuid.UUID(str(value)).hex

    def process_result_value(
        self,
        value: str | uuid.UUID | None,
        dialect: object,
    ) -> uuid.UUID | None:
        if value is None:
            return None
        if isinstance(value, uuid.UUID):
            return value
        return uuid.UUID(str(value))


__all__ = ["GUID", "JSONB_VARIANT"]
