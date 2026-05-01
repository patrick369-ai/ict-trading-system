"""Market data primitives.

``Candle`` is the normalized bar shape used across all DataSource implementations.
Timestamps are UTC-aware datetimes; the canonical on-disk representation is
``ts_utc`` (the bar's open time) as int64 nanoseconds in Parquet.
``Timeframe`` enumerates the subset this project uses (1m base, plus the five
ICT-relevant aggregations). New frames require a constant + ``seconds()`` update.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Timeframe(StrEnum):
    M1 = "1m"
    M5 = "5m"
    M15 = "15m"
    H1 = "1h"
    H4 = "4h"
    D1 = "1d"

    def seconds(self) -> int:
        return _TF_SECONDS[self]


_TF_SECONDS: dict[Timeframe, int] = {
    Timeframe.M1: 60,
    Timeframe.M5: 300,
    Timeframe.M15: 900,
    Timeframe.H1: 3600,
    Timeframe.H4: 14400,
    Timeframe.D1: 86400,
}


class Candle(BaseModel):
    """One OHLCV bar.

    ``ts_utc`` is the bar's open time (UTC). ``source`` tags the origin
    (``tv_mcp`` / ``databento`` / ``tradovate``) so Stage-2 migration bookkeeping
    has a breadcrumb. ``is_closed`` flags bars that may still be moving on the
    realtime path — callers MUST respect this when computing higher timeframes.
    """

    model_config = ConfigDict(frozen=True)

    symbol: str
    timeframe: Timeframe
    ts_utc: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal = Decimal(0)
    source: str = "tv_mcp"
    is_closed: bool = True
    raw: dict[str, Any] | None = None


class CandleSeries(BaseModel):
    """Deterministic sequence of normalized candles for one symbol/timeframe."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    source_id: str
    symbol: str
    timeframe: Timeframe
    candles: tuple[Candle, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_series(self) -> CandleSeries:
        previous_ts: datetime | None = None
        seen_ts: set[datetime] = set()
        for candle in self.candles:
            if candle.symbol != self.symbol:
                raise ValueError(
                    f"CandleSeries contains symbol {candle.symbol!r} outside {self.symbol!r}"
                )
            if candle.timeframe != self.timeframe:
                raise ValueError(
                    "CandleSeries contains timeframe "
                    f"{candle.timeframe.value!r} outside {self.timeframe.value!r}"
                )
            if candle.ts_utc in seen_ts:
                raise ValueError(f"CandleSeries has duplicate candle timestamp {candle.ts_utc}")
            if previous_ts is not None and candle.ts_utc < previous_ts:
                raise ValueError("CandleSeries candles must be sorted by ts_utc ascending")
            seen_ts.add(candle.ts_utc)
            previous_ts = candle.ts_utc
        return self

    def as_recent_candles(self) -> dict[Timeframe, list[Candle]]:
        return {self.timeframe: list(self.candles)}


class OHLCVQuery(BaseModel):
    """Parameters passed to ``DataSource.get_historical_ohlcv``.

    ``count`` is advisory: the concrete source may clamp to its own limit
    (TV MCP is 500 bars per call). ``end_utc`` is the inclusive right edge;
    None means "latest available". Stage C-hist MVP does not implement
    pagination, so callers should assume they get at most ``count`` most-recent
    bars.
    """

    model_config = ConfigDict(frozen=True)

    symbol: str
    timeframe: Timeframe
    count: int = Field(default=500, ge=1, le=5000)
    end_utc: datetime | None = None
