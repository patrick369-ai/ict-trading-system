"""M1 OTE replay fixture built only from public contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import cast
from uuid import NAMESPACE_URL, uuid5

from ict_trader.data_pipeline import (
    LocalHistoricalCandleDataset,
    RecordedExternalCandleDataset,
    ReplayCandleFixture,
)
from ict_trader.data_pipeline.models import Candle, CandleSeries, Timeframe
from ict_trader.entry_engine import SetupModel
from ict_trader.market_state import MarketStateSnapshot, build_market_state_snapshot
from ict_trader.market_structure import (
    Direction,
    EntityRef,
    EventFamily,
    EventStatus,
    MarketStructureEvent,
    PriceZone,
)
from ict_trader.planning.models import RiskBudget, TradingPlan
from tests.fixtures.m1_replay_data import candle_series_ref, load_m1_replay_candle_fixture

SYMBOL = "MNQ"
BASE_TIMEFRAME = Timeframe.M1
SCENARIO_ID = "m1-ote-bullish-lifecycle-replay-gate"
_UNSET_DOL = object()


@dataclass(frozen=True)
class M1OTEReplayFixture:
    """Replay fixture for the OTE lifecycle acceptance gate."""

    symbol: str
    base_timeframe: Timeframe
    as_of: datetime
    data_watermark: datetime
    replay_source_id: str
    replay_scenario_id: str
    replay_source_path: Path
    candle_series: CandleSeries
    detector_events: tuple[MarketStructureEvent, ...]
    recent_candles: dict[Timeframe, list[Candle]]

    @property
    def candle_series_ref(self) -> EntityRef:
        return EntityRef(kind="candle_series", id=self.candle_series.id, context="market_data")

    def build_snapshot(self) -> MarketStateSnapshot:
        return build_market_state_snapshot(
            symbol=self.symbol,
            as_of=self.as_of,
            base_timeframe=self.base_timeframe,
            data_watermark=self.data_watermark,
            events=self.detector_events,
            recent_candles=self.candle_series.as_recent_candles(),
        )

    def build_trading_plan(
        self,
        snapshot: MarketStateSnapshot,
        *,
        allowed_directions: list[Direction] | None = None,
        allowed_setups: list[SetupModel] | None = None,
        allow_new_positions: bool = True,
        max_risk_pct_per_trade: Decimal = Decimal("1"),
        max_daily_loss_pct: Decimal | None = Decimal("3"),
        max_open_positions: int = 1,
        no_trade_conditions: list[str] | None = None,
        draw_on_liquidity: EntityRef | Decimal | None | object = _UNSET_DOL,
    ) -> TradingPlan:
        plan_dol: EntityRef | Decimal | None
        if draw_on_liquidity is _UNSET_DOL:
            plan_dol = snapshot.liquidity_map.nearest_bsl
        else:
            plan_dol = cast(EntityRef | Decimal | None, draw_on_liquidity)

        return TradingPlan(
            symbol=snapshot.symbol,
            trading_date=snapshot.as_of.date(),
            allowed_directions=(
                [Direction.BULLISH] if allowed_directions is None else allowed_directions
            ),
            allowed_setups=[SetupModel.OTE] if allowed_setups is None else allowed_setups,
            allowed_sessions=["NY"],
            draw_on_liquidity=plan_dol,
            no_trade_conditions=no_trade_conditions or [],
            risk_budget=RiskBudget(
                max_risk_pct_per_trade=max_risk_pct_per_trade,
                max_daily_loss_pct=max_daily_loss_pct,
                max_open_positions=max_open_positions,
                allow_new_positions=allow_new_positions,
            ),
            created_at=snapshot.as_of,
        )


def m1_ote_bullish_replay_fixture(
    candle_fixture: (
        ReplayCandleFixture | LocalHistoricalCandleDataset | RecordedExternalCandleDataset | None
    ) = None,
) -> M1OTEReplayFixture:
    """Return the focused OTE M1 replay fixture for lifecycle QA acceptance."""

    replay_fixture = candle_fixture or load_m1_replay_candle_fixture(SCENARIO_ID)
    scenario_id = _fixture_scenario_id(replay_fixture)
    t0 = replay_fixture.series.candles[0].ts_utc
    source_ref = candle_series_ref(replay_fixture)

    def event(
        event_type: str,
        family: EventFamily,
        *,
        offset: int,
        direction: Direction,
        price_level: Decimal | None = None,
        price_zone: PriceZone | None = None,
        status: EventStatus = EventStatus.CONFIRMED,
        source_refs: list[EntityRef] | None = None,
        quality_flags: dict[str, bool | Decimal | str | None] | None = None,
    ) -> MarketStructureEvent:
        return _event(
            event_type,
            family,
            offset=offset,
            direction=direction,
            symbol=replay_fixture.series.symbol,
            timeframe=replay_fixture.series.timeframe,
            t0=t0,
            raw_ref=source_ref,
            price_level=price_level,
            price_zone=price_zone,
            status=status,
            source_refs=source_refs,
            quality_flags=quality_flags,
        )

    swept_ssl = event(
        "ssl",
        EventFamily.LIQUIDITY,
        offset=0,
        direction=Direction.BEARISH,
        price_level=Decimal("17895.00"),
        status=EventStatus.CONSUMED,
        quality_flags={"swept_by_bar_close": False, "in_killzone": True},
    )
    liquidity_sweep = event(
        "liquidity_sweep",
        EventFamily.LIQUIDITY,
        offset=1,
        direction=Direction.BEARISH,
        price_level=Decimal("17895.00"),
        source_refs=[swept_ssl.ref],
        quality_flags={"had_reversal": True, "swept_by_bar_close": False},
    )
    mss = event(
        "mss",
        EventFamily.STRUCTURE,
        offset=2,
        direction=Direction.BULLISH,
        price_level=Decimal("18008.00"),
        source_refs=[liquidity_sweep.ref],
        quality_flags={"prior_liquidity_swept": True},
    )
    displacement = event(
        "displacement",
        EventFamily.STRUCTURE,
        offset=3,
        direction=Direction.BULLISH,
        price_level=Decimal("18008.00"),
        source_refs=[mss.ref],
        quality_flags={"in_killzone": True, "htf_aligned": True},
    )
    ote_zone = event(
        "ote_zone",
        EventFamily.PDA,
        offset=4,
        direction=Direction.BULLISH,
        price_zone=PriceZone(
            top=Decimal("17976.00"),
            bottom=Decimal("17942.00"),
            ce=Decimal("17959.00"),
        ),
        source_refs=[displacement.ref],
        quality_flags={
            "sweet_spot_price": Decimal("17959.000"),
            "leg_start_price": Decimal("17900.00"),
            "leg_end_price": Decimal("18100.00"),
            "in_discount": True,
        },
    )
    fvg = event(
        "fvg",
        EventFamily.PDA,
        offset=5,
        direction=Direction.BULLISH,
        price_zone=PriceZone(
            top=Decimal("17970.00"),
            bottom=Decimal("17950.00"),
            ce=Decimal("17960.00"),
        ),
        source_refs=[displacement.ref, ote_zone.ref],
        quality_flags={"overlaps_ote_zone": True, "has_displacement": True},
    )
    active_bsl = event(
        "bsl",
        EventFamily.LIQUIDITY,
        offset=6,
        direction=Direction.BULLISH,
        price_level=Decimal("18030.00"),
        quality_flags={"in_killzone": True, "htf_aligned": True},
    )

    return M1OTEReplayFixture(
        symbol=replay_fixture.series.symbol,
        base_timeframe=replay_fixture.series.timeframe,
        as_of=replay_fixture.as_of,
        data_watermark=replay_fixture.data_watermark,
        replay_source_id=replay_fixture.source_id,
        replay_scenario_id=scenario_id,
        replay_source_path=replay_fixture.source_path,
        candle_series=replay_fixture.series,
        detector_events=(
            swept_ssl,
            liquidity_sweep,
            mss,
            displacement,
            ote_zone,
            fvg,
            active_bsl,
        ),
        recent_candles=replay_fixture.series.as_recent_candles(),
    )


def _fixture_scenario_id(
    fixture: ReplayCandleFixture | LocalHistoricalCandleDataset | RecordedExternalCandleDataset,
) -> str:
    if isinstance(fixture, ReplayCandleFixture):
        return str(fixture.scenario_id)
    return str(fixture.dataset_id)


def _event(
    event_type: str,
    family: EventFamily,
    *,
    offset: int,
    direction: Direction,
    symbol: str,
    timeframe: Timeframe,
    t0: datetime,
    raw_ref: EntityRef | None,
    price_level: Decimal | None = None,
    price_zone: PriceZone | None = None,
    status: EventStatus = EventStatus.CONFIRMED,
    source_refs: list[EntityRef] | None = None,
    quality_flags: dict[str, bool | Decimal | str | None] | None = None,
) -> MarketStructureEvent:
    formed_at = t0 + timedelta(minutes=offset)
    return MarketStructureEvent(
        id=uuid5(NAMESPACE_URL, f"{SCENARIO_ID}:{event_type}:{offset}"),
        symbol=symbol,
        timeframe=timeframe,
        family=family,
        event_type=event_type,
        direction=direction,
        status=status,
        formed_at=formed_at,
        confirmed_at=formed_at if status != EventStatus.CANDIDATE else None,
        price_level=price_level,
        price_zone=price_zone,
        source_refs=source_refs or [],
        quality_flags=quality_flags or {},
        raw_ref=raw_ref,
    )
