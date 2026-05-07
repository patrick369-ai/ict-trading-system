"""SMT Divergence unit tests — M2 / INN-164.

Per knowledge/concepts/event/smt_divergence.yaml v2.0 + atom_minimalism rule:
    - 1 divergent swing pair → 1 SMTDivergence entity
    - 2-state lifecycle PENDING → CONFIRMED only
    - direction = expected primary reversal direction (BEARISH/BULLISH)
    - hard rule (Decision #21 identification):
        BEARISH SMT — primary_b > primary_a (new HH) AND
                      secondary_b ≤ secondary_a (failed to confirm)
        BULLISH SMT — primary_b < primary_a (new LL) AND
                      secondary_b ≥ secondary_a (failed to confirm)

Detection algorithm:
    BEARISH: walk primary swings_high pairs;新 HH 时配对 secondary swings_high;
        若 secondary 未同步创新 HH → emit;CONFIRMED 当 primary close < primary
        opposing swing low (between primary_a and primary_b)
    BULLISH: 镜像;CONFIRMED 当 primary close > primary opposing swing high

Pine source ref: NONE (跨市场 SMT 在 Pine 社区无成熟翻译候选 — ICT canonical
from-scratch path). detect_swings shared with OB / StructureEvent / LP /
Inducement detectors via LuxAlgo Pine ``swings(length)`` translation
(CC BY-NC-SA 4.0).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.pda_engine import (
    FVGDirection,
    IllegalSMTDivergenceTransitionError,
    PDAInputError,
    SMTDivergence,
    SMTDivergenceConfig,
    SMTDivergenceDetector,
    SMTDivergenceState,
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
    swing_length: int = 3,
    pairing_window_bars: int = 5,
) -> SMTDivergenceDetector:
    return SMTDivergenceDetector(
        config=SMTDivergenceConfig(
            swing_length=swing_length,
            pairing_window_bars=pairing_window_bars,
        )
    )


# Bearish SMT — primary (NQ) makes HH₂=130; secondary (ES) only LH=118.
# Primary HH₁=120 at idx 3, HL₁=104 at idx 6, HH₂=130 at idx 9.
# Confirmation at bar 13 (close=103 < HL=104).
def _bearish_primary_bars(symbol: str = "MNQ") -> list[Candle]:
    return [
        _bar(0, "85", "86", "80", "85", symbol=symbol),
        _bar(1, "85", "95", "84", "94", symbol=symbol),
        _bar(2, "94", "115", "93", "114", symbol=symbol),
        _bar(3, "114", "120", "113", "119", symbol=symbol),  # HH₁=120
        _bar(4, "119", "119", "110", "111", symbol=symbol),
        _bar(5, "111", "112", "106", "107", symbol=symbol),
        _bar(6, "107", "108", "104", "105", symbol=symbol),  # HL₁=104
        _bar(7, "105", "118", "105", "117", symbol=symbol),
        _bar(8, "117", "125", "116", "124", symbol=symbol),
        _bar(9, "124", "130", "123", "129", symbol=symbol),  # HH₂=130
        _bar(10, "129", "129", "118", "119", symbol=symbol),
        _bar(11, "119", "120", "113", "114", symbol=symbol),
        _bar(12, "114", "115", "108", "109", symbol=symbol),
        _bar(13, "109", "110", "100", "103", symbol=symbol),  # close=103 < HL₁=104 → CONFIRMED
    ]


def _bearish_secondary_bars(symbol: str = "MES") -> list[Candle]:
    """Same bars 0..8 as primary; bar 9 only reaches h=118 (LH, fails to confirm)."""
    return [
        _bar(0, "85", "86", "80", "85", symbol=symbol),
        _bar(1, "85", "95", "84", "94", symbol=symbol),
        _bar(2, "94", "115", "93", "114", symbol=symbol),
        _bar(3, "114", "120", "113", "119", symbol=symbol),  # HH₁=120 same
        _bar(4, "119", "119", "110", "111", symbol=symbol),
        _bar(5, "111", "112", "106", "107", symbol=symbol),
        _bar(6, "107", "108", "104", "105", symbol=symbol),
        _bar(7, "105", "117", "105", "116", symbol=symbol),
        _bar(8, "116", "117", "115", "116", symbol=symbol),
        _bar(9, "116", "118", "115", "117", symbol=symbol),  # LH₂=118 < HH₁=120 (fails)
        _bar(10, "117", "117", "110", "111", symbol=symbol),
        _bar(11, "111", "115", "108", "109", symbol=symbol),
        _bar(12, "109", "110", "105", "106", symbol=symbol),
        _bar(13, "106", "108", "102", "104", symbol=symbol),
    ]


def _bearish_secondary_confirmed_bars(symbol: str = "MES") -> list[Candle]:
    """Secondary ALSO makes new HH (h=125 > 120) — no SMT."""
    bars = _bearish_secondary_bars(symbol=symbol)
    bars[9] = _bar(9, "117", "125", "116", "124", symbol=symbol)  # HH₂=125 > 120
    bars[10] = _bar(10, "124", "124", "118", "119", symbol=symbol)
    bars[11] = _bar(11, "119", "120", "113", "114", symbol=symbol)
    bars[12] = _bar(12, "114", "115", "108", "109", symbol=symbol)
    return bars


def _bearish_primary_no_confirmation_bars(symbol: str = "MNQ") -> list[Candle]:
    """Primary HH₂ formed but no subsequent close < HL (PENDING stays)."""
    bars = _bearish_primary_bars(symbol=symbol)
    bars[13] = _bar(13, "109", "112", "108", "111", symbol=symbol)  # close=111 > HL=104
    return bars


# Bullish SMT — primary (NQ) makes LL₂=90; secondary (ES) only HL=95.
# Primary LL₁=94 at idx 6, LH₁=105 at idx 9, LL₂=90 at idx 12.
# Confirmation at bar 16 (close=107 > LH=105).
def _bullish_primary_bars(symbol: str = "MNQ") -> list[Candle]:
    return [
        _bar(0, "95", "95", "80", "84", symbol=symbol),
        _bar(1, "84", "95", "83", "94", symbol=symbol),
        _bar(2, "94", "100", "92", "99", symbol=symbol),
        _bar(3, "99", "110", "98", "109", symbol=symbol),  # LH₀=110
        _bar(4, "109", "109", "100", "101", symbol=symbol),
        _bar(5, "101", "102", "96", "97", symbol=symbol),
        _bar(6, "97", "98", "94", "96", symbol=symbol),  # LL₁=94
        _bar(7, "96", "100", "95", "99", symbol=symbol),
        _bar(8, "99", "103", "97", "102", symbol=symbol),
        _bar(9, "102", "105", "101", "104", symbol=symbol),  # LH₁=105
        _bar(10, "104", "104", "100", "101", symbol=symbol),
        _bar(11, "101", "102", "96", "97", symbol=symbol),
        _bar(12, "97", "98", "90", "91", symbol=symbol),  # LL₂=90 < LL₁=94
        _bar(13, "91", "97", "91", "96", symbol=symbol),
        _bar(14, "96", "99", "92", "98", symbol=symbol),
        _bar(15, "98", "105", "93", "104", symbol=symbol),  # close=104 not yet > 105
        _bar(16, "104", "108", "103", "107", symbol=symbol),  # close=107 > 105 → CONFIRMED
    ]


def _bullish_secondary_bars(symbol: str = "MES") -> list[Candle]:
    """Same as primary up to bar 11; bar 12 only reaches l=95 (HL, fails to confirm)."""
    return [
        _bar(0, "95", "95", "80", "84", symbol=symbol),
        _bar(1, "84", "95", "83", "94", symbol=symbol),
        _bar(2, "94", "100", "92", "99", symbol=symbol),
        _bar(3, "99", "110", "98", "109", symbol=symbol),
        _bar(4, "109", "109", "100", "101", symbol=symbol),
        _bar(5, "101", "102", "96", "97", symbol=symbol),
        _bar(6, "97", "98", "94", "96", symbol=symbol),  # LL₁=94 same
        _bar(7, "96", "100", "95", "99", symbol=symbol),
        _bar(8, "99", "103", "97", "102", symbol=symbol),
        _bar(9, "102", "105", "101", "104", symbol=symbol),
        _bar(10, "104", "104", "100", "101", symbol=symbol),
        _bar(11, "101", "102", "96", "97", symbol=symbol),
        _bar(12, "97", "98", "95", "96", symbol=symbol),  # HL=95 (NOT < 94, fails)
        _bar(13, "96", "97", "96", "96", symbol=symbol),
        _bar(14, "96", "99", "96", "98", symbol=symbol),
        _bar(15, "98", "105", "96", "104", symbol=symbol),
        _bar(16, "104", "108", "103", "107", symbol=symbol),
    ]


# ---------------------------------------------------------------------------
# Identification (geometric rule)
# ---------------------------------------------------------------------------


def test_t1_bearish_smt_emits_with_correct_direction() -> None:
    """primary new HH + secondary LH → 1 SMTDivergence(direction=BEARISH)."""
    primary = _bearish_primary_bars()
    secondary = _bearish_secondary_bars()
    events = _det().scan_closed_bars(primary, secondary)
    assert len(events) == 1
    e = events[0]
    assert e.direction == FVGDirection.BEARISH
    assert e.primary_swing_a_price == Decimal("120")  # HH₁
    assert e.primary_swing_b_price == Decimal("130")  # HH₂
    assert e.secondary_swing_a_price == Decimal("120")
    assert e.secondary_swing_b_price == Decimal("118")  # LH
    assert e.primary_opposing_swing_price == Decimal("104")  # HL
    assert e.primary_symbol == "MNQ"
    assert e.secondary_symbol == "MES"


def test_t2_bullish_smt_emits_with_correct_direction() -> None:
    """primary new LL + secondary HL → 1 SMTDivergence(direction=BULLISH)."""
    primary = _bullish_primary_bars()
    secondary = _bullish_secondary_bars()
    events = _det().scan_closed_bars(primary, secondary)
    bullish = [e for e in events if e.direction == FVGDirection.BULLISH]
    assert len(bullish) == 1
    e = bullish[0]
    assert e.primary_swing_a_price == Decimal("94")  # LL₁
    assert e.primary_swing_b_price == Decimal("90")  # LL₂
    assert e.secondary_swing_a_price == Decimal("94")
    assert e.secondary_swing_b_price == Decimal("95")  # HL
    assert e.primary_opposing_swing_price == Decimal("105")  # LH


def test_t3_no_smt_when_secondary_also_confirms_hh() -> None:
    """primary new HH + secondary ALSO new HH → no SMT."""
    primary = _bearish_primary_bars()
    secondary = _bearish_secondary_confirmed_bars()
    events = _det().scan_closed_bars(primary, secondary)
    assert events == []


def test_t4_no_smt_when_primary_does_not_make_new_extreme() -> None:
    """primary HH₂ is lower than HH₁ (LH, not new HH) → no SMT pair.

    Override bars 7-13 so primary makes only LH=119 at bar 9 (< HH₁=120) —
    detector walks consecutive swing-high pair (3, 9) and skips since
    119 NOT > 120 (primary failed to make new extreme).
    """
    primary = _bearish_primary_bars()
    primary[7] = _bar(7, "105", "110", "105", "109")
    primary[8] = _bar(8, "109", "115", "108", "114")
    primary[9] = _bar(9, "114", "119", "113", "118")  # LH=119 < HH₁=120
    primary[10] = _bar(10, "118", "118", "110", "111")
    primary[11] = _bar(11, "111", "115", "108", "109")
    primary[12] = _bar(12, "109", "110", "105", "106")
    primary[13] = _bar(13, "106", "108", "100", "103")
    secondary = _bearish_secondary_bars()
    events = _det().scan_closed_bars(primary, secondary)
    assert events == []


def test_t5_empty_primary_returns_empty() -> None:
    secondary = _bearish_secondary_bars()
    assert _det().scan_closed_bars([], secondary) == []


def test_t6_empty_secondary_returns_empty() -> None:
    primary = _bearish_primary_bars()
    assert _det().scan_closed_bars(primary, []) == []


def test_t7_id_is_uuid_and_symbols_distinct() -> None:
    primary = _bearish_primary_bars()
    secondary = _bearish_secondary_bars()
    e = _det().scan_closed_bars(primary, secondary)[0]
    assert isinstance(e.id, UUID)
    assert e.primary_symbol != e.secondary_symbol


# ---------------------------------------------------------------------------
# State machine (PENDING → CONFIRMED)
# ---------------------------------------------------------------------------


def test_t8_pending_when_no_confirmation_close() -> None:
    """no primary close < HL → state stays PENDING."""
    primary = _bearish_primary_no_confirmation_bars()
    secondary = _bearish_secondary_bars()
    events = _det().scan_closed_bars(primary, secondary)
    assert len(events) == 1
    e = events[0]
    assert e.state == SMTDivergenceState.PENDING
    assert e.confirmed_ts is None
    assert e.confirmed_bar_close is None
    assert e.confirmed_by_bar_close is None
    assert e.confirmed_within_n_bars is None


def test_t9_confirmed_on_close_below_opposing_low_bearish() -> None:
    """primary close < primary_opposing_swing_low → BEARISH SMT CONFIRMED."""
    primary = _bearish_primary_bars()
    secondary = _bearish_secondary_bars()
    e = _det().scan_closed_bars(primary, secondary)[0]
    assert e.state == SMTDivergenceState.CONFIRMED
    # bar 13 close=103 < HL=104
    assert e.confirmed_bar_close == Decimal("103")
    assert e.confirmed_ts == primary[13].ts_utc
    assert e.confirmed_by_bar_close is True
    assert e.confirmed_within_n_bars == 13 - 9


def test_t10_confirmed_on_close_above_opposing_high_bullish() -> None:
    """primary close > primary_opposing_swing_high → BULLISH SMT CONFIRMED."""
    primary = _bullish_primary_bars()
    secondary = _bullish_secondary_bars()
    bullish = [
        e
        for e in _det().scan_closed_bars(primary, secondary)
        if e.direction == FVGDirection.BULLISH
    ]
    e = bullish[0]
    assert e.state == SMTDivergenceState.CONFIRMED
    # bar 16 close=107 > LH=105
    assert e.confirmed_bar_close == Decimal("107")
    assert e.confirmed_within_n_bars == 16 - 12


def test_t11_state_history_records_pending_then_confirmed() -> None:
    primary = _bearish_primary_bars()
    secondary = _bearish_secondary_bars()
    e = _det().scan_closed_bars(primary, secondary)[0]
    states = [s for s, _ in e.state_history]
    assert states == [SMTDivergenceState.PENDING, SMTDivergenceState.CONFIRMED]


def test_t12_pairing_offset_bars_set_on_emit() -> None:
    """pairing_offset_bars = |primary_b.idx - secondary_b.idx|."""
    primary = _bearish_primary_bars()
    secondary = _bearish_secondary_bars()
    e = _det().scan_closed_bars(primary, secondary)[0]
    assert e.pairing_offset_bars == 0  # both swings at idx 9


# ---------------------------------------------------------------------------
# Pydantic model validators
# ---------------------------------------------------------------------------


def _valid_bearish_kwargs() -> dict[str, Any]:
    return {
        "primary_symbol": "MNQ",
        "secondary_symbol": "MES",
        "timeframe": Timeframe.M5,
        "direction": FVGDirection.BEARISH,
        "primary_swing_a_idx": 3,
        "primary_swing_a_ts": _T0,
        "primary_swing_a_price": Decimal("120"),
        "primary_swing_b_idx": 9,
        "primary_swing_b_ts": _T0 + timedelta(minutes=45),
        "primary_swing_b_price": Decimal("130"),
        "secondary_swing_a_idx": 3,
        "secondary_swing_a_ts": _T0,
        "secondary_swing_a_price": Decimal("120"),
        "secondary_swing_b_idx": 9,
        "secondary_swing_b_ts": _T0 + timedelta(minutes=45),
        "secondary_swing_b_price": Decimal("118"),
        "primary_opposing_swing_idx": 6,
        "primary_opposing_swing_ts": _T0 + timedelta(minutes=30),
        "primary_opposing_swing_price": Decimal("104"),
    }


def test_t13_validator_rejects_bearish_primary_b_le_a() -> None:
    """BEARISH SMT requires primary_swing_b_price > primary_swing_a_price."""
    kwargs = _valid_bearish_kwargs()
    kwargs["primary_swing_b_price"] = Decimal("119")  # not > 120
    with pytest.raises(
        ValidationError, match=r"BEARISH SMT requires primary_swing_b_price"
    ):
        SMTDivergence(**kwargs)


def test_t14_validator_rejects_bearish_secondary_confirmed() -> None:
    """BEARISH SMT requires secondary_swing_b_price ≤ secondary_swing_a_price."""
    kwargs = _valid_bearish_kwargs()
    kwargs["secondary_swing_b_price"] = Decimal("125")  # > 120 (confirmed)
    with pytest.raises(
        ValidationError, match=r"BEARISH SMT requires secondary_swing_b_price"
    ):
        SMTDivergence(**kwargs)


def test_t15_validator_rejects_bullish_primary_b_ge_a() -> None:
    """BULLISH SMT requires primary_swing_b_price < primary_swing_a_price."""
    kwargs = _valid_bearish_kwargs()
    kwargs["direction"] = FVGDirection.BULLISH
    kwargs["primary_swing_a_price"] = Decimal("100")
    kwargs["primary_swing_b_price"] = Decimal("101")  # not < 100
    kwargs["secondary_swing_a_price"] = Decimal("100")
    kwargs["secondary_swing_b_price"] = Decimal("100")
    kwargs["primary_opposing_swing_price"] = Decimal("110")
    with pytest.raises(
        ValidationError, match=r"BULLISH SMT requires primary_swing_b_price"
    ):
        SMTDivergence(**kwargs)


def test_t16_validator_rejects_swing_b_idx_not_after_swing_a() -> None:
    """primary_swing_b_idx must be > primary_swing_a_idx."""
    kwargs = _valid_bearish_kwargs()
    kwargs["primary_swing_b_idx"] = 3  # equal to a
    with pytest.raises(ValidationError, match=r"primary_swing_b_idx"):
        SMTDivergence(**kwargs)


def test_t17_validator_rejects_opposing_swing_outside_window() -> None:
    """primary_opposing_swing_idx must be strictly between primary_a and b."""
    kwargs = _valid_bearish_kwargs()
    kwargs["primary_opposing_swing_idx"] = 12  # > primary_b_idx=9
    with pytest.raises(ValidationError, match=r"primary_opposing_swing_idx"):
        SMTDivergence(**kwargs)


def test_t18_validator_rejects_bearish_opposing_above_primary_a() -> None:
    """BEARISH SMT opposing must be a swing LOW — price < primary_a price."""
    kwargs = _valid_bearish_kwargs()
    kwargs["primary_opposing_swing_price"] = Decimal("125")  # >= primary_a (120)
    with pytest.raises(
        ValidationError, match=r"BEARISH SMT primary_opposing_swing_price"
    ):
        SMTDivergence(**kwargs)


def test_t19_validator_confirmed_requires_confirmed_ts() -> None:
    """state=CONFIRMED requires confirmed_ts AND confirmed_bar_close AND ..."""
    kwargs = _valid_bearish_kwargs()
    kwargs["state"] = SMTDivergenceState.CONFIRMED
    # missing confirmed_ts
    with pytest.raises(ValidationError, match=r"state=CONFIRMED requires confirmed_ts"):
        SMTDivergence(**kwargs)


def test_t20_validator_pending_forbids_confirmation_fields() -> None:
    """state=PENDING forbids any confirmation-evidence field being set."""
    kwargs = _valid_bearish_kwargs()
    kwargs["state"] = SMTDivergenceState.PENDING
    kwargs["confirmed_ts"] = _T0 + timedelta(minutes=60)
    with pytest.raises(ValidationError, match=r"state=PENDING forbids confirmed_ts"):
        SMTDivergence(**kwargs)


def test_t21_validator_rejects_same_primary_secondary_symbol() -> None:
    """primary_symbol and secondary_symbol must differ."""
    kwargs = _valid_bearish_kwargs()
    kwargs["secondary_symbol"] = "MNQ"
    with pytest.raises(ValidationError, match=r"distinct primary_symbol"):
        SMTDivergence(**kwargs)


def test_t22_validator_confirmed_within_n_bars_must_be_positive() -> None:
    """confirmed_within_n_bars must be > 0."""
    kwargs = _valid_bearish_kwargs()
    kwargs["state"] = SMTDivergenceState.CONFIRMED
    kwargs["confirmed_ts"] = _T0 + timedelta(minutes=60)
    kwargs["confirmed_bar_close"] = Decimal("103")
    kwargs["confirmed_by_bar_close"] = True
    kwargs["confirmed_within_n_bars"] = 0  # invalid
    with pytest.raises(ValidationError, match=r"confirmed_within_n_bars"):
        SMTDivergence(**kwargs)


def test_t23_illegal_transition_confirmed_to_pending() -> None:
    """transition() raises on backward / illegal moves."""
    kwargs = _valid_bearish_kwargs()
    kwargs["state"] = SMTDivergenceState.CONFIRMED
    kwargs["confirmed_ts"] = _T0 + timedelta(minutes=60)
    kwargs["confirmed_bar_close"] = Decimal("103")
    kwargs["confirmed_by_bar_close"] = True
    kwargs["confirmed_within_n_bars"] = 4
    kwargs["state_history"] = [
        (SMTDivergenceState.PENDING, _T0 + timedelta(minutes=45)),
        (SMTDivergenceState.CONFIRMED, _T0 + timedelta(minutes=60)),
    ]
    e = SMTDivergence(**kwargs)
    with pytest.raises(IllegalSMTDivergenceTransitionError):
        e.transition(SMTDivergenceState.PENDING, _T0 + timedelta(minutes=70))


# ---------------------------------------------------------------------------
# Quality flags + properties
# ---------------------------------------------------------------------------


def test_t24_quality_flags_default_none() -> None:
    """correlation_coefficient / htf_aligned / in_killzone default to None."""
    primary = _bearish_primary_bars()
    secondary = _bearish_secondary_bars()
    e = _det().scan_closed_bars(primary, secondary)[0]
    assert e.correlation_coefficient is None
    assert e.htf_aligned is None
    assert e.in_killzone is None


def test_t25_primary_break_distance_property_bearish() -> None:
    """primary_break_distance = primary_b - primary_a for BEARISH."""
    primary = _bearish_primary_bars()
    secondary = _bearish_secondary_bars()
    e = _det().scan_closed_bars(primary, secondary)[0]
    assert e.primary_break_distance == Decimal("10")  # 130 - 120


def test_t26_secondary_failure_distance_property_bearish() -> None:
    """secondary_failure_distance = primary_a - secondary_b (≥ 0)."""
    primary = _bearish_primary_bars()
    secondary = _bearish_secondary_bars()
    e = _det().scan_closed_bars(primary, secondary)[0]
    assert e.secondary_failure_distance == Decimal("2")  # 120 - 118


def test_t27_primary_break_distance_property_bullish() -> None:
    primary = _bullish_primary_bars()
    secondary = _bullish_secondary_bars()
    e = next(
        x
        for x in _det().scan_closed_bars(primary, secondary)
        if x.direction == FVGDirection.BULLISH
    )
    assert e.primary_break_distance == Decimal("4")  # 94 - 90


# ---------------------------------------------------------------------------
# Decision #21: identification (geometry) vs quality (flags) separation
# ---------------------------------------------------------------------------


def test_t28_quality_flag_changes_dont_alter_emit() -> None:
    """Quality flags are post-emit metadata; setting htf_aligned / in_killzone
    / correlation_coefficient does NOT retroactively alter identification."""
    primary = _bearish_primary_bars()
    secondary = _bearish_secondary_bars()
    e = _det().scan_closed_bars(primary, secondary)[0]
    backfilled = e.model_copy(
        update={
            "htf_aligned": True,
            "in_killzone": False,
            "correlation_coefficient": Decimal("0.85"),
        }
    )
    assert backfilled.state == e.state
    assert backfilled.primary_swing_b_price == e.primary_swing_b_price
    assert backfilled.primary_opposing_swing_price == e.primary_opposing_swing_price


# ---------------------------------------------------------------------------
# Edge cases & input invariants
# ---------------------------------------------------------------------------


def test_t29_timeframe_mismatch_raises() -> None:
    """primary timeframe != secondary timeframe → PDAInputError."""
    primary = _bearish_primary_bars()
    secondary = [
        Candle(
            symbol="MES",
            timeframe=Timeframe.M15,  # different from primary M5
            ts_utc=b.ts_utc,
            open=b.open,
            high=b.high,
            low=b.low,
            close=b.close,
            volume=b.volume,
        )
        for b in _bearish_secondary_bars()
    ]
    with pytest.raises(PDAInputError, match=r"timeframe"):
        _det().scan_closed_bars(primary, secondary)


def test_t30_same_symbol_raises() -> None:
    """primary and secondary must be distinct symbols → PDAInputError."""
    primary = _bearish_primary_bars(symbol="MNQ")
    secondary = _bearish_secondary_bars(symbol="MNQ")
    with pytest.raises(PDAInputError, match=r"distinct markets"):
        _det().scan_closed_bars(primary, secondary)


def test_t31_mixed_symbols_in_primary_raises() -> None:
    """PDAInputError when primary bars span multiple symbols."""
    primary = _bearish_primary_bars()
    primary[5] = _bar(5, "111", "112", "106", "107", symbol="ZS")  # different symbol
    secondary = _bearish_secondary_bars()
    with pytest.raises(PDAInputError, match=r"primary_bars"):
        _det().scan_closed_bars(primary, secondary)


def test_t32_pairing_window_too_small_filters_pair() -> None:
    """If pairing_window_bars=0 (no slack), pairing fails for any tiny offset.

    In our fixture both swings align at idx 3 / 9 → distance 0 → still pairs.
    Use offset by shifting secondary timestamps to break alignment.
    """
    primary = _bearish_primary_bars()
    # Shift secondary timestamps by 30 minutes — pairing window 0 should fail.
    secondary_shifted: list[Candle] = []
    for b in _bearish_secondary_bars():
        secondary_shifted.append(
            Candle(
                symbol=b.symbol,
                timeframe=b.timeframe,
                ts_utc=b.ts_utc + timedelta(minutes=30),
                open=b.open,
                high=b.high,
                low=b.low,
                close=b.close,
                volume=b.volume,
            )
        )
    events = _det(pairing_window_bars=0).scan_closed_bars(primary, secondary_shifted)
    assert events == []


def test_t33_pydantic_default_state_is_pending() -> None:
    e = SMTDivergence(**_valid_bearish_kwargs())
    assert e.state == SMTDivergenceState.PENDING
    assert e.confirmed_ts is None


def test_t34_dedupe_repeated_scan_does_not_double_emit() -> None:
    """Running the detector twice on the same bars yields equivalent counts.

    This guards the internal ``seen`` dedupe within a single scan AND ensures
    successive scans produce stable output (no leftover state).
    """
    primary = _bearish_primary_bars()
    secondary = _bearish_secondary_bars()
    det = _det()
    first = det.scan_closed_bars(primary, secondary)
    second = det.scan_closed_bars(primary, secondary)
    assert len(first) == len(second) == 1
    assert first[0].primary_swing_b_idx == second[0].primary_swing_b_idx


def test_t35_sort_by_primary_swing_b_idx_ascending() -> None:
    """Multiple SMT events ordered by primary_swing_b_idx ASC (deterministic)."""
    primary = _bullish_primary_bars()
    secondary = _bullish_secondary_bars()
    events = _det().scan_closed_bars(primary, secondary)
    idxs = [e.primary_swing_b_idx for e in events]
    assert idxs == sorted(idxs)


def test_t36_minimal_validator_passes_with_valid_kwargs() -> None:
    """A direct SMTDivergence(**valid_kwargs) construct succeeds (sanity)."""
    e = SMTDivergence(**_valid_bearish_kwargs())
    assert e.direction == FVGDirection.BEARISH
    assert e.primary_break_distance == Decimal("10")
    assert e.secondary_failure_distance == Decimal("2")
    # uuid distinct between two builds
    e2 = SMTDivergence(**_valid_bearish_kwargs())
    assert e.id != e2.id


def test_t37_uuid_explicit_matches() -> None:
    """Explicitly provided id is preserved (used in serialization round-trips)."""
    fixed = uuid4()
    kwargs = _valid_bearish_kwargs()
    kwargs["id"] = fixed
    e = SMTDivergence(**kwargs)
    assert e.id == fixed
