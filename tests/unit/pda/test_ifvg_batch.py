# mypy: disable-error-code="attr-defined,import-untyped,index"
"""Unit tests for ``IFVGDetector.scan_closed_bars_batch`` (M2 INN-EXEC-B1b)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.numerical import candles_to_arrays
from ict_trader.pda_engine.fvg import FVGDetector
from ict_trader.pda_engine.ifvg import IFVGDetector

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
    arr["tick_size_dec"] = Decimal("0.25")
    return arr


def test_ifvg_batch_no_inverted_returns_empty() -> None:
    bars = [
        _bar(0, "99.5", "101", "99", "100.5"),
        _bar(1, "100.5", "104.5", "100.5", "104"),
        _bar(2, "104", "105", "102", "104.5"),
    ]
    fvg_df = FVGDetector(tick_size=Decimal("0.25")).scan_closed_bars_batch(_arr(bars))
    df = IFVGDetector().scan_closed_bars_batch(fvg_df, _arr(bars))
    assert df.empty
    assert "state" in df.columns
    assert df["formed_ts_ns"].dtype == np.dtype("int64")


def test_ifvg_batch_empty_input_returns_empty_locked_schema() -> None:
    empty = pd.DataFrame()
    arrs = _arr(
        [_bar(0, "100", "100", "100", "100"), _bar(1, "100", "100", "100", "100")]
    )
    df = IFVGDetector().scan_closed_bars_batch(empty, arrs)
    assert df.empty
    assert df["had_displacement_on_invert"].dtype == pd.BooleanDtype()


def test_ifvg_batch_derives_from_inverted_parent() -> None:
    """Bullish FVG that body-closes-through emits a bearish IFVG."""
    bars = [
        _bar(0, "99.5", "101", "99", "100.5"),
        _bar(1, "100.5", "104.5", "100.5", "104"),
        _bar(2, "104", "105", "102", "104.5"),
        _bar(3, "104.5", "105", "100", "100.5"),  # close below FVG bottom → INVERTED
        _bar(4, "100.5", "101", "99", "99.5"),  # bar after inversion (no zone touch)
    ]
    arrs = _arr(bars)
    fvg_df = FVGDetector(tick_size=Decimal("0.25")).scan_closed_bars_batch(arrs)
    assert (fvg_df["state"] == "inverted").any()

    df = IFVGDetector().scan_closed_bars_batch(fvg_df, arrs)
    assert len(df) == 1
    row = df.iloc[0]
    assert row["direction"] == "bearish"  # parent was bullish, IFVG flips
    assert row["top"] == 102.0
    assert row["bottom"] == 101.0
    history = json.loads(row["state_history_json"])
    states = [s for s, _ in history]
    assert states[0] == "formed"
    # Subsequent bar(s) should advance state.
    assert row["state"] in {"formed", "active", "tested", "validated", "failed"}
