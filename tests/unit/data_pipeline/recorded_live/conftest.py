"""Fixtures shared across recorded-live unit tests.

The :class:`InMemoryCandleRepo` is a tiny ``CandleRangeFetcher``-conforming
fake that lets tests exercise :class:`RecordedLiveCandleSource` without
SQLite or PostgreSQL.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from ict_trader.data_pipeline.models import Candle, Timeframe


class InMemoryCandleRepo:
    """``CandleRangeFetcher``-conforming in-memory candle store."""

    def __init__(self) -> None:
        self._store: dict[
            tuple[str, Timeframe, str], list[Candle]
        ] = defaultdict(list)

    def add(
        self,
        candles: list[Candle],
        *,
        source_id: str,
    ) -> None:
        if not candles:
            return
        key = (candles[0].symbol, candles[0].timeframe, source_id)
        existing = self._store[key]
        existing.extend(candles)
        existing.sort(key=lambda c: c.ts_utc)
        self._store[key] = existing

    async def fetch_range(
        self,
        *,
        symbol: str,
        timeframe: Timeframe,
        start: datetime,
        end: datetime,
        source_id: str | None = None,
    ) -> list[Candle]:
        if source_id is None:
            keys = [
                k
                for k in self._store
                if k[0] == symbol and k[1] == timeframe
            ]
        else:
            keys = [(symbol, timeframe, source_id)]
        rows: list[Candle] = []
        for key in keys:
            for candle in self._store.get(key, []):
                if start <= candle.ts_utc < end:
                    rows.append(candle)
        rows.sort(key=lambda c: c.ts_utc)
        return rows


def _decimal(value: float | int | str | Decimal) -> Decimal:
    return Decimal(str(value))


def make_candle(
    *,
    symbol: str = "MNQ 06-26",
    timeframe: Timeframe = Timeframe.M1,
    ts_utc: datetime,
    base_price: float = 20000.0,
    delta: float = 0.0,
    volume: float = 100.0,
) -> Candle:
    """Synthesize one closed candle with a deterministic OHLC."""

    open_p = _decimal(base_price + delta)
    close_p = _decimal(base_price + delta + 1.5)
    high_p = _decimal(max(open_p, close_p) + Decimal("2.5"))
    low_p = _decimal(min(open_p, close_p) - Decimal("2.5"))
    return Candle(
        symbol=symbol,
        timeframe=timeframe,
        ts_utc=ts_utc,
        open=open_p,
        high=high_p,
        low=low_p,
        close=close_p,
        volume=_decimal(volume),
        is_closed=True,
        source="recorded_live_unit_test",
    )


def synth_series(
    *,
    base_ts: datetime,
    count: int,
    timeframe: Timeframe = Timeframe.M1,
    symbol: str = "MNQ 06-26",
    base_price: float = 20000.0,
) -> list[Candle]:
    """Build ``count`` consecutive closed candles spaced by one timeframe."""

    seconds = timeframe.seconds()
    candles: list[Candle] = []
    for index in range(count):
        ts = base_ts + timedelta(seconds=seconds * index)
        candles.append(
            make_candle(
                symbol=symbol,
                timeframe=timeframe,
                ts_utc=ts,
                base_price=base_price,
                delta=index * 0.25,
            )
        )
    return candles


@pytest.fixture()
def repo() -> InMemoryCandleRepo:
    return InMemoryCandleRepo()
