# mypy: disable-error-code="attr-defined,import-untyped,index"
"""Unit tests for ``FVGDetector.scan_closed_bars_batch`` (M2 INN-EXEC-B1b).

Per ``docs/m2/pda_vectorization_contract.md`` §4.1 + §8.2 DoD: schema/dtype
verification, formation, state propagation, and empty/boundary inputs.
Streaming/batch equivalence is the responsibility of INN-EXEC-B1d and is
intentionally NOT asserted here.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.numerical import candles_to_arrays
from ict_trader.pda_engine.fvg import FVGDetector

_T0 = datetime(2026, 4, 25, 13, 0, tzinfo=UTC)


def _bar(
    minute: int,
    o: str,
    h: str,
    low: str,
    c: str,
    v: str = "10",
    tf: Timeframe = Timeframe.M1,
) -> Candle:
    return Candle(
        symbol="MNQ",
        timeframe=tf,
        ts_utc=_T0 + timedelta(minutes=minute),
        open=Decimal(o),
        high=Decimal(h),
        low=Decimal(low),
        close=Decimal(c),
        volume=Decimal(v),
    )


def _arr(bars: list[Candle], tick_size: float = 0.25) -> dict[str, object]:
    arr = candles_to_arrays(bars)
    arr["tick_size"] = tick_size
    arr["tick_size_dec"] = Decimal(str(tick_size))
    return arr


def _det(tick: str = "0.25") -> FVGDetector:
    return FVGDetector(tick_size=Decimal(tick))


# ---------------------------------------------------------------------------
# Formation
# ---------------------------------------------------------------------------


def test_batch_bullish_fvg_formation() -> None:
    bars = [
        _bar(0, "99.5", "101", "99", "100.5"),
        _bar(1, "100.5", "104.5", "100.5", "104"),
        _bar(2, "104", "105", "102", "104.5"),
    ]
    df = _det().scan_closed_bars_batch(_arr(bars))
    assert len(df) == 1
    row = df.iloc[0]
    assert row["direction"] == "bullish"
    assert row["top"] == 102.0
    assert row["bottom"] == 101.0
    assert row["state"] == "active"
    assert row["strength"] in {"weak", "quietly_strong", "exceptional"}


def test_batch_bearish_fvg_formation() -> None:
    bars = [
        _bar(0, "106", "106.5", "105", "105.5"),
        _bar(1, "105.5", "105.5", "101", "101.5"),
        _bar(2, "101.5", "104", "101", "103"),
    ]
    df = _det().scan_closed_bars_batch(_arr(bars))
    assert len(df) == 1
    row = df.iloc[0]
    assert row["direction"] == "bearish"
    assert row["top"] == 105.0
    assert row["bottom"] == 104.0


def test_batch_no_fvg_when_overlap() -> None:
    bars = [
        _bar(0, "100", "102", "99", "101"),
        _bar(1, "101", "103", "100", "102.5"),
        _bar(2, "102", "103", "101", "102"),
    ]
    df = _det().scan_closed_bars_batch(_arr(bars))
    assert len(df) == 0
    # Empty DataFrame still has locked schema.
    assert list(df.columns) == [
        "symbol",
        "timeframe",
        "direction",
        "left_ts_ns",
        "mid_ts_ns",
        "right_ts_ns",
        "top",
        "bottom",
        "state",
        "state_history_json",
        "strength",
        "has_displacement",
        "htf_aligned",
        "in_killzone",
    ]


def test_batch_empty_input_returns_empty_locked_schema() -> None:
    bars = [_bar(0, "100", "100", "100", "100"), _bar(1, "100", "100", "100", "100")]
    df = _det().scan_closed_bars_batch(_arr(bars))
    assert df.empty
    assert df["top"].dtype == np.dtype("float64")
    assert df["mid_ts_ns"].dtype == np.dtype("int64")
    assert df["has_displacement"].dtype == pd.BooleanDtype()


def test_batch_state_propagation_to_inverted() -> None:
    """Bullish FVG that gets body-closed-through must end in INVERTED."""
    bars = [
        _bar(0, "99.5", "101", "99", "100.5"),
        _bar(1, "100.5", "104.5", "100.5", "104"),
        _bar(2, "104", "105", "102", "104.5"),
        _bar(3, "104.5", "105", "100", "100.5"),  # body closes below FVG bottom (101)
    ]
    df = _det().scan_closed_bars_batch(_arr(bars))
    assert len(df) == 1
    row = df.iloc[0]
    assert row["state"] == "inverted"
    history = json.loads(row["state_history_json"])
    states = [h[0] for h in history]
    assert "active" in states
    assert states[-1] == "inverted"


def test_batch_session_break_exclusion() -> None:
    """A 5-minute gap between left and right of an M1 series must skip the FVG."""
    bars = [
        _bar(0, "99.5", "101", "99", "100.5"),
        _bar(60, "100.5", "104.5", "100.5", "104"),  # 60-min gap to bars[0]
        _bar(61, "104", "105", "102", "104.5"),
    ]
    df = _det().scan_closed_bars_batch(_arr(bars))
    assert len(df) == 0
