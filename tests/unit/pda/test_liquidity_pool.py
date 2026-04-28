"""LiquidityPool (BSL + SSL) unit tests — Sprint 1.A.5.

Pine source ref: https://www.tradingview.com/v/ib4uqBJx/  (CC BY-NC-SA 4.0)

Patrick 2026-04-29 lock:
- 1:1 swing → pool entity (NO cluster aggregation; rejects LuxAlgo Pine cluster path)
- 2-state lifecycle: ACTIVE → SWEPT only
- No tier field
- EQH/EQL is a separate atom (not embedded here)

Direction convention:
    BSL → BULLISH (swing high, above market)
    SSL → BEARISH (swing low, below market)

Sweep semantics:
    BSL.SWEPT when bar.high > pool.price (wick or body)
    SSL.SWEPT when bar.low  < pool.price
    swept_by_bar_close = True iff bar.close also crossed (richer info for
    Phase 5 Confluence to discriminate wick-only vs body break).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from pydantic import ValidationError

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.pda_engine import (
    FVGDirection,
    IllegalLiquidityPoolTransitionError,
    LiquidityPool,
    LiquidityPoolConfig,
    LiquidityPoolDetector,
    LiquidityPoolState,
    LiquidityPoolType,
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


def _det(swing_length: int = 3) -> LiquidityPoolDetector:
    return LiquidityPoolDetector(config=LiquidityPoolConfig(swing_length=swing_length))


def _swing_high_then_swept() -> list[Candle]:
    """Form a swing high, then a later bar whose wick exceeds it.

    bars 0-3: rising → swing high at h=120 confirmed by k=6 (length=3)
    bars 4-6: pullback below 120
    bar 7-8: rise, bar 8 wick=122 > 120 → BSL SWEPT
    """
    return [
        _bar(0, "110", "115", "110", "114"),
        _bar(1, "114", "118", "109", "117"),
        _bar(2, "117", "120", "115", "119"),
        _bar(3, "119", "120", "117", "118"),  # swing high candidate (h=120)
        _bar(4, "118", "119", "111", "112"),
        _bar(5, "112", "113", "110", "111"),
        _bar(6, "111", "115", "110", "114"),
        _bar(7, "114", "118", "112", "117"),
        _bar(8, "117", "122", "116", "118"),  # wick=122 > 120, close=118 < 120 → wick-only sweep
    ]


def _swing_low_then_swept() -> list[Candle]:
    """Mirror — swing low, later wick exceeds (downward)."""
    return [
        _bar(0, "120", "120", "115", "115"),  # high start (avoid swing high at bar 0)
        _bar(1, "115", "120", "112", "113"),
        _bar(2, "113", "115", "110", "111"),
        _bar(3, "111", "112", "110", "111"),  # swing low candidate (l=110)
        _bar(4, "111", "118", "111", "117"),  # bounce
        _bar(5, "117", "120", "115", "119"),
        _bar(6, "119", "120", "115", "118"),
        _bar(7, "118", "120", "115", "116"),
        _bar(8, "116", "117", "108", "112"),  # wick=108 < 110 → SSL SWEPT (wick only)
    ]


def _swing_high_body_close_through() -> list[Candle]:
    """Bar closes ABOVE the swing high → swept_by_bar_close=True."""
    return [
        _bar(0, "110", "115", "110", "114"),
        _bar(1, "114", "118", "109", "117"),
        _bar(2, "117", "120", "115", "119"),
        _bar(3, "119", "120", "117", "118"),  # swing high = 120
        _bar(4, "118", "119", "111", "112"),
        _bar(5, "112", "113", "110", "111"),
        _bar(6, "111", "115", "110", "114"),
        _bar(7, "114", "118", "112", "117"),
        _bar(8, "117", "125", "116", "124"),  # close=124 > 120, body close-through
    ]


def _no_sweep_setup() -> list[Candle]:
    """Form a swing high but no later bar exceeds it."""
    return [
        _bar(0, "110", "115", "110", "114"),
        _bar(1, "114", "118", "109", "117"),
        _bar(2, "117", "120", "115", "119"),
        _bar(3, "119", "120", "117", "118"),
        _bar(4, "118", "119", "111", "112"),
        _bar(5, "112", "115", "111", "114"),
        _bar(6, "114", "118", "112", "117"),
        _bar(7, "117", "119", "115", "118"),  # max high = 119 < 120
    ]


# ---------------------------------------------------------------------------
# Detection (1:1 swing mapping)
# ---------------------------------------------------------------------------


def test_t1_swing_high_emits_bsl() -> None:
    """Each detected swing high emits one BSL pool with direction=BULLISH."""
    pools = _det().scan_closed_bars(_swing_high_then_swept())
    bsls = [p for p in pools if p.pool_type == LiquidityPoolType.BSL]
    assert bsls, "expected at least one BSL"
    bsl = bsls[0]
    assert bsl.direction == FVGDirection.BULLISH
    assert bsl.price == Decimal("120")  # swing high price


def test_t2_swing_low_emits_ssl() -> None:
    """Each detected swing low emits one SSL pool with direction=BEARISH."""
    pools = _det().scan_closed_bars(_swing_low_then_swept())
    ssls = [p for p in pools if p.pool_type == LiquidityPoolType.SSL]
    assert ssls, "expected at least one SSL"
    ssl = ssls[0]
    assert ssl.direction == FVGDirection.BEARISH
    assert ssl.price == Decimal("110")  # swing low price


def test_t3_one_pool_per_swing_no_cluster() -> None:
    """1:1 mapping — 2 swings → 2 pools (no cluster aggregation)."""
    # Build bars with two clearly separated swing highs.
    bars = [
        _bar(0, "110", "115", "110", "114"),
        _bar(1, "114", "118", "109", "117"),
        _bar(2, "117", "120", "115", "119"),
        _bar(3, "119", "120", "117", "118"),  # swing high #1 = 120
        _bar(4, "118", "119", "111", "112"),
        _bar(5, "112", "113", "110", "111"),
        _bar(6, "111", "115", "110", "114"),
        _bar(7, "114", "118", "112", "117"),
        _bar(8, "117", "122", "116", "118"),  # sweep #1
        _bar(9, "118", "125", "117", "124"),
        _bar(10, "124", "128", "123", "127"),
        _bar(11, "127", "130", "126", "129"),  # swing high #2 candidate
        _bar(12, "129", "129", "124", "125"),
        _bar(13, "125", "126", "123", "124"),
        _bar(14, "124", "125", "122", "123"),
    ]
    pools = _det().scan_closed_bars(bars)
    bsls = [p for p in pools if p.pool_type == LiquidityPoolType.BSL]
    # Each unique swing high price should have its own pool entity.
    swing_idxs = [b.swing_idx for b in bsls]
    assert len(swing_idxs) == len(set(swing_idxs)), "duplicate emissions per swing"


def test_t4_sort_by_swing_idx_ascending() -> None:
    """Pools are returned sorted by swing_idx ASC (deterministic ordering)."""
    pools = _det().scan_closed_bars(_swing_high_then_swept())
    idxs = [p.swing_idx for p in pools]
    assert idxs == sorted(idxs)


# ---------------------------------------------------------------------------
# State machine (ACTIVE → SWEPT only)
# ---------------------------------------------------------------------------


def test_t5_active_when_no_sweep() -> None:
    """Pool stays ACTIVE if no later bar's wick crosses the level."""
    pools = _det().scan_closed_bars(_no_sweep_setup())
    bsls = [p for p in pools if p.pool_type == LiquidityPoolType.BSL]
    assert bsls
    assert bsls[0].state == LiquidityPoolState.ACTIVE
    assert bsls[0].swept_ts is None
    assert bsls[0].swept_by_bar_close is None


def test_t6_swept_on_wick_exceed_bsl() -> None:
    """BSL transitions to SWEPT when bar.high > pool.price."""
    pools = _det().scan_closed_bars(_swing_high_then_swept())
    bsl = next(
        p for p in pools if p.pool_type == LiquidityPoolType.BSL and p.price == Decimal("120")
    )
    assert bsl.state == LiquidityPoolState.SWEPT
    assert bsl.swept_ts is not None
    # Wick-only sweep (close=118 < 120) → swept_by_bar_close=False
    assert bsl.swept_by_bar_close is False


def test_t7_swept_on_wick_exceed_ssl() -> None:
    """SSL transitions to SWEPT when bar.low < pool.price."""
    pools = _det().scan_closed_bars(_swing_low_then_swept())
    ssl = next(
        p for p in pools if p.pool_type == LiquidityPoolType.SSL and p.price == Decimal("110")
    )
    assert ssl.state == LiquidityPoolState.SWEPT
    assert ssl.swept_ts is not None


def test_t8_swept_by_bar_close_true_on_body_break() -> None:
    """swept_by_bar_close=True when bar.close also crossed the level."""
    pools = _det().scan_closed_bars(_swing_high_body_close_through())
    bsl = next(
        p for p in pools if p.pool_type == LiquidityPoolType.BSL and p.price == Decimal("120")
    )
    assert bsl.state == LiquidityPoolState.SWEPT
    assert bsl.swept_by_bar_close is True


def test_t9_only_first_sweep_advances_state() -> None:
    """Once SWEPT (terminal), subsequent bars don't re-trigger anything."""
    bars = _swing_high_then_swept()
    bars.extend(
        [
            _bar(9, "118", "130", "117", "128"),  # higher wick after first sweep
            _bar(10, "128", "135", "127", "133"),
        ]
    )
    pools = _det().scan_closed_bars(bars)
    bsl = next(
        p for p in pools if p.pool_type == LiquidityPoolType.BSL and p.price == Decimal("120")
    )
    # Sweep happens at bar 8 (the first wick > 120), not at bar 9 or 10.
    assert bsl.state == LiquidityPoolState.SWEPT
    assert bsl.swept_ts == bars[8].ts_utc


def test_t10_state_history_records_transition() -> None:
    """state_history has ACTIVE then SWEPT entries in order."""
    pools = _det().scan_closed_bars(_swing_high_then_swept())
    bsl = next(
        p for p in pools if p.pool_type == LiquidityPoolType.BSL and p.price == Decimal("120")
    )
    states = [s for s, _ in bsl.state_history]
    assert states == [LiquidityPoolState.ACTIVE, LiquidityPoolState.SWEPT]


# ---------------------------------------------------------------------------
# Pydantic schema validators
# ---------------------------------------------------------------------------


def test_t11_validator_rejects_bsl_with_bearish_direction() -> None:
    """pool_type=BSL must have direction=BULLISH (role-direction lock)."""
    with pytest.raises(ValidationError, match=r"pool_type=bsl requires direction=bullish"):
        LiquidityPool(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            pool_type=LiquidityPoolType.BSL,
            direction=FVGDirection.BEARISH,  # invalid
            swing_idx=0,
            swing_ts=_T0,
            price=Decimal("100"),
        )


def test_t12_validator_rejects_ssl_with_bullish_direction() -> None:
    """pool_type=SSL must have direction=BEARISH."""
    with pytest.raises(ValidationError, match=r"pool_type=ssl requires direction=bearish"):
        LiquidityPool(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            pool_type=LiquidityPoolType.SSL,
            direction=FVGDirection.BULLISH,  # invalid
            swing_idx=0,
            swing_ts=_T0,
            price=Decimal("100"),
        )


def test_t13_validator_swept_requires_swept_ts() -> None:
    """state=SWEPT requires swept_ts to be set."""
    with pytest.raises(ValidationError, match=r"state=SWEPT requires swept_ts"):
        LiquidityPool(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            pool_type=LiquidityPoolType.BSL,
            direction=FVGDirection.BULLISH,
            swing_idx=0,
            swing_ts=_T0,
            price=Decimal("100"),
            state=LiquidityPoolState.SWEPT,
            # missing swept_ts
        )


def test_t14_validator_active_forbids_sweep_fields() -> None:
    """state=ACTIVE forbids swept_ts / swept_by_bar_close."""
    with pytest.raises(ValidationError, match=r"state=ACTIVE forbids swept_ts"):
        LiquidityPool(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            pool_type=LiquidityPoolType.BSL,
            direction=FVGDirection.BULLISH,
            swing_idx=0,
            swing_ts=_T0,
            price=Decimal("100"),
            state=LiquidityPoolState.ACTIVE,
            swept_ts=_T0,  # invalid
        )


def test_t15_illegal_transition_swept_to_active() -> None:
    """transition() raises on backward / illegal moves."""
    pool = LiquidityPool(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        pool_type=LiquidityPoolType.BSL,
        direction=FVGDirection.BULLISH,
        swing_idx=0,
        swing_ts=_T0,
        price=Decimal("100"),
        state=LiquidityPoolState.SWEPT,
        swept_ts=_T0,
        swept_by_bar_close=True,
        state_history=[(LiquidityPoolState.ACTIVE, _T0), (LiquidityPoolState.SWEPT, _T0)],
    )
    with pytest.raises(IllegalLiquidityPoolTransitionError):
        pool.transition(LiquidityPoolState.ACTIVE, _T0 + timedelta(minutes=5))


# ---------------------------------------------------------------------------
# Quality flags + properties
# ---------------------------------------------------------------------------


def test_t16_quality_flags_default_none() -> None:
    """htf_aligned + in_killzone default to None (Phase 5/7 backfill)."""
    pools = _det().scan_closed_bars(_swing_high_then_swept())
    for p in pools:
        assert p.htf_aligned is None
        assert p.in_killzone is None


def test_t17_id_is_uuid() -> None:
    """Each pool has a unique UUID."""
    pools = _det().scan_closed_bars(_swing_high_then_swept())
    assert all(isinstance(p.id, UUID) for p in pools)
    ids = [p.id for p in pools]
    assert len(ids) == len(set(ids))


# ---------------------------------------------------------------------------
# Input invariants
# ---------------------------------------------------------------------------


def test_t18_empty_bars_returns_empty() -> None:
    assert _det().scan_closed_bars([]) == []


def test_t19_no_swings_returns_empty() -> None:
    """If swing detection yields no swings, no pools emit."""
    bars = [_bar(i, "100", "101", "99", "100") for i in range(10)]  # too flat
    det = LiquidityPoolDetector(config=LiquidityPoolConfig(swing_length=10))
    assert det.scan_closed_bars(bars) == []


def test_t20_mixed_symbols_raises() -> None:
    bars = [
        _bar(0, "100", "101", "99", "100", symbol="MNQ"),
        _bar(1, "100", "101", "99", "99", symbol="ES"),
    ]
    with pytest.raises(PDAInputError):
        _det().scan_closed_bars(bars)
