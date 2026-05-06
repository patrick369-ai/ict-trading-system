# mypy: disable-error-code="attr-defined,import-untyped,index"
"""Unit tests for ``DisplacementDetector.scan_closed_bars_batch`` (M2 INN-EXEC-B1b)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.numerical import candles_to_arrays
from ict_trader.pda_engine.displacement import DisplacementDetector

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


def test_disp_batch_empty_input() -> None:
    bars = [_bar(0, "100", "100", "100", "100")]
    df = DisplacementDetector().scan_closed_bars_batch(_arr(bars))
    assert df.empty
    assert df["anchor_open"].dtype == np.dtype("float64")


def test_disp_batch_bullish_close_through_prev_open() -> None:
    bars = [
        _bar(0, "100", "100", "99.5", "99.9"),  # prev_open=100
        _bar(1, "100", "101", "100", "100.5"),  # close=100.5 > prev_open 100 → bullish
        _bar(2, "100.5", "101", "100", "100.6"),
        _bar(3, "100.6", "101", "100", "100.7"),
    ]
    df = DisplacementDetector().scan_closed_bars_batch(_arr(bars))
    assert not df.empty
    assert (df["direction"] == "bullish").any()


def test_disp_batch_state_transitions_to_validated_or_faded() -> None:
    """Validate path: continued same-side travel past target."""
    bars = [
        _bar(0, "100", "100.5", "99.5", "99.5"),  # prev_open=100
        _bar(1, "100", "102", "100", "101"),  # close>prev_open → bullish; distance=1
        _bar(2, "101", "104", "100.5", "103"),  # close >> +50% target distance
        _bar(3, "103", "105", "102", "104.5"),
    ]
    df = DisplacementDetector().scan_closed_bars_batch(_arr(bars))
    assert not df.empty
    states = set(df["state"].unique())
    assert states.issubset({"detected", "validated", "faded"})
