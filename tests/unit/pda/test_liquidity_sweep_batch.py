# mypy: disable-error-code="attr-defined,import-untyped,index"
"""Unit tests for ``LiquiditySweepDetector.scan_closed_bars_batch`` (M2 INN-EXEC-B1b)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.numerical import candles_to_arrays
from ict_trader.pda_engine.liquidity_sweep import LiquiditySweepDetector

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


def test_sweep_batch_empty_input() -> None:
    bars = [_bar(0, "100", "100", "100", "100")]
    df = LiquiditySweepDetector().scan_closed_bars_batch(pd.DataFrame(), _arr(bars))
    assert df.empty
    assert df["had_reversal"].dtype == pd.BooleanDtype()


def test_sweep_batch_filters_active_pools() -> None:
    bars = [_bar(i, "100", "100", "100", "100") for i in range(5)]
    pools = pd.DataFrame(
        [
            {
                "symbol": "MNQ",
                "timeframe": "1m",
                "pool_type": "bsl",
                "direction": "bullish",
                "swing_idx": 0,
                "swing_ts_ns": int(_arr(bars)["ts_utc_ns"][0]),
                "price": 100.0,
                "state": "active",
                "state_history_json": json.dumps([("active", 0)]),
                "swept_ts_ns": None,
                "swept_by_bar_close": None,
            }
        ]
    )
    df = LiquiditySweepDetector().scan_closed_bars_batch(pools, _arr(bars))
    assert df.empty


def test_sweep_batch_classifies_reversal() -> None:
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "100"),
        _bar(2, "100", "105", "99.5", "104"),  # sweeps BSL at 102
        _bar(3, "104", "104", "100", "100"),  # closes back below 102 → reversal
    ]
    arrs = _arr(bars)
    pools = pd.DataFrame(
        [
            {
                "symbol": "MNQ",
                "timeframe": "1m",
                "pool_type": "bsl",
                "direction": "bullish",
                "swing_idx": 0,
                "swing_ts_ns": int(arrs["ts_utc_ns"][0]),
                "price": 102.0,
                "state": "swept",
                "state_history_json": json.dumps(
                    [("active", 0), ("swept", int(arrs["ts_utc_ns"][2]))]
                ),
                "swept_ts_ns": int(arrs["ts_utc_ns"][2]),
                "swept_by_bar_close": True,
            }
        ]
    )
    df = LiquiditySweepDetector().scan_closed_bars_batch(pools, arrs)
    assert len(df) == 1
    assert bool(df.iloc[0]["had_reversal"]) is True
    assert df["swept_ts_ns"].dtype == np.dtype("int64")
