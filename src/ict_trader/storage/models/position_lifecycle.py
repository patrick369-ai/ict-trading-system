"""``position_lifecycle`` ORM model.

Schema spec: ``docs/m2/storage_layer_contract.md`` §2.2.

One row per ``PositionState`` state-machine transition (see
``contracts.md`` §7.1 + §7.1.1).
"""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, Index, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from ict_trader.storage.models._compat import GUID, JSONB_VARIANT
from ict_trader.storage.models.base import Base


class PositionLifecycleORM(Base):
    __tablename__ = "position_lifecycle"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True)
    position_state_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    order_intent_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    symbol: Mapped[str] = mapped_column(String, nullable=False)

    from_status: Mapped[str | None] = mapped_column(String, nullable=True)
    to_status: Mapped[str] = mapped_column(String, nullable=False)
    event_kind: Mapped[str] = mapped_column(String, nullable=False)

    execution_report_id: Mapped[uuid.UUID | None] = mapped_column(
        GUID(),
        nullable=True,
    )

    realized_pnl_delta: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8),
        nullable=True,
    )
    realized_pnl_running: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8),
        nullable=True,
    )

    transition_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    notes: Mapped[dict[str, Any]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    inserted_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        Index(
            "ix_position_lifecycle_position_state_transition_at",
            "position_state_id",
            "transition_at",
        ),
        Index("ix_position_lifecycle_order_intent_id", "order_intent_id"),
        Index(
            "ix_position_lifecycle_symbol_transition_at",
            "symbol",
            "transition_at",
        ),
        Index(
            "ix_position_lifecycle_execution_report_id",
            "execution_report_id",
        ),
    )


__all__ = ["PositionLifecycleORM"]
