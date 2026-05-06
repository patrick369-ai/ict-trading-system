# mypy: disable-error-code="attr-defined,import-untyped,index"
"""Unit tests for ``EqualLevelsDetector.scan_closed_bars_batch`` (M2 INN-EXEC-B1b)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.numerical import candles_to_arrays
from ict_trader.pda_engine.equal_levels import EqualLevelsDetector

_T0 = datetime(2026, 4, 25, 13, 0, tzinfo=UTC)


def _bar(m: int, o: str, h: str, low: str, c: str) -> Candle:
    return Candle(
        symbol="MNQ",
        timeframe=Timeframe.M1,
        ts_utc=_T0 + timedelta(minutes=m),
        open=Decimal(o),
        high=Decimal(h),
        low=Decimal(low),
        close=Decimal(c),
        volume=Decimal("10"),
    )


def _arr(bars: list[Candle]) -> dict[str, object]:
    arr = candles_to_arrays(bars)
    arr["tick_size"] = 0.25
    return arr


def _pool_row(
    pool_type: str,
    swing_idx: int,
    swing_ts_ns: int,
    price: float,
) -> dict[str, object]:
    return {
        "symbol": "MNQ",
        "timeframe": "1m",
        "pool_type": pool_type,
        "direction": "bullish" if pool_type == "bsl" else "bearish",
        "swing_idx": swing_idx,
        "swing_ts_ns": swing_ts_ns,
        "price": price,
        "state": "active",
        "state_history_json": json.dumps([("active", swing_ts_ns)]),
        "swept_ts_ns": None,
        "swept_by_bar_close": None,
    }


def test_eq_batch_empty_pools_returns_locked_schema() -> None:
    bars = [_bar(0, "100", "100", "100", "100")]
    df = EqualLevelsDetector().scan_closed_bars_batch(pd.DataFrame(), _arr(bars))
    assert df.empty
    assert df["price_min"].dtype == np.dtype("float64")
    assert df["is_smooth"].dtype == pd.BooleanDtype()


def test_eq_batch_below_min_count_no_emit() -> None:
    bars = [_bar(i, "100", "100", "100", "100") for i in range(20)]
    pools = pd.DataFrame([_pool_row("bsl", 0, 0, 100.0)])  # only 1 → < min_count=2
    df = EqualLevelsDetector().scan_closed_bars_batch(pools, _arr(bars))
    assert df.empty


def test_eq_batch_clusters_close_pools_into_eqh() -> None:
    bars = [_bar(i, "100", "100", "100", "100") for i in range(30)]
    arrs = _arr(bars)
    # Two close BSL pools well-separated in time (swing_idx gap >= 5).
    pools = pd.DataFrame(
        [
            _pool_row("bsl", 0, int(arrs["ts_utc_ns"][0]), 100.0),
            _pool_row("bsl", 10, int(arrs["ts_utc_ns"][10]), 100.5),
        ]
    )
    df = EqualLevelsDetector().scan_closed_bars_batch(pools, arrs)
    assert len(df) == 1
    row = df.iloc[0]
    assert row["level_type"] == "eqh"
    assert row["constituent_count"] == 2
    assert row["price_min"] == 100.0
    assert row["price_max"] == 100.5
