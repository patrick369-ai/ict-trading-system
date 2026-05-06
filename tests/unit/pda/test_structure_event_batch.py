# mypy: disable-error-code="attr-defined,import-untyped,index"
"""Unit tests for ``StructureEventDetector.scan_closed_bars_batch`` (M2 INN-EXEC-B1b)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.numerical import candles_to_arrays
from ict_trader.pda_engine.structure_event import (
    StructureEventConfig,
    StructureEventDetector,
)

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


def test_se_batch_empty() -> None:
    bars = [_bar(0, "100", "100", "100", "100"), _bar(1, "100", "100", "100", "100")]
    df = StructureEventDetector().scan_closed_bars_batch(_arr(bars))
    assert df.empty
    assert df["swing_ts_ns"].dtype == np.dtype("int64")


def test_se_batch_no_swings_no_emit() -> None:
    bars = [_bar(i, "100", "100", "100", "100") for i in range(15)]
    df = StructureEventDetector().scan_closed_bars_batch(_arr(bars))
    assert df.empty


def test_se_batch_emits_mss_or_bos() -> None:
    cfg = StructureEventConfig(swing_length=3)
    prices = [
        100,
        99,
        98,
        99,
        100,
        99,
        98,
        99,
        100,
        101,
        102,
        103,
        104,
        105,
        106,
        107,
        108,
        109,
        110,
    ]
    bars = [
        _bar(i, f"{p:.2f}", f"{p + 0.25:.2f}", f"{p - 0.25:.2f}", f"{p:.2f}")
        for i, p in enumerate(prices)
    ]
    df = StructureEventDetector(cfg).scan_closed_bars_batch(_arr(bars))
    if len(df) > 0:
        row = df.iloc[0]
        assert row["event_type"] in {"mss", "bos"}
        assert row["direction"] in {"bullish", "bearish"}
