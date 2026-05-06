"""``market_data_candles`` ORM model.

Schema spec: ``docs/m2/storage_layer_contract.md`` §2.1.

The table is declared as a plain PG table here. The TimescaleDB
``create_hypertable(...)`` call lives in Alembic migration ``0002`` per
spec §3.5; SQLAlchemy never sees the hypertable concept.

Composite PK: ``(symbol, timeframe, ts_utc, source_id)`` — TimescaleDB
hypertables require the partitioning column (``ts_utc``) to be part of any
unique constraint that spans chunks.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from sqlalchemy import DateTime, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from ict_trader.storage.models.base import Base


class MarketDataCandleORM(Base):
    __tablename__ = "market_data_candles"

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    timeframe: Mapped[str] = mapped_column(String, primary_key=True)
    ts_utc: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        primary_key=True,
    )
    source_id: Mapped[str] = mapped_column(String, primary_key=True)

    open: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    high: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    low: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    close: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    volume: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)

    dataset_id: Mapped[str | None] = mapped_column(String, nullable=True)

    inserted_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


__all__ = ["MarketDataCandleORM"]
