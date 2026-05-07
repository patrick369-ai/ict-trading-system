"""Deterministic fixture builders for INN-177 confluence v0.2 acceptance tests.

The fixture: a 200-bar MNQ 5m candle stream starting 2026-05-07 13:30:00 UTC
(09:30 ET — NY AM open). Bar prices are a closed-form deterministic series so
two passes over the same scenario builder produce byte-identical inputs (replay
invariant per spec §3.2A / §10.2).

Each scenario builder returns the 5 entities the engine consumes:
``(setup, snapshot, narrative, timing, daily_bias)`` plus the anchor fvg event
so the test can verify atom backfill on it.

Subscore design — every scenario chooses inputs that drive each of the 7 outer
dimensions to a known target subscore. The scenario builders document the
target subscore + its derivation (per `docs/m2/confluence_layer_contract.md`
§4A formulas) so the assertions in `test_c2_v02_acceptance.py` can lock the
expected tier deterministically.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from ict_trader.bias_engine.daily import (
    BiasDirection,
    DailyBiasOutput,
    ExpectedDayType,
)
from ict_trader.core import SetupModel
from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.entry_engine.models import Setup, SetupQualityFlags
from ict_trader.market_state.models import (
    LiquidityMap,
    MarketStateSnapshot,
    StructureMap,
    TimeframeState,
)
from ict_trader.market_structure.models import (
    Direction,
    EventFamily,
    EventStatus,
    MarketStructureEvent,
    PriceZone,
    QualityFlags,
)
from ict_trader.planning.models import (
    DailyProfile,
    DOLEntry,
    MarketNarrative,
    MarketRegime,
    SessionPermission,
    SessionState,
    WeeklyProfile,
)
from ict_trader.time_engine.models import (
    InstrumentClass,
    KillzoneTier,
    TimingContext,
)

SYMBOL = "MNQ"
BASE_TF = Timeframe.M5
TZ = UTC

# 2026-05-07 13:30 UTC == 09:30 ET (NY AM open, no DST in the test month
# domain — this is a fixture timestamp, not a real-clock dependency).
START_TS = datetime(2026, 5, 7, 13, 30, tzinfo=TZ)
TOTAL_BARS = 200


# ---------------------------------------------------------------------------
# 200-bar deterministic candle stream
# ---------------------------------------------------------------------------


def build_200_bar_mnq_5m_series() -> list[Candle]:
    """200 closed M5 candles, deterministic OHLCV.

    Series shape: linear uptrend `open = 18000 + 0.25 * i`, range
    `[open - 2, open + 3]`, close = open + 1. Every bar is closed.

    Range size 5 points is intentional — large enough that Confluence
    calculators that derive H1 / H4 from M5 candles see a non-trivial ATR.
    """
    base_price = Decimal("18000")
    candles: list[Candle] = []
    for i in range(TOTAL_BARS):
        ts = START_TS + timedelta(seconds=BASE_TF.seconds() * i)
        open_p = base_price + Decimal(i) * Decimal("0.25")
        candles.append(
            Candle(
                symbol=SYMBOL,
                timeframe=BASE_TF,
                ts_utc=ts,
                open=open_p,
                high=open_p + Decimal("3"),
                low=open_p - Decimal("2"),
                close=open_p + Decimal("1"),
                volume=Decimal(100),
                is_closed=True,
            )
        )
    return candles


def build_h1_candles_from_m5(m5_candles: list[Candle], window: int = 20) -> list[Candle]:
    """Synthesise H1 candles aligned with the M5 fixture for ATR derivation."""
    bar = m5_candles[0]
    out: list[Candle] = []
    for j in range(window):
        anchor = m5_candles[min(len(m5_candles) - 1, j * 12)]
        out.append(
            Candle(
                symbol=SYMBOL,
                timeframe=Timeframe.H1,
                ts_utc=bar.ts_utc + timedelta(hours=j),
                open=anchor.open,
                high=anchor.high + Decimal("8"),
                low=anchor.low - Decimal("8"),
                close=anchor.close,
                volume=Decimal(100),
                is_closed=True,
            )
        )
    return out


def build_h4_candles_from_m5(m5_candles: list[Candle]) -> list[Candle]:
    """Synthesise H4 candles wide enough to host the dealing-range fallback."""
    out: list[Candle] = []
    bar = m5_candles[0]
    for j in range(5):
        out.append(
            Candle(
                symbol=SYMBOL,
                timeframe=Timeframe.H4,
                ts_utc=bar.ts_utc + timedelta(hours=4 * j),
                open=Decimal("18000"),
                high=Decimal("18100"),
                low=Decimal("17900"),
                close=Decimal("18000") + Decimal(j),
                volume=Decimal(100),
                is_closed=True,
            )
        )
    return out


# ---------------------------------------------------------------------------
# Event helpers
# ---------------------------------------------------------------------------


def make_event(
    *,
    timeframe: Timeframe = BASE_TF,
    family: EventFamily = EventFamily.PDA,
    event_type: str = "fvg",
    direction: Direction | None = Direction.BULLISH,
    status: EventStatus = EventStatus.CONFIRMED,
    formed_at: datetime | None = None,
    price_zone: PriceZone | None = None,
    price_level: Decimal | None = None,
    quality_flags: QualityFlags | None = None,
) -> MarketStructureEvent:
    if formed_at is None:
        formed_at = START_TS - timedelta(minutes=10)
    if price_zone is None and price_level is None:
        price_zone = PriceZone(top=Decimal("18010"), bottom=Decimal("18000"))
    return MarketStructureEvent(
        symbol=SYMBOL,
        timeframe=timeframe,
        family=family,
        event_type=event_type,
        direction=direction,
        status=status,
        formed_at=formed_at,
        price_zone=price_zone,
        price_level=price_level,
        quality_flags=dict(quality_flags or {}),
    )


# ---------------------------------------------------------------------------
# Scenario inputs — return tuple shared across acceptance tests
# ---------------------------------------------------------------------------


class ScenarioInputs:
    """Bundle the 5 engine inputs + bookkeeping refs."""

    def __init__(
        self,
        *,
        setup: Setup,
        snapshot: MarketStateSnapshot,
        narrative: MarketNarrative | None,
        timing: TimingContext | None,
        daily_bias: DailyBiasOutput | None,
        anchor_event: MarketStructureEvent | None = None,
        ec_distance_hours: Decimal | None = Decimal("48"),
    ) -> None:
        self.setup = setup
        self.snapshot = snapshot
        self.narrative = narrative
        self.timing = timing
        self.daily_bias = daily_bias
        self.anchor_event = anchor_event
        self.ec_distance_hours = ec_distance_hours


def _ny_am_killzone_id() -> str:
    return "ny_am_kz_index"


# --- Scenario 1 — S-tier (target: every subscore 1.0) -------------------


def build_s_tier_inputs(formation_idx: int = 120) -> ScenarioInputs:
    """High-confluence Unicorn — every subscore ≥ 0.75; total ≥ 0.75; tier=S.

    Subscore design (per §4A formulas + default config):
        HTF PDA overlap: 3 timeframes (M15 ∩ H1 ∩ H4) carry BULLISH PDA atoms
            whose price_zone overlaps the entry zone → overlap_count=3 → 1.0
        Key level proximity: pdh_level == entry_price (distance=0 ATR) → 1.0
        PD zone: BULLISH at the very bottom of an H4 dealing range → pos≈0
            → score ≈ 1.0
        Event confluence: 6 same-direction events (sweep+reversal=0.25,
            inducement_swept=0.25, mss=0.20, cisd=0.15, displacement=0.10,
            bos=0.05) sum to 1.00 → cap 1.0
        Bias alignment: directional_bias=BULLISH (1.0) + confidence=1.0 (1.0)
            + 4 tier engine_versions (1.0) + 0 warnings (1.0) → mean = 1.0
        Geometry: zone_size=21 ticks (mid 2..40 → 1.0) + freshness=1.0
            + Unicorn overlap_size_ticks=10 (≥8 → 1.0) → mean = 1.0
        Timing: in_macro=true (1.0) + NY_AM (1.0) + ec=48h (≥24h → 1.0)
            → outer = 1.0
    """
    candles = build_200_bar_mnq_5m_series()
    formation_bar = candles[formation_idx]
    formation_ts = formation_bar.ts_utc
    entry_price = formation_bar.close  # entry = candle close (deterministic)

    # Entry zone aligned with anchor FVG; 21 ticks wide (top-bottom = 21*0.25 = 5.25).
    setup_entry_zone = PriceZone(
        top=entry_price + Decimal("3.0"),
        bottom=entry_price - Decimal("2.25"),
    )

    anchor_fvg = make_event(
        event_type="fvg",
        family=EventFamily.PDA,
        formed_at=formation_ts,  # freshness = 1.0
        price_zone=setup_entry_zone,
    )

    # 3 HTF PDA atoms aligned with the entry zone — drives htf_pda_overlap=1.0
    htf_atoms = [
        make_event(
            timeframe=tf,
            event_type="fvg",
            family=EventFamily.PDA,
            formed_at=formation_ts - timedelta(hours=2),
            price_zone=setup_entry_zone,
        )
        for tf in (Timeframe.M15, Timeframe.H1, Timeframe.H4)
    ]

    # Event confluence stack: 6 same-direction events
    sweep = make_event(
        event_type="liquidity_sweep",
        family=EventFamily.LIQUIDITY,
        formed_at=formation_ts - timedelta(minutes=10),
        price_level=formation_bar.low,
        price_zone=None,
        quality_flags={"had_reversal": True},
    )
    inducement = make_event(
        event_type="inducement_swept",
        family=EventFamily.LIQUIDITY,
        formed_at=formation_ts - timedelta(minutes=8),
        price_level=formation_bar.low - Decimal("1"),
        price_zone=None,
    )
    mss = make_event(
        event_type="mss",
        family=EventFamily.STRUCTURE,
        formed_at=formation_ts - timedelta(minutes=6),
        price_level=formation_bar.high,
        price_zone=None,
    )
    cisd = make_event(
        event_type="cisd",
        family=EventFamily.STRUCTURE,
        formed_at=formation_ts - timedelta(minutes=4),
        price_level=formation_bar.high - Decimal("1"),
        price_zone=None,
    )
    displacement = make_event(
        event_type="displacement",
        family=EventFamily.STRUCTURE,
        formed_at=formation_ts - timedelta(minutes=3),
        price_level=formation_bar.high - Decimal("0.5"),
        price_zone=None,
    )
    bos = make_event(
        event_type="bos",
        family=EventFamily.STRUCTURE,
        formed_at=formation_ts - timedelta(minutes=2),
        price_level=formation_bar.high + Decimal("0.5"),
        price_zone=None,
    )

    # PWH key level pool sitting on top of the dealing range — also contributes
    # liquidity_map.draw_candidates so KeyLevelProximity calculator picks it up.
    pwh_pool = make_event(
        event_type="liquidity_pool",
        family=EventFamily.LIQUIDITY,
        formed_at=formation_ts - timedelta(hours=4),
        price_level=Decimal("18100"),
        price_zone=None,
        quality_flags={"attribute": "PWH", "pool_type": "BSL"},
    )
    psl_pool = make_event(
        event_type="liquidity_pool",
        family=EventFamily.LIQUIDITY,
        formed_at=formation_ts - timedelta(hours=4),
        price_level=Decimal("17900"),
        price_zone=None,
        quality_flags={"attribute": "PDL", "pool_type": "SSL"},
    )

    timeframe_states = {
        BASE_TF: TimeframeState(
            timeframe=BASE_TF,
            last_closed_candle_at=formation_ts,
            orderflow_direction=Direction.BULLISH,
        ),
        Timeframe.M15: TimeframeState(
            timeframe=Timeframe.M15,
            last_closed_candle_at=formation_ts,
            orderflow_direction=Direction.BULLISH,
            active_pda_refs=[htf_atoms[0].ref],
            active_liquidity_refs=[pwh_pool.ref, psl_pool.ref],
        ),
        Timeframe.H1: TimeframeState(
            timeframe=Timeframe.H1,
            last_closed_candle_at=formation_ts,
            orderflow_direction=Direction.BULLISH,
            active_pda_refs=[htf_atoms[1].ref],
            active_liquidity_refs=[pwh_pool.ref, psl_pool.ref],
        ),
        Timeframe.H4: TimeframeState(
            timeframe=Timeframe.H4,
            last_closed_candle_at=formation_ts,
            orderflow_direction=Direction.BULLISH,
            active_pda_refs=[htf_atoms[2].ref],
            active_liquidity_refs=[pwh_pool.ref, psl_pool.ref],
        ),
    }

    # Tight H4 dealing range with entry near the bottom → BULLISH PD zone ≈ 1.0
    h4_dealing_range = [
        Candle(
            symbol=SYMBOL,
            timeframe=Timeframe.H4,
            ts_utc=formation_ts - timedelta(hours=4 * (5 - j)),
            open=Decimal("18000"),
            high=Decimal("18100"),
            low=Decimal("17900"),
            close=Decimal("18020"),
            volume=Decimal(100),
            is_closed=True,
        )
        for j in range(1, 6)
    ]

    snapshot = MarketStateSnapshot(
        symbol=SYMBOL,
        as_of=formation_ts,
        base_timeframe=BASE_TF,
        data_watermark=formation_ts,
        latest_price=entry_price,
        timeframe_states=timeframe_states,
        active_events=[
            anchor_fvg,
            *htf_atoms,
            sweep,
            inducement,
            mss,
            cisd,
            displacement,
            bos,
            pwh_pool,
            psl_pool,
        ],
        recent_events=[],
        liquidity_map=LiquidityMap(
            nearest_bsl=pwh_pool.ref,
            nearest_ssl=psl_pool.ref,
            draw_candidates=[pwh_pool.ref, psl_pool.ref],
        ),
        structure_map=StructureMap(
            primary_timeframe=BASE_TF,
            current_direction=Direction.BULLISH,
        ),
        recent_candles={
            BASE_TF: candles[max(0, formation_idx - 20) : formation_idx + 1],
            Timeframe.H1: build_h1_candles_from_m5(candles),
            Timeframe.H4: h4_dealing_range,
        },
    )

    setup = Setup(
        model_name=SetupModel.UNICORN,
        symbol=SYMBOL,
        timeframe=BASE_TF,
        direction=Direction.BULLISH,
        formation_ts=formation_ts,
        entry_price=entry_price,
        sl_price=entry_price - Decimal("5"),
        tp1_price=entry_price + Decimal("10"),
        tp2_price=entry_price + Decimal("20"),
        supporting_atom_refs={"fvg": anchor_fvg.id, "breaker": uuid4()},
        quality_flags=SetupQualityFlags(
            bias_aligned=True,
            killzone=True,
            overlap_size_ticks=10,
            entered_at_sweet_spot=True,
        ),
        explain=["S-tier scenario"],
    )

    narrative = MarketNarrative(
        snapshot_id=snapshot.id,
        generated_at=formation_ts,
        directional_bias=Direction.BULLISH,
        draw_on_liquidity=Decimal("18100"),
        confidence=1.0,
        weekly_profile=WeeklyProfile.II_CLASSIC_TUESDAY_HIGH,
        daily_profile=DailyProfile.T1_TREND_BULLISH_OLHC,
        session_state=SessionState(session="ny_am", permission=SessionPermission.ALLOWED),
        market_regime=MarketRegime.TRENDING,
        dol_hierarchy=[
            DOLEntry(source_engine="weekly", target=Decimal("18100"), confidence=0.9, rank=0),
            DOLEntry(source_engine="daily", target=Decimal("18100"), confidence=0.85, rank=1),
        ],
        engine_versions={
            "weekly": "v0.1",
            "daily": "v0.1",
            "session": "v0.1",
            "intraday": "v0.1",
        },
        warnings=[],
        aggregator_warnings=[],
    )

    timing = TimingContext(
        ts=formation_ts,
        instrument=SYMBOL,
        instrument_class=InstrumentClass.INDEX,
        in_killzone=KillzoneTier.NY_AM,
        active_killzone_id=_ny_am_killzone_id(),
        in_macro=True,
        active_macro_id="macro_0950_index",
    )

    daily_bias = DailyBiasOutput(
        bias_direction=BiasDirection.BULLISH,
        confidence=0.9,
        narrative_reason="s tier scenario",
        pdh_level=entry_price,  # distance 0 → key_level_proximity = 1.0
        pdl_level=Decimal("17900"),
        draw_on_liquidity_target=Decimal("18100"),
        expected_day_type=ExpectedDayType.T1_TREND_BULLISH,
    )

    return ScenarioInputs(
        setup=setup,
        snapshot=snapshot,
        narrative=narrative,
        timing=timing,
        daily_bias=daily_bias,
        anchor_event=anchor_fvg,
    )


# --- Scenario 2 — C-tier (target: total in [0.30, 0.45)) ----------------


def build_c_tier_inputs(formation_idx: int = 60) -> ScenarioInputs:
    """Marginal Unicorn — score lands in C tier (0.30..0.45) → multiplier 0.2.

    Subscore design (per §4A):
        HTF PDA overlap: 1 tf overlaps (only M15) → 0.4
        Key level proximity: pdh exists but ATR distance ≈ 1.3 → ratio
            (2.0-1.3)/(2.0-0.25) = 0.4
        PD zone: BULLISH but at premium half (pos=0.7) → 0.3
        Event confluence: sweep_with_reversal (0.25) + bos_recent (0.05) = 0.30
        Bias alignment: NEUTRAL bias (0.5 component A) + confidence 0.2
            (component B = (0.2/0.4)*0.4 = 0.2) + engine_versions empty
            (component C = None / degraded) + 6 warnings (component D = 0.4)
            → mean over 3 valid components = (0.5+0.2+0.4)/3 = 0.3667
        Geometry: zone 3 ticks (0.5263) + freshness=0.4 (formed 30 bars ago)
            + Unicorn overlap_size_ticks=1 (0.4) → mean ≈ 0.4421
        Timing: in_macro=False (0.3) + dead zone (0.1) + ec_proximity medium
            6h..24h (0.6) → outer ≈ 0.285

    Total ≈ 0.10*0.4 + 0.10*0.4 + 0.10*0.3 + 0.20*0.30 + 0.20*0.3667
            + 0.15*0.4421 + 0.15*0.285
          ≈ 0.04 + 0.04 + 0.03 + 0.06 + 0.0733 + 0.0663 + 0.0428 ≈ 0.353
    Tier C (≥0.30, <0.45); multiplier 0.2.
    """
    candles = build_200_bar_mnq_5m_series()
    formation_bar = candles[formation_idx]
    formation_ts = formation_bar.ts_utc
    entry_price = formation_bar.close

    # Tight 3-tick entry zone (0.75 points). Drives geometry component A=0.5263.
    setup_entry_zone = PriceZone(
        top=entry_price + Decimal("0.5"),
        bottom=entry_price - Decimal("0.25"),
    )

    # FVG was formed 30 bars (= 30 * 5 = 150 minutes) before formation_ts;
    # freshness = 1 - 30/50 = 0.4
    fvg_formed_at = formation_ts - timedelta(minutes=5 * 30)
    anchor_fvg = make_event(
        event_type="fvg",
        family=EventFamily.PDA,
        formed_at=fvg_formed_at,
        price_zone=setup_entry_zone,
    )

    # Only ONE htf timeframe (M15) carries an overlapping PDA atom.
    m15_pda = make_event(
        timeframe=Timeframe.M15,
        event_type="fvg",
        family=EventFamily.PDA,
        formed_at=formation_ts - timedelta(hours=2),
        price_zone=setup_entry_zone,
    )

    # Sweep + bos events for event_confluence = 0.30
    sweep = make_event(
        event_type="liquidity_sweep",
        family=EventFamily.LIQUIDITY,
        formed_at=formation_ts - timedelta(minutes=12),
        price_level=formation_bar.low,
        price_zone=None,
        quality_flags={"had_reversal": True},
    )
    bos = make_event(
        event_type="bos",
        family=EventFamily.STRUCTURE,
        formed_at=formation_ts - timedelta(minutes=8),
        price_level=formation_bar.high,
        price_zone=None,
    )

    # Liquidity pool tagged PWH at distance ≈ 1.3 H1-ATR from entry. We seed
    # H1 candles with high-low range ≈ 25 (so ATR ≈ 25), then place the level
    # at entry + 32.5 → ratio 32.5/25 = 1.3 → key_level subscore = 0.4.
    pdh_pool_level = entry_price + Decimal("32.5")
    pdh_pool = make_event(
        event_type="liquidity_pool",
        family=EventFamily.LIQUIDITY,
        formed_at=formation_ts - timedelta(hours=4),
        price_level=pdh_pool_level,
        price_zone=None,
        quality_flags={"attribute": "PDH", "pool_type": "BSL"},
    )

    # H4 dealing range [17900, 18100] for PD calc; entry is 0.7 of the way up
    # the range (positioned by raising entry vs. the 17900 floor).
    pd_low = entry_price - Decimal("70")  # makes pos = 70/100 = 0.7
    pd_high = entry_price + Decimal("30")
    bsl_event = make_event(
        event_type="liquidity_pool",
        family=EventFamily.LIQUIDITY,
        timeframe=Timeframe.H4,
        formed_at=formation_ts - timedelta(hours=8),
        price_level=pd_high,
        price_zone=None,
        quality_flags={"attribute": "BSL", "pool_type": "BSL"},
    )
    ssl_event = make_event(
        event_type="liquidity_pool",
        family=EventFamily.LIQUIDITY,
        timeframe=Timeframe.H4,
        formed_at=formation_ts - timedelta(hours=8),
        price_level=pd_low,
        price_zone=None,
        quality_flags={"attribute": "SSL", "pool_type": "SSL"},
    )

    timeframe_states = {
        BASE_TF: TimeframeState(
            timeframe=BASE_TF,
            last_closed_candle_at=formation_ts,
            orderflow_direction=Direction.BULLISH,
        ),
        Timeframe.M15: TimeframeState(
            timeframe=Timeframe.M15,
            last_closed_candle_at=formation_ts,
            orderflow_direction=Direction.BULLISH,
            active_pda_refs=[m15_pda.ref],
        ),
        Timeframe.H1: TimeframeState(
            timeframe=Timeframe.H1,
            last_closed_candle_at=formation_ts,
            orderflow_direction=Direction.NEUTRAL,
            active_pda_refs=[],  # no overlap on H1
        ),
        Timeframe.H4: TimeframeState(
            timeframe=Timeframe.H4,
            last_closed_candle_at=formation_ts,
            orderflow_direction=Direction.NEUTRAL,
            active_pda_refs=[],
            active_liquidity_refs=[bsl_event.ref, ssl_event.ref],
        ),
    }

    # H1 candles with deterministic 25-point range so ATR(14) ≈ 25.
    h1_candles: list[Candle] = []
    for j in range(20):
        h1_candles.append(
            Candle(
                symbol=SYMBOL,
                timeframe=Timeframe.H1,
                ts_utc=formation_ts - timedelta(hours=20 - j),
                open=Decimal("18000"),
                high=Decimal("18012.5"),
                low=Decimal("17987.5"),
                close=Decimal("18000"),
                volume=Decimal(100),
                is_closed=True,
            )
        )

    snapshot = MarketStateSnapshot(
        symbol=SYMBOL,
        as_of=formation_ts,
        base_timeframe=BASE_TF,
        data_watermark=formation_ts,
        latest_price=entry_price,
        timeframe_states=timeframe_states,
        active_events=[anchor_fvg, m15_pda, sweep, bos, pdh_pool, bsl_event, ssl_event],
        recent_events=[],
        liquidity_map=LiquidityMap(
            nearest_bsl=pdh_pool.ref,
            draw_candidates=[pdh_pool.ref],
        ),
        structure_map=StructureMap(
            primary_timeframe=BASE_TF,
            current_direction=Direction.BULLISH,
        ),
        recent_candles={
            BASE_TF: candles[max(0, formation_idx - 20) : formation_idx + 1],
            Timeframe.H1: h1_candles,
        },
    )

    setup = Setup(
        model_name=SetupModel.UNICORN,
        symbol=SYMBOL,
        timeframe=BASE_TF,
        direction=Direction.BULLISH,
        formation_ts=formation_ts,
        entry_price=entry_price,
        sl_price=entry_price - Decimal("5"),
        tp1_price=entry_price + Decimal("10"),
        tp2_price=entry_price + Decimal("20"),
        supporting_atom_refs={"fvg": anchor_fvg.id},
        quality_flags=SetupQualityFlags(
            bias_aligned=True,
            killzone=False,  # dead zone
            overlap_size_ticks=1,
        ),
        explain=["C-tier scenario"],
    )

    narrative = MarketNarrative(
        snapshot_id=snapshot.id,
        generated_at=formation_ts,
        directional_bias=Direction.NEUTRAL,
        draw_on_liquidity=Decimal("18050"),
        confidence=0.2,
        weekly_profile=WeeklyProfile.UNKNOWN,
        daily_profile=DailyProfile.T7_RANGE_OR_INSIDE_DAY,
        session_state=SessionState(session="asia", permission=SessionPermission.ALLOWED),
        market_regime=MarketRegime.RANGING,
        warnings=["w1", "w2", "w3", "w4", "w5", "w6"],
        engine_versions={},
        aggregator_warnings=[],
    )

    timing = TimingContext(
        ts=formation_ts,
        instrument=SYMBOL,
        instrument_class=InstrumentClass.INDEX,
        in_killzone=None,  # dead zone
        in_macro=False,
    )

    daily_bias = DailyBiasOutput(
        bias_direction=BiasDirection.NEUTRAL,
        confidence=0.3,
        narrative_reason="c tier scenario",
        pdh_level=pdh_pool_level,
        pdl_level=Decimal("17900"),
        draw_on_liquidity_target=Decimal("18050"),
        expected_day_type=ExpectedDayType.T7_RANGE_OR_INSIDE,
    )

    return ScenarioInputs(
        setup=setup,
        snapshot=snapshot,
        narrative=narrative,
        timing=timing,
        daily_bias=daily_bias,
        anchor_event=anchor_fvg,
        ec_distance_hours=Decimal("8"),  # medium ec_proximity → 0.6
    )


# --- Scenario 3 — Reject (total < 0.30, NOT driven by timing alone) ------


def build_reject_low_quality_inputs(formation_idx: int = 30) -> ScenarioInputs:
    """Comprehensive low quality — total < 0.30 → tier=Reject.

    Patrick 弹性原则 (§2B.2): reject is綜合 score, NOT a single-dim hard gate.
    To prove the弹性 invariant we deliberately pin TIMING at 1.0 (NY AM macro
    + far ec) — the setup still rejects because the OTHER 6 dims are weak.

    Subscore design:
        HTF PDA overlap: no overlapping atoms → overlap_count=0 → 0.1
        Key level proximity: pdh sits 2.4*ATR away → ≥ too_far_atr_threshold
            → 0.0
        PD zone: BULLISH at premium pos=0.9 → 0.1
        Event confluence: zero matching events → 0.0
        Bias alignment: opposite directional_bias (BEARISH for BULLISH setup)
            → A=0.0 + confidence 0.0 → B=0.0 + 0 tiers → C=None
            + 6 warnings → D=0.4 → mean = (0+0+0.4)/3 = 0.1333
        Geometry: A=0.3 (zone 1 tick → narrow boundary) + B=0.0
            (formed > 50 bars ago) + C=0.2 (overlap_size_ticks=0) → mean ≈ 0.166
        Timing: macro=1.0 + NY_AM=1.0 + ec=48h=1.0 → 1.0  (timing is fine!)

    Total ≈ 0.10*0.1 + 0.10*0.0 + 0.10*0.1 + 0.20*0.0 + 0.20*0.1333
            + 0.15*0.1666 + 0.15*1.0
          ≈ 0.01 + 0 + 0.01 + 0 + 0.0267 + 0.025 + 0.15 ≈ 0.222
    Tier=Reject (<0.30); multiplier=0.0.
    """
    candles = build_200_bar_mnq_5m_series()
    formation_bar = candles[formation_idx]
    formation_ts = formation_bar.ts_utc
    entry_price = formation_bar.close

    # Tiny 1-tick entry zone (0.25 points) — boundary case for geometry.
    setup_entry_zone = PriceZone(
        top=entry_price + Decimal("0.125"),
        bottom=entry_price - Decimal("0.125"),
    )

    # FVG formed 60 bars ago (> max=50) → freshness B=0.0
    fvg_formed_at = formation_ts - timedelta(minutes=5 * 60)
    anchor_fvg = make_event(
        event_type="fvg",
        family=EventFamily.PDA,
        formed_at=fvg_formed_at,
        price_zone=setup_entry_zone,
    )

    # No overlapping HTF PDA atoms — overlap_count=0 → 0.1
    far_pda_zone = PriceZone(
        top=entry_price + Decimal("100"),
        bottom=entry_price + Decimal("90"),
    )
    m15_pda = make_event(
        timeframe=Timeframe.M15,
        event_type="fvg",
        family=EventFamily.PDA,
        formed_at=formation_ts - timedelta(hours=2),
        price_zone=far_pda_zone,
    )

    # Key level at entry+60 with H1-ATR ≈ 25 → distance 2.4*ATR ≥ too_far → 0.0
    pdh_pool = make_event(
        event_type="liquidity_pool",
        family=EventFamily.LIQUIDITY,
        formed_at=formation_ts - timedelta(hours=4),
        price_level=entry_price + Decimal("60"),
        price_zone=None,
        quality_flags={"attribute": "PDH", "pool_type": "BSL"},
    )

    # H4 dealing range [entry-10, entry+90] → entry pos = 10/100 = 0.1 → BULLISH
    # PD score = 1 - 0.1 = 0.9? Wait that's HIGH. We want premium (pos=0.9 / score 0.1)
    # for low score. Flip: range [entry-90, entry+10] → pos=90/100=0.9 → BULLISH score=1-0.9=0.1
    pd_low = entry_price - Decimal("90")
    pd_high = entry_price + Decimal("10")
    bsl_event = make_event(
        event_type="liquidity_pool",
        family=EventFamily.LIQUIDITY,
        timeframe=Timeframe.H4,
        formed_at=formation_ts - timedelta(hours=8),
        price_level=pd_high,
        price_zone=None,
        quality_flags={"attribute": "BSL", "pool_type": "BSL"},
    )
    ssl_event = make_event(
        event_type="liquidity_pool",
        family=EventFamily.LIQUIDITY,
        timeframe=Timeframe.H4,
        formed_at=formation_ts - timedelta(hours=8),
        price_level=pd_low,
        price_zone=None,
        quality_flags={"attribute": "SSL", "pool_type": "SSL"},
    )

    timeframe_states = {
        BASE_TF: TimeframeState(
            timeframe=BASE_TF,
            last_closed_candle_at=formation_ts,
            orderflow_direction=Direction.BULLISH,
        ),
        Timeframe.M15: TimeframeState(
            timeframe=Timeframe.M15,
            last_closed_candle_at=formation_ts,
            orderflow_direction=Direction.NEUTRAL,
            active_pda_refs=[m15_pda.ref],  # exists but doesn't overlap
        ),
        Timeframe.H1: TimeframeState(
            timeframe=Timeframe.H1,
            last_closed_candle_at=formation_ts,
            orderflow_direction=Direction.NEUTRAL,
        ),
        Timeframe.H4: TimeframeState(
            timeframe=Timeframe.H4,
            last_closed_candle_at=formation_ts,
            orderflow_direction=Direction.NEUTRAL,
            active_liquidity_refs=[bsl_event.ref, ssl_event.ref],
        ),
    }

    h1_candles: list[Candle] = []
    for j in range(20):
        h1_candles.append(
            Candle(
                symbol=SYMBOL,
                timeframe=Timeframe.H1,
                ts_utc=formation_ts - timedelta(hours=20 - j),
                open=Decimal("18000"),
                high=Decimal("18012.5"),
                low=Decimal("17987.5"),
                close=Decimal("18000"),
                volume=Decimal(100),
                is_closed=True,
            )
        )

    snapshot = MarketStateSnapshot(
        symbol=SYMBOL,
        as_of=formation_ts,
        base_timeframe=BASE_TF,
        data_watermark=formation_ts,
        latest_price=entry_price,
        timeframe_states=timeframe_states,
        active_events=[anchor_fvg, m15_pda, pdh_pool, bsl_event, ssl_event],
        recent_events=[],
        liquidity_map=LiquidityMap(
            nearest_bsl=pdh_pool.ref,
            draw_candidates=[pdh_pool.ref],
        ),
        structure_map=StructureMap(
            primary_timeframe=BASE_TF,
            current_direction=Direction.NEUTRAL,
        ),
        recent_candles={
            BASE_TF: candles[max(0, formation_idx - 20) : formation_idx + 1],
            Timeframe.H1: h1_candles,
        },
    )

    setup = Setup(
        model_name=SetupModel.UNICORN,
        symbol=SYMBOL,
        timeframe=BASE_TF,
        direction=Direction.BULLISH,
        formation_ts=formation_ts,
        entry_price=entry_price,
        sl_price=entry_price - Decimal("5"),
        tp1_price=entry_price + Decimal("10"),
        tp2_price=entry_price + Decimal("20"),
        supporting_atom_refs={"fvg": anchor_fvg.id},
        quality_flags=SetupQualityFlags(
            bias_aligned=False,
            killzone=True,
            overlap_size_ticks=0,  # geometry C = 0.2
        ),
        explain=["Reject scenario"],
    )

    # Opposite directional bias to drive bias_alignment.A = 0.0
    narrative = MarketNarrative(
        snapshot_id=snapshot.id,
        generated_at=formation_ts,
        directional_bias=Direction.BEARISH,  # opposite to BULLISH setup
        draw_on_liquidity=Decimal("17900"),
        confidence=0.0,
        weekly_profile=WeeklyProfile.UNKNOWN,
        daily_profile=DailyProfile.UNKNOWN,
        session_state=SessionState(session="ny_am", permission=SessionPermission.ALLOWED),
        market_regime=MarketRegime.RANGING,
        warnings=["w1", "w2", "w3", "w4", "w5", "w6"],
        engine_versions={},
        aggregator_warnings=[],
    )

    # Timing pinned at 1.0 to prove弹性 invariant — NY AM + macro + far ec
    timing = TimingContext(
        ts=formation_ts,
        instrument=SYMBOL,
        instrument_class=InstrumentClass.INDEX,
        in_killzone=KillzoneTier.NY_AM,
        active_killzone_id=_ny_am_killzone_id(),
        in_macro=True,
        active_macro_id="macro_0950_index",
    )

    daily_bias = DailyBiasOutput(
        bias_direction=BiasDirection.BEARISH,
        confidence=0.0,
        narrative_reason="reject scenario — opposite bias, far levels",
        pdh_level=entry_price + Decimal("60"),
        pdl_level=entry_price - Decimal("100"),
        draw_on_liquidity_target=Decimal("17900"),
        expected_day_type=ExpectedDayType.UNKNOWN,
    )

    return ScenarioInputs(
        setup=setup,
        snapshot=snapshot,
        narrative=narrative,
        timing=timing,
        daily_bias=daily_bias,
        anchor_event=anchor_fvg,
        ec_distance_hours=Decimal("48"),  # far ec → 1.0
    )


# --- Scenario 4 — Multi-setup ordering -----------------------------------


def build_multi_setup_inputs(
    formation_idx: int = 100,
) -> tuple[ScenarioInputs, ScenarioInputs]:
    """Two setups for the SAME symbol on the SAME bar — one S, one C.

    Returns ``(s_tier_inputs, c_tier_inputs)``. After running the engine on
    each, the orchestrator's ``order_candidates_for_risk`` helper must place
    the S candidate first and the C candidate second.

    Both setups use the same formation_idx so the bar context (timing, snapshot
    base price) is shared; only the entry/quality differ between the two
    so the two scores diverge sharply.
    """
    s_inputs = build_s_tier_inputs(formation_idx=formation_idx)
    c_inputs = build_c_tier_inputs(formation_idx=formation_idx)
    return s_inputs, c_inputs


# --- Scenario 5 — Atom backfill -----------------------------------------


def build_backfill_inputs(formation_idx: int = 80) -> ScenarioInputs:
    """High-confluence inputs that drive bias_alignment ≥ 0.6 AND
    htf_pda_overlap_count ≥ 2 — the §6.5 boundary conditions for backfilling
    `htf_aligned=True` and `at_htf_pda=True` onto the supporting atom.

    We re-use the S-tier scenario builder because its bias_alignment subscore
    is 1.0 (≥ 0.6 threshold) and overlap_count is 3 (≥ 2 threshold). The same
    anchor FVG that engine pulls into ``score.evidence`` should receive both
    backfill flags.
    """
    return build_s_tier_inputs(formation_idx=formation_idx)
