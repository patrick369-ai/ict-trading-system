"""Shared fixture builders for ``tests/unit/numerical/`` (M2 Stream B / INN-128).

Tests construct Candle sequences and pass them through ``candles_to_arrays``;
these builders keep the surface compact and uniform.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from ict_trader.data_pipeline.models import Candle, Timeframe

_T0 = datetime(2026, 4, 25, 13, 0, tzinfo=UTC)


def make_bar(
    minute: int,
    o: str,
    h: str,
    low: str,
    c: str,
    v: str = "10",
    *,
    tf: Timeframe = Timeframe.M1,
    symbol: str = "MNQ",
) -> Candle:
    """Build one ``Candle`` with Decimal OHLCV from string inputs."""
    return Candle(
        symbol=symbol,
        timeframe=tf,
        ts_utc=_T0 + timedelta(minutes=minute),
        open=Decimal(o),
        high=Decimal(h),
        low=Decimal(low),
        close=Decimal(c),
        volume=Decimal(v),
    )


def make_flat_series(n: int, base_price: str = "15000.00") -> list[Candle]:
    """``n`` flat bars (open == high == low == close) for shape / dtype tests."""
    return [
        make_bar(i, base_price, base_price, base_price, base_price)
        for i in range(n)
    ]
