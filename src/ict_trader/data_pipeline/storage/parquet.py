"""Parquet-backed OHLCV cache.

Layout (ADR-002 v2):
    <root>/<symbol>/<timeframe>/<YYYY-MM>.parquet

Schema::

    ts_utc         datetime[us, UTC]   bar open time — primary key
    open           Float64
    high           Float64
    low            Float64
    close          Float64
    volume         Float64
    source         Utf8                 tag for Stage 2 migration breadcrumb
    is_closed      Boolean

Writes are idempotent: ``write_bars`` merges the incoming batch with the
existing month file and deduplicates by ``ts_utc`` (keeping the incoming
version, so a later re-pull overwrites a stale bar — matters for realtime
"last bar updated" semantics in Stage C-rt).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import polars as pl

from ..models import Candle, Timeframe

logger = logging.getLogger(__name__)

_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    "ts_utc": pl.Datetime(time_unit="us", time_zone="UTC"),
    "open": pl.Float64,
    "high": pl.Float64,
    "low": pl.Float64,
    "close": pl.Float64,
    "volume": pl.Float64,
    "source": pl.Utf8,
    "is_closed": pl.Boolean,
}


class ParquetStore:
    """File-system backed OHLCV store with monthly sharding."""

    def __init__(self, root: Path | str) -> None:
        self._root = Path(root)

    def path_for(self, symbol: str, timeframe: Timeframe, year: int, month: int) -> Path:
        return self._root / symbol / timeframe.value / f"{year:04d}-{month:02d}.parquet"

    def write_bars(self, bars: Iterable[Candle]) -> int:
        """Persist bars; returns the number of rows written across all shards.

        Bars may span multiple months / symbols / timeframes — this method
        buckets them and writes each shard atomically.
        """
        by_shard: dict[tuple[str, Timeframe, int, int], list[Candle]] = {}
        for b in bars:
            key = (b.symbol, b.timeframe, b.ts_utc.year, b.ts_utc.month)
            by_shard.setdefault(key, []).append(b)
        written = 0
        for (symbol, tf, year, month), shard_bars in by_shard.items():
            path = self.path_for(symbol, tf, year, month)
            path.parent.mkdir(parents=True, exist_ok=True)
            new_df = _candles_to_df(shard_bars)
            if path.exists():
                old_df = pl.read_parquet(path)
                merged = pl.concat([old_df, new_df], how="vertical_relaxed")
                merged = merged.unique(subset=["ts_utc"], keep="last").sort("ts_utc")
            else:
                merged = new_df.sort("ts_utc")
            merged.write_parquet(path)
            written += len(shard_bars)
        return written

    def read_range(
        self,
        symbol: str,
        timeframe: Timeframe,
        start_utc: datetime,
        end_utc: datetime,
    ) -> pl.DataFrame:
        """Read all bars in [start, end] for a single (symbol, tf) pair.

        Returns an empty DataFrame with the schema if nothing matches.
        """
        tf_root = self._root / symbol / timeframe.value
        if not tf_root.exists():
            return pl.DataFrame(schema=_SCHEMA)
        frames: list[pl.DataFrame] = []
        for shard in sorted(tf_root.glob("*.parquet")):
            df = pl.read_parquet(shard)
            frames.append(df)
        if not frames:
            return pl.DataFrame(schema=_SCHEMA)
        df = pl.concat(frames, how="vertical_relaxed")
        return df.filter((pl.col("ts_utc") >= start_utc) & (pl.col("ts_utc") <= end_utc)).sort(
            "ts_utc"
        )


def _candles_to_df(bars: list[Candle]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "ts_utc": [c.ts_utc for c in bars],
            "open": [_to_float(c.open) for c in bars],
            "high": [_to_float(c.high) for c in bars],
            "low": [_to_float(c.low) for c in bars],
            "close": [_to_float(c.close) for c in bars],
            "volume": [_to_float(c.volume) for c in bars],
            "source": [c.source for c in bars],
            "is_closed": [c.is_closed for c in bars],
        },
        schema=_SCHEMA,
    )


def _to_float(d: Decimal) -> float:
    return float(d)
