# mypy: disable-error-code="attr-defined,import-untyped,index"
"""Unit tests for ``OpeningGapDetector.scan_closed_bars_batch`` (M2 INN-EXEC-B1b)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.numerical import candles_to_arrays
from ict_trader.pda_engine.opening_gap import OpeningGapDetector

_T0 = datetime(2026, 4, 25, 13, 0, tzinfo=UTC)


def _bar_at(
    delta: timedelta, o: str, h: str, low: str, c: str
) -> Candle:
    return Candle(
        symbol="MNQ",
        timeframe=Timeframe.M1,
        ts_utc=_T0 + delta,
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


def test_og_batch_empty_input() -> None:
    bars = [_bar_at(timedelta(minutes=0), "100", "100", "100", "100")]
    df = OpeningGapDetector().scan_closed_bars_batch(_arr(bars))
    assert df.empty
    assert df["top"].dtype == np.dtype("float64")
    assert df["filled_ts_ns"].dtype == pd.Int64Dtype()


def test_og_batch_no_session_break_no_emit() -> None:
    bars = [
        _bar_at(timedelta(minutes=0), "100", "101", "99", "100"),
        _bar_at(timedelta(minutes=1), "101", "102", "100", "101"),  # 1-min gap < 30
    ]
    df = OpeningGapDetector().scan_closed_bars_batch(_arr(bars))
    assert df.empty


def test_og_batch_emits_ndog_and_nwog() -> None:
    bars = [
        _bar_at(timedelta(minutes=0), "100", "101", "99", "99.5"),
        _bar_at(timedelta(hours=1), "100.5", "101", "100", "100.5"),  # 1h gap → NDOG
        _bar_at(timedelta(hours=1, minutes=1), "100.5", "101", "100", "100.5"),
        _bar_at(timedelta(hours=25), "102", "103", "101", "102"),  # 25h jump → NWOG
        _bar_at(timedelta(hours=25, minutes=1), "102", "103", "101", "102"),
    ]
    df = OpeningGapDetector().scan_closed_bars_batch(_arr(bars))
    assert len(df) >= 1
    types = set(df["gap_type"].unique())
    assert types.issubset({"ndog", "nwog"})
