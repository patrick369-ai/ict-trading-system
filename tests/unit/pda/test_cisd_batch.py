# mypy: disable-error-code="attr-defined,import-untyped,index"
"""Unit tests for ``CISDDetector.scan_closed_bars_batch`` (M2 INN-EXEC-B1b)."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from ict_trader.pda_engine.cisd import CISDDetector


def _ifvg_row(
    direction: str,
    top: float,
    bottom: float,
    formed_ts_ns: int,
) -> dict[str, object]:
    return {
        "symbol": "MNQ",
        "timeframe": "1m",
        "direction": direction,
        "parent_left_ts_ns": 0,
        "parent_mid_ts_ns": 60_000_000_000,
        "parent_right_ts_ns": 120_000_000_000,
        "top": top,
        "bottom": bottom,
        "formed_ts_ns": formed_ts_ns,
        "state": "tested",
        "state_history_json": json.dumps([("formed", formed_ts_ns)]),
        "had_displacement_on_invert": None,
        "had_stop_hunt_before": None,
        "htf_aligned": None,
        "in_killzone": None,
    }


def test_cisd_batch_empty_input_locked_schema() -> None:
    df = CISDDetector().scan_closed_bars_batch(pd.DataFrame())
    assert df.empty
    assert df["sensitive_price"].dtype == np.dtype("float64")


def test_cisd_batch_bullish_uses_bottom_as_sensitive() -> None:
    ifvgs = pd.DataFrame([_ifvg_row("bullish", 105.0, 100.0, 180_000_000_000)])
    df = CISDDetector().scan_closed_bars_batch(ifvgs)
    assert len(df) == 1
    row = df.iloc[0]
    assert row["direction"] == "bullish"
    assert row["sensitive_price"] == 100.0
    assert row["state"] == "active"


def test_cisd_batch_bearish_uses_top_as_sensitive() -> None:
    ifvgs = pd.DataFrame([_ifvg_row("bearish", 105.0, 100.0, 180_000_000_000)])
    df = CISDDetector().scan_closed_bars_batch(ifvgs)
    assert len(df) == 1
    row = df.iloc[0]
    assert row["direction"] == "bearish"
    assert row["sensitive_price"] == 105.0
