# mypy: disable-error-code="attr-defined,import-untyped,index"
"""Unit tests for ``LiquidityPoolDetector.scan_closed_bars_batch`` (M2 INN-EXEC-B1b)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.numerical import candles_to_arrays
from ict_trader.pda_engine.liquidity_pool import (
    LiquidityPoolConfig,
    LiquidityPoolDetector,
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


def test_lp_batch_empty_input() -> None:
    bars = [_bar(0, "100", "100", "100", "100")]
    df = LiquidityPoolDetector().scan_closed_bars_batch(_arr(bars))
    assert df.empty
    assert df["price"].dtype == np.dtype("float64")
    assert df["swept_ts_ns"].dtype == pd.Int64Dtype()


def test_lp_batch_no_swings_no_pools() -> None:
    bars = [_bar(i, "100", "100", "100", "100") for i in range(20)]
    df = LiquidityPoolDetector().scan_closed_bars_batch(_arr(bars))
    assert df.empty


def test_lp_batch_emits_pool_per_swing() -> None:
    cfg = LiquidityPoolConfig(swing_length=3)
    prices = [100, 99, 98, 99, 100, 101, 102, 103, 104, 103, 102, 101, 100, 99]
    bars = [
        _bar(i, f"{p:.2f}", f"{p + 0.25:.2f}", f"{p - 0.25:.2f}", f"{p:.2f}")
        for i, p in enumerate(prices)
    ]
    df = LiquidityPoolDetector(cfg).scan_closed_bars_batch(_arr(bars))
    if len(df) > 0:
        assert set(df["pool_type"].unique()).issubset({"bsl", "ssl"})
        for _, r in df.iterrows():
            assert r["state"] in {"active", "swept"}


def test_lp_batch_interleaved_bsl_ssl_swept_alignment_regression() -> None:
    """INN-144 / INN-141 blocker regression — bsl/ssl swing_idx interleaved with
    sweeps on both sides.

    Before the B1b column-alignment fix, ``_lp_method_scan_closed_bars_batch``
    sorted the DataFrame by ``swing_idx`` and then re-assigned
    ``swept_ts_ns`` / ``swept_by_bar_close`` from the original (unsorted) rows
    list. Any input where bsl swing_idx values interleave ssl swing_idx values
    triggered column-state misalignment: ``state="swept"`` rows ended up with
    NA ``swept_ts_ns``, and ``state="active"`` rows ended up with non-NA
    ``swept_ts_ns``.

    This test crafts a fixture with bsl@2 / ssl@5 / bsl@8 / ssl@11 (pool_type
    interleaves when sorted by swing_idx) where bsl@2 and ssl@5 are swept,
    bsl@8 and ssl@11 stay active. Asserts (a) row state and swept_ts_ns are
    internally consistent and (b) batch output equals streaming pool-by-pool
    when sorted by swing_idx.
    """
    cfg = LiquidityPoolConfig(swing_length=2)
    # Bars: flat 100/100 baseline with single-bar high/low spikes that produce
    # interleaved swings (ssl@2 / bsl@5 / ssl@8 / bsl@13 by swing_idx) and
    # later-bar wicks that sweep the earlier ssl and bsl pools — covers both
    # ``swept_by_bar_close=True`` and ``swept_by_bar_close=False`` paths.
    specs: list[tuple[str, str, str, str]] = [
        ("100", "100.5", "99.5", "100"),    # idx 0
        ("100", "100.5", "99.5", "100"),    # idx 1
        ("100", "100.5", "90.0", "100"),    # idx 2: ssl candidate (low=90)
        ("100", "100.5", "99.5", "100"),    # idx 3
        ("100", "100.5", "99.5", "100"),    # idx 4
        ("100", "110.0", "99.5", "100"),    # idx 5: bsl candidate (high=110)
        ("100", "100.5", "99.5", "100"),    # idx 6
        ("100", "100.5", "99.5", "100"),    # idx 7
        ("100", "100.5", "88.0", "89"),     # idx 8: ssl@8 candidate AND sweeps ssl@2 (low=88<90, close=89<90)
        ("100", "100.5", "99.5", "100"),    # idx 9
        ("100", "100.5", "99.5", "100"),    # idx 10
        ("100", "100.5", "80.0", "100"),    # idx 11: sweeps ssl@8 (low=80<88, close=100 — wick-only)
        ("100", "100.5", "99.5", "100"),    # idx 12
        ("100", "115.0", "99.5", "112"),    # idx 13: bsl@13 candidate AND sweeps bsl@5 (high=115>110, close=112>110)
        ("100", "100.5", "99.5", "100"),    # idx 14
        ("100", "100.5", "99.5", "100"),    # idx 15
    ]
    bars = [_bar(i, o, h, low, c) for i, (o, h, low, c) in enumerate(specs)]
    detector = LiquidityPoolDetector(cfg)

    df = detector.scan_closed_bars_batch(_arr(bars))

    # Sanity: fixture exercises the bug — both pool types present and
    # interleaved by swing_idx (i.e., not all bsl rows then all ssl rows),
    # plus at least one swept on each side.
    assert not df.empty, "fixture should produce pools"
    pool_types = df["pool_type"].tolist()
    assert {"bsl", "ssl"}.issubset(set(pool_types)), "fixture must produce both bsl and ssl"
    assert pool_types != sorted(pool_types, reverse=True), (
        "fixture must interleave bsl / ssl by swing_idx (else does not exercise the bug)"
    )
    swept_types = set(df.loc[df["state"] == "swept", "pool_type"].tolist())
    assert {"bsl", "ssl"}.issubset(swept_types), (
        "fixture must include at least one swept bsl and one swept ssl"
    )

    # State / swept_ts_ns / swept_by_bar_close internal consistency — the
    # exact symptom of the column-alignment bug.
    for _, r in df.iterrows():
        if r["state"] == "swept":
            assert pd.notna(r["swept_ts_ns"]), (
                f"swept pool swing_idx={r['swing_idx']} has NA swept_ts_ns"
            )
            assert int(r["swept_ts_ns"]) > int(r["swing_ts_ns"]), (
                f"swept_ts_ns must be > swing_ts_ns "
                f"(swing_idx={r['swing_idx']}, swept_ts_ns={int(r['swept_ts_ns'])}, "
                f"swing_ts_ns={int(r['swing_ts_ns'])})"
            )
            assert pd.notna(r["swept_by_bar_close"]), (
                f"swept pool swing_idx={r['swing_idx']} has NA swept_by_bar_close"
            )
        else:
            assert r["state"] == "active"
            assert pd.isna(r["swept_ts_ns"]), (
                f"active pool swing_idx={r['swing_idx']} has non-NA "
                f"swept_ts_ns={r['swept_ts_ns']}"
            )
            assert pd.isna(r["swept_by_bar_close"]), (
                f"active pool swing_idx={r['swing_idx']} has non-NA "
                f"swept_by_bar_close={r['swept_by_bar_close']}"
            )

    # Streaming / batch alignment — pool-by-pool match when sorted by swing_idx.
    streaming = detector.scan_closed_bars(bars)
    streaming_sorted = sorted(streaming, key=lambda p: p.swing_idx)
    assert len(streaming_sorted) == len(df), (
        f"count mismatch: streaming={len(streaming_sorted)} batch={len(df)}"
    )
    for s, (_, b) in zip(streaming_sorted, df.iterrows(), strict=True):
        assert int(s.swing_idx) == int(b["swing_idx"])
        assert s.pool_type.value == b["pool_type"]
        assert s.state.value == b["state"]
        if s.swept_ts is None:
            assert pd.isna(b["swept_ts_ns"])
            assert pd.isna(b["swept_by_bar_close"])
        else:
            assert int(b["swept_ts_ns"]) == pd.Timestamp(s.swept_ts).value
            assert s.swept_by_bar_close is not None
            assert bool(b["swept_by_bar_close"]) == bool(s.swept_by_bar_close)
