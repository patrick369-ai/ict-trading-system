"""LiquiditySweep unit tests — Sprint 3.1.

Per knowledge/concepts/event/liquidity_sweep.yaml + atom_minimalism rule:
    - 1 LiquidityPool.SWEPT transition → 1 LiquiditySweep event entity
    - 2-state lifecycle ACTIVE → CLASSIFIED only
    - had_reversal: bool quality flag distinguishes Stop Hunt vs Continuation

Detection algorithm:
    BSL sweep (BULLISH event): reversal = bar.close < pool.price within window
    SSL sweep (BEARISH event): reversal = bar.close > pool.price within window
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.pda_engine import (
    FVGDirection,
    IllegalLiquiditySweepTransitionError,
    LiquidityPool,
    LiquidityPoolState,
    LiquidityPoolType,
    LiquiditySweep,
    LiquiditySweepConfig,
    LiquiditySweepDetector,
    LiquiditySweepState,
    PDAInputError,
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
    state: LiquidityPoolState = LiquidityPoolState.SWEPT,
    swept_ts: datetime | None = None,
    swept_by_bar_close: bool | None = False,
) -> LiquidityPool:
    direction = FVGDirection.BULLISH if pool_type == LiquidityPoolType.BSL else FVGDirection.BEARISH
    if state == LiquidityPoolState.SWEPT and swept_ts is None:
        swept_ts = _T0 + timedelta(minutes=(swing_idx + 5) * 5)  # default: 5 bars after swing
    if state == LiquidityPoolState.ACTIVE:
        swept_ts = None
        swept_by_bar_close = None
    history = [(LiquidityPoolState.ACTIVE, _T0 + timedelta(minutes=swing_idx * 5))]
    if state == LiquidityPoolState.SWEPT:
        assert swept_ts is not None
        history.append((LiquidityPoolState.SWEPT, swept_ts))
    return LiquidityPool(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        pool_type=pool_type,
        direction=direction,
        swing_idx=swing_idx,
        swing_ts=_T0 + timedelta(minutes=swing_idx * 5),
        price=Decimal(price),
        state=state,
        state_history=history,
        swept_ts=swept_ts,
        swept_by_bar_close=swept_by_bar_close,
    )


def _det(window: int = 10) -> LiquiditySweepDetector:
    return LiquiditySweepDetector(config=LiquiditySweepConfig(reversal_window_bars=window))


# ---------------------------------------------------------------------------
# Detection (1:1 from SWEPT pools)
# ---------------------------------------------------------------------------


def test_t1_swept_bsl_emits_bullish_sweep() -> None:
    """SWEPT BSL → 1 LiquiditySweep event with direction=BULLISH."""
    swept_ts = _T0 + timedelta(minutes=25)
    pool = _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100", swept_ts=swept_ts)
    bars = [_bar(i, "99", "101", "98", "100") for i in range(10)]
    bars[5] = _bar(5, "99", "102", "98", "98")  # swept bar (high=102 > 100)
    sweeps = _det().scan_closed_bars([pool], bars)
    assert len(sweeps) == 1
    assert sweeps[0].direction == FVGDirection.BULLISH
    assert sweeps[0].pool_price == Decimal("100")


def test_t2_swept_ssl_emits_bearish_sweep() -> None:
    """SWEPT SSL → 1 LiquiditySweep event with direction=BEARISH."""
    swept_ts = _T0 + timedelta(minutes=25)
    pool = _pool(pool_type=LiquidityPoolType.SSL, swing_idx=0, price="95", swept_ts=swept_ts)
    bars = [_bar(i, "100", "101", "99", "100") for i in range(10)]
    bars[5] = _bar(5, "100", "101", "94", "96")  # swept bar (low=94 < 95)
    sweeps = _det().scan_closed_bars([pool], bars)
    assert len(sweeps) == 1
    assert sweeps[0].direction == FVGDirection.BEARISH


def test_t3_active_pool_no_sweep_emit() -> None:
    """ACTIVE pools don't emit sweep events."""
    pool = _pool(
        pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100", state=LiquidityPoolState.ACTIVE
    )
    bars = [_bar(i, "99", "101", "98", "100") for i in range(10)]
    assert _det().scan_closed_bars([pool], bars) == []


def test_t4_one_sweep_per_pool_no_aggregation() -> None:
    """Multiple SWEPT pools → multiple sweep events (1:1)."""
    pool_a = _pool(
        pool_type=LiquidityPoolType.BSL,
        swing_idx=0,
        price="100",
        swept_ts=_T0 + timedelta(minutes=20),
    )
    pool_b = _pool(
        pool_type=LiquidityPoolType.BSL,
        swing_idx=10,
        price="105",
        swept_ts=_T0 + timedelta(minutes=80),
    )
    bars = [_bar(i, "99", "101", "98", "100") for i in range(20)]
    bars[4] = _bar(4, "99", "102", "98", "100")
    bars[16] = _bar(16, "100", "108", "100", "104")
    sweeps = _det().scan_closed_bars([pool_a, pool_b], bars)
    assert len(sweeps) == 2
    assert {s.parent_pool_id for s in sweeps} == {pool_a.id, pool_b.id}


def test_t5_sort_by_swept_ts() -> None:
    """Sweeps returned ordered by swept_ts ASC (deterministic)."""
    pool_late = _pool(
        pool_type=LiquidityPoolType.BSL,
        swing_idx=0,
        price="105",
        swept_ts=_T0 + timedelta(minutes=80),
    )
    pool_early = _pool(
        pool_type=LiquidityPoolType.BSL,
        swing_idx=2,
        price="100",
        swept_ts=_T0 + timedelta(minutes=20),
    )
    bars = [_bar(i, "99", "101", "98", "100") for i in range(20)]
    bars[4] = _bar(4, "99", "102", "98", "100")
    bars[16] = _bar(16, "100", "108", "100", "104")
    sweeps = _det().scan_closed_bars([pool_late, pool_early], bars)
    assert sweeps[0].swept_ts <= sweeps[1].swept_ts


# ---------------------------------------------------------------------------
# Reversal classification
# ---------------------------------------------------------------------------


def test_t6_bsl_with_reversal_within_window() -> None:
    """BSL swept,then close < pool.price within window → had_reversal=True."""
    swept_ts = _T0 + timedelta(minutes=25)  # bar idx 5
    pool = _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100", swept_ts=swept_ts)
    bars = [_bar(i, "99", "101", "98", "100") for i in range(15)]
    bars[5] = _bar(5, "99", "103", "98", "102")  # swept bar (close=102 > pool=100)
    bars[7] = _bar(7, "100", "101", "97", "97")  # reversal: close=97 < pool=100
    sweeps = _det(window=10).scan_closed_bars([pool], bars)
    sweep = sweeps[0]
    assert sweep.state == LiquiditySweepState.CLASSIFIED
    assert sweep.had_reversal is True
    assert sweep.reversal_bar_ts == bars[7].ts_utc


def test_t7_bsl_no_reversal_classified_continuation() -> None:
    """BSL swept,no close < pool.price within window → had_reversal=False (continuation)."""
    swept_ts = _T0 + timedelta(minutes=25)
    pool = _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100", swept_ts=swept_ts)
    bars = [_bar(i, "100", "105", "100", "104") for i in range(15)]  # all close > 100
    bars[5] = _bar(5, "100", "103", "100", "102")  # swept bar
    sweeps = _det(window=10).scan_closed_bars([pool], bars)
    sweep = sweeps[0]
    assert sweep.state == LiquiditySweepState.CLASSIFIED
    assert sweep.had_reversal is False


def test_t8_ssl_reversal_close_through() -> None:
    """SSL swept,then close > pool.price within window → had_reversal=True."""
    swept_ts = _T0 + timedelta(minutes=25)
    pool = _pool(pool_type=LiquidityPoolType.SSL, swing_idx=0, price="95", swept_ts=swept_ts)
    bars = [_bar(i, "98", "100", "97", "98") for i in range(15)]
    bars[5] = _bar(5, "98", "99", "93", "94")  # swept bar (close=94 < pool=95)
    bars[7] = _bar(7, "95", "98", "94", "97")  # reversal: close=97 > pool=95
    sweep = _det(window=10).scan_closed_bars([pool], bars)[0]
    assert sweep.had_reversal is True


def test_t9_reversal_outside_window_classified_continuation() -> None:
    """Reversal happens AFTER window expires → had_reversal=False."""
    swept_ts = _T0 + timedelta(minutes=25)
    pool = _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100", swept_ts=swept_ts)
    bars = [_bar(i, "100", "103", "100", "102") for i in range(20)]
    bars[5] = _bar(5, "100", "103", "100", "102")  # swept bar
    bars[18] = _bar(18, "100", "101", "97", "97")  # reversal at bar 18
    sweep = _det(window=5).scan_closed_bars([pool], bars)[0]  # window only 5 bars
    assert sweep.had_reversal is False


def test_t10_classified_state_required_fields() -> None:
    """state=CLASSIFIED requires both classified_ts AND had_reversal (bool, not None)."""
    swept_ts = _T0 + timedelta(minutes=25)
    pool = _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100", swept_ts=swept_ts)
    bars = [_bar(i, "99", "101", "98", "100") for i in range(15)]
    bars[5] = _bar(5, "99", "103", "98", "102")
    sweep = _det().scan_closed_bars([pool], bars)[0]
    assert sweep.classified_ts is not None
    assert sweep.had_reversal is not None  # bool, not None


# ---------------------------------------------------------------------------
# Geometry / properties
# ---------------------------------------------------------------------------


def test_t11_magnitude_bullish() -> None:
    """magnitude property = swept_bar_high - pool_price for BULLISH."""
    swept_ts = _T0 + timedelta(minutes=25)
    pool = _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100", swept_ts=swept_ts)
    bars = [_bar(i, "99", "101", "98", "100") for i in range(15)]
    bars[5] = _bar(5, "99", "103.50", "98", "100")  # high=103.5
    sweep = _det().scan_closed_bars([pool], bars)[0]
    assert sweep.magnitude == Decimal("3.50")


def test_t12_magnitude_bearish() -> None:
    """magnitude property = pool_price - swept_bar_low for BEARISH."""
    swept_ts = _T0 + timedelta(minutes=25)
    pool = _pool(pool_type=LiquidityPoolType.SSL, swing_idx=0, price="95", swept_ts=swept_ts)
    bars = [_bar(i, "98", "100", "97", "98") for i in range(15)]
    bars[5] = _bar(5, "98", "99", "92.25", "94")  # low=92.25
    sweep = _det().scan_closed_bars([pool], bars)[0]
    assert sweep.magnitude == Decimal("2.75")


def test_t13_swept_by_bar_close_carried_from_pool() -> None:
    """swept_by_bar_close on event mirrors parent pool flag."""
    swept_ts = _T0 + timedelta(minutes=25)
    pool = _pool(
        pool_type=LiquidityPoolType.BSL,
        swing_idx=0,
        price="100",
        swept_ts=swept_ts,
        swept_by_bar_close=True,
    )
    bars = [_bar(i, "99", "101", "98", "100") for i in range(15)]
    bars[5] = _bar(5, "99", "103", "98", "102")
    sweep = _det().scan_closed_bars([pool], bars)[0]
    assert sweep.swept_by_bar_close is True


# ---------------------------------------------------------------------------
# Pydantic validators
# ---------------------------------------------------------------------------


def test_t14_validator_classified_requires_classified_ts() -> None:
    with pytest.raises(ValidationError, match=r"state=CLASSIFIED requires classified_ts"):
        LiquiditySweep(
            parent_pool_id=uuid4(),
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            pool_price=Decimal("100"),
            swept_ts=_T0,
            swept_bar_high=Decimal("102"),
            swept_bar_low=Decimal("99"),
            swept_by_bar_close=False,
            state=LiquiditySweepState.CLASSIFIED,
            had_reversal=True,
            # missing classified_ts
        )


def test_t15_validator_classified_requires_had_reversal() -> None:
    with pytest.raises(ValidationError, match=r"state=CLASSIFIED requires had_reversal"):
        LiquiditySweep(
            parent_pool_id=uuid4(),
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            pool_price=Decimal("100"),
            swept_ts=_T0,
            swept_bar_high=Decimal("102"),
            swept_bar_low=Decimal("99"),
            swept_by_bar_close=False,
            state=LiquiditySweepState.CLASSIFIED,
            classified_ts=_T0 + timedelta(minutes=5),
            # missing had_reversal
        )


def test_t16_validator_active_forbids_classified_fields() -> None:
    with pytest.raises(ValidationError, match=r"state=ACTIVE forbids classified_ts"):
        LiquiditySweep(
            parent_pool_id=uuid4(),
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            pool_price=Decimal("100"),
            swept_ts=_T0,
            swept_bar_high=Decimal("102"),
            swept_bar_low=Decimal("99"),
            swept_by_bar_close=False,
            state=LiquiditySweepState.ACTIVE,
            classified_ts=_T0,  # invalid
        )


def test_t17_illegal_transition_classified_to_active() -> None:
    sweep = LiquiditySweep(
        parent_pool_id=uuid4(),
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=FVGDirection.BULLISH,
        pool_price=Decimal("100"),
        swept_ts=_T0,
        swept_bar_high=Decimal("102"),
        swept_bar_low=Decimal("99"),
        swept_by_bar_close=False,
        state=LiquiditySweepState.CLASSIFIED,
        classified_ts=_T0 + timedelta(minutes=5),
        had_reversal=True,
        state_history=[
            (LiquiditySweepState.ACTIVE, _T0),
            (LiquiditySweepState.CLASSIFIED, _T0 + timedelta(minutes=5)),
        ],
    )
    with pytest.raises(IllegalLiquiditySweepTransitionError):
        sweep.transition(LiquiditySweepState.ACTIVE, _T0 + timedelta(minutes=10))


# ---------------------------------------------------------------------------
# Quality flags
# ---------------------------------------------------------------------------


def test_t18_quality_flags_default_none() -> None:
    swept_ts = _T0 + timedelta(minutes=25)
    pool = _pool(pool_type=LiquidityPoolType.BSL, swing_idx=0, price="100", swept_ts=swept_ts)
    bars = [_bar(i, "99", "101", "98", "100") for i in range(15)]
    bars[5] = _bar(5, "99", "103", "98", "102")
    sweep = _det().scan_closed_bars([pool], bars)[0]
    assert sweep.magnitude_atr is None
    assert sweep.htf_aligned is None
    assert sweep.in_killzone is None


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


def test_t19_empty_pools_returns_empty() -> None:
    assert _det().scan_closed_bars([], []) == []


def test_t20_no_swept_pools_returns_empty() -> None:
    """Only ACTIVE pools → no sweep events."""
    pools = [
        _pool(
            pool_type=LiquidityPoolType.BSL,
            swing_idx=0,
            price="100",
            state=LiquidityPoolState.ACTIVE,
        ),
        _pool(
            pool_type=LiquidityPoolType.SSL,
            swing_idx=5,
            price="95",
            state=LiquidityPoolState.ACTIVE,
        ),
    ]
    assert _det().scan_closed_bars(pools, []) == []


def test_t21_mixed_symbols_in_bars_raises() -> None:
    bars = [
        _bar(0, "100", "101", "99", "100", symbol="MNQ"),
        _bar(1, "100", "101", "99", "99", symbol="ES"),
    ]
    with pytest.raises(PDAInputError):
        _det().scan_closed_bars(
            [
                _pool(
                    pool_type=LiquidityPoolType.BSL,
                    swing_idx=0,
                    price="100",
                    swept_ts=_T0 + timedelta(minutes=20),
                )
            ],
            bars,
        )
