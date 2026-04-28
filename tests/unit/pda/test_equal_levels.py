"""EqualLevels (EQH/EQL) unit tests — Sprint 2.4.

Per knowledge/concepts/external_liq/equal_highs_lows.yaml + atom_minimalism rule:
    - EQH/EQL is a SEPARATE atom that COMPOSES OVER LiquidityPool entities
    - 1 cluster = ≥2 same-type pools within tick_tolerance + min_gap_bars apart
    - 2-state lifecycle ACTIVE → SWEPT
    - is_smooth quality flag inline (smooth_tolerance config)
    - Patrick BSL/SSL lock (#038) explicitly required this separation
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.pda_engine import (
    EqualLevels,
    EqualLevelsConfig,
    EqualLevelsDetector,
    EqualLevelsState,
    EqualLevelsType,
    FVGDirection,
    IllegalEqualLevelsTransitionError,
    LiquidityPool,
    LiquidityPoolState,
    LiquidityPoolType,
)

_T0 = datetime(2026, 4, 29, 13, 0, tzinfo=UTC)


def _bar(
    minute: int,
    o: str,
    h: str,
    low: str,
    c: str,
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
        volume=Decimal("10"),
    )


def _pool(
    *,
    pool_type: LiquidityPoolType,
    swing_idx: int,
    price: str,
    direction: FVGDirection | None = None,
    tf: Timeframe = Timeframe.M5,
    symbol: str = "MNQ",
) -> LiquidityPool:
    if direction is None:
        direction = (
            FVGDirection.BULLISH if pool_type == LiquidityPoolType.BSL else FVGDirection.BEARISH
        )
    return LiquidityPool(
        symbol=symbol,
        timeframe=tf,
        pool_type=pool_type,
        direction=direction,
        swing_idx=swing_idx,
        swing_ts=_T0 + timedelta(minutes=swing_idx * 5),
        price=Decimal(price),
        state=LiquidityPoolState.ACTIVE,
        state_history=[(LiquidityPoolState.ACTIVE, _T0 + timedelta(minutes=swing_idx * 5))],
    )


def _det() -> EqualLevelsDetector:
    return EqualLevelsDetector()


# ---------------------------------------------------------------------------
# Detection — EQH (BSL clusters)
# ---------------------------------------------------------------------------


def test_t1_two_close_bsls_form_eqh() -> None:
    """Two BSL pools within tolerance + min_gap_bars apart → 1 EQH."""
    pools = [
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100.25"),
        _pool(
            pool_type=LiquidityPoolType.BSL, swing_idx=10, price="100.50"
        ),  # within 0.75 tolerance
    ]
    eqs = _det().scan_closed_bars(pools, [])
    assert len(eqs) == 1
    eq = eqs[0]
    assert eq.levels_type == EqualLevelsType.EQH
    assert eq.direction == FVGDirection.BULLISH
    assert eq.constituent_count == 2


def test_t2_two_close_ssls_form_eql() -> None:
    """Two SSL pools cluster → 1 EQL."""
    pools = [
        _pool(pool_type=LiquidityPoolType.SSL, swing_idx=0, price="95.00"),
        _pool(pool_type=LiquidityPoolType.SSL, swing_idx=10, price="95.25"),
    ]
    eqs = _det().scan_closed_bars(pools, [])
    assert len(eqs) == 1
    assert eqs[0].levels_type == EqualLevelsType.EQL
    assert eqs[0].direction == FVGDirection.BEARISH


def test_t3_far_apart_pools_no_cluster() -> None:
    """Pools beyond tolerance → no cluster."""
    pools = [
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100"),
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=10, price="105"),  # 5.0 spread > 0.75
    ]
    assert _det().scan_closed_bars(pools, []) == []


def test_t4_close_swings_filtered_by_min_gap_bars() -> None:
    """Pools within tolerance but too close in time → rejected."""
    pools = [
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100.25"),
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=2, price="100.50"),  # gap=2 < 5 default
    ]
    assert _det().scan_closed_bars(pools, []) == []


def test_t5_three_clustered_pools_emit_one_eq() -> None:
    """3 pools all close in price + spread out in time → 1 EQ with 3 constituents."""
    pools = [
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100.00"),
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=10, price="100.25"),
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=20, price="100.50"),
    ]
    eqs = _det().scan_closed_bars(pools, [])
    assert len(eqs) == 1
    assert eqs[0].constituent_count == 3
    assert eqs[0].price_min == Decimal("100.00")
    assert eqs[0].price_max == Decimal("100.50")


def test_t6_bsl_and_ssl_separate_clusters() -> None:
    """BSL + SSL pools yield separate EQH and EQL clusters."""
    pools = [
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100.00"),
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=10, price="100.50"),
        _pool(pool_type=LiquidityPoolType.SSL, swing_idx=5, price="95.00"),
        _pool(pool_type=LiquidityPoolType.SSL, swing_idx=15, price="95.25"),
    ]
    eqs = _det().scan_closed_bars(pools, [])
    types = {e.levels_type for e in eqs}
    assert types == {EqualLevelsType.EQH, EqualLevelsType.EQL}


def test_t7_price_avg_is_arithmetic_mean() -> None:
    """price_avg = mean of constituent prices."""
    pools = [
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100.00"),
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=10, price="100.50"),
    ]
    eq = _det().scan_closed_bars(pools, [])[0]
    assert eq.price_avg == Decimal("100.25")


def test_t8_constituent_pool_ids_match() -> None:
    """constituent_pool_ids contains the source pool IDs in time order."""
    p0 = _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100.00")
    p1 = _pool(pool_type=LiquidityPoolType.BSL, swing_idx=10, price="100.50")
    eq = _det().scan_closed_bars([p0, p1], [])[0]
    assert set(eq.constituent_pool_ids) == {p0.id, p1.id}


def test_t9_swing_idx_first_last_anchors() -> None:
    """swing_idx_first = earliest, swing_idx_last = latest."""
    pools = [
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=20, price="100.50"),
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=5, price="100.00"),  # earlier
    ]
    eq = _det().scan_closed_bars(pools, [])[0]
    assert eq.swing_idx_first == 5
    assert eq.swing_idx_last == 20


def test_t10_is_smooth_flag_when_within_smooth_tolerance() -> None:
    """is_smooth=True when spread <= smooth_tolerance (default 0.5)."""
    pools = [
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100.00"),
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=10, price="100.25"),  # spread 0.25 ≤ 0.5
    ]
    eq = _det().scan_closed_bars(pools, [])[0]
    assert eq.is_smooth is True


def test_t11_is_smooth_false_when_spread_exceeds() -> None:
    """is_smooth=False when spread > smooth_tolerance (but still ≤ price_tolerance)."""
    pools = [
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100.00"),
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=10, price="100.75"),  # spread 0.75 > 0.5
    ]
    eq = _det().scan_closed_bars(pools, [])[0]
    assert eq.is_smooth is False


# ---------------------------------------------------------------------------
# State machine
# ---------------------------------------------------------------------------


def test_t12_active_when_no_bar_sweeps() -> None:
    """No bar wick exceeds cluster band → ACTIVE."""
    pools = [
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100.00"),
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=10, price="100.50"),
    ]
    bars = [_bar(i, "98", "99", "97", "98") for i in range(20)]  # all below cluster
    eq = _det().scan_closed_bars(pools, bars)[0]
    assert eq.state == EqualLevelsState.ACTIVE
    assert eq.swept_ts is None


def test_t13_swept_on_eqh_breach() -> None:
    """EQH band: bar.high > price_max → SWEPT."""
    pools = [
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100.00"),
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=10, price="100.50"),
    ]
    bars = [_bar(i, "98", "99", "97", "98") for i in range(11)]
    bars.append(_bar(15, "99", "102", "98", "100"))  # high=102 > 100.50, close=100 < 100.50
    eq = _det().scan_closed_bars(pools, bars)[0]
    assert eq.state == EqualLevelsState.SWEPT
    assert eq.swept_by_bar_close is False  # close=100 < price_max=100.50


def test_t14_swept_on_eql_breach() -> None:
    """EQL band: bar.low < price_min → SWEPT."""
    pools = [
        _pool(pool_type=LiquidityPoolType.SSL, swing_idx=0, price="95.00"),
        _pool(pool_type=LiquidityPoolType.SSL, swing_idx=10, price="95.50"),
    ]
    bars = [_bar(i, "98", "99", "97", "98") for i in range(11)]
    bars.append(_bar(15, "98", "99", "94", "95.5"))  # low=94 < 95, close=95.5 > 95
    eq = _det().scan_closed_bars(pools, bars)[0]
    assert eq.state == EqualLevelsState.SWEPT
    assert eq.swept_by_bar_close is False  # close=95.5 > price_min=95


def test_t15_swept_by_bar_close_true_on_body_break() -> None:
    """body close also crosses → swept_by_bar_close=True."""
    pools = [
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100.00"),
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=10, price="100.50"),
    ]
    bars = [_bar(i, "98", "99", "97", "98") for i in range(11)]
    bars.append(_bar(15, "99", "105", "98", "104"))  # close=104 > 100.50
    eq = _det().scan_closed_bars(pools, bars)[0]
    assert eq.swept_by_bar_close is True


# ---------------------------------------------------------------------------
# Pydantic validators
# ---------------------------------------------------------------------------


def test_t16_validator_rejects_constituent_count_lt_2() -> None:
    with pytest.raises(ValidationError, match=r"requires ≥2 constituents"):
        EqualLevels(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            levels_type=EqualLevelsType.EQH,
            direction=FVGDirection.BULLISH,
            constituent_pool_ids=[uuid4()],
            constituent_count=1,  # invalid
            price_min=Decimal("100"),
            price_max=Decimal("100"),
            price_avg=Decimal("100"),
            swing_idx_first=0,
            swing_idx_last=0,
            formed_ts=_T0,
        )


def test_t17_validator_rejects_eqh_with_bearish_direction() -> None:
    with pytest.raises(ValidationError, match=r"levels_type=eqh requires direction=bullish"):
        EqualLevels(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            levels_type=EqualLevelsType.EQH,
            direction=FVGDirection.BEARISH,  # invalid for EQH
            constituent_pool_ids=[uuid4(), uuid4()],
            constituent_count=2,
            price_min=Decimal("100"),
            price_max=Decimal("100.5"),
            price_avg=Decimal("100.25"),
            swing_idx_first=0,
            swing_idx_last=10,
            formed_ts=_T0,
        )


def test_t18_validator_swept_requires_swept_ts() -> None:
    with pytest.raises(ValidationError, match=r"state=SWEPT requires swept_ts"):
        EqualLevels(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            levels_type=EqualLevelsType.EQH,
            direction=FVGDirection.BULLISH,
            constituent_pool_ids=[uuid4(), uuid4()],
            constituent_count=2,
            price_min=Decimal("100"),
            price_max=Decimal("100.5"),
            price_avg=Decimal("100.25"),
            swing_idx_first=0,
            swing_idx_last=10,
            formed_ts=_T0,
            state=EqualLevelsState.SWEPT,
        )


def test_t19_illegal_transition_swept_to_active() -> None:
    eq = EqualLevels(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        levels_type=EqualLevelsType.EQH,
        direction=FVGDirection.BULLISH,
        constituent_pool_ids=[uuid4(), uuid4()],
        constituent_count=2,
        price_min=Decimal("100"),
        price_max=Decimal("100.5"),
        price_avg=Decimal("100.25"),
        swing_idx_first=0,
        swing_idx_last=10,
        formed_ts=_T0,
        state=EqualLevelsState.SWEPT,
        swept_ts=_T0 + timedelta(hours=1),
        swept_by_bar_close=False,
        state_history=[
            (EqualLevelsState.ACTIVE, _T0),
            (EqualLevelsState.SWEPT, _T0 + timedelta(hours=1)),
        ],
    )
    with pytest.raises(IllegalEqualLevelsTransitionError):
        eq.transition(EqualLevelsState.ACTIVE, _T0 + timedelta(hours=2))


# ---------------------------------------------------------------------------
# Properties
# ---------------------------------------------------------------------------


def test_t20_spread_property() -> None:
    eq = EqualLevels(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        levels_type=EqualLevelsType.EQH,
        direction=FVGDirection.BULLISH,
        constituent_pool_ids=[uuid4(), uuid4()],
        constituent_count=2,
        price_min=Decimal("100.00"),
        price_max=Decimal("100.75"),
        price_avg=Decimal("100.375"),
        swing_idx_first=0,
        swing_idx_last=10,
        formed_ts=_T0,
    )
    assert eq.spread == Decimal("0.75")


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


def test_t21_empty_pools_returns_empty() -> None:
    assert _det().scan_closed_bars([], []) == []


def test_t22_single_pool_no_cluster() -> None:
    pools = [_pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100.00")]
    assert _det().scan_closed_bars(pools, []) == []


def test_t23_custom_config_changes_tolerance() -> None:
    """Custom price_tolerance changes clustering."""
    pools = [
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100.00"),
        _pool(pool_type=LiquidityPoolType.BSL, swing_idx=10, price="100.40"),  # spread 0.40
    ]
    # Strict tolerance 0.25 → no cluster
    det_strict = EqualLevelsDetector(config=EqualLevelsConfig(price_tolerance=Decimal("0.25")))
    assert det_strict.scan_closed_bars(pools, []) == []
    # Loose tolerance 1.0 → cluster
    det_loose = EqualLevelsDetector(config=EqualLevelsConfig(price_tolerance=Decimal("1.00")))
    assert len(det_loose.scan_closed_bars(pools, [])) == 1
