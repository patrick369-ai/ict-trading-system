"""``trade_history`` ORM model.

Schema spec: ``docs/m2/storage_layer_contract.md`` §2.2.

Stores every entry / exit ``ExecutionReport`` (see ``contracts.md`` §6.5 +
§6.5.2). One row per report; ``intent_phase`` discriminates entry vs exit
fills.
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


class TradeHistoryORM(Base):
    __tablename__ = "trade_history"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True)
    order_intent_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    symbol: Mapped[str] = mapped_column(String, nullable=False)
    side: Mapped[str] = mapped_column(String, nullable=False)
    intent_phase: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    source: Mapped[str] = mapped_column(String, nullable=False)

    exit_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    triggered_by: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB_VARIANT,
        nullable=True,
    )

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

    inserted_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        Index("ix_trade_history_order_intent_id", "order_intent_id"),
        Index("ix_trade_history_symbol_reported_at", "symbol", "reported_at"),
        Index("ix_trade_history_reported_at", "reported_at"),
    )


__all__ = ["TradeHistoryORM"]
