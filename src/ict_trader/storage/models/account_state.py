"""``account_state`` ORM + Pydantic dataclass.

Schema spec: ``docs/m2/risk_layer_contract.md`` §2.3 — :class:`AccountState`
is the snapshot of static + dynamic account state consumed by every
``RiskEngine.evaluate(...)`` call. The contract entity is a frozen
Pydantic v2 model in ``risk_engine.models``; the storage layer keeps
its own ORM + persistence-shaped Pydantic envelope so repos can
round-trip rows without depending on the engine module.

Per ``docs/m2/storage_layer_contract.md`` §10 contract entity tables
land via CCR; INN-189 introduces this ORM as part of the fold-in fix
and the migration ``0007`` companion creates the table. A follow-up
storage CCR is expected to ratify the column naming + index choices —
documented in the PR body so the drift is visible.
"""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import DateTime, Index, Integer, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from ict_trader.storage.models._compat import GUID, JSONB_VARIANT
from ict_trader.storage.models.base import Base


class AccountStateORM(Base):
    """``account_state`` table — one row per snapshot/refresh."""

    __tablename__ = "account_state"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True)

    account_currency: Mapped[str] = mapped_column(String, nullable=False)
    account_equity: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    point_value: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8),
        nullable=True,
    )

    daily_loss_state: Mapped[str] = mapped_column(String, nullable=False)
    daily_loss_pct_realized: Mapped[Decimal] = mapped_column(
        Numeric(10, 4),
        nullable=False,
    )
    last_session_open_equity: Mapped[Decimal] = mapped_column(
        Numeric(20, 8),
        nullable=False,
    )

    consecutive_loss_streak: Mapped[int] = mapped_column(Integer, nullable=False)
    cooldown_state: Mapped[str] = mapped_column(String, nullable=False)
    cooldown_until_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    dead_man_state: Mapped[str] = mapped_column(String, nullable=False)
    dead_man_last_check_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    dead_man_last_reason: Mapped[str | None] = mapped_column(String, nullable=True)

    open_positions_count: Mapped[int] = mapped_column(Integer, nullable=False)
    current_concurrent_risk_amount: Mapped[Decimal] = mapped_column(
        Numeric(20, 8),
        nullable=False,
    )

    notes: Mapped[dict[str, Any]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    snapshot_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    inserted_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        Index(
            "ix_account_state_snapshot_at",
            "snapshot_at",
        ),
        Index(
            "ix_account_state_dead_man_state_snapshot_at",
            "dead_man_state",
            "snapshot_at",
        ),
    )


class AccountStateRow(BaseModel):
    """Persistence-shaped Pydantic mirror of one ``account_state`` row.

    Mirrors the contract :class:`AccountState` shape but adds the
    persistence-only ``id`` / ``snapshot_at`` fields so repos can write
    + read rows directly without indirection. Datetime fields are
    UTC-aware per storage spec §1.3 invariant 3.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    account_currency: str = "USD"
    account_equity: Decimal
    point_value: Decimal | None = None

    daily_loss_state: str
    daily_loss_pct_realized: Decimal
    last_session_open_equity: Decimal

    consecutive_loss_streak: int = Field(ge=0)
    cooldown_state: str
    cooldown_until_at: dt.datetime | None = None

    dead_man_state: str
    dead_man_last_check_at: dt.datetime
    dead_man_last_reason: str | None = None

    open_positions_count: int = Field(ge=0)
    current_concurrent_risk_amount: Decimal

    notes: dict[str, Any] = Field(default_factory=dict)
    snapshot_at: dt.datetime

    @field_validator("snapshot_at", "dead_man_last_check_at", "cooldown_until_at")
    @classmethod
    def _require_aware_utc(cls, value: dt.datetime | None) -> dt.datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("AccountStateRow datetime fields must be timezone-aware")
        return value


__all__ = ["AccountStateORM", "AccountStateRow"]
