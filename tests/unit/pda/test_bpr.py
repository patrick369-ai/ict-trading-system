"""BPR (Balanced Price Range) unit tests — Sprint 2.1.

Per knowledge/concepts/gap/bpr.yaml + atom_minimalism rule:
    BPR = bullish FVG ∩ bearish FVG positive overlap
    1:1 (bull, bear) pair → 1 BPR (no aggregation)
    State machine ACTIVE → TESTED only (no validated/broken in v0)
    direction-agnostic
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.pda_engine import (
    BPR,
    FVG,
    BPRDetector,
    BPRState,
    FVGDirection,
    FVGState,
    FVGStrength,
    IllegalBPRTransitionError,
    PDAInputError,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_T0 = datetime(2026, 4, 29, 13, 0, tzinfo=UTC)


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


def _fvg(
    *,
    direction: FVGDirection,
    top: str,
    bottom: str,
    minute: int = 0,
    tf: Timeframe = Timeframe.M5,
    symbol: str = "MNQ",
) -> FVG:
    """Construct an FVG anchored at minute=N (left=N, mid=N+1, right=N+2)."""
    return FVG(
        symbol=symbol,
        timeframe=tf,
        direction=direction,
        left_ts=_T0 + timedelta(minutes=minute * 5),
        mid_ts=_T0 + timedelta(minutes=(minute + 1) * 5),
        right_ts=_T0 + timedelta(minutes=(minute + 2) * 5),
        top=Decimal(top),
        bottom=Decimal(bottom),
        strength=FVGStrength.QUIETLY_STRONG,
        state=FVGState.ACTIVE,
    )


def _det() -> BPRDetector:
    return BPRDetector()


# ---------------------------------------------------------------------------
# Detection — overlap geometry
# ---------------------------------------------------------------------------


def test_t1_overlap_emits_bpr() -> None:
    """Bullish FVG [100, 105] ∩ bearish FVG [102, 108] → BPR [102, 105]."""
    bull = _fvg(direction=FVGDirection.BULLISH, top="105", bottom="100", minute=0)
    bear = _fvg(direction=FVGDirection.BEARISH, top="108", bottom="102", minute=3)
    bprs = _det().scan_closed_bars([bull, bear], [])
    assert len(bprs) == 1
    bpr = bprs[0]
    assert bpr.top == Decimal("105")  # min(105, 108)
    assert bpr.bottom == Decimal("102")  # max(100, 102)


def test_t2_no_overlap_emits_nothing() -> None:
    """Disjoint FVGs (bullish above bearish) → no overlap → no BPR."""
    bull = _fvg(direction=FVGDirection.BULLISH, top="120", bottom="115", minute=0)
    bear = _fvg(direction=FVGDirection.BEARISH, top="110", bottom="105", minute=3)
    assert _det().scan_closed_bars([bull, bear], []) == []


def test_t3_touching_edges_no_overlap() -> None:
    """top == bottom is degenerate (zero overlap area) — no BPR emit."""
    bull = _fvg(direction=FVGDirection.BULLISH, top="105", bottom="100", minute=0)
    bear = _fvg(direction=FVGDirection.BEARISH, top="110", bottom="105", minute=3)  # touches at 105
    assert _det().scan_closed_bars([bull, bear], []) == []


def test_t4_one_to_one_no_aggregation() -> None:
    """2 bullish + 2 bearish, all overlapping → 4 distinct BPRs (1:1 pairs)."""
    bulls = [
        _fvg(direction=FVGDirection.BULLISH, top="105", bottom="100", minute=0),
        _fvg(direction=FVGDirection.BULLISH, top="106", bottom="101", minute=4),
    ]
    bears = [
        _fvg(direction=FVGDirection.BEARISH, top="108", bottom="102", minute=8),
        _fvg(direction=FVGDirection.BEARISH, top="107", bottom="103", minute=12),
    ]
    bprs = _det().scan_closed_bars([*bulls, *bears], [])
    assert len(bprs) == 4  # every pair overlaps
    # Each parent ID combination is unique.
    pairs = [(b.parent_bullish_fvg_id, b.parent_bearish_fvg_id) for b in bprs]
    assert len(set(pairs)) == 4


def test_t5_formed_ts_is_later_parent_right_ts() -> None:
    """formed_ts = max(bull.right_ts, bear.right_ts)."""
    bull = _fvg(direction=FVGDirection.BULLISH, top="105", bottom="100", minute=0)
    bear = _fvg(direction=FVGDirection.BEARISH, top="108", bottom="102", minute=3)
    bpr = _det().scan_closed_bars([bull, bear], [])[0]
    assert bpr.formed_ts == max(bull.right_ts, bear.right_ts)


def test_t6_only_bullish_returns_empty() -> None:
    """No bearish FVGs → no overlap pairs → empty."""
    bulls = [_fvg(direction=FVGDirection.BULLISH, top="105", bottom="100", minute=0)]
    assert _det().scan_closed_bars(bulls, []) == []


def test_t7_empty_fvgs_returns_empty() -> None:
    assert _det().scan_closed_bars([], []) == []


def test_t8_sort_by_formed_ts() -> None:
    """BPRs returned sorted by formed_ts ASC (deterministic)."""
    bull = _fvg(direction=FVGDirection.BULLISH, top="105", bottom="100", minute=0)
    bear_early = _fvg(direction=FVGDirection.BEARISH, top="108", bottom="102", minute=2)
    bear_late = _fvg(direction=FVGDirection.BEARISH, top="107", bottom="103", minute=10)
    bprs = _det().scan_closed_bars([bull, bear_early, bear_late], [])
    assert bprs[0].formed_ts <= bprs[1].formed_ts


# ---------------------------------------------------------------------------
# State machine — ACTIVE → TESTED
# ---------------------------------------------------------------------------


def test_t9_active_when_no_bar_overlap() -> None:
    """Pool stays ACTIVE if no bar's price range touches BPR zone."""
    bull = _fvg(direction=FVGDirection.BULLISH, top="105", bottom="100", minute=0)
    bear = _fvg(direction=FVGDirection.BEARISH, top="108", bottom="102", minute=3)
    # All bars are well above [102, 105].
    bars = [_bar(i + 6, "120", "125", "118", "122") for i in range(5)]
    bpr = _det().scan_closed_bars([bull, bear], bars)[0]
    assert bpr.state == BPRState.ACTIVE
    assert bpr.tested_ts is None
    assert bpr.test_body_inside is None


def test_t10_tested_on_bar_overlap_body_inside() -> None:
    """Bar's price range overlaps BPR + body close inside → TESTED, body_inside=True."""
    bull = _fvg(direction=FVGDirection.BULLISH, top="105", bottom="100", minute=0)
    bear = _fvg(direction=FVGDirection.BEARISH, top="108", bottom="102", minute=3)
    # BPR = [102, 105]. Bar 6 has high=104, low=103, close=104 — body inside.
    bars = [_bar(6, "104", "104", "103", "104")]
    bpr = _det().scan_closed_bars([bull, bear], bars)[0]
    assert bpr.state == BPRState.TESTED
    assert bpr.test_body_inside is True


def test_t11_tested_body_pierce_through() -> None:
    """Bar wick enters BPR but body closes outside → TESTED, body_inside=False."""
    bull = _fvg(direction=FVGDirection.BULLISH, top="105", bottom="100", minute=0)
    bear = _fvg(direction=FVGDirection.BEARISH, top="108", bottom="102", minute=3)
    # BPR = [102, 105]. Bar wick=104 enters zone, but close=110 above zone.
    bars = [_bar(6, "108", "112", "104", "110")]
    bpr = _det().scan_closed_bars([bull, bear], bars)[0]
    assert bpr.state == BPRState.TESTED
    assert bpr.test_body_inside is False


def test_t12_first_overlap_terminates_state_machine() -> None:
    """Once TESTED (terminal), subsequent bars don't change anything."""
    bull = _fvg(direction=FVGDirection.BULLISH, top="105", bottom="100", minute=0)
    bear = _fvg(direction=FVGDirection.BEARISH, top="108", bottom="102", minute=3)
    bars = [
        _bar(6, "104", "104", "103", "104"),  # first test (body inside)
        _bar(7, "104", "115", "104", "114"),  # second test (body outside) — should NOT reapply
    ]
    bpr = _det().scan_closed_bars([bull, bear], bars)[0]
    # tested_ts pinned to first test bar
    assert bpr.tested_ts == bars[0].ts_utc
    assert bpr.test_body_inside is True  # not overwritten


def test_t13_state_history_records_transition() -> None:
    """state_history has ACTIVE then TESTED entries when tested."""
    bull = _fvg(direction=FVGDirection.BULLISH, top="105", bottom="100", minute=0)
    bear = _fvg(direction=FVGDirection.BEARISH, top="108", bottom="102", minute=3)
    bars = [_bar(6, "104", "104", "103", "104")]
    bpr = _det().scan_closed_bars([bull, bear], bars)[0]
    states = [s for s, _ in bpr.state_history]
    assert states == [BPRState.ACTIVE, BPRState.TESTED]


# ---------------------------------------------------------------------------
# Pydantic validators
# ---------------------------------------------------------------------------


def test_t14_validator_rejects_top_le_bottom() -> None:
    with pytest.raises(ValidationError, match=r"top.*must be > bottom"):
        BPR(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            parent_bullish_fvg_id=uuid4(),
            parent_bearish_fvg_id=uuid4(),
            top=Decimal("100"),
            bottom=Decimal("100"),  # invalid
            formed_ts=_T0,
        )


def test_t15_validator_tested_requires_tested_ts() -> None:
    with pytest.raises(ValidationError, match=r"state=TESTED requires tested_ts"):
        BPR(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            parent_bullish_fvg_id=uuid4(),
            parent_bearish_fvg_id=uuid4(),
            top=Decimal("105"),
            bottom=Decimal("100"),
            formed_ts=_T0,
            state=BPRState.TESTED,
            # missing tested_ts
        )


def test_t16_validator_active_forbids_test_fields() -> None:
    with pytest.raises(ValidationError, match=r"state=ACTIVE forbids tested_ts"):
        BPR(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            parent_bullish_fvg_id=uuid4(),
            parent_bearish_fvg_id=uuid4(),
            top=Decimal("105"),
            bottom=Decimal("100"),
            formed_ts=_T0,
            state=BPRState.ACTIVE,
            tested_ts=_T0,  # invalid
        )


def test_t17_illegal_transition_tested_to_active() -> None:
    bpr = BPR(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        parent_bullish_fvg_id=uuid4(),
        parent_bearish_fvg_id=uuid4(),
        top=Decimal("105"),
        bottom=Decimal("100"),
        formed_ts=_T0,
        state=BPRState.TESTED,
        tested_ts=_T0,
        test_body_inside=True,
        state_history=[(BPRState.ACTIVE, _T0), (BPRState.TESTED, _T0)],
    )
    with pytest.raises(IllegalBPRTransitionError):
        bpr.transition(BPRState.ACTIVE, _T0 + timedelta(minutes=5))


# ---------------------------------------------------------------------------
# Properties
# ---------------------------------------------------------------------------


def test_t18_ce_and_size() -> None:
    bpr = BPR(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        parent_bullish_fvg_id=uuid4(),
        parent_bearish_fvg_id=uuid4(),
        top=Decimal("110"),
        bottom=Decimal("100"),
        formed_ts=_T0,
    )
    assert bpr.ce == Decimal("105")
    assert bpr.size == Decimal("10")


# ---------------------------------------------------------------------------
# Quality flags
# ---------------------------------------------------------------------------


def test_t19_quality_flags_default_none() -> None:
    bull = _fvg(direction=FVGDirection.BULLISH, top="105", bottom="100", minute=0)
    bear = _fvg(direction=FVGDirection.BEARISH, top="108", bottom="102", minute=3)
    bpr = _det().scan_closed_bars([bull, bear], [])[0]
    assert bpr.htf_aligned is None
    assert bpr.in_killzone is None
    assert bpr.at_htf_pda is None


# ---------------------------------------------------------------------------
# Input invariants
# ---------------------------------------------------------------------------


def test_t20_mixed_symbols_in_bars_raises() -> None:
    bull = _fvg(direction=FVGDirection.BULLISH, top="105", bottom="100", minute=0)
    bear = _fvg(direction=FVGDirection.BEARISH, top="108", bottom="102", minute=3)
    bars = [
        _bar(6, "104", "104", "103", "104", symbol="MNQ"),
        _bar(7, "104", "104", "103", "104", symbol="ES"),
    ]
    with pytest.raises(PDAInputError):
        _det().scan_closed_bars([bull, bear], bars)
