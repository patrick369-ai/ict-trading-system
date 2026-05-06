# mypy: disable-error-code="attr-defined,import-untyped,index"
"""Unit tests for ``BreakerDetector.scan_closed_bars_batch`` (M2 INN-EXEC-B1b)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.numerical import candles_to_arrays
from ict_trader.pda_engine.breaker import BreakerDetector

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


def _ob_row(
    direction: str,
    top: float,
    bottom: float,
    *,
    state: str,
    state_history: list[tuple[str, int]],
    anchor_ts_ns: int = 60_000_000_000,
) -> dict[str, object]:
    return {
        "symbol": "MNQ",
        "timeframe": "1m",
        "direction": direction,
        "anchor_ts_ns": anchor_ts_ns,
        "anchor_open": (top + bottom) / 2,
        "anchor_close": (top + bottom) / 2,
        "top": top,
        "bottom": bottom,
        "displacement_bar_ts_ns": anchor_ts_ns + 60_000_000_000,
        "displacement_bar_close": top,
        "swing_idx": 0,
        "formation_type": "unclassified",
        "state": state,
        "state_history_json": json.dumps(state_history),
        "had_stop_hunt_through_ob": False,
    }


def test_breaker_batch_empty() -> None:
    df = BreakerDetector().scan_closed_bars_batch(
        pd.DataFrame(), _arr([_bar(0, "100", "100", "100", "100")])
    )
    assert df.empty
    assert df["formed_ts_ns"].dtype == np.dtype("int64")
    assert df["mss_confirmed"].dtype == pd.BooleanDtype()


def test_breaker_batch_no_broken_ob_no_emit() -> None:
    obs = pd.DataFrame(
        [
            _ob_row(
                "bullish",
                102,
                100,
                state="active",
                state_history=[("active", 60_000_000_000)],
            )
        ]
    )
    df = BreakerDetector().scan_closed_bars_batch(
        obs, _arr([_bar(0, "100", "100", "100", "100")])
    )
    assert df.empty


def test_breaker_batch_emits_flipped_from_broken_ob() -> None:
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "100"),
        _bar(2, "100", "101", "99", "100"),
    ]
    arrs = _arr(bars)
    ts_at_idx_2 = int(arrs["ts_utc_ns"][2])
    obs = pd.DataFrame(
        [
            _ob_row(
                "bullish",
                top=102.0,
                bottom=100.0,
                state="broken",
                state_history=[("active", int(arrs["ts_utc_ns"][0])), ("broken", ts_at_idx_2)],
            )
        ]
    )
    df = BreakerDetector().scan_closed_bars_batch(obs, arrs)
    assert len(df) == 1
    row = df.iloc[0]
    assert row["direction"] == "bearish"  # flipped from bullish parent
    assert row["top"] == 102.0
    assert row["bottom"] == 100.0
    assert row["formed_ts_ns"] == ts_at_idx_2
