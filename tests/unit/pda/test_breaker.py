"""BreakerBlock unit tests — Sprint 1.A.3 (Pine→Python via LuxAlgo ICT Concepts).

Pine source: https://www.tradingview.com/v/ib4uqBJx/  (CC BY-NC-SA 4.0)

LuxAlgo Pine treats Breaker as OB-derived: when an OB body-closes through
its boundary, ``element.breaker := true`` and the same price zone now acts
in the OPPOSITE role (support→resistance, resistance→support).

Direction convention (per breaker_block.yaml + LuxAlgo):
    parent_ob.BULLISH (was support)   → BreakerBlock.BEARISH (now resistance, -BB)
    parent_ob.BEARISH (was resistance)→ BreakerBlock.BULLISH (now support, +BB)

Decision #21/#26 锁定原则在此适用 (quality flags 不作 emit gate;mss_confirmed
等待 Phase 4 MSS detector 回填)。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.pda_engine import (
    BreakerBlock,
    BreakerConfig,
    BreakerDetector,
    BreakerState,
    FVGDirection,
    IllegalBreakerTransitionError,
    OBState,
    OrderBlock,
    OrderBlockConfig,
    OrderBlockDetector,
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


def _det(cfg: BreakerConfig | None = None) -> BreakerDetector:
    return BreakerDetector(
        config=cfg or BreakerConfig(ob_config=OrderBlockConfig(swing_length=3, use_body=True))
    )


def _bullish_ob_then_broken() -> list[Candle]:
    """Bullish OB forms (bar ~6, low ~100) then bar 12 closes-through below → BROKEN.

    After BROKEN, breaker (BEARISH, resistance) lives at OB.low/high zone.
    Bars 13+ retest and validate / invalidate the breaker.
    """
    return [
        _bar(0, "100", "105", "99", "104"),
        _bar(1, "104", "108", "103", "107"),
        _bar(2, "107", "110", "106", "109"),  # swing high candidate
        _bar(3, "109", "110", "107", "108"),
        _bar(4, "108", "109", "105", "106"),
        _bar(5, "106", "107", "101", "102"),
        _bar(6, "102", "103", "99", "100"),  # OB candle (lowest body)
        _bar(7, "100", "102", "99", "101"),
        _bar(8, "101", "105", "100", "104"),
        _bar(9, "104", "111", "103", "110"),  # close=110 > swing high → OB triggered
        _bar(10, "110", "112", "109", "111"),
        _bar(11, "111", "113", "110", "112"),
        # Now break the bullish OB downward.
        _bar(12, "112", "112", "94", "96"),  # close=96 << OB.low=100 → BROKEN
    ]


def _bearish_ob_then_broken() -> list[Candle]:
    """Bearish OB then bar closes-through above → BROKEN. Yields BULLISH breaker."""
    return [
        _bar(0, "112", "113", "108", "109"),
        _bar(1, "109", "110", "105", "106"),
        _bar(2, "106", "107", "103", "104"),  # swing low candidate
        _bar(3, "104", "106", "103", "105"),
        _bar(4, "105", "108", "104", "107"),
        _bar(5, "107", "112", "106", "111"),
        _bar(6, "111", "114", "110", "113"),  # OB candle (highest body)
        _bar(7, "113", "114", "111", "112"),
        _bar(8, "112", "113", "108", "109"),
        _bar(9, "109", "110", "102", "103"),  # close=103 < swing low → OB triggered
        _bar(10, "103", "104", "100", "101"),
        _bar(11, "101", "102", "99", "100"),
        # Now break the bearish OB upward.
        _bar(12, "100", "120", "100", "118"),  # close=118 >> OB.high → BROKEN
    ]


def _bullish_ob_active_no_break() -> list[Candle]:
    """Bullish OB forms but never gets broken — no breaker should emit."""
    return [
        _bar(0, "100", "105", "99", "104"),
        _bar(1, "104", "108", "103", "107"),
        _bar(2, "107", "110", "106", "109"),
        _bar(3, "109", "110", "107", "108"),
        _bar(4, "108", "109", "105", "106"),
        _bar(5, "106", "107", "101", "102"),
        _bar(6, "102", "103", "99", "100"),
        _bar(7, "100", "102", "99", "101"),
        _bar(8, "101", "105", "100", "104"),
        _bar(9, "104", "111", "103", "110"),
        _bar(10, "110", "112", "109", "111"),
        _bar(11, "111", "113", "110", "112"),
        # Continue rising — no break.
        _bar(12, "112", "115", "111", "114"),
        _bar(13, "114", "116", "113", "115"),
    ]


def _make_breaker(
    *,
    direction: FVGDirection = FVGDirection.BEARISH,
    top: Decimal = Decimal("102"),
    bottom: Decimal = Decimal("100"),
    state: BreakerState = BreakerState.FORMED,
    state_history: list[tuple[BreakerState, datetime]] | None = None,
) -> BreakerBlock:
    """Helper: typed BreakerBlock constructor for direct unit tests."""
    history = state_history if state_history is not None else [(BreakerState.FORMED, _T0)]
    return BreakerBlock(
        parent_ob_id=uuid4(),
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=direction,
        top=top,
        bottom=bottom,
        formed_ts=_T0,
        parent_ob_displacement_id=uuid4(),
        state=state,
        state_history=history,
    )


# ---------------------------------------------------------------------------
# Detection (formation derived from OB.BROKEN)
# ---------------------------------------------------------------------------


def test_t1_bullish_ob_broken_emits_bearish_breaker() -> None:
    """Bullish OB → BROKEN → BEARISH breaker (resistance, role-flipped)."""
    breakers = _det().scan_closed_bars(_bullish_ob_then_broken())
    bearish_brs = [b for b in breakers if b.direction == FVGDirection.BEARISH]
    assert len(bearish_brs) >= 1
    br = bearish_brs[0]
    assert br.direction == FVGDirection.BEARISH  # role flip from bullish OB
    assert br.top > br.bottom


def test_t2_bearish_ob_broken_emits_bullish_breaker() -> None:
    """Bearish OB → BROKEN → BULLISH breaker (support, role-flipped)."""
    breakers = _det().scan_closed_bars(_bearish_ob_then_broken())
    bullish_brs = [b for b in breakers if b.direction == FVGDirection.BULLISH]
    assert len(bullish_brs) >= 1
    br = bullish_brs[0]
    assert br.direction == FVGDirection.BULLISH


def test_t3_no_breaker_when_ob_not_broken() -> None:
    """OBs ending in ACTIVE / TESTED / VALIDATED produce no breaker."""
    breakers = _det().scan_closed_bars(_bullish_ob_active_no_break())
    assert breakers == []


def test_t4_breaker_geometry_inherits_parent_ob() -> None:
    """BreakerBlock top/bottom equal parent OB high/low."""
    bars = _bullish_ob_then_broken()
    obs = OrderBlockDetector(
        config=OrderBlockConfig(swing_length=3, use_body=True)
    ).scan_closed_bars(bars)
    broken_obs = [o for o in obs if o.state == OBState.BROKEN]
    assert len(broken_obs) >= 1
    parent_ob = broken_obs[0]

    # Use derive_from_obs so we share the SAME OB instances (UUIDs match).
    breakers = _det().derive_from_obs(obs, bars)
    matching = [b for b in breakers if b.parent_ob_id == parent_ob.id]
    assert len(matching) == 1
    br = matching[0]
    assert br.top == parent_ob.high
    assert br.bottom == parent_ob.low


def test_t5_breaker_parent_ob_id_set() -> None:
    """parent_ob_id correctly links breaker to source OB."""
    bars = _bullish_ob_then_broken()
    obs = OrderBlockDetector(
        config=OrderBlockConfig(swing_length=3, use_body=True)
    ).scan_closed_bars(bars)
    broken_ids = {o.id for o in obs if o.state == OBState.BROKEN}
    assert broken_ids  # at least one broken OB

    breakers = _det().derive_from_obs(obs, bars)
    for br in breakers:
        assert br.parent_ob_id in broken_ids


def test_t6_breaker_formed_ts_matches_ob_broken_transition() -> None:
    """formed_ts equals the timestamp at which parent OB transitioned to BROKEN."""
    bars = _bullish_ob_then_broken()
    obs = OrderBlockDetector(
        config=OrderBlockConfig(swing_length=3, use_body=True)
    ).scan_closed_bars(bars)
    broken_ob = next(o for o in obs if o.state == OBState.BROKEN)
    broken_ts = next(ts for s, ts in broken_ob.state_history if s == OBState.BROKEN)

    breakers = _det().derive_from_obs(obs, bars)
    matching = next(b for b in breakers if b.parent_ob_id == broken_ob.id)
    assert matching.formed_ts == broken_ts


def test_t7_derive_from_obs_skips_non_broken() -> None:
    """derive_from_obs only emits breakers for OBs in BROKEN state."""
    # Synthesize a non-broken OB directly.
    active_ob = OrderBlock(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=FVGDirection.BULLISH,
        cluster_first_ts=_T0,
        cluster_last_ts=_T0,
        cluster_size=1,
        high=Decimal("102"),
        low=Decimal("100"),
        cluster_last_open=Decimal("101"),
        displacement_id=uuid4(),
        displacement_bar_ts=_T0 + timedelta(minutes=5),
        displacement_bar_close=Decimal("105"),
        state=OBState.ACTIVE,
        state_history=[(OBState.ACTIVE, _T0)],
    )
    breakers = _det().derive_from_obs([active_ob], [])
    assert breakers == []


# ---------------------------------------------------------------------------
# State machine
# ---------------------------------------------------------------------------


def test_t8_breaker_formed_state_on_emission() -> None:
    """Breaker starts in FORMED state when emitted (no retest yet)."""
    # Use bars that produce a BROKEN OB but no further bars after the break.
    bars = _bullish_ob_then_broken()  # last bar is the BROKEN bar
    breakers = _det().scan_closed_bars(bars)
    assert any(b.state == BreakerState.FORMED for b in breakers)


def test_t9_breaker_formed_to_tested_on_retest() -> None:
    """FORMED → TESTED when subsequent bar wick re-enters [bottom, top]."""
    bars = _bullish_ob_then_broken()
    # Add bar 13 that wicks back up into the breaker zone.
    bars.append(_bar(13, "96", "101", "95", "97"))  # high=101 enters [100, 102]
    breakers = _det().scan_closed_bars(bars)
    bearish_br = next(b for b in breakers if b.direction == FVGDirection.BEARISH)
    assert bearish_br.state in {
        BreakerState.TESTED,
        BreakerState.VALIDATED,
        BreakerState.INVALIDATED,
    }


def test_t10_breaker_tested_to_validated_on_reaction() -> None:
    """TESTED → VALIDATED when close moves past ce by ≥ 50% of size in breaker direction.

    BEARISH breaker (resistance): validate when close ≤ bottom (ce - size/2 = bottom).
    """
    bars = _bullish_ob_then_broken()
    # bar 13: wick into [100, 102] zone (TESTED)
    bars.append(_bar(13, "97", "101", "96", "98"))
    # bar 14: close drops well below bottom (validated reaction off resistance)
    bars.append(_bar(14, "98", "99", "92", "93"))  # close=93 < bottom=100, well past ce
    breakers = _det().scan_closed_bars(bars)
    bearish_br = next(b for b in breakers if b.direction == FVGDirection.BEARISH)
    # Either VALIDATED (clean reaction) or INVALIDATED (close < bottom is the invalidate edge)
    # Note: for BEARISH breaker, INVALIDATE = close > top. close=93 < bottom is the
    # validation edge, NOT the invalidate edge.
    assert bearish_br.state == BreakerState.VALIDATED


def test_t11_breaker_invalidated_on_close_through() -> None:
    """FORMED → INVALIDATED when close goes through the OPPOSITE side.

    BEARISH breaker (resistance): invalidate when close > top (price closed
    above the resistance zone — broken upward).
    """
    bars = _bullish_ob_then_broken()
    # OB.high ≈ 102. After break (bar 12 close=96), price reverses up and closes > 102.
    bars.append(_bar(13, "97", "108", "96", "107"))  # close=107 > top=102
    breakers = _det().scan_closed_bars(bars)
    bearish_br = next(b for b in breakers if b.direction == FVGDirection.BEARISH)
    assert bearish_br.state == BreakerState.INVALIDATED


def test_t12_state_history_records_transitions() -> None:
    """state_history captures FORMED + any subsequent transitions in order."""
    bars = _bullish_ob_then_broken()
    bars.append(_bar(13, "96", "101", "95", "97"))  # TESTED
    bars.append(_bar(14, "97", "98", "92", "93"))  # VALIDATED
    breakers = _det().scan_closed_bars(bars)
    bearish_br = next(b for b in breakers if b.direction == FVGDirection.BEARISH)
    states = [s for s, _ in bearish_br.state_history]
    assert states[0] == BreakerState.FORMED
    # Any subsequent transitions are appended in chronological order.
    for idx in range(1, len(states)):
        prev_ts = bearish_br.state_history[idx - 1][1]
        curr_ts = bearish_br.state_history[idx][1]
        assert curr_ts >= prev_ts


# ---------------------------------------------------------------------------
# Pydantic schema validators
# ---------------------------------------------------------------------------


def test_t13_geometry_validator_top_must_exceed_bottom() -> None:
    """BreakerBlock validator rejects top ≤ bottom."""
    with pytest.raises(ValidationError, match=r"top.*must be > bottom"):
        BreakerBlock(
            parent_ob_id=uuid4(),
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BEARISH,
            top=Decimal("100"),
            bottom=Decimal("100"),  # == top → invalid
            formed_ts=_T0,
            parent_ob_displacement_id=uuid4(),
        )


def test_t14_illegal_transition_validated_to_tested() -> None:
    """transition() raises IllegalBreakerTransitionError for backward / skip moves."""
    br = _make_breaker(state=BreakerState.VALIDATED, state_history=[(BreakerState.VALIDATED, _T0)])
    with pytest.raises(IllegalBreakerTransitionError):
        br.transition(BreakerState.TESTED, _T0 + timedelta(minutes=5))


def test_t15_illegal_transition_formed_to_validated_skip() -> None:
    """FORMED cannot skip directly to VALIDATED — must go via TESTED."""
    br = _make_breaker(state=BreakerState.FORMED)
    with pytest.raises(IllegalBreakerTransitionError):
        br.transition(BreakerState.VALIDATED, _T0 + timedelta(minutes=5))


# ---------------------------------------------------------------------------
# Quality flags
# ---------------------------------------------------------------------------


def test_t16_quality_flags_default_to_unknown_or_false() -> None:
    """Decision #21 / #26 — None convention for backfilled flags."""
    br = _make_breaker()
    assert br.mss_confirmed is None  # Phase 4 backfill
    assert br.htf_aligned is None  # Phase 7 backfill
    assert br.in_killzone is None  # Phase 5 backfill
    assert br.at_htf_pda is None  # Phase 5 backfill
    assert br.parent_had_stop_hunt is False  # carry-over default


def test_t17_parent_had_stop_hunt_carried_from_ob() -> None:
    """parent_had_stop_hunt copies parent OB.had_stop_hunt_through_ob at emission."""
    parent_ob = OrderBlock(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=FVGDirection.BULLISH,
        cluster_first_ts=_T0,
        cluster_last_ts=_T0,
        cluster_size=1,
        high=Decimal("102"),
        low=Decimal("100"),
        cluster_last_open=Decimal("101"),
        displacement_id=uuid4(),
        displacement_bar_ts=_T0 + timedelta(minutes=5),
        displacement_bar_close=Decimal("105"),
        state=OBState.BROKEN,
        state_history=[(OBState.ACTIVE, _T0), (OBState.BROKEN, _T0 + timedelta(minutes=10))],
        had_stop_hunt_through_ob=True,
    )
    breakers = _det().derive_from_obs([parent_ob], [])
    assert len(breakers) == 1
    assert breakers[0].parent_had_stop_hunt is True


# ---------------------------------------------------------------------------
# Properties (ce, size)
# ---------------------------------------------------------------------------


def test_t18_ce_and_size_properties() -> None:
    """ce = (top + bottom) / 2; size = top - bottom."""
    br = _make_breaker(top=Decimal("110"), bottom=Decimal("100"))
    assert br.ce == Decimal("105")
    assert br.size == Decimal("10")


# ---------------------------------------------------------------------------
# Input invariants
# ---------------------------------------------------------------------------


def test_t19_empty_bars_returns_empty() -> None:
    assert _det().scan_closed_bars([]) == []


def test_t20_mixed_symbols_raises() -> None:
    bars = [
        _bar(0, "100", "101", "99", "100", symbol="MNQ"),
        _bar(1, "100", "101", "99", "99", symbol="ES"),
    ]
    with pytest.raises(PDAInputError):
        _det().scan_closed_bars(bars)


def test_t21_displacement_id_is_uuid() -> None:
    """parent_ob_displacement_id is a UUID inherited from parent OB."""
    breakers = _det().scan_closed_bars(_bullish_ob_then_broken())
    if breakers:
        assert isinstance(breakers[0].parent_ob_displacement_id, UUID)
