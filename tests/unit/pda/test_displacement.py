"""Displacement unit tests — mapped to docs/design/displacement.md v1 §4 edges.

Per Decision #23 + conflicts #022 lock — judgement is purely geometric
``bar.close`` crosses ``anchor.open``. No ATR thresholds, no body ratios.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.pda_engine import (
    Displacement,
    DisplacementConfig,
    DisplacementDetector,
    DisplacementState,
    FVGDirection,
    IllegalDisplacementTransitionError,
    PDAInputError,
)
from ict_trader.pda_engine._geometry import crosses_candle_open
from ict_trader.pda_engine.displacement import AnchorResolver

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_T0 = datetime(2026, 4, 26, 13, 0, tzinfo=UTC)


def _bar(
    minute: int,
    o: str,
    h: str,
    low: str,
    c: str,
    v: str = "10",
    tf: Timeframe = Timeframe.M1,
    symbol: str = "MNQ",
) -> Candle:
    return Candle(
        symbol=symbol,
        timeframe=tf,
        ts_utc=_T0 + timedelta(minutes=minute),
        open=Decimal(o),
        high=Decimal(h),
        low=Decimal(low),
        close=Decimal(c),
        volume=Decimal(v),
    )


def _anchor_at(idx: int) -> AnchorResolver:
    """Return an anchor_resolver that pins anchor to a fixed bar index."""

    def resolver(bars: list[Candle], _candidate_idx: int) -> tuple[datetime, Decimal] | None:
        if idx >= len(bars):
            return None
        return bars[idx].ts_utc, bars[idx].open

    return resolver


# ---------------------------------------------------------------------------
# _geometry.crosses_candle_open (2 tests)
# ---------------------------------------------------------------------------


def test_geometry_bullish_close_above_anchor_open() -> None:
    bar = _bar(0, "100", "105", "99", "104")
    assert crosses_candle_open(bar, Decimal("103"), FVGDirection.BULLISH) is True
    assert crosses_candle_open(bar, Decimal("104"), FVGDirection.BULLISH) is False
    assert crosses_candle_open(bar, Decimal("105"), FVGDirection.BULLISH) is False


def test_geometry_bearish_close_below_anchor_open() -> None:
    bar = _bar(0, "100", "101", "94", "95")
    assert crosses_candle_open(bar, Decimal("96"), FVGDirection.BEARISH) is True
    assert crosses_candle_open(bar, Decimal("95"), FVGDirection.BEARISH) is False
    assert crosses_candle_open(bar, Decimal("94"), FVGDirection.BEARISH) is False


# ---------------------------------------------------------------------------
# find_after — primary OB / MSS / CISD interface (8 tests)
# ---------------------------------------------------------------------------


def test_find_after_bullish_close_through_anchor() -> None:
    """Bar 1 anchor open = 100. Bar 2 close = 105 > 100 → DETECTED."""
    bars = [
        _bar(0, "100", "101", "99", "100.5"),
        _bar(1, "100.5", "101", "99", "100"),  # anchor: open = 100.5
        _bar(2, "100", "106", "99", "105"),  # close 105 > 100.5 ✓
        _bar(3, "105", "108", "104", "107"),  # follow-through
        _bar(4, "107", "109", "106", "108"),
    ]
    det = DisplacementDetector()
    disp = det.find_after(
        bars,
        bars[2].ts_utc,
        _anchor_at(1),
        FVGDirection.BULLISH,
    )
    assert disp is not None
    assert disp.direction == FVGDirection.BULLISH
    assert disp.anchor_open == Decimal("100.5")
    assert disp.displacement_bar_close == Decimal("105")
    assert disp.state in {DisplacementState.DETECTED, DisplacementState.VALIDATED}


def test_find_after_bearish_close_below_anchor() -> None:
    bars = [
        _bar(0, "100", "101", "99", "100.5"),
        _bar(1, "100.5", "101", "99", "100"),  # anchor: open = 100.5
        _bar(2, "100", "101", "94", "95"),  # close 95 < 100.5 ✓
        _bar(3, "95", "96", "92", "93"),  # follow-through
    ]
    det = DisplacementDetector()
    disp = det.find_after(
        bars,
        bars[2].ts_utc,
        _anchor_at(1),
        FVGDirection.BEARISH,
    )
    assert disp is not None
    assert disp.direction == FVGDirection.BEARISH
    assert disp.displacement_bar_close == Decimal("95")


def test_find_after_returns_none_when_no_close_through() -> None:
    """All future bars stay below anchor — no displacement."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "99.5"),  # anchor 100
        _bar(2, "99.5", "100", "98", "99"),
        _bar(3, "99", "100.5", "98.5", "100"),  # close 100 = anchor, not strict >
        _bar(4, "100", "100.5", "99", "100"),
    ]
    det = DisplacementDetector()
    disp = det.find_after(
        bars,
        bars[2].ts_utc,
        _anchor_at(1),
        FVGDirection.BULLISH,
    )
    assert disp is None


def test_find_after_strict_greater_than_excludes_equality() -> None:
    bars = [
        _bar(0, "100", "100", "100", "100"),
        _bar(1, "100", "101", "99", "100"),  # anchor open = 100
        _bar(2, "100", "100", "100", "100"),  # close == anchor, not >
    ]
    det = DisplacementDetector()
    disp = det.find_after(
        bars,
        bars[2].ts_utc,
        _anchor_at(1),
        FVGDirection.BULLISH,
    )
    assert disp is None


def test_find_after_anchor_resolver_returns_none_skips_bar() -> None:
    bars = [_bar(i, "100", "101", "99", str(100 + i)) for i in range(5)]

    def resolver(bars: list[Candle], idx: int) -> tuple[datetime, Decimal] | None:
        # Only resolve at index 4 — earlier candidates are skipped.
        if idx == 4:
            return bars[0].ts_utc, bars[0].open
        return None

    det = DisplacementDetector()
    disp = det.find_after(bars, bars[1].ts_utc, resolver, FVGDirection.BULLISH)
    assert disp is not None
    assert disp.anchor_ts == bars[0].ts_utc
    assert disp.displacement_bar_ts == bars[4].ts_utc


def test_find_after_max_lookahead_caps_search() -> None:
    """Even if displacement happens later, max_lookahead cuts search."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "100"),  # anchor = 100
        _bar(2, "100", "101", "99", "99.5"),  # no
        _bar(3, "99.5", "100", "99", "99.7"),  # no
        _bar(4, "99.7", "108", "99", "107"),  # would match
    ]
    det = DisplacementDetector()
    disp = det.find_after(
        bars,
        bars[2].ts_utc,
        _anchor_at(1),
        FVGDirection.BULLISH,
        max_lookahead=2,  # only checks bars[2], bars[3]
    )
    assert disp is None


def test_find_after_empty_bars_returns_none() -> None:
    det = DisplacementDetector()
    assert det.find_after([], _T0, _anchor_at(0), FVGDirection.BULLISH) is None


def test_find_after_start_ts_past_window_returns_none() -> None:
    bars = [_bar(i, "100", "101", "99", "100") for i in range(3)]
    det = DisplacementDetector()
    far_future = _T0 + timedelta(days=10)
    assert det.find_after(bars, far_future, _anchor_at(0), FVGDirection.BULLISH) is None


# ---------------------------------------------------------------------------
# State machine — VALIDATED / FADED / DETECTED-trailing (4 tests)
# ---------------------------------------------------------------------------


def test_state_validated_when_continuation_holds() -> None:
    """Bullish displacement followed by 50%+ continuation → VALIDATED."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "100"),  # anchor 100
        _bar(2, "100", "106", "99", "105"),  # +5 displacement
        _bar(3, "105", "110", "104", "108"),  # +3 more — past 50% target (5*1.5=7.5)
        _bar(4, "108", "112", "107", "111"),
    ]
    det = DisplacementDetector(
        DisplacementConfig(
            validation_lookahead=3,
            validation_min_continuation_pct=Decimal("0.5"),
        )
    )
    disp = det.find_after(bars, bars[2].ts_utc, _anchor_at(1), FVGDirection.BULLISH)
    assert disp is not None
    assert disp.state == DisplacementState.VALIDATED


def test_state_faded_when_price_returns_past_anchor() -> None:
    """Bullish displacement followed by reverse close-through → FADED."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "100"),  # anchor 100
        _bar(2, "100", "106", "99", "105"),  # +5 disp
        _bar(3, "105", "105", "98", "99"),  # close 99 < 100 → reverse
    ]
    det = DisplacementDetector()
    disp = det.find_after(bars, bars[2].ts_utc, _anchor_at(1), FVGDirection.BULLISH)
    assert disp is not None
    assert disp.state == DisplacementState.FADED


def test_state_stays_detected_when_window_exhausted() -> None:
    """Data window cut short, no validation/fade resolution yet."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "100"),  # anchor 100
        _bar(2, "100", "106", "99", "105"),  # disp at last bar
    ]
    det = DisplacementDetector()
    disp = det.find_after(bars, bars[2].ts_utc, _anchor_at(1), FVGDirection.BULLISH)
    assert disp is not None
    assert disp.state == DisplacementState.DETECTED


def test_state_machine_rejects_illegal_transition() -> None:
    """VALIDATED is terminal — cannot go back to DETECTED."""
    disp = Displacement(
        symbol="MNQ",
        timeframe=Timeframe.M1,
        direction=FVGDirection.BULLISH,
        anchor_ts=_T0,
        anchor_open=Decimal("100"),
        displacement_bar_ts=_T0 + timedelta(minutes=2),
        displacement_bar_close=Decimal("105"),
        state=DisplacementState.VALIDATED,
        state_history=[(DisplacementState.VALIDATED, _T0)],
    )
    with pytest.raises(IllegalDisplacementTransitionError):
        disp.transition(DisplacementState.FADED, _T0 + timedelta(minutes=3))


# ---------------------------------------------------------------------------
# scan() — anchor-agnostic raw stream (2 tests)
# ---------------------------------------------------------------------------


def test_scan_emits_candidates_on_each_close_through() -> None:
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "105", "99", "104"),  # close 104 > prev open 100 → bull
        _bar(2, "104", "105", "98", "99"),  # close 99 < prev open 104 → bear
    ]
    det = DisplacementDetector()
    candidates = det.scan(bars)
    assert len(candidates) == 2
    assert candidates[0].direction == FVGDirection.BULLISH
    assert candidates[1].direction == FVGDirection.BEARISH


def test_scan_skips_when_close_equals_prev_open() -> None:
    """close == prev_open is not a crossing — strict inequality."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "101", "99", "100"),  # close 100 = prev open 100
    ]
    det = DisplacementDetector()
    assert det.scan(bars) == []


# ---------------------------------------------------------------------------
# find_validated() — Phase 6 Entry Model query (2 tests)
# ---------------------------------------------------------------------------


def test_find_validated_returns_only_validated() -> None:
    """Strong continuation → validated; faded → excluded."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "106", "99", "105"),  # bull disp
        _bar(2, "105", "112", "104", "111"),  # continuation +6 of init +5 → validated
        _bar(3, "111", "113", "110", "112"),
    ]
    det = DisplacementDetector(
        DisplacementConfig(
            validation_lookahead=3,
            validation_min_continuation_pct=Decimal("0.5"),
        )
    )
    out = det.find_validated(bars, window=timedelta(hours=1))
    assert len(out) >= 1
    assert all(d.state == DisplacementState.VALIDATED for d in out)


def test_find_validated_window_filter() -> None:
    """Window restricts which displacements count by displacement_bar ts."""
    bars = [
        _bar(0, "100", "101", "99", "100"),
        _bar(1, "100", "106", "99", "105"),  # bull disp at minute 1
        _bar(2, "105", "112", "104", "111"),
        _bar(60, "111", "113", "110", "112"),  # gap to minute 60
        _bar(61, "112", "118", "111", "117"),  # bull disp at minute 61
        _bar(62, "117", "125", "116", "124"),
    ]
    # Force single timeframe by using same tf — minute deltas don't validate gaps.
    det = DisplacementDetector()
    # Window 5 minutes ending at last bar — only minute 61's disp qualifies.
    out = det.find_validated(bars, window=timedelta(minutes=5))
    for d in out:
        assert d.displacement_bar_ts >= bars[-1].ts_utc - timedelta(minutes=5)


# ---------------------------------------------------------------------------
# Input invariants (1 test)
# ---------------------------------------------------------------------------


def test_mixed_symbols_raises_pda_input_error() -> None:
    bars = [
        _bar(0, "100", "101", "99", "100", symbol="MNQ"),
        _bar(1, "100", "101", "99", "100", symbol="ES"),
    ]
    det = DisplacementDetector()
    with pytest.raises(PDAInputError):
        det.find_after(bars, bars[0].ts_utc, _anchor_at(0), FVGDirection.BULLISH)
