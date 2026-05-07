"""``setup_decisions`` ORM + Pydantic dataclass.

Schema spec: ``docs/m1/contracts.md`` §4 + ``docs/m2/setup_engine``
references. :class:`SetupDecision` is the contract entity emitted by
``setup_engine.evaluate_setup`` — INN-189 lifts it into a typed
``setup_decisions`` table so analytics can query candidate /
confirmed / invalidated distributions without unpacking ``audit_log``.

A storage CCR is expected to ratify the column / index choices; the
PR body flags it. The ORM mirrors the contract field set verbatim so
repo round-trip logic does not have to translate enums by hand.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import DateTime, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from ict_trader.storage.models._compat import GUID, JSONB_VARIANT
from ict_trader.storage.models.base import Base


class SetupDecisionORM(Base):
    """``setup_decisions`` table — one row per ``SetupDecision``."""

    __tablename__ = "setup_decisions"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True)
    snapshot_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    plan_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)

    setup_model: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    direction: Mapped[str | None] = mapped_column(String, nullable=True)
    decided_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    evidence: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
        server_default="[]",
    )
    missing_requirements: Mapped[list[str]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
        server_default="[]",
    )
    invalidation: Mapped[list[str]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
        server_default="[]",
    )
    explain: Mapped[list[str]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
        server_default="[]",
    )

    correlation_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)

    inserted_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        Index("ix_setup_decisions_plan_id", "plan_id"),
        Index("ix_setup_decisions_snapshot_id", "snapshot_id"),
        Index(
            "ix_setup_decisions_status_decided_at",
            "status",
            "decided_at",
        ),
        Index(
            "ix_setup_decisions_setup_model_decided_at",
            "setup_model",
            "decided_at",
        ),
    )


class SetupDecisionRow(BaseModel):
    """Persistence-shaped Pydantic mirror of one ``setup_decisions`` row."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    snapshot_id: uuid.UUID
    plan_id: uuid.UUID
    setup_model: str
    status: str
    direction: str | None = None
    decided_at: dt.datetime
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    missing_requirements: list[str] = Field(default_factory=list)
    invalidation: list[str] = Field(default_factory=list)
    explain: list[str] = Field(default_factory=list)
    correlation_id: uuid.UUID | None = None

    @field_validator("decided_at")
    @classmethod
    def _require_aware_utc(cls, value: dt.datetime) -> dt.datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("SetupDecisionRow.decided_at must be timezone-aware")
        return value


__all__ = ["SetupDecisionORM", "SetupDecisionRow"]
