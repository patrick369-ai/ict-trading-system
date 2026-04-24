"""IFVG unit tests — maps to design doc v3 §6.1 Group 4 (T21-T27)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.pda_engine import (
    FVGDetector,
    FVGState,
    IFVGDetector,
    IFVGState,
)
from ict_trader.pda_engine.models import FVG, IFVG

_T0 = datetime(2026, 4, 25, 13, 0, tzinfo=UTC)


def _bar(minute: int, o: str, h: str, low: str, c: str, v: str = "10") -> Candle:
    return Candle(
        symbol="MNQ",
        timeframe=Timeframe.M1,
        ts_utc=_T0 + timedelta(minutes=minute),
        open=Decimal(o),
        high=Decimal(h),
        low=Decimal(low),
        close=Decimal(c),
        volume=Decimal(v),
    )


def _series_inverting_bullish_fvg() -> list[Candle]:
    """Bullish FVG forms at bars[0..2], inverted at bar[3]."""
    return [
        _bar(0, "99.5", "101", "99", "100.5"),
        _bar(1, "100.5", "104.5", "100.5", "104"),  # mid
        _bar(2, "104", "105", "102", "104.5"),  # K[+1] → FVG [101, 102]
        _bar(3, "100.5", "101", "99", "99.5"),  # body close below bottom → INVERTED
    ]


def _series_inverting_bearish_fvg() -> list[Candle]:
    """Bearish FVG forms, inverted bar at the end."""
    return [
        _bar(0, "106", "106.5", "105", "105.5"),
        _bar(1, "105.5", "105.5", "101", "101.5"),
        _bar(2, "101.5", "104", "101", "103"),  # FVG [104, 105]
        _bar(3, "104.5", "106", "104", "105.5"),  # close 105.5 > top=105 → INVERTED
    ]


def _run(bars: list[Candle]) -> tuple[list[FVG], list[IFVG]]:
    fvgs = FVGDetector(tick_size=Decimal("0.25")).scan_closed_bars(bars)
    ifvgs: list[IFVG] = []
    for fvg in fvgs:
        if fvg.state == FVGState.INVERTED:
            ifvg = IFVGDetector().from_inverted_fvg(fvg, bars)
            if ifvg is not None:
                ifvgs.append(ifvg)
    return fvgs, ifvgs


# ---------------------------------------------------------------------------
# T21 / T22: formation
# ---------------------------------------------------------------------------


def test_t21_bullish_fvg_inverts_to_bearish_ifvg() -> None:
    fvgs, ifvgs = _run(_series_inverting_bullish_fvg())
    assert len(fvgs) == 1 and fvgs[0].state == FVGState.INVERTED
    assert len(ifvgs) == 1
    ifvg = ifvgs[0]
    assert ifvg.direction.value == "bearish"
    assert ifvg.parent_fvg_id == fvgs[0].id
    assert ifvg.top == Decimal("102")
    assert ifvg.bottom == Decimal("101")


def test_t22_bearish_fvg_inverts_to_bullish_ifvg() -> None:
    fvgs, ifvgs = _run(_series_inverting_bearish_fvg())
    assert len(fvgs) == 1 and fvgs[0].state == FVGState.INVERTED
    assert len(ifvgs) == 1
    ifvg = ifvgs[0]
    assert ifvg.direction.value == "bullish"


# ---------------------------------------------------------------------------
# T23-T27: IFVG state transitions
# ---------------------------------------------------------------------------


def test_t23_formed_to_active() -> None:
    """Bar after inversion does not re-enter zone → ACTIVE."""
    bars = [
        *_series_inverting_bullish_fvg(),
        # IFVG zone is [101, 102]. A bar entirely below that does not touch.
        _bar(4, "99.5", "100", "99", "99.8"),
    ]
    _, ifvgs = _run(bars)
    assert ifvgs[0].state == IFVGState.ACTIVE


def test_t24_active_to_tested() -> None:
    """After ACTIVE, a re-entry bar into [101, 102] → TESTED."""
    bars = [
        *_series_inverting_bullish_fvg(),
        _bar(4, "99.5", "100", "99", "99.8"),  # ACTIVE
        _bar(5, "99.8", "101.5", "99.5", "101"),  # touches [101, 102]
    ]
    _, ifvgs = _run(bars)
    assert ifvgs[0].state == IFVGState.TESTED


def test_t25_tested_to_validated() -> None:
    """TESTED → VALIDATED: exit in IFVG direction (bearish) with bar range >= zone size."""
    # IFVG is bearish with zone [101, 102], size = 1.
    bars = [
        *_series_inverting_bullish_fvg(),
        _bar(4, "99.5", "100", "99", "99.8"),  # ACTIVE
        _bar(5, "99.8", "101.5", "99.5", "101"),  # TESTED (touches zone)
        _bar(6, "101", "101.2", "99", "99.2"),  # exits below zone, range 2.2 >= 1 ✓
    ]
    _, ifvgs = _run(bars)
    assert ifvgs[0].state == IFVGState.VALIDATED


def test_t26_tested_to_failed() -> None:
    """TESTED → FAILED when body closes back through in parent direction (up for bearish IFVG)."""
    # Bearish IFVG with zone [101, 102]; FAILED when close > top.
    bars = [
        *_series_inverting_bullish_fvg(),
        _bar(4, "99.5", "100", "99", "99.8"),  # ACTIVE
        _bar(5, "99.8", "101.5", "99.5", "101"),  # TESTED
        _bar(6, "101", "103", "100.5", "102.5"),  # close 102.5 > top 102 → FAILED
    ]
    _, ifvgs = _run(bars)
    assert ifvgs[0].state == IFVGState.FAILED


def test_t27_wick_only_stays_tested() -> None:
    """Wick pokes above but body stays in zone → remains TESTED, not FAILED."""
    bars = [
        *_series_inverting_bullish_fvg(),
        _bar(4, "99.5", "100", "99", "99.8"),  # ACTIVE
        _bar(5, "99.8", "101.5", "99.5", "101"),  # TESTED
        _bar(6, "101", "102.5", "100.5", "101.5"),  # wick above top, body stays in zone
    ]
    _, ifvgs = _run(bars)
    # close=101.5 is not > top=102, so not FAILED
    # exits_in_direction requires close < bottom=101, close=101.5 is not
    # So stays TESTED.
    assert ifvgs[0].state == IFVGState.TESTED


# ---------------------------------------------------------------------------
# extra: terminal-state invariants
# ---------------------------------------------------------------------------


def test_ifvg_terminal_no_further_transitions() -> None:
    """Once VALIDATED / FAILED, subsequent bars do nothing."""
    bars = [
        *_series_inverting_bullish_fvg(),
        _bar(4, "99.5", "100", "99", "99.8"),
        _bar(5, "99.8", "101.5", "99.5", "101"),
        _bar(6, "101", "101.2", "99", "99.2"),  # VALIDATED
        _bar(7, "99.2", "101", "98", "100"),  # no effect
    ]
    _, ifvgs = _run(bars)
    assert ifvgs[0].state == IFVGState.VALIDATED
