"""Factory helpers for confluence_engine unit tests.

Keep factories small + deterministic — every test wires its own fixture using
these helpers + tweaks. Avoid `pytest.fixture` for the entity factories so we
can call them inline with explicit kwargs (clearer than fixture parameterization).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from ict_trader.bias_engine.daily import BiasDirection, DailyBiasOutput, ExpectedDayType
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
    EntityRef,
    EventFamily,
    EventStatus,
    MarketStructureEvent,
    PriceZone,
    QualityFlags,
)
from ict_trader.planning.models import (
    DailyProfile,
    MarketNarrative,
    MarketRegime,
    SessionPermission,
    SessionState,
    WeeklyProfile,
)
from ict_trader.setup_engine.models import SetupDecision, SetupDecisionStatus
from ict_trader.time_engine.models import (
    InstrumentClass,
    KillzoneTier,
    TimingContext,
)

_TZ = UTC
BASE_TS = datetime(2026, 5, 7, 13, 30, 0, tzinfo=_TZ)


def make_event(
    *,
    symbol: str = "MNQ",
    timeframe: Timeframe = Timeframe.M5,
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
        formed_at = BASE_TS - timedelta(minutes=10)
    if price_zone is None and price_level is None:
        price_zone = PriceZone(top=Decimal("18010"), bottom=Decimal("18000"))
    return MarketStructureEvent(
        symbol=symbol,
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


def make_candles(
    count: int,
    *,
    symbol: str = "MNQ",
    timeframe: Timeframe = Timeframe.H1,
    start_ts: datetime | None = None,
    base_price: Decimal = Decimal("18000"),
    range_size: Decimal = Decimal("20"),
) -> list[Candle]:
    """Generate `count` deterministic candles for ATR / dealing-range derivation."""
    start_ts = start_ts or (BASE_TS - timedelta(hours=count))
    candles = []
    for i in range(count):
        ts = start_ts + timedelta(seconds=timeframe.seconds() * i)
        offset = Decimal(i) * Decimal("0.25")
        candles.append(
            Candle(
                symbol=symbol,
                timeframe=timeframe,
                ts_utc=ts,
                open=base_price + offset,
                high=base_price + offset + range_size,
                low=base_price + offset - range_size,
                close=base_price + offset + Decimal("1"),
                volume=Decimal(100),
                is_closed=True,
            )
        )
    return candles


def make_timeframe_state(
    *,
    timeframe: Timeframe,
    last_closed_at: datetime | None = None,
    direction: Direction | None = Direction.BULLISH,
    active_pda_refs: list[EntityRef] | None = None,
    active_liquidity_refs: list[EntityRef] | None = None,
) -> TimeframeState:
    return TimeframeState(
        timeframe=timeframe,
        last_closed_candle_at=last_closed_at or BASE_TS,
        orderflow_direction=direction,
        active_pda_refs=active_pda_refs or [],
        active_liquidity_refs=active_liquidity_refs or [],
    )


def make_snapshot(
    *,
    symbol: str = "MNQ",
    as_of: datetime | None = None,
    base_timeframe: Timeframe = Timeframe.M5,
    timeframe_states: dict[Timeframe, TimeframeState] | None = None,
    active_events: list[MarketStructureEvent] | None = None,
    recent_events: list[MarketStructureEvent] | None = None,
    liquidity_map: LiquidityMap | None = None,
    recent_candles: dict[Timeframe, list[Candle]] | None = None,
    structure_map: StructureMap | None = None,
) -> MarketStateSnapshot:
    as_of = as_of or BASE_TS
    states = timeframe_states or {Timeframe.M5: make_timeframe_state(timeframe=Timeframe.M5)}
    smap = structure_map or StructureMap(primary_timeframe=base_timeframe)
    return MarketStateSnapshot(
        symbol=symbol,
        as_of=as_of,
        base_timeframe=base_timeframe,
        data_watermark=as_of,
        timeframe_states=states,
        active_events=list(active_events or []),
        recent_events=list(recent_events or []),
        liquidity_map=liquidity_map or LiquidityMap(),
        structure_map=smap,
        recent_candles=dict(recent_candles or {}),
    )


_UNSET: object = object()


def make_narrative(
    *,
    snapshot_id: UUID | None = None,
    directional_bias: Direction = Direction.BULLISH,
    confidence: float = 0.8,
    draw_on_liquidity: Decimal | None = Decimal("18100"),
    weekly_profile: WeeklyProfile | None = WeeklyProfile.UNKNOWN,
    daily_profile: DailyProfile | None = DailyProfile.UNKNOWN,
    session_state: SessionState | None | object = _UNSET,
    market_regime: MarketRegime | None = MarketRegime.TRENDING,
    warnings: list[str] | None = None,
) -> MarketNarrative:
    if session_state is _UNSET:
        session_state = SessionState(session="ny_am", permission=SessionPermission.ALLOWED)
    return MarketNarrative(
        snapshot_id=snapshot_id or uuid4(),
        generated_at=BASE_TS,
        directional_bias=directional_bias,
        draw_on_liquidity=draw_on_liquidity,
        confidence=confidence,
        weekly_profile=weekly_profile,
        daily_profile=daily_profile,
        session_state=session_state,  # type: ignore[arg-type]
        market_regime=market_regime,
        warnings=list(warnings or []),
    )


def make_setup(
    *,
    symbol: str = "MNQ",
    timeframe: Timeframe = Timeframe.M5,
    direction: Direction = Direction.BULLISH,
    formation_ts: datetime | None = None,
    entry_price: Decimal = Decimal("18005"),
    sl_price: Decimal | None = None,
    tp1_price: Decimal | None = None,
    tp2_price: Decimal | None = None,
    model_name: SetupModel = SetupModel.UNICORN,
    supporting_atom_refs: dict[str, UUID] | None = None,
    quality_flags: SetupQualityFlags | None = None,
    explain: list[str] | None = None,
) -> Setup:
    if direction == Direction.BULLISH:
        sl_price = sl_price or entry_price - Decimal("5")
        tp1_price = tp1_price or entry_price + Decimal("10")
        tp2_price = tp2_price or entry_price + Decimal("20")
    else:
        sl_price = sl_price or entry_price + Decimal("5")
        tp1_price = tp1_price or entry_price - Decimal("10")
        tp2_price = tp2_price or entry_price - Decimal("20")
    qflags = quality_flags or SetupQualityFlags(bias_aligned=True, killzone=True)
    refs = supporting_atom_refs or {"fvg": uuid4(), "breaker": uuid4()}
    return Setup(
        model_name=model_name,
        symbol=symbol,
        timeframe=timeframe,
        direction=direction,
        formation_ts=formation_ts or BASE_TS,
        entry_price=entry_price,
        sl_price=sl_price,
        tp1_price=tp1_price,
        tp2_price=tp2_price,
        supporting_atom_refs=refs,
        quality_flags=qflags,
        explain=explain or ["test setup"],
    )


def make_decision(
    *,
    setup_model: SetupModel = SetupModel.UNICORN,
    direction: Direction = Direction.BULLISH,
    snapshot_id: UUID | None = None,
    plan_id: UUID | None = None,
    evidence: list[EntityRef] | None = None,
) -> SetupDecision:
    return SetupDecision(
        snapshot_id=snapshot_id or uuid4(),
        plan_id=plan_id or uuid4(),
        setup_model=setup_model,
        status=SetupDecisionStatus.CONFIRMED,
        direction=direction,
        decided_at=BASE_TS,
        evidence=list(evidence or [EntityRef(kind="fvg", id=uuid4(), context="market_structure")]),
        explain=["test decision"],
    )


def make_daily_bias(
    *,
    bias_direction: BiasDirection = BiasDirection.BULLISH,
    confidence: float = 0.85,
    pdh_level: Decimal | None = Decimal("18020"),
    pdl_level: Decimal | None = Decimal("17980"),
    draw_on_liquidity_target: Decimal | None = Decimal("18100"),
) -> DailyBiasOutput:
    return DailyBiasOutput(
        bias_direction=bias_direction,
        confidence=confidence,
        narrative_reason="test fixture",
        pdh_level=pdh_level,
        pdl_level=pdl_level,
        draw_on_liquidity_target=draw_on_liquidity_target,
        expected_day_type=ExpectedDayType.T1_TREND_BULLISH,
    )


def make_timing(
    *,
    in_killzone: KillzoneTier | None = KillzoneTier.NY_AM,
    in_macro: bool = True,
    macro_id: str | None = None,
    instrument: str = "MNQ",
    instrument_class: InstrumentClass = InstrumentClass.INDEX,
) -> TimingContext:
    macro_id_resolved = macro_id if in_macro else None
    if in_macro and macro_id_resolved is None:
        macro_id_resolved = "macro_0930_index"
    active_kz_id = None
    if in_killzone is not None:
        active_kz_id = f"{in_killzone.value}_kz_index"
    return TimingContext(
        ts=BASE_TS,
        instrument=instrument,
        instrument_class=instrument_class,
        in_killzone=in_killzone,
        active_killzone_id=active_kz_id,
        in_macro=in_macro,
        active_macro_id=macro_id_resolved,
        in_lunch_blackout=False,
        ipda_lookback_trading_days=20,
        quality_flags=[],
    )


__all__ = [
    "BASE_TS",
    "make_candles",
    "make_daily_bias",
    "make_decision",
    "make_event",
    "make_narrative",
    "make_setup",
    "make_snapshot",
    "make_timeframe_state",
    "make_timing",
]
