"""``daily_pnl_state`` ORM + Pydantic dataclass.

Schema spec: ``docs/m2/risk_layer_contract.md`` §4.3 — drives the
daily-loss governor reset cadence and provides the persistence target
for ``RiskEngine`` daily PnL accounting between 06:00 ET reset windows.

INN-189 lands the ORM + the ``0007`` Alembic migration so paper-run
daemons no longer rely on the in-memory rebuild fallback (per spec
§4.3.1) past the v1 R1 EXEC stage. A follow-up storage CCR is expected
to ratify the column / index choices — flagged in the PR body.
"""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import DateTime, Index, Integer, Numeric, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from ict_trader.storage.models._compat import GUID
from ict_trader.storage.models.base import Base


class DailyPnLStateORM(Base):
    """``daily_pnl_state`` table — one row per ICT trading day."""

    __tablename__ = "daily_pnl_state"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True)

    session_open_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    session_close_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    session_open_equity: Mapped[Decimal] = mapped_column(
        Numeric(20, 8),
        nullable=False,
    )
    daily_loss_pct_realized: Mapped[Decimal] = mapped_column(
        Numeric(10, 4),
        nullable=False,
        default=Decimal("0"),
        server_default="0",
    )
    daily_loss_state: Mapped[str] = mapped_column(
        String,
        nullable=False,
        default="ok",
        server_default="ok",
    )
    breach_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    closed_position_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    realized_pnl_amount: Mapped[Decimal] = mapped_column(
        Numeric(20, 8),
        nullable=False,
        default=Decimal("0"),
        server_default="0",
    )
    risk_engine_version: Mapped[str] = mapped_column(String, nullable=False)

    inserted_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "session_open_at",
            name="uq_daily_pnl_state_session_open_at",
        ),
        Index(
            "ix_daily_pnl_state_session_open_at",
            "session_open_at",
        ),
        Index(
            "ix_daily_pnl_state_daily_loss_state",
            "daily_loss_state",
        ),
    )


class DailyPnLStateRow(BaseModel):
    """Persistence-shaped Pydantic mirror of one ``daily_pnl_state`` row."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    session_open_at: dt.datetime
    session_close_at: dt.datetime | None = None
    session_open_equity: Decimal
    daily_loss_pct_realized: Decimal = Decimal("0")
    daily_loss_state: str = "ok"
    breach_at: dt.datetime | None = None
    closed_position_count: int = Field(default=0, ge=0)
    realized_pnl_amount: Decimal = Decimal("0")
    risk_engine_version: str

    @field_validator("session_open_at", "session_close_at", "breach_at")
    @classmethod
    def _require_aware_utc(cls, value: dt.datetime | None) -> dt.datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(
                "DailyPnLStateRow datetime fields must be timezone-aware",
            )
        return value


__all__ = ["DailyPnLStateORM", "DailyPnLStateRow"]
