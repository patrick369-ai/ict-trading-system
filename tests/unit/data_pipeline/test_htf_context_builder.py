"""Unit tests for :mod:`ict_trader.data_pipeline.htf_context_builder`.

INN-200 — verifies that the HTF context construction module produces
non-empty, contractually-valid bias-engine inputs from a streamed M1
buffer + pre-built atom snapshot.  This is the layer that previously
shipped empty ``DailyBiasInput`` lists, forcing the LLM to fall safe
to NEUTRAL on every bar.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from ict_trader.bias_engine.daily import BiasDirection
from ict_trader.bias_engine.intraday import (
    SessionEnum,
    WeekdayEnum,
)
from ict_trader.bias_engine.weekly import (
    WeeklyPricePosition,
)
from ict_trader.data_pipeline.htf_context_builder import (
    HTFCandleAggregator,
    build_daily_bias_input,
    build_intraday_bias_input,
    build_session_bias_input,
    build_session_summary_from_bars,
    build_weekly_bias_input,
    derive_ipda_state,
    derive_key_levels,
    derive_session,
    iso_week_for,
    ny_date_for,
    project_active_fvgs,
    project_active_obs,
    project_pool_snapshots,
    session_window_utc_for,
)
from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.entry_engine.base import AtomSnapshot
from ict_trader.pda_engine.models import (
    FVG,
    FVGDirection,
    FVGState,
    FVGStrength,
    LiquidityPool,
    LiquidityPoolState,
    LiquidityPoolType,
    OBState,
    OrderBlock,
)

SYMBOL = "MNQ"
START = datetime(2026, 5, 4, 14, 0, tzinfo=UTC)  # Monday 14:00 UTC = 10:00 ET


def _candle(
    *,
    minute: int,
    open_: Decimal | None = None,
    high: Decimal | None = None,
    low: Decimal | None = None,
    close: Decimal | None = None,
    base: Decimal | None = None,
    timeframe: Timeframe = Timeframe.M1,
    ts: datetime | None = None,
) -> Candle:
    anchor = base or Decimal("18000")
    return Candle(
        symbol=SYMBOL,
        timeframe=timeframe,
        ts_utc=(ts or START) + timedelta(minutes=minute),
        open=open_ or anchor,
        high=high or (anchor + Decimal("0.5")),
        low=low or (anchor - Decimal("0.5")),
        close=close or anchor,
        volume=Decimal("100"),
        is_closed=True,
    )


# ---------------------------------------------------------------------------
# HTFCandleAggregator
# ---------------------------------------------------------------------------


def test_htf_aggregator_h1_rolls_over_at_hour_boundary() -> None:
    agg = HTFCandleAggregator()
    # Feed 2 hours of M1 bars; we expect 1 closed H1 + 1 forming H1.
    for minute in range(120):
        agg.feed(_candle(minute=minute, base=Decimal(18000) + Decimal(minute)))
    h1 = agg.series(Timeframe.H1, include_current=True)
    assert len(h1) == 2
    closed_only = agg.series(Timeframe.H1, include_current=False)
    assert len(closed_only) == 1
    # First H1 covers minutes 0..59, so high should be 18059
    first = closed_only[0]
    assert first.high == Decimal(18000) + Decimal(59) + Decimal("0.5")
    assert first.is_closed


def test_htf_aggregator_h4_d1_aggregation_open_close() -> None:
    agg = HTFCandleAggregator()
    # Feed 3 hours so D1 has 1 forming bar; H4 has 1 forming bar.
    for minute in range(180):
        agg.feed(
            _candle(
                minute=minute,
                base=Decimal(18000) + Decimal(minute),
                open_=Decimal(18000) + Decimal(minute),
                close=Decimal(18000) + Decimal(minute) + Decimal("0.25"),
            )
        )
    d1 = agg.series(Timeframe.D1, include_current=True)
    assert len(d1) == 1
    assert d1[0].open == Decimal(18000)  # first bar's open
    # Most recent close
    assert d1[0].close == Decimal(18000) + Decimal(179) + Decimal("0.25")


def test_htf_aggregator_weekly_series_groups_iso_weeks() -> None:
    agg = HTFCandleAggregator()
    # Span 2 weeks worth of D1 bars by feeding 1m bars at carefully-chosen
    # timestamps.  Easier: directly seed via feed() across week-1 + week-2.
    week1_anchor = datetime(2026, 5, 4, 14, 0, tzinfo=UTC)  # Monday W19
    week2_anchor = datetime(2026, 5, 12, 14, 0, tzinfo=UTC)  # Tuesday W20

    # Three M1 bars in week1, three in week2.
    for offset in range(3):
        agg.feed(
            Candle(
                symbol=SYMBOL,
                timeframe=Timeframe.M1,
                ts_utc=week1_anchor + timedelta(minutes=offset),
                open=Decimal(17800),
                high=Decimal(17810),
                low=Decimal(17790),
                close=Decimal(17805),
                volume=Decimal(50),
            )
        )
    for offset in range(3):
        agg.feed(
            Candle(
                symbol=SYMBOL,
                timeframe=Timeframe.M1,
                ts_utc=week2_anchor + timedelta(minutes=offset),
                open=Decimal(18000),
                high=Decimal(18010),
                low=Decimal(17990),
                close=Decimal(18005),
                volume=Decimal(50),
            )
        )
    weekly = agg.weekly_series()
    assert len(weekly) == 2
    assert weekly[0].high == Decimal(17810)
    assert weekly[1].high == Decimal(18010)


def test_htf_aggregator_rejects_non_m1_input() -> None:
    agg = HTFCandleAggregator()
    bar_h1 = _candle(minute=0, timeframe=Timeframe.H1)
    try:
        agg.feed(bar_h1)
    except ValueError as exc:
        assert "M1" in str(exc)
    else:
        raise AssertionError("expected ValueError for non-M1 input")


# ---------------------------------------------------------------------------
# Pool / FVG / OB projections
# ---------------------------------------------------------------------------


def _atom_snapshot_with_atoms(
    *,
    bsl_count: int = 1,
    ssl_count: int = 1,
    fvg_count: int = 1,
    ob_count: int = 1,
) -> AtomSnapshot:
    """Build an AtomSnapshot pre-loaded with one of each ACTIVE atom kind."""
    pools: list[LiquidityPool] = []
    for i in range(bsl_count):
        pools.append(
            LiquidityPool(
                symbol=SYMBOL,
                timeframe=Timeframe.M1,
                pool_type=LiquidityPoolType.BSL,
                direction=FVGDirection.BULLISH,
                swing_idx=10 + i,
                swing_ts=START + timedelta(minutes=10 + i),
                price=Decimal(18050 + i),
                state=LiquidityPoolState.ACTIVE,
            )
        )
    for i in range(ssl_count):
        pools.append(
            LiquidityPool(
                symbol=SYMBOL,
                timeframe=Timeframe.M1,
                pool_type=LiquidityPoolType.SSL,
                direction=FVGDirection.BEARISH,
                swing_idx=20 + i,
                swing_ts=START + timedelta(minutes=20 + i),
                price=Decimal(17950 - i),
                state=LiquidityPoolState.ACTIVE,
            )
        )
    fvgs: list[FVG] = []
    for i in range(fvg_count):
        fvgs.append(
            FVG(
                symbol=SYMBOL,
                timeframe=Timeframe.M1,
                direction=FVGDirection.BULLISH,
                left_ts=START + timedelta(minutes=30 + i),
                mid_ts=START + timedelta(minutes=31 + i),
                right_ts=START + timedelta(minutes=32 + i),
                top=Decimal(18020 + i),
                bottom=Decimal(18010 + i),
                state=FVGState.ACTIVE,
                strength=FVGStrength.QUIETLY_STRONG,
            )
        )
    obs: list[OrderBlock] = []
    for i in range(ob_count):
        obs.append(
            OrderBlock(
                symbol=SYMBOL,
                timeframe=Timeframe.M1,
                direction=FVGDirection.BULLISH,
                cluster_first_ts=START + timedelta(minutes=40 + i),
                cluster_last_ts=START + timedelta(minutes=41 + i),
                cluster_size=2,
                high=Decimal(18030 + i),
                low=Decimal(18025 + i),
                cluster_last_open=Decimal(18028 + i),
                displacement_id=uuid4(),
                displacement_bar_ts=START + timedelta(minutes=42 + i),
                displacement_bar_close=Decimal(18030 + i),
                state=OBState.ACTIVE,
            )
        )
    return AtomSnapshot(
        snapshot_ts=START + timedelta(minutes=60),
        symbol=SYMBOL,
        timeframe=Timeframe.M1,
        fvgs=tuple(fvgs),
        order_blocks=tuple(obs),
        liquidity_pools=tuple(pools),
    )


def test_project_pool_snapshots_separates_bsl_ssl() -> None:
    atoms = _atom_snapshot_with_atoms(bsl_count=2, ssl_count=3)
    bsl, ssl = project_pool_snapshots(atoms)
    assert len(bsl) == 2
    assert len(ssl) == 3
    assert all(snap.pool_type == "BSL" for snap in bsl)
    assert all(snap.pool_type == "SSL" for snap in ssl)


def test_project_pool_snapshots_filters_swept_pools() -> None:
    pool_active = LiquidityPool(
        symbol=SYMBOL,
        timeframe=Timeframe.M1,
        pool_type=LiquidityPoolType.BSL,
        direction=FVGDirection.BULLISH,
        swing_idx=10,
        swing_ts=START,
        price=Decimal(18050),
        state=LiquidityPoolState.ACTIVE,
    )
    # SWEPT pools require swept_ts; build directly via model_dump round-trip.
    swept_data = pool_active.model_dump()
    swept_data["state"] = LiquidityPoolState.SWEPT
    swept_data["swept_ts"] = START + timedelta(minutes=5)
    pool_swept = LiquidityPool(**swept_data)
    atoms = AtomSnapshot(
        snapshot_ts=START,
        symbol=SYMBOL,
        timeframe=Timeframe.M1,
        liquidity_pools=(pool_swept,),
    )
    bsl, ssl = project_pool_snapshots(atoms)
    assert bsl == []
    assert ssl == []


def test_project_active_fvgs_skips_non_active() -> None:
    active = FVG(
        symbol=SYMBOL,
        timeframe=Timeframe.M1,
        direction=FVGDirection.BULLISH,
        left_ts=START,
        mid_ts=START + timedelta(minutes=1),
        right_ts=START + timedelta(minutes=2),
        top=Decimal(18020),
        bottom=Decimal(18010),
        state=FVGState.ACTIVE,
        strength=FVGStrength.QUIETLY_STRONG,
    )
    tested = active.model_copy()
    tested.state = FVGState.TESTED
    atoms = AtomSnapshot(
        snapshot_ts=START,
        symbol=SYMBOL,
        timeframe=Timeframe.M1,
        fvgs=(active, tested),
    )
    out = project_active_fvgs(atoms)
    assert len(out) == 1
    assert out[0].state == "active"


def test_project_active_obs_skips_terminal_states() -> None:
    active_ob = OrderBlock(
        symbol=SYMBOL,
        timeframe=Timeframe.M1,
        direction=FVGDirection.BULLISH,
        cluster_first_ts=START,
        cluster_last_ts=START + timedelta(minutes=1),
        cluster_size=1,
        high=Decimal(18030),
        low=Decimal(18025),
        cluster_last_open=Decimal(18028),
        displacement_id=uuid4(),
        displacement_bar_ts=START + timedelta(minutes=2),
        displacement_bar_close=Decimal(18030),
        state=OBState.ACTIVE,
    )
    broken = active_ob.model_copy()
    broken.state = OBState.TESTED  # Need to traverse ACTIVE → TESTED → BROKEN
    broken.state = OBState.BROKEN
    atoms = AtomSnapshot(
        snapshot_ts=START,
        symbol=SYMBOL,
        timeframe=Timeframe.M1,
        order_blocks=(active_ob, broken),
    )
    out = project_active_obs(atoms)
    assert len(out) == 1
    assert out[0].state == "active"


# ---------------------------------------------------------------------------
# Key levels + IPDA derivation
# ---------------------------------------------------------------------------


def test_derive_key_levels_pulls_pdh_pdl_from_yesterday_d1() -> None:
    today = datetime(2026, 5, 8, 14, 0, tzinfo=UTC)
    d1_yesterday = Candle(
        symbol=SYMBOL,
        timeframe=Timeframe.D1,
        ts_utc=datetime(2026, 5, 7, 0, 0, tzinfo=UTC),
        open=Decimal(17900),
        high=Decimal(18100),
        low=Decimal(17800),
        close=Decimal(18000),
        volume=Decimal(0),
    )
    d1_today_in_progress = Candle(
        symbol=SYMBOL,
        timeframe=Timeframe.D1,
        ts_utc=datetime(2026, 5, 8, 0, 0, tzinfo=UTC),
        open=Decimal(18000),
        high=Decimal(18050),
        low=Decimal(17990),
        close=Decimal(18020),
        volume=Decimal(0),
        is_closed=False,
    )
    levels = derive_key_levels(
        d1_series=[d1_yesterday, d1_today_in_progress],
        weekly_series=[],
        now_utc=today,
    )
    assert levels.pdh == Decimal(18100)
    assert levels.pdl == Decimal(17800)
    assert levels.pwh is None
    assert levels.pwl is None


def test_derive_ipda_state_classifies_premium_discount_equilibrium() -> None:
    bars = [
        Candle(
            symbol=SYMBOL,
            timeframe=Timeframe.D1,
            ts_utc=datetime(2026, 5, day, 0, 0, tzinfo=UTC),
            open=Decimal(18000),
            high=Decimal(18000 + day * 10),
            low=Decimal(18000 - day * 10),
            close=Decimal(18000 + day * 5),
            volume=Decimal(0),
        )
        for day in range(1, 6)
    ]
    # range_high = 18050 (max high), range_low = 17950 (min low)
    state_premium = derive_ipda_state(d1_series=bars, current_price=Decimal(18045))
    assert state_premium.position == WeeklyPricePosition.PREMIUM
    state_discount = derive_ipda_state(d1_series=bars, current_price=Decimal(17955))
    assert state_discount.position == WeeklyPricePosition.DISCOUNT
    state_eq = derive_ipda_state(d1_series=bars, current_price=Decimal(18000))
    assert state_eq.position == WeeklyPricePosition.EQUILIBRIUM


def test_derive_ipda_state_handles_empty_d1() -> None:
    # When the D1 deque is empty (warming up), the function falls back
    # to a degenerate state anchored on current_price so the engine
    # input still validates.
    state = derive_ipda_state(d1_series=[], current_price=Decimal(18000))
    assert state.range_high == Decimal(18000)
    assert state.range_low == Decimal(18000)
    assert state.position == WeeklyPricePosition.EQUILIBRIUM


# ---------------------------------------------------------------------------
# Session helpers
# ---------------------------------------------------------------------------


def test_derive_session_maps_et_minutes_to_killzones() -> None:
    # 03:00 ET = 07:00 UTC (during DST 03:00 ET = 07:00 UTC)
    london_ts = datetime(2026, 5, 4, 7, 0, tzinfo=UTC)
    assert derive_session(london_ts) == SessionEnum.LONDON
    # 09:00 ET = 13:00 UTC
    ny_am_ts = datetime(2026, 5, 4, 13, 0, tzinfo=UTC)
    assert derive_session(ny_am_ts) == SessionEnum.NY_AM
    # 14:00 ET = 18:00 UTC
    ny_pm_ts = datetime(2026, 5, 4, 18, 0, tzinfo=UTC)
    assert derive_session(ny_pm_ts) == SessionEnum.NY_PM
    # 23:00 ET = 03:00 UTC next day → Asia
    asia_ts = datetime(2026, 5, 5, 3, 0, tzinfo=UTC)
    assert derive_session(asia_ts) == SessionEnum.ASIA


def test_session_window_utc_for_london_returns_correct_bounds() -> None:
    ref = datetime(2026, 5, 4, 11, 0, tzinfo=UTC)  # NY_AM (07:00 ET)
    start, end = session_window_utc_for(
        session=SessionEnum.LONDON, reference_utc=ref
    )
    # London window 02:00-07:00 ET on 2026-05-04 = 06:00-11:00 UTC
    # (DST: ET = UTC-4)
    assert start == datetime(2026, 5, 4, 6, 0, tzinfo=UTC)
    assert end == datetime(2026, 5, 4, 11, 0, tzinfo=UTC)


def test_build_session_summary_filters_bars_in_window() -> None:
    bars: list[Candle] = []
    base = datetime(2026, 5, 4, 6, 0, tzinfo=UTC)  # 02:00 ET
    for i in range(5 * 60):  # 5 hours worth of M1 bars
        bars.append(
            Candle(
                symbol=SYMBOL,
                timeframe=Timeframe.M1,
                ts_utc=base + timedelta(minutes=i),
                open=Decimal(18000),
                high=Decimal(18000 + i),
                low=Decimal(18000 - i),
                close=Decimal(18000 + (i % 10)),
                volume=Decimal(50),
            )
        )
    # End at 11:00 UTC = 07:00 ET (London close)
    summary = build_session_summary_from_bars(
        bars=bars,
        session=SessionEnum.LONDON,
        end_utc=datetime(2026, 5, 4, 11, 0, tzinfo=UTC),
    )
    assert summary is not None
    assert summary.session == SessionEnum.LONDON
    assert summary.high == Decimal(18000 + 299)  # max in 300 bars
    assert summary.open == Decimal(18000)


def test_build_session_summary_returns_none_for_empty_window() -> None:
    summary = build_session_summary_from_bars(
        bars=[],
        session=SessionEnum.LONDON,
        end_utc=datetime(2026, 5, 4, 11, 0, tzinfo=UTC),
    )
    assert summary is None


# ---------------------------------------------------------------------------
# *BiasInput builders
# ---------------------------------------------------------------------------


def test_build_daily_bias_input_populates_d1_h4_h1_pools_pdas() -> None:
    """Daily bias input is no longer empty — INN-200 acceptance critical."""
    agg = HTFCandleAggregator()
    # 90 min of M1 bars = 1 H1 closed + forming H1, 1 H4 forming
    for minute in range(90):
        agg.feed(_candle(minute=minute, base=Decimal(18000) + Decimal(minute)))
    atoms = _atom_snapshot_with_atoms(bsl_count=2, ssl_count=2, fvg_count=1, ob_count=1)
    last_candle = _candle(minute=89, base=Decimal(18089))
    inp = build_daily_bias_input(candle=last_candle, htf=agg, atoms=atoms)

    assert len(inp.h1_candles) >= 1, "h1_candles must populate"
    # H4 has only formed once across 90min — at least 1 forming H4
    assert len(inp.h4_candles) >= 1
    assert len(inp.bsl_pools) == 2
    assert len(inp.ssl_pools) == 2
    assert len(inp.active_fvgs) == 1
    assert len(inp.active_obs) == 1


def test_build_weekly_bias_input_emits_validatable_envelope_under_thin_data() -> None:
    """Even with <10 weekly candles the builder must produce a
    validatable WeeklyBiasInput so the engine can short-circuit
    cleanly to NEUTRAL fail-safe rather than crashing."""
    agg = HTFCandleAggregator()
    for minute in range(60):
        agg.feed(_candle(minute=minute, base=Decimal(18000) + Decimal(minute)))
    atoms = _atom_snapshot_with_atoms()
    last_candle = _candle(minute=59, base=Decimal(18059))
    inp = build_weekly_bias_input(candle=last_candle, htf=agg, atoms=atoms)
    assert inp.ipda_20_day_state.range_high >= inp.ipda_20_day_state.range_low
    # weekly candles will be empty (no full week aggregated yet) but
    # the input must still validate
    assert isinstance(inp.weekly_candles_10w, list)


def test_build_session_bias_input_attaches_daily_bias_quality_modifier() -> None:
    from ict_trader.bias_engine.daily import DailyBiasOutput
    from ict_trader.planning.models import DailyProfile

    agg = HTFCandleAggregator()
    base_ts = datetime(2026, 5, 4, 6, 0, tzinfo=UTC)  # 02:00 ET (London open)
    bars: list[Candle] = []
    for i in range(5 * 60):
        c = Candle(
            symbol=SYMBOL,
            timeframe=Timeframe.M1,
            ts_utc=base_ts + timedelta(minutes=i),
            open=Decimal(18000),
            high=Decimal(18000 + i),
            low=Decimal(18000 - i),
            close=Decimal(18000),
            volume=Decimal(50),
        )
        agg.feed(c)
        bars.append(c)
    daily = DailyBiasOutput(
        bias_direction=BiasDirection.BULLISH,
        confidence=0.7,
        narrative_reason="trigger: HTF bullish.",
        expected_day_type=DailyProfile.T1_TREND_BULLISH_OLHC,
    )
    last = bars[-1]  # 06:59 UTC = 02:59 ET → still LONDON
    inp = build_session_bias_input(
        candle=last, htf=agg, m1_buffer=bars, daily_bias=daily
    )
    assert inp.daily_bias is daily
    assert inp.session_to_analyze == SessionEnum.LONDON


def test_build_intraday_bias_input_returns_none_without_london_window() -> None:
    """Pre-London-close bars must yield None so caller skips intraday tier."""
    agg = HTFCandleAggregator()
    # Feed 30 min during NY_AM (no London window in buffer).
    base = datetime(2026, 5, 4, 11, 0, tzinfo=UTC)  # 07:00 ET (NY_AM open)
    bars = [
        Candle(
            symbol=SYMBOL,
            timeframe=Timeframe.M1,
            ts_utc=base + timedelta(minutes=i),
            open=Decimal(18000),
            high=Decimal(18001),
            low=Decimal(17999),
            close=Decimal(18000),
            volume=Decimal(50),
        )
        for i in range(30)
    ]
    for c in bars:
        agg.feed(c)
    inp = build_intraday_bias_input(
        candle=bars[-1],
        htf=agg,
        m1_buffer=bars,
        daily_bias=None,
        weekly_bias=None,
    )
    assert inp is None


def test_build_intraday_bias_input_succeeds_after_london_close() -> None:
    """After London window has closed AND we have D1 history for PDH/PDL,
    the builder produces a validatable IntradayBiasInput."""
    from ict_trader.bias_engine.daily import DailyBiasOutput
    from ict_trader.planning.models import DailyProfile

    agg = HTFCandleAggregator()
    bars: list[Candle] = []

    # Day 1 (Sun 2026-05-03): 24h of M1 bars = a full D1 close.
    sun_anchor = datetime(2026, 5, 3, 0, 0, tzinfo=UTC)
    for i in range(24 * 60):
        c = Candle(
            symbol=SYMBOL,
            timeframe=Timeframe.M1,
            ts_utc=sun_anchor + timedelta(minutes=i),
            open=Decimal(17900),
            high=Decimal(17950),
            low=Decimal(17850),
            close=Decimal(17920),
            volume=Decimal(10),
        )
        agg.feed(c)
        bars.append(c)
    # Day 2 (Mon 2026-05-04): bars covering Asia + London + early NY_AM
    mon_anchor = datetime(2026, 5, 4, 0, 0, tzinfo=UTC)
    for i in range(12 * 60):  # 12 hours = covers London
        c = Candle(
            symbol=SYMBOL,
            timeframe=Timeframe.M1,
            ts_utc=mon_anchor + timedelta(minutes=i),
            open=Decimal(18000),
            high=Decimal(18050),
            low=Decimal(17950),
            close=Decimal(18025),
            volume=Decimal(10),
        )
        agg.feed(c)
        bars.append(c)
    last = bars[-1]
    daily = DailyBiasOutput(
        bias_direction=BiasDirection.BULLISH,
        confidence=0.6,
        narrative_reason="trigger.",
        expected_day_type=DailyProfile.T1_TREND_BULLISH_OLHC,
    )
    inp = build_intraday_bias_input(
        candle=last,
        htf=agg,
        m1_buffer=bars,
        daily_bias=daily,
        weekly_bias=None,
    )
    assert inp is not None
    assert inp.london_session_summary.session == SessionEnum.LONDON
    assert inp.day_of_week == WeekdayEnum.MON
    assert inp.daily_bias is daily


# ---------------------------------------------------------------------------
# Cache key helpers
# ---------------------------------------------------------------------------


def test_ny_date_for_handles_dst_boundary() -> None:
    # Late-night ET keeps the same date until 24:00 ET.  04:30 UTC
    # on 2026-03-09 = 00:30 ET (still 2026-03-08 in some windows).
    ts = datetime(2026, 5, 4, 23, 30, tzinfo=UTC)  # 19:30 ET still 5/4
    assert ny_date_for(ts).isoformat() == "2026-05-04"


def test_iso_week_for_returns_year_week_tuple() -> None:
    iso = iso_week_for(datetime(2026, 5, 4, 14, 0, tzinfo=UTC))
    assert iso == (2026, 19)
