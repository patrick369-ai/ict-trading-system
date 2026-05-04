"""M1 Unicorn replay fixture built only from public contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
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
SCENARIO_ID = "m1-unicorn-bullish-detector-snapshot-gate"


@dataclass(frozen=True)
class M1UnicornReplayFixture:
    """Replay fixture for the detector -> snapshot gate."""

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
    ) -> TradingPlan:
        return TradingPlan(
            symbol=snapshot.symbol,
            trading_date=snapshot.as_of.date(),
            allowed_directions=(
                [Direction.BULLISH] if allowed_directions is None else allowed_directions
            ),
            allowed_setups=[SetupModel.UNICORN] if allowed_setups is None else allowed_setups,
            allowed_sessions=["NY"],
            draw_on_liquidity=snapshot.liquidity_map.nearest_bsl,
            no_trade_conditions=no_trade_conditions or [],
            risk_budget=RiskBudget(
                max_risk_pct_per_trade=max_risk_pct_per_trade,
                max_daily_loss_pct=max_daily_loss_pct,
                max_open_positions=max_open_positions,
                allow_new_positions=allow_new_positions,
            ),
            created_at=snapshot.as_of,
        )


def m1_unicorn_bullish_replay_fixture(
    candle_fixture: (
        ReplayCandleFixture | LocalHistoricalCandleDataset | RecordedExternalCandleDataset | None
    ) = None,
) -> M1UnicornReplayFixture:
    """Return the focused Unicorn M1 replay fixture for PR #2 QA acceptance."""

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
        price_level=Decimal("18391.25"),
        status=EventStatus.CONSUMED,
        quality_flags={
            "swept_by_bar_close": False,
            "in_killzone": True,
            "htf_aligned": True,
        },
    )
    liquidity_sweep = event(
        "liquidity_sweep",
        EventFamily.LIQUIDITY,
        offset=1,
        direction=Direction.BEARISH,
        price_level=Decimal("18391.25"),
        source_refs=[swept_ssl.ref],
        quality_flags={
            "had_reversal": True,
            "reversal_close_through_level": True,
            "swept_by_bar_close": False,
        },
    )
    active_ssl = event(
        "ssl",
        EventFamily.LIQUIDITY,
        offset=2,
        direction=Direction.BEARISH,
        price_level=Decimal("18388.50"),
        quality_flags={"in_killzone": True, "htf_aligned": True},
    )
    mss = event(
        "mss",
        EventFamily.STRUCTURE,
        offset=3,
        direction=Direction.BULLISH,
        price_level=Decimal("18407.00"),
        source_refs=[liquidity_sweep.ref],
        quality_flags={"prior_liquidity_swept": True},
    )
    displacement = event(
        "displacement",
        EventFamily.STRUCTURE,
        offset=4,
        direction=Direction.BULLISH,
        price_level=Decimal("18400.25"),
        source_refs=[mss.ref],
        quality_flags={"left_fvg": True, "in_killzone": True, "htf_aligned": True},
    )
    order_block = event(
        "order_block",
        EventFamily.PDA,
        offset=5,
        direction=Direction.BULLISH,
        price_zone=PriceZone(
            top=Decimal("18402.50"),
            bottom=Decimal("18397.25"),
            ce=Decimal("18399.875"),
        ),
        source_refs=[displacement.ref],
        quality_flags={"swept_liquidity_before": True, "in_killzone": True},
    )
    breaker_block = event(
        "breaker_block",
        EventFamily.PDA,
        offset=6,
        direction=Direction.BULLISH,
        price_zone=PriceZone(
            top=Decimal("18404.25"),
            bottom=Decimal("18399.50"),
            ce=Decimal("18401.875"),
        ),
        source_refs=[order_block.ref, displacement.ref],
        quality_flags={"mss_confirmed": True, "parent_had_stop_hunt": True},
    )
    fvg = event(
        "fvg",
        EventFamily.PDA,
        offset=7,
        direction=Direction.BULLISH,
        price_zone=PriceZone(
            top=Decimal("18409.75"),
            bottom=Decimal("18405.25"),
            ce=Decimal("18407.50"),
        ),
        source_refs=[displacement.ref],
        quality_flags={"has_displacement": True, "in_killzone": True, "htf_aligned": True},
    )
    active_bsl = event(
        "bsl",
        EventFamily.LIQUIDITY,
        offset=8,
        direction=Direction.BULLISH,
        price_level=Decimal("18428.00"),
        quality_flags={"in_killzone": True, "htf_aligned": True},
    )

    return M1UnicornReplayFixture(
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
            active_ssl,
            liquidity_sweep,
            mss,
            displacement,
            order_block,
            breaker_block,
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
