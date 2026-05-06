# mypy: disable-error-code="attr-defined,import-untyped,index"
"""Unit tests for ``BPRDetector.scan_closed_bars_batch`` (M2 INN-EXEC-B1b)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.numerical import candles_to_arrays
from ict_trader.pda_engine.bpr import BPRDetector

_T0 = datetime(2026, 4, 25, 13, 0, tzinfo=UTC)


def _arr(bars: list[Candle]) -> dict[str, object]:
    arr = candles_to_arrays(bars)
    arr["tick_size"] = 0.25
    return arr


def _flat_bars(n: int) -> list[Candle]:
    return [
        Candle(
            symbol="MNQ",
            timeframe=Timeframe.M1,
            ts_utc=_T0 + timedelta(minutes=i),
            open=Decimal("100"),
            high=Decimal("100"),
            low=Decimal("100"),
            close=Decimal("100"),
            volume=Decimal("1"),
        )
        for i in range(n)
    ]


def _fvg_row(
    direction: str,
    top: float,
    bottom: float,
    *,
    left_ts_ns: int = 0,
    mid_ts_ns: int = 60_000_000_000,
    right_ts_ns: int = 120_000_000_000,
    state: str = "active",
) -> dict[str, object]:
    return {
        "symbol": "MNQ",
        "timeframe": "1m",
        "direction": direction,
        "left_ts_ns": left_ts_ns,
        "mid_ts_ns": mid_ts_ns,
        "right_ts_ns": right_ts_ns,
        "top": top,
        "bottom": bottom,
        "state": state,
        "state_history_json": json.dumps([(state, right_ts_ns)]),
        "strength": "weak",
        "has_displacement": None,
        "htf_aligned": None,
        "in_killzone": None,
    }


def test_bpr_batch_no_overlap_yields_empty() -> None:
    fvgs = pd.DataFrame(
        [_fvg_row("bullish", 105, 100), _fvg_row("bearish", 99, 95)]
    )
    df = BPRDetector().scan_closed_bars_batch(fvgs, _arr(_flat_bars(3)))
    assert df.empty
    assert df["formed_ts_ns"].dtype == np.dtype("int64")


def test_bpr_batch_emits_overlap_pair_active() -> None:
    fvgs = pd.DataFrame(
        [
            _fvg_row("bullish", 105, 100),
            _fvg_row("bearish", 103, 98, right_ts_ns=180_000_000_000),
        ]
    )
    # Bars that do not overlap [100, 103] so state stays ACTIVE.
    bars = [
        Candle(
            symbol="MNQ",
            timeframe=Timeframe.M1,
            ts_utc=_T0 + timedelta(minutes=i + 5),
            open=Decimal("110"),
            high=Decimal("110.5"),
            low=Decimal("109.5"),
            close=Decimal("110"),
            volume=Decimal("1"),
        )
        for i in range(3)
    ]
    df = BPRDetector().scan_closed_bars_batch(fvgs, _arr(bars))
    assert len(df) == 1
    row = df.iloc[0]
    assert row["top"] == 103.0
    assert row["bottom"] == 100.0
    assert row["state"] == "active"
    assert row["formed_ts_ns"] == 180_000_000_000


def test_bpr_batch_state_transitions_to_tested() -> None:
    """A bar after formed_ts whose range overlaps the BPR zone → TESTED."""
    fvgs = pd.DataFrame(
        [
            _fvg_row("bullish", 105, 100),
            _fvg_row("bearish", 103, 98, right_ts_ns=120_000_000_000),
        ]
    )
    bars = [
        Candle(
            symbol="MNQ",
            timeframe=Timeframe.M1,
            ts_utc=_T0 + timedelta(minutes=i),
            open=Decimal("110"),
            high=Decimal("110"),
            low=Decimal("110"),
            close=Decimal("110"),
            volume=Decimal("1"),
        )
        for i in range(3)
    ]
    bars.append(
        Candle(
            symbol="MNQ",
            timeframe=Timeframe.M1,
            ts_utc=_T0 + timedelta(minutes=3),
            open=Decimal("110"),
            high=Decimal("110"),
            low=Decimal("100.5"),  # wick into the BPR zone [100, 103]
            close=Decimal("105"),
            volume=Decimal("1"),
        )
    )
    df = BPRDetector().scan_closed_bars_batch(fvgs, _arr(bars))
    assert len(df) == 1
    row = df.iloc[0]
    assert row["state"] == "tested"
    assert pd.notna(row["tested_ts_ns"])


def test_bpr_batch_empty_inputs_return_locked_empty() -> None:
    df = BPRDetector().scan_closed_bars_batch(pd.DataFrame(), _arr(_flat_bars(2)))
    assert df.empty
    assert df["test_body_inside"].dtype == pd.BooleanDtype()
