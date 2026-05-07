"""``risk_decision`` ORM + Pydantic dataclass.

Schema spec: ``docs/m2/risk_layer_contract.md`` §10 — :class:`RiskDecision`
is the frozen contract entity emitted by every ``RiskEngine.evaluate``
call (per ``contracts.md`` §6.3.1). The v0 storage layer captures
decisions through :mod:`audit_log`; INN-189 lifts them into a typed
``risk_decision`` table so analytics can query approve / reject ratios
without unpacking JSONB.

A storage CCR is expected to ratify the column / index choices — see
the PR body. The Pydantic mirror :class:`RiskDecisionRow` adapts the
existing contract entity into a row shape (no new fields, just the
inserted_at / candidate_id index column lifted from ``notes``).
"""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import DateTime, Index, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from ict_trader.storage.models._compat import GUID, JSONB_VARIANT
from ict_trader.storage.models.base import Base


class RiskDecisionORM(Base):
    """``risk_decision`` table — one row per ``RiskDecision``."""

    __tablename__ = "risk_decision"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True)
    candidate_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)

    status: Mapped[str] = mapped_column(String, nullable=False)
    decided_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    rejection_reasons: Mapped[list[str]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
        server_default="[]",
    )
    notes: Mapped[list[str]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
        server_default="[]",
    )

    account_risk_pct: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 4),
        nullable=True,
    )
    position_size: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8),
        nullable=True,
    )
    max_loss_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8),
        nullable=True,
    )

    risk_engine_version: Mapped[str | None] = mapped_column(String, nullable=True)
    correlation_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)

    inserted_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        Index("ix_risk_decision_candidate_id", "candidate_id"),
        Index(
            "ix_risk_decision_status_decided_at",
            "status",
            "decided_at",
        ),
        Index("ix_risk_decision_correlation_id", "correlation_id"),
    )


class RiskDecisionRow(BaseModel):
    """Persistence-shaped Pydantic mirror of one ``risk_decision`` row."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    candidate_id: uuid.UUID
    status: str
    decided_at: dt.datetime
    rejection_reasons: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    account_risk_pct: Decimal | None = None
    position_size: Decimal | None = None
    max_loss_amount: Decimal | None = None
    risk_engine_version: str | None = None
    correlation_id: uuid.UUID | None = None

    @field_validator("decided_at")
    @classmethod
    def _require_aware_utc(cls, value: dt.datetime) -> dt.datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("RiskDecisionRow.decided_at must be timezone-aware")
        return value


__all__ = ["RiskDecisionORM", "RiskDecisionRow"]
