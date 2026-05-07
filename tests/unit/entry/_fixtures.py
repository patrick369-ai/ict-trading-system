"""Shared atom fixture builders for entry_engine tests.

Constructing 13 atom kinds verbatim across many test cases is unreadable;
these helpers produce minimal-valid atoms parameterized only by the fields
each test actually cares about.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from ict_trader.bias_engine.daily import (
    BiasDirection,
    DailyBiasOutput,
)
from ict_trader.data_pipeline.models import Timeframe
from ict_trader.entry_engine.base import AtomSnapshot
from ict_trader.market_structure.models import EntityRef, PriceZone
from ict_trader.pda_engine.displacement import Displacement, DisplacementState
from ict_trader.pda_engine.models import (
    FVG,
    BreakerBlock,
    BreakerState,
    EqualLevels,
    EqualLevelsState,
    EqualLevelsType,
    FVGDirection,
    FVGState,
    FVGStrength,
    HTFPDAOverlap,
    HTFPDAOverlapState,
    Inducement,
    InducementState,
    LiquidityPool,
    LiquidityPoolState,
    LiquidityPoolType,
    LiquiditySweep,
    LiquiditySweepState,
    OBFormationType,
    OBState,
    OrderBlock,
    OTEZone,
    OTEZoneState,
    SMTDivergence,
    SMTDivergenceState,
    StructureEvent,
    StructureEventState,
    StructureEventType,
)
from ict_trader.planning.models import DailyProfile
from ict_trader.time_engine.models import (
    InstrumentClass,
    KillzoneTier,
    TimingContext,
)

# Re-export for tests so callers can `from . import _fixtures as fx` and
# reach `fx.EqualLevelsType`, etc., without importing pda_engine separately.
__all__ = [
    "BASE_TS",
    "SYMBOL",
    "TF",
    "TICK",
    "BreakerState",
    "EqualLevelsState",
    "EqualLevelsType",
    "FVGDirection",
    "FVGState",
    "HTFPDAOverlapState",
    "InducementState",
    "InstrumentClass",
    "KillzoneTier",
    "LiquidityPoolState",
    "LiquidityPoolType",
    "LiquiditySweepState",
    "OBFormationType",
    "OBState",
    "OTEZoneState",
    "SMTDivergenceState",
    "StructureEventState",
    "StructureEventType",
    "breaker",
    "daily_bias",
    "displacement",
    "equal_levels",
    "fvg",
    "htf_pda_overlap",
    "inducement",
    "liquidity_pool",
    "liquidity_sweep",
    "order_block",
    "ote_zone",
    "smt_divergence",
    "snapshot",
    "structure_event",
    "timing_context",
    "ts",
]


SYMBOL = "MNQ"
TF = Timeframe.M5
TICK = Decimal("0.25")
BASE_TS = datetime(2026, 4, 29, 14, 0, tzinfo=UTC)


def ts(offset_minutes: int = 0) -> datetime:
    return BASE_TS + timedelta(minutes=offset_minutes)


def fvg(
    *,
    direction: FVGDirection,
    top: Decimal,
    bottom: Decimal,
    state: FVGState = FVGState.ACTIVE,
    formed_offset: int = -10,
) -> FVG:
    return FVG(
        symbol=SYMBOL,
        timeframe=TF,
        direction=direction,
        left_ts=ts(formed_offset - 5),
        mid_ts=ts(formed_offset),
        right_ts=ts(formed_offset + 5),
        top=top,
        bottom=bottom,
        state=state,
        strength=FVGStrength.QUIETLY_STRONG,
    )


def breaker(
    *,
    direction: FVGDirection,
    top: Decimal,
    bottom: Decimal,
    state: BreakerState = BreakerState.FORMED,
    parent_ob_id: UUID | None = None,
    parent_displacement_id: UUID | None = None,
    formed_offset: int = -8,
    mss_confirmed: bool | None = None,
) -> BreakerBlock:
    return BreakerBlock(
        parent_ob_id=parent_ob_id or uuid4(),
        symbol=SYMBOL,
        timeframe=TF,
        direction=direction,
        top=top,
        bottom=bottom,
        formed_ts=ts(formed_offset),
        parent_ob_displacement_id=parent_displacement_id or uuid4(),
        state=state,
        mss_confirmed=mss_confirmed,
    )


def order_block(
    *,
    direction: FVGDirection,
    high: Decimal,
    low: Decimal,
    state: OBState = OBState.ACTIVE,
    formation_type: OBFormationType = OBFormationType.UNCLASSIFIED,
    cluster_offset: int = -12,
) -> OrderBlock:
    return OrderBlock(
        symbol=SYMBOL,
        timeframe=TF,
        direction=direction,
        formation_type=formation_type,
        cluster_first_ts=ts(cluster_offset - 2),
        cluster_last_ts=ts(cluster_offset),
        cluster_size=2,
        high=high,
        low=low,
        cluster_last_open=(high + low) / Decimal(2),
        displacement_id=uuid4(),
        displacement_bar_ts=ts(cluster_offset + 1),
        displacement_bar_close=high if direction == FVGDirection.BULLISH else low,
        state=state,
    )


def liquidity_pool(
    *,
    pool_type: LiquidityPoolType,
    price: Decimal,
    swing_offset: int = -30,
    swing_idx: int = 50,
    state: LiquidityPoolState = LiquidityPoolState.ACTIVE,
) -> LiquidityPool:
    direction = FVGDirection.BULLISH if pool_type == LiquidityPoolType.BSL else FVGDirection.BEARISH
    return LiquidityPool(
        symbol=SYMBOL,
        timeframe=TF,
        pool_type=pool_type,
        direction=direction,
        swing_idx=swing_idx,
        swing_ts=ts(swing_offset),
        price=price,
        state=state,
    )


def equal_levels(
    *,
    levels_type: EqualLevelsType,
    price_min: Decimal,
    price_max: Decimal,
    pool_ids: list[UUID] | None = None,
    state: EqualLevelsState = EqualLevelsState.ACTIVE,
) -> EqualLevels:
    direction = FVGDirection.BULLISH if levels_type == EqualLevelsType.EQH else FVGDirection.BEARISH
    constituent_ids = pool_ids or [uuid4(), uuid4()]
    return EqualLevels(
        symbol=SYMBOL,
        timeframe=TF,
        levels_type=levels_type,
        direction=direction,
        constituent_pool_ids=constituent_ids,
        constituent_count=len(constituent_ids),
        price_min=price_min,
        price_max=price_max,
        price_avg=(price_min + price_max) / Decimal(2),
        swing_idx_first=10,
        swing_idx_last=20,
        formed_ts=ts(-25),
        state=state,
    )


def liquidity_sweep(
    *,
    direction: FVGDirection,
    pool_price: Decimal,
    swept_offset: int = -15,
    parent_pool_id: UUID | None = None,
    state: LiquiditySweepState = LiquiditySweepState.ACTIVE,
    had_reversal: bool | None = None,
) -> LiquiditySweep:
    extra: dict[str, object] = {}
    if state == LiquiditySweepState.CLASSIFIED:
        extra["classified_ts"] = ts(swept_offset + 5)
        extra["had_reversal"] = had_reversal if had_reversal is not None else True
    return LiquiditySweep(
        parent_pool_id=parent_pool_id or uuid4(),
        symbol=SYMBOL,
        timeframe=TF,
        direction=direction,
        pool_price=pool_price,
        swept_ts=ts(swept_offset),
        swept_bar_high=pool_price + Decimal("2"),
        swept_bar_low=pool_price - Decimal("2"),
        swept_by_bar_close=False,
        state=state,
        **extra,  # type: ignore[arg-type, unused-ignore]
    )


def structure_event(
    *,
    event_type: StructureEventType,
    direction: FVGDirection,
    swing_price: Decimal,
    trigger_offset: int = -12,
    state: StructureEventState = StructureEventState.DETECTED,
) -> StructureEvent:
    new_dir = 1 if direction == FVGDirection.BULLISH else -1
    return StructureEvent(
        symbol=SYMBOL,
        timeframe=TF,
        event_type=event_type,
        direction=direction,
        swing_idx=40,
        swing_price=swing_price,
        swing_ts=ts(trigger_offset - 5),
        trigger_bar_ts=ts(trigger_offset),
        trigger_bar_close=swing_price + (Decimal("3") * Decimal(new_dir)),
        prior_dir=-new_dir,
        new_dir=new_dir,
        state=state,
    )


def displacement(
    *,
    direction: FVGDirection,
    anchor_price: Decimal,
    bar_offset: int = -10,
    state: DisplacementState = DisplacementState.DETECTED,
) -> Displacement:
    sign = Decimal(1) if direction == FVGDirection.BULLISH else Decimal(-1)
    return Displacement(
        symbol=SYMBOL,
        timeframe=TF,
        direction=direction,
        anchor_ts=ts(bar_offset - 1),
        anchor_open=anchor_price,
        displacement_bar_ts=ts(bar_offset),
        displacement_bar_close=anchor_price + (sign * Decimal("4")),
        state=state,
    )


def ote_zone(
    *,
    direction: FVGDirection,
    leg_start_price: Decimal,
    leg_end_price: Decimal,
    state: OTEZoneState = OTEZoneState.ACTIVE,
) -> OTEZone:
    if direction == FVGDirection.BULLISH:
        leg_size = leg_end_price - leg_start_price
        top = leg_end_price - Decimal("0.62") * leg_size
        bottom = leg_end_price - Decimal("0.79") * leg_size
        sweet_spot = leg_end_price - Decimal("0.705") * leg_size
    else:
        leg_size = leg_start_price - leg_end_price
        top = leg_end_price + Decimal("0.79") * leg_size
        bottom = leg_end_price + Decimal("0.62") * leg_size
        sweet_spot = leg_end_price + Decimal("0.705") * leg_size
    return OTEZone(
        symbol=SYMBOL,
        timeframe=TF,
        direction=direction,
        leg_start_swing_idx=10,
        leg_start_ts=ts(-50),
        leg_start_price=leg_start_price,
        leg_end_swing_idx=20,
        leg_end_ts=ts(-30),
        leg_end_price=leg_end_price,
        top=top,
        bottom=bottom,
        sweet_spot_price=sweet_spot,
        state=state,
    )


def inducement(
    *,
    direction: FVGDirection,
    minor_swing_price: Decimal,
    key_level_price: Decimal,
    minor_swing_offset: int = -25,
    key_level_offset: int = -40,
    state: InducementState = InducementState.SWEPT,
    swept_offset: int | None = -22,
    parent_event_id: UUID | None = None,
) -> Inducement:
    minor_idx = max(minor_swing_offset, key_level_offset) + 100
    key_idx = min(minor_swing_offset, key_level_offset) + 90
    if minor_idx <= key_idx:
        minor_idx = key_idx + 1
    fields: dict[str, object] = {
        "parent_structure_event_id": parent_event_id or uuid4(),
        "symbol": SYMBOL,
        "timeframe": TF,
        "direction": direction,
        "minor_swing_idx": minor_idx,
        "minor_swing_ts": ts(minor_swing_offset),
        "minor_swing_price": minor_swing_price,
        "key_level_swing_idx": key_idx,
        "key_level_swing_ts": ts(key_level_offset),
        "key_level_price": key_level_price,
        "state": state,
        "is_below_key_level": True,
        "state_history": [(InducementState.PENDING, ts(minor_swing_offset))],
    }
    if state == InducementState.SWEPT:
        if swept_offset is None:
            raise ValueError("SWEPT inducement fixture requires swept_offset")
        fields["state_history"] = [
            (InducementState.PENDING, ts(minor_swing_offset)),
            (InducementState.SWEPT, ts(swept_offset)),
        ]
        fields["swept_ts"] = ts(swept_offset)
        fields["swept_by_bar_close"] = True
        fields["swept_within_n_bars"] = max(1, swept_offset - minor_swing_offset)
    return Inducement(**fields)  # type: ignore[arg-type]


def smt_divergence(
    *,
    direction: FVGDirection,
    primary_a_price: Decimal,
    primary_b_price: Decimal,
    primary_opposing_price: Decimal,
    secondary_a_price: Decimal,
    secondary_b_price: Decimal,
    primary_a_offset: int = -45,
    primary_b_offset: int = -25,
    primary_opposing_offset: int = -35,
    state: SMTDivergenceState = SMTDivergenceState.CONFIRMED,
    confirmed_offset: int | None = -22,
) -> SMTDivergence:
    base_idx = 50
    fields: dict[str, object] = {
        "primary_symbol": SYMBOL,
        "secondary_symbol": "MES",
        "timeframe": TF,
        "direction": direction,
        "primary_swing_a_idx": base_idx,
        "primary_swing_a_ts": ts(primary_a_offset),
        "primary_swing_a_price": primary_a_price,
        "primary_opposing_swing_idx": base_idx + 5,
        "primary_opposing_swing_ts": ts(primary_opposing_offset),
        "primary_opposing_swing_price": primary_opposing_price,
        "primary_swing_b_idx": base_idx + 10,
        "primary_swing_b_ts": ts(primary_b_offset),
        "primary_swing_b_price": primary_b_price,
        "secondary_swing_a_idx": base_idx,
        "secondary_swing_a_ts": ts(primary_a_offset),
        "secondary_swing_a_price": secondary_a_price,
        "secondary_swing_b_idx": base_idx + 10,
        "secondary_swing_b_ts": ts(primary_b_offset),
        "secondary_swing_b_price": secondary_b_price,
        "state": state,
        "state_history": [(SMTDivergenceState.PENDING, ts(primary_b_offset))],
        "pairing_offset_bars": 0,
    }
    if state == SMTDivergenceState.CONFIRMED:
        if confirmed_offset is None:
            raise ValueError("CONFIRMED SMT fixture requires confirmed_offset")
        fields["state_history"] = [
            (SMTDivergenceState.PENDING, ts(primary_b_offset)),
            (SMTDivergenceState.CONFIRMED, ts(confirmed_offset)),
        ]
        fields["confirmed_ts"] = ts(confirmed_offset)
        fields["confirmed_bar_close"] = primary_opposing_price + (
            Decimal("-1") if direction == FVGDirection.BEARISH else Decimal("1")
        )
        fields["confirmed_by_bar_close"] = True
        fields["confirmed_within_n_bars"] = max(1, confirmed_offset - primary_b_offset)
    return SMTDivergence(**fields)  # type: ignore[arg-type]


def htf_pda_overlap(
    *,
    top: Decimal,
    bottom: Decimal,
    timeframes: list[Timeframe] | None = None,
    formed_offset: int = -20,
    state: HTFPDAOverlapState = HTFPDAOverlapState.ACTIVE,
    consumed_offset: int | None = None,
) -> HTFPDAOverlap:
    tfs = timeframes or [Timeframe.M15, Timeframe.H1]
    member_refs = [
        EntityRef(kind="fvg", id=uuid4(), context="pda_engine"),
        EntityRef(kind="order_block", id=uuid4(), context="pda_engine"),
    ]
    fields: dict[str, object] = {
        "symbol": SYMBOL,
        "timeframes_overlapping": tfs,
        "price_zone": PriceZone(top=top, bottom=bottom),
        "member_atom_refs": member_refs,
        "member_count": len(member_refs),
        "formed_ts": ts(formed_offset),
        "overlap_strength": Decimal(len(tfs)),
        "state": state,
        "state_history": [(HTFPDAOverlapState.ACTIVE, ts(formed_offset))],
    }
    if state == HTFPDAOverlapState.CONSUMED:
        if consumed_offset is None:
            raise ValueError("CONSUMED overlap fixture requires consumed_offset")
        fields["state_history"] = [
            (HTFPDAOverlapState.ACTIVE, ts(formed_offset)),
            (HTFPDAOverlapState.CONSUMED, ts(consumed_offset)),
        ]
        fields["consumed_ts"] = ts(consumed_offset)
        fields["consumed_member_id"] = member_refs[0].id
    return HTFPDAOverlap(**fields)  # type: ignore[arg-type]


def timing_context(
    *,
    in_killzone: KillzoneTier | None = KillzoneTier.NY_AM,
    active_killzone_id: str | None = "NY_AM_KZ_INDEX",
    instrument_class: InstrumentClass = InstrumentClass.INDEX,
    snapshot_offset: int = 0,
) -> TimingContext:
    return TimingContext(
        ts=ts(snapshot_offset),
        instrument=SYMBOL,
        instrument_class=instrument_class,
        in_killzone=in_killzone,
        active_killzone_id=None if in_killzone is None else active_killzone_id,
    )


def snapshot(
    *,
    snapshot_offset: int = 0,
    fvgs: list[FVG] | None = None,
    breakers: list[BreakerBlock] | None = None,
    obs: list[OrderBlock] | None = None,
    pools: list[LiquidityPool] | None = None,
    eqls: list[EqualLevels] | None = None,
    sweeps: list[LiquiditySweep] | None = None,
    events: list[StructureEvent] | None = None,
    disps: list[Displacement] | None = None,
    otes: list[OTEZone] | None = None,
    inducements: list[Inducement] | None = None,
    htf_pda_overlaps: list[HTFPDAOverlap] | None = None,
    smt_divergences: list[SMTDivergence] | None = None,
    timing_ctx: TimingContext | None = None,
) -> AtomSnapshot:
    return AtomSnapshot(
        snapshot_ts=ts(snapshot_offset),
        symbol=SYMBOL,
        timeframe=TF,
        fvgs=tuple(fvgs or ()),
        breakers=tuple(breakers or ()),
        order_blocks=tuple(obs or ()),
        liquidity_pools=tuple(pools or ()),
        equal_levels=tuple(eqls or ()),
        liquidity_sweeps=tuple(sweeps or ()),
        structure_events=tuple(events or ()),
        displacements=tuple(disps or ()),
        ote_zones=tuple(otes or ()),
        inducements=tuple(inducements or ()),
        htf_pda_overlaps=tuple(htf_pda_overlaps or ()),
        smt_divergences=tuple(smt_divergences or ()),
        timing_context=timing_ctx,
    )


def daily_bias(
    *,
    direction: BiasDirection = BiasDirection.BULLISH,
    confidence: float = 0.75,
    dol: Decimal | None = Decimal("18100.00"),
    pdh: Decimal | None = Decimal("18050"),
    pdl: Decimal | None = Decimal("17950"),
) -> DailyBiasOutput:
    return DailyBiasOutput(
        bias_direction=direction,
        confidence=confidence,
        narrative_reason="TRIGGER: HTF aligned. QUALITY: killzone clear.",
        draw_on_liquidity_target=dol,
        pdh_level=pdh,
        pdl_level=pdl,
        expected_day_type=DailyProfile.T1_TREND_BULLISH_OLHC,
    )
