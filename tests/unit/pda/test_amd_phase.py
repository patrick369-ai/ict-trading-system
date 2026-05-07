"""AMDPhase / AMDPhaseDetector unit tests — M2 / INN-188.

Per knowledge/concepts/narrative/power_of_3_amd.yaml v1.0 (CLASSIC_AMD
variant detector projection of POWER_OF_3 narrative):

    - 1 cycle anchor → 1 AMDPhase entity
    - 3-state lifecycle ACCUMULATION → MANIPULATION → DISTRIBUTION (linear)
    - direction = HTF bias hint provided per anchor (not inferred)
    - identification (Decision #21):
        Accumulation: acc range built from anchor+1 .. anchor+lookback bars
        Manipulation: Judas wick beyond OPPOSITE bound + close back inside,
                      depth >= min_manipulation_depth
        Distribution: bar.close past the OPPOSITE acc bound

Pine source: NONE — Pine 社区无 PO3/AMD 阶段追踪成熟翻译候选 (ICT canonical
from-scratch path)。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.pda_engine import (
    AMDCycleAnchor,
    AMDPhase,
    AMDPhaseConfig,
    AMDPhaseDetector,
    AMDPhaseState,
    FVGDirection,
    IllegalAMDPhaseTransitionError,
    PDAInputError,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_T0 = datetime(2026, 5, 7, 13, 0, tzinfo=UTC)


def _bar(
    minute: int,
    o: str,
    h: str,
    low: str,
    c: str,
    v: str = "10",
    tf: Timeframe = Timeframe.M5,
    symbol: str = "MNQ",
) -> Candle:
    return Candle(
        symbol=symbol,
        timeframe=tf,
        ts_utc=_T0 + timedelta(minutes=minute * 5),
        open=Decimal(o),
        high=Decimal(h),
        low=Decimal(low),
        close=Decimal(c),
        volume=Decimal(v),
    )


def _det(
    accumulation_lookback_bars: int = 5,
    manipulation_max_bars: int = 4,
    distribution_max_bars: int = 6,
    min_manipulation_depth: str = "0",
) -> AMDPhaseDetector:
    return AMDPhaseDetector(
        config=AMDPhaseConfig(
            accumulation_lookback_bars=accumulation_lookback_bars,
            manipulation_max_bars=manipulation_max_bars,
            distribution_max_bars=distribution_max_bars,
            min_manipulation_depth=Decimal(min_manipulation_depth),
        )
    )


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _bullish_full_cycle() -> list[Candle]:
    """anchor=bar 0; acc window bars 1..5 (lookback=5);
    acc_high=105, acc_low=98 (bar 4 wicks low 98).
    Manipulation at bar 7 (low=96 < acc_low=98, close=99 >= 98).
    Distribution at bar 10 (close=107 > acc_high=105).
    """
    return [
        _bar(0, "100", "100", "100", "100"),  # 0 anchor
        _bar(1, "100", "103", "99", "102"),
        _bar(2, "102", "105", "101", "104"),  # acc_high=105
        _bar(3, "104", "104", "100", "101"),
        _bar(4, "101", "102", "98", "100"),  # acc_low=98
        _bar(5, "100", "103", "99", "102"),  # accumulation_end = bar 5
        _bar(6, "102", "104", "99", "100"),
        _bar(7, "100", "101", "96", "99"),  # MANIPULATION (Judas wick + close back)
        _bar(8, "99", "102", "98", "101"),
        _bar(9, "101", "104", "100", "103"),
        _bar(10, "103", "108", "102", "107"),  # DISTRIBUTION (close > acc_high=105)
        _bar(11, "107", "110", "106", "109"),
    ]


def _bearish_full_cycle() -> list[Candle]:
    """Mirror: anchor=bar 0; acc window bars 1..5;
    acc_high=102, acc_low=95.
    Manipulation at bar 7 (high=104 > acc_high=102, close=101 <= 102).
    Distribution at bar 10 (close=93 < acc_low=95).
    """
    return [
        _bar(0, "100", "100", "100", "100"),  # 0 anchor
        _bar(1, "100", "101", "97", "98"),
        _bar(2, "98", "99", "95", "96"),  # acc_low=95
        _bar(3, "96", "100", "96", "99"),
        _bar(4, "99", "102", "98", "101"),  # acc_high=102
        _bar(5, "101", "101", "97", "98"),  # accumulation_end = bar 5
        _bar(6, "98", "100", "96", "97"),
        _bar(7, "97", "104", "97", "101"),  # MANIPULATION (Judas wick up + close back)
        _bar(8, "101", "102", "98", "99"),
        _bar(9, "99", "100", "95", "96"),
        _bar(10, "96", "97", "92", "93"),  # DISTRIBUTION (close < acc_low=95)
        _bar(11, "93", "94", "90", "91"),
    ]


def _bullish_acc_only() -> list[Candle]:
    """Same acc but no Judas wick within manipulation_max_bars; cycle stays
    in ACCUMULATION."""
    return [
        _bar(0, "100", "100", "100", "100"),
        _bar(1, "100", "103", "99", "102"),
        _bar(2, "102", "105", "101", "104"),
        _bar(3, "104", "104", "100", "101"),
        _bar(4, "101", "102", "98", "100"),
        _bar(5, "100", "103", "99", "102"),
        _bar(6, "102", "104", "99", "100"),
        _bar(7, "100", "104", "99", "103"),  # no wick below 98
        _bar(8, "103", "104", "99", "102"),
        _bar(9, "102", "104", "100", "103"),
    ]


def _bullish_acc_to_manipulation_only() -> list[Candle]:
    """Manipulation at bar 7 but no distribution close > acc_high within
    distribution_max_bars; cycle stays in MANIPULATION."""
    return [
        _bar(0, "100", "100", "100", "100"),
        _bar(1, "100", "103", "99", "102"),
        _bar(2, "102", "105", "101", "104"),
        _bar(3, "104", "104", "100", "101"),
        _bar(4, "101", "102", "98", "100"),
        _bar(5, "100", "103", "99", "102"),
        _bar(6, "102", "104", "99", "100"),
        _bar(7, "100", "101", "96", "99"),  # MANIPULATION
        _bar(8, "99", "102", "98", "101"),
        _bar(9, "101", "104", "100", "103"),
        _bar(10, "103", "104", "102", "104"),  # close=104 < 105
        _bar(11, "104", "105", "103", "104"),
        _bar(12, "104", "105", "103", "104"),
        _bar(13, "104", "105", "103", "104"),
    ]


def _bullish_judas_no_close_back() -> list[Candle]:
    """Bar wicks below acc_low but ALSO closes below — not a Judas (real
    breakdown, not manipulation). Cycle stays ACCUMULATION."""
    return [
        _bar(0, "100", "100", "100", "100"),
        _bar(1, "100", "103", "99", "102"),
        _bar(2, "102", "105", "101", "104"),
        _bar(3, "104", "104", "100", "101"),
        _bar(4, "101", "102", "98", "100"),
        _bar(5, "100", "103", "99", "102"),
        _bar(6, "102", "104", "99", "100"),
        _bar(7, "100", "101", "96", "97"),  # close=97 < acc_low=98 — body break, NOT Judas
        _bar(8, "97", "98", "95", "96"),
        _bar(9, "96", "97", "94", "95"),
    ]


# ---------------------------------------------------------------------------
# Identification — full cycle bullish + bearish
# ---------------------------------------------------------------------------


def test_t1_bullish_full_cycle_reaches_distribution() -> None:
    bars = _bullish_full_cycle()
    anchors = [AMDCycleAnchor(anchor_idx=0, direction_hint=FVGDirection.BULLISH)]
    phases = _det().scan_closed_bars(bars, anchors)
    assert len(phases) == 1
    p = phases[0]
    assert p.direction == FVGDirection.BULLISH
    assert p.state == AMDPhaseState.DISTRIBUTION
    assert p.acc_high == Decimal("105")
    assert p.acc_low == Decimal("98")
    assert p.manipulation_idx == 7
    assert p.manipulation_extreme_price == Decimal("96")
    assert p.manipulation_close == Decimal("99")
    assert p.distribution_idx == 10
    assert p.distribution_trigger_close == Decimal("107")


def test_t2_bearish_full_cycle_reaches_distribution() -> None:
    bars = _bearish_full_cycle()
    anchors = [AMDCycleAnchor(anchor_idx=0, direction_hint=FVGDirection.BEARISH)]
    phases = _det().scan_closed_bars(bars, anchors)
    assert len(phases) == 1
    p = phases[0]
    assert p.direction == FVGDirection.BEARISH
    assert p.state == AMDPhaseState.DISTRIBUTION
    assert p.acc_high == Decimal("102")
    assert p.acc_low == Decimal("95")
    assert p.manipulation_idx == 7
    assert p.manipulation_extreme_price == Decimal("104")
    assert p.manipulation_close == Decimal("101")
    assert p.distribution_idx == 10
    assert p.distribution_trigger_close == Decimal("93")


def test_t3_acc_range_built_from_lookback_extremes() -> None:
    """acc_high / acc_low pinned to the bar carrying that extreme."""
    bars = _bullish_full_cycle()
    anchors = [AMDCycleAnchor(anchor_idx=0, direction_hint=FVGDirection.BULLISH)]
    p = _det().scan_closed_bars(bars, anchors)[0]
    assert p.acc_high_idx == 2  # bar 2 high=105
    assert p.acc_low_idx == 4  # bar 4 low=98
    assert p.accumulation_end_idx == 5
    assert p.accumulation_range_size == Decimal("7")


# ---------------------------------------------------------------------------
# Partial cycle outcomes
# ---------------------------------------------------------------------------


def test_t4_no_judas_within_window_stays_accumulation() -> None:
    bars = _bullish_acc_only()
    anchors = [AMDCycleAnchor(anchor_idx=0, direction_hint=FVGDirection.BULLISH)]
    p = _det().scan_closed_bars(bars, anchors)[0]
    assert p.state == AMDPhaseState.ACCUMULATION
    assert p.manipulation_idx is None
    assert p.distribution_idx is None
    assert p.manipulation_depth is None


def test_t5_no_distribution_within_window_stays_manipulation() -> None:
    bars = _bullish_acc_to_manipulation_only()
    anchors = [AMDCycleAnchor(anchor_idx=0, direction_hint=FVGDirection.BULLISH)]
    p = _det().scan_closed_bars(bars, anchors)[0]
    assert p.state == AMDPhaseState.MANIPULATION
    assert p.manipulation_idx == 7
    assert p.manipulation_depth == Decimal("2")  # acc_low=98 - extreme=96
    assert p.distribution_idx is None
    assert p.manipulation_to_distribution_bars is None


def test_t6_judas_close_below_low_is_not_manipulation() -> None:
    """Close-through past acc_low is a real breakdown, not a Judas. Stays in
    ACCUMULATION."""
    bars = _bullish_judas_no_close_back()
    anchors = [AMDCycleAnchor(anchor_idx=0, direction_hint=FVGDirection.BULLISH)]
    p = _det().scan_closed_bars(bars, anchors)[0]
    assert p.state == AMDPhaseState.ACCUMULATION


def test_t7_min_manipulation_depth_filters_marginal_judas() -> None:
    """A wick that only barely crosses acc_low fails when a deeper threshold
    is required — cycle stays ACCUMULATION."""
    bars = _bullish_full_cycle()
    # Replace bar 7 with a barely-touching wick at low=97.5; depth = 0.5.
    bars[7] = _bar(7, "100", "101", "97.5", "99")
    anchors = [AMDCycleAnchor(anchor_idx=0, direction_hint=FVGDirection.BULLISH)]
    p = _det(min_manipulation_depth="1").scan_closed_bars(bars, anchors)[0]
    assert p.state == AMDPhaseState.ACCUMULATION


# ---------------------------------------------------------------------------
# Quality flags & properties
# ---------------------------------------------------------------------------


def test_t8_quality_flags_filled_inline_full_cycle() -> None:
    bars = _bullish_full_cycle()
    anchors = [AMDCycleAnchor(anchor_idx=0, direction_hint=FVGDirection.BULLISH)]
    p = _det().scan_closed_bars(bars, anchors)[0]
    assert p.accumulation_range_size == Decimal("7")
    assert p.manipulation_depth == Decimal("2")  # 98 - 96
    assert p.manipulation_to_distribution_bars == 10 - 7
    assert p.distribution_within_n_bars == 10 - 5
    # Phase 5/7 flags untouched
    assert p.htf_aligned is None
    assert p.in_killzone is None


def test_t9_state_history_records_all_three_phases() -> None:
    bars = _bullish_full_cycle()
    anchors = [AMDCycleAnchor(anchor_idx=0, direction_hint=FVGDirection.BULLISH)]
    p = _det().scan_closed_bars(bars, anchors)[0]
    states = [s for s, _ in p.state_history]
    assert states == [
        AMDPhaseState.ACCUMULATION,
        AMDPhaseState.MANIPULATION,
        AMDPhaseState.DISTRIBUTION,
    ]


def test_t10_accumulation_size_property() -> None:
    bars = _bullish_full_cycle()
    anchors = [AMDCycleAnchor(anchor_idx=0, direction_hint=FVGDirection.BULLISH)]
    p = _det().scan_closed_bars(bars, anchors)[0]
    assert p.accumulation_size == p.acc_high - p.acc_low


# ---------------------------------------------------------------------------
# Detector edge cases
# ---------------------------------------------------------------------------


def test_t11_empty_bars_or_anchors_return_empty() -> None:
    assert _det().scan_closed_bars([], []) == []
    assert (
        _det().scan_closed_bars(
            _bullish_full_cycle(), []
        )
        == []
    )


def test_t12_anchor_without_enough_bars_is_skipped() -> None:
    """Anchor placed too late (acc window does not fit) is skipped."""
    bars = _bullish_full_cycle()
    # lookback=5; anchor=8 → acc window 9..13, but len(bars)=12 → fewer than 5 bars
    anchors = [AMDCycleAnchor(anchor_idx=8, direction_hint=FVGDirection.BULLISH)]
    assert _det().scan_closed_bars(bars, anchors) == []


def test_t13_negative_or_oob_anchor_is_skipped() -> None:
    bars = _bullish_full_cycle()
    anchors = [
        AMDCycleAnchor(anchor_idx=-1, direction_hint=FVGDirection.BULLISH),
        AMDCycleAnchor(anchor_idx=999, direction_hint=FVGDirection.BULLISH),
    ]
    assert _det().scan_closed_bars(bars, anchors) == []


def test_t14_duplicate_anchor_idx_dedupes() -> None:
    bars = _bullish_full_cycle()
    anchors = [
        AMDCycleAnchor(anchor_idx=0, direction_hint=FVGDirection.BULLISH),
        AMDCycleAnchor(anchor_idx=0, direction_hint=FVGDirection.BEARISH),
    ]
    phases = _det().scan_closed_bars(bars, anchors)
    assert len(phases) == 1
    # First anchor wins (BULLISH direction_hint)
    assert phases[0].direction == FVGDirection.BULLISH


def test_t15_mixed_symbols_raises_pda_input_error() -> None:
    bars = [
        _bar(0, "100", "100", "100", "100", symbol="MNQ"),
        _bar(1, "100", "101", "99", "100", symbol="ES"),
    ]
    anchors = [AMDCycleAnchor(anchor_idx=0, direction_hint=FVGDirection.BULLISH)]
    with pytest.raises(PDAInputError):
        _det().scan_closed_bars(bars, anchors)


def test_t16_phases_returned_sorted_by_anchor_idx() -> None:
    """Two anchors back-to-back; result list is anchor-idx ascending."""
    # build a longer series with two non-overlapping cycles
    base = _bullish_full_cycle()
    extension = [
        _bar(12, "109", "110", "108", "109"),  # treat as 2nd anchor
        _bar(13, "109", "112", "108", "111"),
        _bar(14, "111", "113", "109", "112"),
        _bar(15, "112", "114", "110", "113"),
        _bar(16, "113", "114", "108", "111"),
        _bar(17, "111", "113", "110", "112"),
        _bar(18, "112", "113", "106", "111"),  # Judas wick
        _bar(19, "111", "117", "110", "116"),  # distribution
    ]
    bars = base + extension
    anchors = [
        AMDCycleAnchor(anchor_idx=12, direction_hint=FVGDirection.BULLISH),
        AMDCycleAnchor(anchor_idx=0, direction_hint=FVGDirection.BULLISH),
    ]
    phases = _det(
        accumulation_lookback_bars=5,
        manipulation_max_bars=4,
        distribution_max_bars=6,
    ).scan_closed_bars(bars, anchors)
    assert len(phases) == 2
    assert [p.cycle_anchor_idx for p in phases] == [0, 12]


# ---------------------------------------------------------------------------
# Pydantic model validators
# ---------------------------------------------------------------------------


def _valid_acc_phase(direction: FVGDirection = FVGDirection.BULLISH) -> AMDPhase:
    """Convenience: build a minimal AMDPhase in ACCUMULATION state."""
    return AMDPhase(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=direction,
        cycle_anchor_idx=0,
        cycle_anchor_ts=_T0,
        acc_high=Decimal("105"),
        acc_high_idx=2,
        acc_high_ts=_T0 + timedelta(minutes=10),
        acc_low=Decimal("98"),
        acc_low_idx=4,
        acc_low_ts=_T0 + timedelta(minutes=20),
        accumulation_end_idx=5,
        accumulation_end_ts=_T0 + timedelta(minutes=25),
    )


def test_t17_validator_rejects_degenerate_acc_range() -> None:
    with pytest.raises(ValidationError, match=r"acc_high .* must be > acc_low"):
        AMDPhase(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            cycle_anchor_idx=0,
            cycle_anchor_ts=_T0,
            acc_high=Decimal("100"),
            acc_high_idx=2,
            acc_high_ts=_T0,
            acc_low=Decimal("100"),  # equal — invalid
            acc_low_idx=4,
            acc_low_ts=_T0,
            accumulation_end_idx=5,
            accumulation_end_ts=_T0,
        )


def test_t18_validator_rejects_acc_end_before_anchor() -> None:
    with pytest.raises(
        ValidationError, match=r"accumulation_end_idx .* must be >= cycle_anchor_idx"
    ):
        AMDPhase(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            cycle_anchor_idx=10,
            cycle_anchor_ts=_T0,
            acc_high=Decimal("105"),
            acc_high_idx=10,
            acc_high_ts=_T0,
            acc_low=Decimal("98"),
            acc_low_idx=10,
            acc_low_ts=_T0,
            accumulation_end_idx=5,  # before anchor — invalid
            accumulation_end_ts=_T0,
        )


def test_t19_validator_rejects_zero_length_acc_window() -> None:
    """accumulation_end_idx - cycle_anchor_idx must be >= 1."""
    with pytest.raises(ValidationError, match=r"at least one closed bar"):
        AMDPhase(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            cycle_anchor_idx=5,
            cycle_anchor_ts=_T0,
            acc_high=Decimal("105"),
            acc_high_idx=5,
            acc_high_ts=_T0,
            acc_low=Decimal("98"),
            acc_low_idx=5,
            acc_low_ts=_T0,
            accumulation_end_idx=5,  # zero-length window
            accumulation_end_ts=_T0,
        )


def test_t20_validator_rejects_bullish_judas_above_acc_low() -> None:
    """state=MANIPULATION + BULLISH requires manipulation_extreme_price <
    acc_low."""
    with pytest.raises(
        ValidationError, match=r"BULLISH AMD requires manipulation_extreme_price"
    ):
        AMDPhase(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            cycle_anchor_idx=0,
            cycle_anchor_ts=_T0,
            acc_high=Decimal("105"),
            acc_high_idx=2,
            acc_high_ts=_T0,
            acc_low=Decimal("98"),
            acc_low_idx=4,
            acc_low_ts=_T0,
            accumulation_end_idx=5,
            accumulation_end_ts=_T0,
            state=AMDPhaseState.MANIPULATION,
            manipulation_idx=7,
            manipulation_ts=_T0 + timedelta(minutes=35),
            manipulation_extreme_price=Decimal("99"),  # >= acc_low — invalid
            manipulation_close=Decimal("99"),
            manipulation_depth=Decimal("0"),
        )


def test_t21_validator_rejects_bullish_judas_close_below_acc_low() -> None:
    """BULLISH Judas must close back into the range (close >= acc_low)."""
    with pytest.raises(ValidationError, match=r"Judas close must recover"):
        AMDPhase(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            cycle_anchor_idx=0,
            cycle_anchor_ts=_T0,
            acc_high=Decimal("105"),
            acc_high_idx=2,
            acc_high_ts=_T0,
            acc_low=Decimal("98"),
            acc_low_idx=4,
            acc_low_ts=_T0,
            accumulation_end_idx=5,
            accumulation_end_ts=_T0,
            state=AMDPhaseState.MANIPULATION,
            manipulation_idx=7,
            manipulation_ts=_T0 + timedelta(minutes=35),
            manipulation_extreme_price=Decimal("96"),
            manipulation_close=Decimal("97"),  # close < acc_low — body break, invalid Judas
            manipulation_depth=Decimal("2"),
        )


def test_t22_validator_rejects_distribution_close_inside_range_bullish() -> None:
    """BULLISH DISTRIBUTION requires distribution_trigger_close > acc_high."""
    with pytest.raises(
        ValidationError, match=r"BULLISH AMD requires distribution_trigger_close"
    ):
        AMDPhase(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            cycle_anchor_idx=0,
            cycle_anchor_ts=_T0,
            acc_high=Decimal("105"),
            acc_high_idx=2,
            acc_high_ts=_T0,
            acc_low=Decimal("98"),
            acc_low_idx=4,
            acc_low_ts=_T0,
            accumulation_end_idx=5,
            accumulation_end_ts=_T0,
            state=AMDPhaseState.DISTRIBUTION,
            manipulation_idx=7,
            manipulation_ts=_T0 + timedelta(minutes=35),
            manipulation_extreme_price=Decimal("96"),
            manipulation_close=Decimal("99"),
            manipulation_depth=Decimal("2"),
            distribution_idx=10,
            distribution_ts=_T0 + timedelta(minutes=50),
            distribution_trigger_close=Decimal("104"),  # <= acc_high — invalid
            manipulation_to_distribution_bars=3,
            distribution_within_n_bars=5,
        )


def test_t23_validator_acc_state_forbids_manipulation_fields() -> None:
    """state=ACCUMULATION forbids any manipulation_* field being set."""
    with pytest.raises(
        ValidationError, match=r"forbids any manipulation_\* field"
    ):
        AMDPhase(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            cycle_anchor_idx=0,
            cycle_anchor_ts=_T0,
            acc_high=Decimal("105"),
            acc_high_idx=2,
            acc_high_ts=_T0,
            acc_low=Decimal("98"),
            acc_low_idx=4,
            acc_low_ts=_T0,
            accumulation_end_idx=5,
            accumulation_end_ts=_T0,
            state=AMDPhaseState.ACCUMULATION,
            manipulation_idx=7,  # invalid: must be None in ACCUMULATION
        )


def test_t24_validator_manipulation_state_forbids_distribution_fields() -> None:
    """state=MANIPULATION forbids any distribution_* field being set."""
    with pytest.raises(
        ValidationError, match=r"forbids any distribution_\* field"
    ):
        AMDPhase(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            cycle_anchor_idx=0,
            cycle_anchor_ts=_T0,
            acc_high=Decimal("105"),
            acc_high_idx=2,
            acc_high_ts=_T0,
            acc_low=Decimal("98"),
            acc_low_idx=4,
            acc_low_ts=_T0,
            accumulation_end_idx=5,
            accumulation_end_ts=_T0,
            state=AMDPhaseState.MANIPULATION,
            manipulation_idx=7,
            manipulation_ts=_T0 + timedelta(minutes=35),
            manipulation_extreme_price=Decimal("96"),
            manipulation_close=Decimal("99"),
            manipulation_depth=Decimal("2"),
            distribution_idx=10,  # invalid: must be None in MANIPULATION
        )


def test_t25_validator_distribution_state_requires_all_evidence() -> None:
    """state=DISTRIBUTION requires distribution_idx / ts / trigger_close all set."""
    with pytest.raises(
        ValidationError, match=r"state=DISTRIBUTION requires distribution_idx"
    ):
        AMDPhase(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            cycle_anchor_idx=0,
            cycle_anchor_ts=_T0,
            acc_high=Decimal("105"),
            acc_high_idx=2,
            acc_high_ts=_T0,
            acc_low=Decimal("98"),
            acc_low_idx=4,
            acc_low_ts=_T0,
            accumulation_end_idx=5,
            accumulation_end_ts=_T0,
            state=AMDPhaseState.DISTRIBUTION,
            manipulation_idx=7,
            manipulation_ts=_T0 + timedelta(minutes=35),
            manipulation_extreme_price=Decimal("96"),
            manipulation_close=Decimal("99"),
            manipulation_depth=Decimal("2"),
            # distribution_idx / ts / trigger_close missing
        )


# ---------------------------------------------------------------------------
# State machine transition rules
# ---------------------------------------------------------------------------


def test_t26_illegal_skip_acc_to_distribution() -> None:
    p = _valid_acc_phase()
    with pytest.raises(IllegalAMDPhaseTransitionError):
        p.transition(AMDPhaseState.DISTRIBUTION, _T0 + timedelta(minutes=50))


def test_t27_illegal_rollback_distribution_to_manipulation() -> None:
    """DISTRIBUTION is terminal — no rollback allowed."""
    bars = _bullish_full_cycle()
    anchors = [AMDCycleAnchor(anchor_idx=0, direction_hint=FVGDirection.BULLISH)]
    p = _det().scan_closed_bars(bars, anchors)[0]
    assert p.state == AMDPhaseState.DISTRIBUTION
    with pytest.raises(IllegalAMDPhaseTransitionError):
        p.transition(AMDPhaseState.MANIPULATION, _T0 + timedelta(minutes=99))


def test_t28_id_is_uuid_and_independent_per_cycle() -> None:
    bars = _bullish_full_cycle()
    anchors = [AMDCycleAnchor(anchor_idx=0, direction_hint=FVGDirection.BULLISH)]
    p1 = _det().scan_closed_bars(bars, anchors)[0]
    p2 = _det().scan_closed_bars(bars, anchors)[0]
    assert isinstance(p1.id, UUID)
    assert isinstance(p2.id, UUID)
    assert p1.id != p2.id  # fresh UUID per emit


# ---------------------------------------------------------------------------
# Decision #21: identification vs quality flags
# ---------------------------------------------------------------------------


def test_t29_quality_flag_backfill_does_not_alter_identification() -> None:
    """Setting htf_aligned / in_killzone post-emit must not change the
    cycle's geometric / state identity."""
    bars = _bullish_full_cycle()
    anchors = [AMDCycleAnchor(anchor_idx=0, direction_hint=FVGDirection.BULLISH)]
    p = _det().scan_closed_bars(bars, anchors)[0]
    enriched = p.model_copy(
        update={"htf_aligned": True, "in_killzone": False}
    )
    assert enriched.state == p.state
    assert enriched.acc_high == p.acc_high
    assert enriched.acc_low == p.acc_low
    assert enriched.manipulation_idx == p.manipulation_idx
    assert enriched.distribution_idx == p.distribution_idx


def test_t30_invalid_config_raises() -> None:
    """Negative / zero config values are rejected at construction."""
    with pytest.raises(ValueError, match=r"accumulation_lookback_bars"):
        AMDPhaseDetector(config=AMDPhaseConfig(accumulation_lookback_bars=0))
    with pytest.raises(ValueError, match=r"manipulation_max_bars"):
        AMDPhaseDetector(config=AMDPhaseConfig(manipulation_max_bars=0))
    with pytest.raises(ValueError, match=r"distribution_max_bars"):
        AMDPhaseDetector(config=AMDPhaseConfig(distribution_max_bars=0))
    with pytest.raises(ValueError, match=r"min_manipulation_depth"):
        AMDPhaseDetector(
            config=AMDPhaseConfig(min_manipulation_depth=Decimal("-1"))
        )
