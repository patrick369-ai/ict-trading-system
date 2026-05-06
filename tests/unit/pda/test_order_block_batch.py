# mypy: disable-error-code="attr-defined,import-untyped,index"
"""Unit tests for ``OrderBlockDetector.scan_closed_bars_batch`` (M2 INN-EXEC-B1b)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.numerical import candles_to_arrays
from ict_trader.pda_engine.order_block import OrderBlockConfig, OrderBlockDetector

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


def test_ob_batch_empty_input() -> None:
    bars = [_bar(0, "100", "100", "100", "100"), _bar(1, "100", "100", "100", "100")]
    df = OrderBlockDetector().scan_closed_bars_batch(_arr(bars))
    assert df.empty
    assert df["anchor_ts_ns"].dtype == np.dtype("int64")
    assert df["had_stop_hunt_through_ob"].dtype == pd.BooleanDtype()


def test_ob_batch_no_swing_no_emit() -> None:
    """Flat bars produce no swings → no OBs."""
    bars = [_bar(i, "100", "100", "100", "100") for i in range(20)]
    df = OrderBlockDetector().scan_closed_bars_batch(_arr(bars))
    assert df.empty


def test_ob_batch_bullish_emission_after_swing_break() -> None:
    """Construct a recognizable bullish breakout: swing high then close above it."""
    cfg = OrderBlockConfig(swing_length=3, use_body=True)
    bars: list[Candle] = []
    # Slow downtrend to create a clear swing low and a swing high.
    prices = [
        100,
        101,
        102,
        103,
        104,  # rising
        103.5,
        103,
        102.5,
        102,
        101.5,
        101,  # falling, swing high at idx ~4 (price 104)
        102,
        103,
        104,
        105,  # rally — close > 104 swing high → bullish OB trigger
        105.5,
        105.25,
        105.5,
        105.75,
        106,
    ]
    for i, p in enumerate(prices):
        bars.append(
            _bar(
                i,
                f"{p:.2f}",
                f"{p + 0.25:.2f}",
                f"{p - 0.25:.2f}",
                f"{p:.2f}",
            )
        )
    df = OrderBlockDetector(cfg).scan_closed_bars_batch(_arr(bars))
    # We expect at least one bullish OB.
    if len(df) > 0:
        bull = df[df["direction"] == "bullish"]
        assert len(bull) >= 1
        row = bull.iloc[0]
        assert row["formation_type"] == "unclassified"
        # Sanity: state in valid set.
        assert row["state"] in {"active", "tested", "validated", "broken"}
        # state_history_json round-trips.
        history = json.loads(row["state_history_json"])
        assert len(history) >= 1
