"""``execution_report`` ORM + Pydantic dataclass.

Schema spec: ``docs/m1/contracts.md`` §6.5 / §6.5.2 — :class:`ExecutionReport`
is the contract entity returned by replay / paper-sim / broker
execution stages.

The v0 storage layer already persists every entry / exit
``ExecutionReport`` into ``trade_history`` (see
``ict_trader.storage.models.trade_history``), and INN-189 keeps that
hot path untouched. This module ships a parallel typed mirror under
the name the contract entity suggests so analytics / audit tooling
can query against ``execution_report`` directly without first
demangling the wider ``trade_history`` row shape.

A storage CCR is expected to either consolidate the two tables or
formally split semantics (entry/exit vs report) — flagged in the PR
body. Until that CCR ratifies the model, the table created in
migration ``0007`` is **append-only audit copy**: no repo writes to
it from inside the runtime hot path; the dedicated
``ExecutionReportRepo`` (future) will own that wiring.
"""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import DateTime, Index, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from ict_trader.storage.models._compat import GUID, JSONB_VARIANT
from ict_trader.storage.models.base import Base


class ExecutionReportORM(Base):
    """``execution_report`` table — one row per ``ExecutionReport`` entity."""

    __tablename__ = "execution_report"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True)
    order_intent_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)

    symbol: Mapped[str] = mapped_column(String, nullable=False)
    side: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    source: Mapped[str] = mapped_column(String, nullable=False)
    intent_phase: Mapped[str] = mapped_column(
        String,
        nullable=False,
        default="entry",
        server_default="entry",
    )
    exit_reason: Mapped[str | None] = mapped_column(String, nullable=True)

    reported_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    filled_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    filled_quantity: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8),
        nullable=True,
    )
    avg_fill_price: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8),
        nullable=True,
    )
    fees: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    slippage: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)

    rejection_reasons: Mapped[list[str]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
        server_default="[]",
    )
    raw_ref: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB_VARIANT,
        nullable=True,
    )
    triggered_by: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB_VARIANT,
        nullable=True,
    )

    correlation_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)

    inserted_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        Index(
            "ix_execution_report_order_intent_id",
            "order_intent_id",
        ),
        Index(
            "ix_execution_report_symbol_reported_at",
            "symbol",
            "reported_at",
        ),
        Index(
            "ix_execution_report_status_reported_at",
            "status",
            "reported_at",
        ),
        Index(
            "ix_execution_report_correlation_id",
            "correlation_id",
        ),
    )


class ExecutionReportRow(BaseModel):
    """Persistence-shaped Pydantic mirror of one ``execution_report`` row."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    order_intent_id: uuid.UUID
    symbol: str
    side: str
    status: str
    source: str
    intent_phase: str = "entry"
    exit_reason: str | None = None
    reported_at: dt.datetime
    filled_at: dt.datetime | None = None
    filled_quantity: Decimal | None = None
    avg_fill_price: Decimal | None = None
    fees: Decimal | None = None
    slippage: Decimal | None = None
    rejection_reasons: list[str] = Field(default_factory=list)
    raw_ref: dict[str, Any] | None = None
    triggered_by: dict[str, Any] | None = None
    correlation_id: uuid.UUID | None = None

    @field_validator("reported_at", "filled_at")
    @classmethod
    def _require_aware_utc(cls, value: dt.datetime | None) -> dt.datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(
                "ExecutionReportRow datetime fields must be timezone-aware",
            )
        return value


__all__ = ["ExecutionReportORM", "ExecutionReportRow"]
