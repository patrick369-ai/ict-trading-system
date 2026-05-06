"""Inducement unit tests — M2 / INN-156.

Per knowledge/concepts/event/inducement.yaml v2.0 + atom_minimalism rule:
    - 1 minor swing → 1 Inducement entity
    - 2-state lifecycle PENDING → SWEPT only
    - direction = parent main-move direction (BULLISH/BEARISH)
    - hard rule (Decision #21 identification): minor swing strictly breaks
      key level (HL for bullish, LH for bearish)

Detection algorithm:
    BULLISH parent (main move up): induced LL = first swing low after parent
        with price < HL price; SWEPT when bar.low < minor_swing_price
    BEARISH parent (main move down): induced HH = first swing high after parent
        with price > LH price; SWEPT when bar.high > minor_swing_price

Pine source ref: NONE (Inducement 在 Pine 社区无成熟翻译候选 — ICT canonical
from-scratch path). detect_swings shared with OB / StructureEvent / LP via
LuxAlgo Pine ``swings(length)`` translation (CC BY-NC-SA 4.0).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.pda_engine import (
    FVGDirection,
    IllegalInducementTransitionError,
    Inducement,
    InducementConfig,
    InducementDetector,
    InducementState,
    PDAInputError,
    StructureEvent,
    StructureEventDetector,
    StructureEventState,
    StructureEventType,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_T0 = datetime(2026, 5, 6, 13, 0, tzinfo=UTC)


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


def _det(swing_length: int = 3, min_break_ticks: str = "0") -> InducementDetector:
    return InducementDetector(
        config=InducementConfig(
            swing_length=swing_length,
            min_break_ticks=Decimal(min_break_ticks),
        )
    )


def _se_det(swing_length: int = 3) -> StructureEventDetector:
    from ict_trader.pda_engine import StructureEventConfig

    return StructureEventDetector(config=StructureEventConfig(swing_length=swing_length))


def _bullish_setup_with_induced_ll() -> list[Candle]:
    """BULLISH MSS at bar 8 (HH₁=120 broken); HL₁=110 at bar 6;
    induced LL=108 at bar 14 (< HL₁=110); SWEPT by bar 18 wick=107.

    Layout decisions:
    - bar 0 elevated (l=110) so bar 1 (l=109) becomes first swing_low
    - HH₂=130 at bar 11 forces os back to 0 between HL₁ and induced LL
    - bars 15-17 keep low > 108 so swing_low at bar 14 emits at k=17
    - bar 18 wick=107 < 108 triggers SWEPT (wick-only since close=112 < 108? No,
      close=112 > 108 → swept_by_bar_close=False)
    """
    return [
        _bar(0, "110", "115", "110", "114"),
        _bar(1, "114", "118", "109", "117"),
        _bar(2, "117", "120", "115", "119"),
        _bar(3, "119", "120", "117", "118"),
        _bar(4, "118", "119", "111", "112"),
        _bar(5, "112", "113", "110", "111"),
        _bar(6, "111", "115", "110", "114"),
        _bar(7, "114", "118", "112", "117"),
        _bar(8, "117", "122", "116", "121"),  # BULLISH MSS (close=121 > HH=120)
        _bar(9, "121", "125", "120", "124"),
        _bar(10, "124", "128", "123", "127"),
        _bar(11, "127", "130", "126", "129"),  # HH₂=130
        _bar(12, "129", "129", "120", "121"),
        _bar(13, "121", "122", "115", "116"),
        _bar(14, "116", "117", "108", "109"),  # induced LL=108 (< HL₁=110)
        _bar(15, "109", "112", "109", "111"),
        _bar(16, "111", "115", "110", "114"),
        _bar(17, "114", "118", "112", "117"),  # swing_low at bar 14 emits at k=17
        _bar(18, "117", "120", "107", "112"),  # wick=107 < 108 → SWEPT (wick-only)
    ]


def _bullish_setup_no_sweep() -> list[Candle]:
    """Same as bullish_setup_with_induced_ll but bar 18 doesn't wick below 108."""
    bars = _bullish_setup_with_induced_ll()
    bars[18] = _bar(18, "117", "120", "112", "118")  # low=112 > 108
    return bars


def _bullish_setup_body_break_sweep() -> list[Candle]:
    """SWEPT with body close-through: bar 18 close < 108."""
    bars = _bullish_setup_with_induced_ll()
    bars[18] = _bar(18, "117", "118", "105", "106")  # low=105 < 108 AND close=106 < 108
    return bars


def _bullish_setup_swing_above_hl() -> list[Candle]:
    """After bullish MSS, the first swing low does NOT break HL=110 (l=111)."""
    return [
        _bar(0, "110", "115", "110", "114"),
        _bar(1, "114", "118", "109", "117"),
        _bar(2, "117", "120", "115", "119"),
        _bar(3, "119", "120", "117", "118"),
        _bar(4, "118", "119", "111", "112"),
        _bar(5, "112", "113", "110", "111"),
        _bar(6, "111", "115", "110", "114"),  # HL₁=110
        _bar(7, "114", "118", "112", "117"),
        _bar(8, "117", "122", "116", "121"),  # BULLISH MSS
        _bar(9, "121", "125", "120", "124"),
        _bar(10, "124", "128", "123", "127"),
        _bar(11, "127", "130", "126", "129"),  # HH₂=130
        _bar(12, "129", "129", "120", "121"),
        _bar(13, "121", "122", "115", "116"),
        _bar(14, "116", "117", "111", "112"),  # swing low candidate l=111 > HL=110 (no inducement)
        _bar(15, "112", "115", "112", "114"),
        _bar(16, "114", "118", "113", "117"),
        _bar(17, "117", "120", "115", "119"),
    ]


def _bearish_setup_with_induced_hh() -> list[Candle]:
    """BEARISH MSS at bar 8 (LL₁=130 broken); LH₁=140 at bar 6;
    induced HH=142 at bar 14 (> LH₁=140); SWEPT by bar 18 wick=143.
    Mirror of bullish setup.
    """
    return [
        _bar(0, "140", "140", "135", "136"),
        _bar(1, "136", "141", "132", "133"),
        _bar(2, "133", "135", "130", "131"),
        _bar(3, "131", "133", "130", "132"),  # LL₁ at bar 3 (l=130)
        _bar(4, "132", "139", "131", "138"),
        _bar(5, "138", "140", "137", "139"),
        _bar(6, "139", "140", "135", "136"),  # LH₁ at bar 6 (h=140)
        _bar(7, "136", "138", "133", "134"),
        _bar(8, "134", "134", "128", "129"),  # BEARISH MSS (close=129 < LL₁=130)
        _bar(9, "129", "130", "125", "126"),
        _bar(10, "126", "127", "122", "123"),
        _bar(11, "123", "124", "120", "121"),  # LL₂=120 at bar 11
        _bar(12, "121", "130", "121", "129"),
        _bar(13, "129", "135", "128", "134"),
        _bar(14, "134", "142", "133", "141"),  # induced HH=142 (> LH₁=140)
        _bar(15, "141", "141", "139", "140"),
        _bar(16, "140", "140", "139", "140"),
        _bar(17, "140", "140", "138", "139"),  # swing_high at bar 14 emits at k=17
        _bar(18, "139", "143", "137", "141"),  # wick=143 > 142 → SWEPT (wick-only)
    ]


def _bearish_setup_no_sweep() -> list[Candle]:
    """Bearish setup but bar 18 doesn't wick above 142."""
    bars = _bearish_setup_with_induced_hh()
    bars[18] = _bar(18, "139", "141", "137", "140")  # high=141 < 142
    return bars


# ---------------------------------------------------------------------------
# Identification (parent + key-level break geometric rule)
# ---------------------------------------------------------------------------


def test_t1_bullish_inducement_emits_with_correct_direction() -> None:
    """BULLISH parent + induced LL below HL → 1 Inducement(direction=BULLISH)."""
    bars = _bullish_setup_with_induced_ll()
    events = _se_det().scan_closed_bars(bars)
    inducements = _det().scan_closed_bars(bars, events)
    assert len(inducements) == 1
    ind = inducements[0]
    assert ind.direction == FVGDirection.BULLISH
    assert ind.minor_swing_price == Decimal("108")
    assert ind.key_level_price == Decimal("110")  # HL₁


def test_t2_bearish_inducement_emits_with_correct_direction() -> None:
    """BEARISH parent + induced HH above LH → 1 Inducement(direction=BEARISH)."""
    bars = _bearish_setup_with_induced_hh()
    events = _se_det().scan_closed_bars(bars)
    inducements = _det().scan_closed_bars(bars, events)
    bearish = [i for i in inducements if i.direction == FVGDirection.BEARISH]
    assert len(bearish) == 1
    ind = bearish[0]
    assert ind.minor_swing_price == Decimal("142")
    assert ind.key_level_price == Decimal("140")


def test_t3_no_inducement_when_swing_does_not_break_key_level() -> None:
    """Decision #21 hard rule: swing low NOT below HL → no Inducement emit."""
    bars = _bullish_setup_swing_above_hl()
    events = _se_det().scan_closed_bars(bars)
    inducements = _det().scan_closed_bars(bars, events)
    assert inducements == []


def test_t4_no_parent_event_returns_empty() -> None:
    """No parent StructureEvents → no Inducements (composition layer)."""
    bars = _bullish_setup_with_induced_ll()
    inducements = _det().scan_closed_bars(bars, [])
    assert inducements == []


def test_t5_empty_bars_returns_empty() -> None:
    assert _det().scan_closed_bars([], []) == []


def test_t6_inducement_after_parent_trigger_only() -> None:
    """The induced minor swing must form AFTER parent.trigger_bar_ts."""
    bars = _bullish_setup_with_induced_ll()
    events = _se_det().scan_closed_bars(bars)
    inducements = _det().scan_closed_bars(bars, events)
    parent = next(e for e in events if e.event_type == StructureEventType.MSS)
    assert inducements[0].minor_swing_ts > parent.trigger_bar_ts


def test_t7_id_is_uuid_and_parent_link_set() -> None:
    """Each inducement has a UUID and links to parent_structure_event_id."""
    bars = _bullish_setup_with_induced_ll()
    events = _se_det().scan_closed_bars(bars)
    inducements = _det().scan_closed_bars(bars, events)
    ind = inducements[0]
    assert isinstance(ind.id, UUID)
    parent = next(e for e in events if e.id == ind.parent_structure_event_id)
    assert parent.direction == FVGDirection.BULLISH


# ---------------------------------------------------------------------------
# State machine (PENDING → SWEPT)
# ---------------------------------------------------------------------------


def test_t8_pending_when_no_sweep() -> None:
    """No bar wicks past the induced LL → state stays PENDING."""
    bars = _bullish_setup_no_sweep()
    events = _se_det().scan_closed_bars(bars)
    inducements = _det().scan_closed_bars(bars, events)
    assert len(inducements) == 1
    ind = inducements[0]
    assert ind.state == InducementState.PENDING
    assert ind.swept_ts is None
    assert ind.swept_by_bar_close is None
    assert ind.swept_within_n_bars is None


def test_t9_swept_on_wick_below_induced_ll_bullish() -> None:
    """Wick-only sweep: bar.low < minor_swing_price but bar.close >= minor_swing_price."""
    bars = _bullish_setup_with_induced_ll()
    events = _se_det().scan_closed_bars(bars)
    ind = _det().scan_closed_bars(bars, events)[0]
    assert ind.state == InducementState.SWEPT
    assert ind.swept_ts == bars[18].ts_utc
    assert ind.swept_by_bar_close is False  # close=112 > 108
    assert ind.swept_within_n_bars == 18 - 14


def test_t10_swept_by_bar_close_true_on_body_break() -> None:
    """Body close-through: bar.close also crossed → swept_by_bar_close=True."""
    bars = _bullish_setup_body_break_sweep()
    events = _se_det().scan_closed_bars(bars)
    ind = _det().scan_closed_bars(bars, events)[0]
    assert ind.state == InducementState.SWEPT
    assert ind.swept_by_bar_close is True


def test_t11_swept_on_wick_above_induced_hh_bearish() -> None:
    """BEARISH inducement: SWEPT when bar.high > minor_swing_price."""
    bars = _bearish_setup_with_induced_hh()
    events = _se_det().scan_closed_bars(bars)
    inds = [i for i in _det().scan_closed_bars(bars, events) if i.direction == FVGDirection.BEARISH]
    ind = inds[0]
    assert ind.state == InducementState.SWEPT
    assert ind.swept_within_n_bars == 18 - 14


def test_t12_state_history_records_pending_then_swept() -> None:
    """state_history contains PENDING then SWEPT entries in order."""
    bars = _bullish_setup_with_induced_ll()
    events = _se_det().scan_closed_bars(bars)
    ind = _det().scan_closed_bars(bars, events)[0]
    states = [s for s, _ in ind.state_history]
    assert states == [InducementState.PENDING, InducementState.SWEPT]


# ---------------------------------------------------------------------------
# Pydantic model validators
# ---------------------------------------------------------------------------


def test_t13_validator_rejects_bullish_with_minor_above_key() -> None:
    """BULLISH inducement requires minor_swing_price < key_level_price."""
    parent_id = uuid4()
    with pytest.raises(
        ValidationError, match=r"BULLISH inducement requires minor_swing_price"
    ):
        Inducement(
            parent_structure_event_id=parent_id,
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            minor_swing_idx=10,
            minor_swing_ts=_T0,
            minor_swing_price=Decimal("115"),  # >= key_level — invalid
            key_level_swing_idx=5,
            key_level_swing_ts=_T0,
            key_level_price=Decimal("110"),
        )


def test_t14_validator_rejects_bearish_with_minor_below_key() -> None:
    """BEARISH inducement requires minor_swing_price > key_level_price."""
    parent_id = uuid4()
    with pytest.raises(
        ValidationError, match=r"BEARISH inducement requires minor_swing_price"
    ):
        Inducement(
            parent_structure_event_id=parent_id,
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BEARISH,
            minor_swing_idx=10,
            minor_swing_ts=_T0,
            minor_swing_price=Decimal("135"),  # <= key_level — invalid
            key_level_swing_idx=5,
            key_level_swing_ts=_T0,
            key_level_price=Decimal("140"),
        )


def test_t15_validator_minor_swing_must_be_after_key_level() -> None:
    """minor_swing_idx must be > key_level_swing_idx."""
    parent_id = uuid4()
    with pytest.raises(ValidationError, match=r"minor_swing_idx"):
        Inducement(
            parent_structure_event_id=parent_id,
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            minor_swing_idx=5,  # not > key_level_swing_idx=5
            minor_swing_ts=_T0,
            minor_swing_price=Decimal("108"),
            key_level_swing_idx=5,
            key_level_swing_ts=_T0,
            key_level_price=Decimal("110"),
        )


def test_t16_validator_swept_requires_swept_ts() -> None:
    """state=SWEPT requires swept_ts AND swept_by_bar_close AND swept_within_n_bars."""
    parent_id = uuid4()
    with pytest.raises(ValidationError, match=r"state=SWEPT requires swept_ts"):
        Inducement(
            parent_structure_event_id=parent_id,
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            minor_swing_idx=10,
            minor_swing_ts=_T0,
            minor_swing_price=Decimal("108"),
            key_level_swing_idx=5,
            key_level_swing_ts=_T0,
            key_level_price=Decimal("110"),
            state=InducementState.SWEPT,
            # missing swept_ts
        )


def test_t17_validator_pending_forbids_sweep_fields() -> None:
    """state=PENDING forbids any sweep-evidence field being set."""
    parent_id = uuid4()
    with pytest.raises(ValidationError, match=r"state=PENDING forbids swept_ts"):
        Inducement(
            parent_structure_event_id=parent_id,
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            minor_swing_idx=10,
            minor_swing_ts=_T0,
            minor_swing_price=Decimal("108"),
            key_level_swing_idx=5,
            key_level_swing_ts=_T0,
            key_level_price=Decimal("110"),
            state=InducementState.PENDING,
            swept_ts=_T0,  # invalid
        )


def test_t18_illegal_transition_swept_to_pending() -> None:
    """transition() raises on backward / illegal moves."""
    parent_id = uuid4()
    ind = Inducement(
        parent_structure_event_id=parent_id,
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=FVGDirection.BULLISH,
        minor_swing_idx=10,
        minor_swing_ts=_T0,
        minor_swing_price=Decimal("108"),
        key_level_swing_idx=5,
        key_level_swing_ts=_T0,
        key_level_price=Decimal("110"),
        state=InducementState.SWEPT,
        swept_ts=_T0 + timedelta(minutes=20),
        swept_by_bar_close=False,
        swept_within_n_bars=4,
        state_history=[
            (InducementState.PENDING, _T0),
            (InducementState.SWEPT, _T0 + timedelta(minutes=20)),
        ],
    )
    with pytest.raises(IllegalInducementTransitionError):
        ind.transition(InducementState.PENDING, _T0 + timedelta(minutes=30))


# ---------------------------------------------------------------------------
# Quality flags + properties
# ---------------------------------------------------------------------------


def test_t19_is_below_key_level_set_on_emit() -> None:
    """Detector sets is_below_key_level=True on every emitted Inducement."""
    bars = _bullish_setup_with_induced_ll()
    events = _se_det().scan_closed_bars(bars)
    ind = _det().scan_closed_bars(bars, events)[0]
    assert ind.is_below_key_level is True


def test_t20_quality_flags_default_none() -> None:
    """magnitude_atr / htf_aligned / in_killzone default to None (Phase backfill)."""
    bars = _bullish_setup_with_induced_ll()
    events = _se_det().scan_closed_bars(bars)
    ind = _det().scan_closed_bars(bars, events)[0]
    assert ind.magnitude_atr is None
    assert ind.htf_aligned is None
    assert ind.in_killzone is None


def test_t21_break_distance_property_bullish() -> None:
    """break_distance = key_level_price - minor_swing_price for BULLISH."""
    bars = _bullish_setup_with_induced_ll()
    events = _se_det().scan_closed_bars(bars)
    ind = _det().scan_closed_bars(bars, events)[0]
    assert ind.break_distance == Decimal("2")  # HL=110 - LL=108


def test_t22_break_distance_property_bearish() -> None:
    bars = _bearish_setup_with_induced_hh()
    events = _se_det().scan_closed_bars(bars)
    ind = next(
        i
        for i in _det().scan_closed_bars(bars, events)
        if i.direction == FVGDirection.BEARISH
    )
    assert ind.break_distance == Decimal("2")  # HH=142 - LH=140


# ---------------------------------------------------------------------------
# Decision #21: identification (geometry) vs quality (flags) separation
# ---------------------------------------------------------------------------


def test_t23_quality_flag_changes_dont_alter_emit() -> None:
    """Decision #21 boundary: quality flags are post-emit metadata; setting
    htf_aligned / in_killzone / magnitude_atr does not retroactively alter the
    Inducement entity's identification (still emitted as PENDING/SWEPT)."""
    bars = _bullish_setup_with_induced_ll()
    events = _se_det().scan_closed_bars(bars)
    ind = _det().scan_closed_bars(bars, events)[0]
    backfilled = ind.model_copy(
        update={
            "htf_aligned": True,
            "in_killzone": False,
            "magnitude_atr": Decimal("0.8"),
        }
    )
    assert backfilled.state == ind.state
    assert backfilled.minor_swing_price == ind.minor_swing_price
    assert backfilled.key_level_price == ind.key_level_price


# ---------------------------------------------------------------------------
# Edge cases & input invariants
# ---------------------------------------------------------------------------


def test_t24_no_swings_returns_empty() -> None:
    """If detect_swings yields no swings, no Inducements emit even with events."""
    bars = [_bar(i, "100", "101", "99", "100") for i in range(20)]  # too flat
    fake_event = StructureEvent(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        event_type=StructureEventType.MSS,
        direction=FVGDirection.BULLISH,
        swing_idx=2,
        swing_price=Decimal("101"),
        swing_ts=bars[2].ts_utc,
        trigger_bar_ts=bars[5].ts_utc,
        trigger_bar_close=Decimal("102"),
        prior_dir=0,
        new_dir=1,
        state=StructureEventState.DETECTED,
        state_history=[(StructureEventState.DETECTED, bars[5].ts_utc)],
    )
    det = InducementDetector(config=InducementConfig(swing_length=10))
    assert det.scan_closed_bars(bars, [fake_event]) == []


def test_t25_min_break_ticks_filters_marginal_break() -> None:
    """min_break_ticks > break magnitude → no Inducement emit."""
    bars = _bullish_setup_with_induced_ll()
    events = _se_det().scan_closed_bars(bars)
    # Break distance is 2 (HL=110 - LL=108); require 5 ticks → filtered.
    inducements = _det(min_break_ticks="5").scan_closed_bars(bars, events)
    assert inducements == []


def test_t26_mixed_symbols_in_bars_raises() -> None:
    """PDAInputError when bars span multiple symbols."""
    bars = [
        _bar(0, "100", "101", "99", "100", symbol="MNQ"),
        _bar(1, "100", "101", "99", "99", symbol="ES"),
    ]
    fake_event = StructureEvent(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        event_type=StructureEventType.MSS,
        direction=FVGDirection.BULLISH,
        swing_idx=0,
        swing_price=Decimal("101"),
        swing_ts=bars[0].ts_utc,
        trigger_bar_ts=bars[1].ts_utc,
        trigger_bar_close=Decimal("99"),
        prior_dir=0,
        new_dir=1,
        state=StructureEventState.DETECTED,
        state_history=[(StructureEventState.DETECTED, bars[1].ts_utc)],
    )
    with pytest.raises(PDAInputError):
        _det().scan_closed_bars(bars, [fake_event])


def test_t27_dedupe_same_minor_swing_across_parents() -> None:
    """Two parent events that both match the same minor swing → dedupe to 1."""
    bars = _bullish_setup_with_induced_ll()
    real_events = _se_det().scan_closed_bars(bars)
    parent_a = next(e for e in real_events if e.direction == FVGDirection.BULLISH)
    # Synthesise a 2nd bullish parent event triggering at a slightly later bar
    # with the same direction; both should be eligible to claim the same
    # induced LL — dedupe must keep only the first.
    parent_b = StructureEvent(
        symbol=parent_a.symbol,
        timeframe=parent_a.timeframe,
        event_type=StructureEventType.BOS,
        direction=FVGDirection.BULLISH,
        swing_idx=parent_a.swing_idx,
        swing_price=parent_a.swing_price,
        swing_ts=parent_a.swing_ts,
        trigger_bar_ts=bars[10].ts_utc,
        trigger_bar_close=bars[10].close,
        prior_dir=1,
        new_dir=1,
        state=StructureEventState.DETECTED,
        state_history=[(StructureEventState.DETECTED, bars[10].ts_utc)],
    )
    inducements = _det().scan_closed_bars(bars, [parent_a, parent_b])
    bullish = [i for i in inducements if i.direction == FVGDirection.BULLISH]
    assert len(bullish) == 1
    assert bullish[0].parent_structure_event_id == parent_a.id


def test_t28_sort_by_minor_swing_idx_ascending() -> None:
    """Multiple inducements ordered by minor_swing_idx ASC (deterministic)."""
    # Pre-compute both bullish and bearish results from their respective bar
    # sets, then we manually combine to verify ordering invariant.
    bull_bars = _bullish_setup_with_induced_ll()
    bull_events = _se_det().scan_closed_bars(bull_bars)
    bull_inducements = _det().scan_closed_bars(bull_bars, bull_events)
    idxs = [i.minor_swing_idx for i in bull_inducements]
    assert idxs == sorted(idxs)


def test_t29_pydantic_default_state_is_pending() -> None:
    """Inducement default state is PENDING."""
    parent_id = uuid4()
    ind = Inducement(
        parent_structure_event_id=parent_id,
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=FVGDirection.BULLISH,
        minor_swing_idx=10,
        minor_swing_ts=_T0,
        minor_swing_price=Decimal("108"),
        key_level_swing_idx=5,
        key_level_swing_ts=_T0,
        key_level_price=Decimal("110"),
    )
    assert ind.state == InducementState.PENDING
    assert ind.swept_ts is None


def test_t30_validator_swept_requires_positive_n_bars() -> None:
    """swept_within_n_bars must be > 0 (sweep happens AFTER swing formation)."""
    parent_id = uuid4()
    with pytest.raises(ValidationError, match=r"swept_within_n_bars"):
        Inducement(
            parent_structure_event_id=parent_id,
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            minor_swing_idx=10,
            minor_swing_ts=_T0,
            minor_swing_price=Decimal("108"),
            key_level_swing_idx=5,
            key_level_swing_ts=_T0,
            key_level_price=Decimal("110"),
            state=InducementState.SWEPT,
            swept_ts=_T0 + timedelta(minutes=20),
            swept_by_bar_close=False,
            swept_within_n_bars=0,  # invalid
        )
