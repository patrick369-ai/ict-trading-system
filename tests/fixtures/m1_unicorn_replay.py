"""M1 Unicorn replay fixture built only from public contracts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from ict_trader.data_pipeline.models import Candle, Timeframe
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

SYMBOL = "MNQ"
BASE_TIMEFRAME = Timeframe.M1
SCENARIO_ID = "m1-unicorn-bullish-detector-snapshot-gate"
T0 = datetime(2026, 5, 1, 13, 30, tzinfo=UTC)


@dataclass(frozen=True)
class M1UnicornReplayFixture:
    """Replay fixture for the detector -> snapshot gate."""

    symbol: str
    base_timeframe: Timeframe
    as_of: datetime
    data_watermark: datetime
    detector_events: tuple[MarketStructureEvent, ...]
    recent_candles: dict[Timeframe, list[Candle]]

    def build_snapshot(self) -> MarketStateSnapshot:
        return build_market_state_snapshot(
            symbol=self.symbol,
            as_of=self.as_of,
            base_timeframe=self.base_timeframe,
            data_watermark=self.data_watermark,
            events=self.detector_events,
            recent_candles=self.recent_candles,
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


def m1_unicorn_bullish_replay_fixture() -> M1UnicornReplayFixture:
    """Return the focused Unicorn M1 replay fixture for PR #2 QA acceptance."""

    swept_ssl = _event(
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
    liquidity_sweep = _event(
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
    active_ssl = _event(
        "ssl",
        EventFamily.LIQUIDITY,
        offset=2,
        direction=Direction.BEARISH,
        price_level=Decimal("18388.50"),
        quality_flags={"in_killzone": True, "htf_aligned": True},
    )
    mss = _event(
        "mss",
        EventFamily.STRUCTURE,
        offset=3,
        direction=Direction.BULLISH,
        price_level=Decimal("18407.00"),
        source_refs=[liquidity_sweep.ref],
        quality_flags={"prior_liquidity_swept": True},
    )
    displacement = _event(
        "displacement",
        EventFamily.STRUCTURE,
        offset=4,
        direction=Direction.BULLISH,
        price_level=Decimal("18400.25"),
        source_refs=[mss.ref],
        quality_flags={"left_fvg": True, "in_killzone": True, "htf_aligned": True},
    )
    order_block = _event(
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
    breaker_block = _event(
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
    fvg = _event(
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
    active_bsl = _event(
        "bsl",
        EventFamily.LIQUIDITY,
        offset=8,
        direction=Direction.BULLISH,
        price_level=Decimal("18428.00"),
        quality_flags={"in_killzone": True, "htf_aligned": True},
    )

    return M1UnicornReplayFixture(
        symbol=SYMBOL,
        base_timeframe=BASE_TIMEFRAME,
        as_of=T0 + timedelta(minutes=9),
        data_watermark=T0 + timedelta(minutes=8),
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
        recent_candles={BASE_TIMEFRAME: _candles()},
    )


def _event(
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
    formed_at = T0 + timedelta(minutes=offset)
    return MarketStructureEvent(
        id=uuid5(NAMESPACE_URL, f"{SCENARIO_ID}:{event_type}:{offset}"),
        symbol=SYMBOL,
        timeframe=BASE_TIMEFRAME,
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
    )


def _candles() -> list[Candle]:
    bars = [
        (Decimal("18403.00"), Decimal("18406.00"), Decimal("18391.25"), Decimal("18395.00")),
        (Decimal("18395.00"), Decimal("18401.25"), Decimal("18390.75"), Decimal("18398.25")),
        (Decimal("18398.25"), Decimal("18407.00"), Decimal("18396.50"), Decimal("18406.75")),
        (Decimal("18406.75"), Decimal("18412.25"), Decimal("18400.25"), Decimal("18411.50")),
        (Decimal("18411.50"), Decimal("18415.00"), Decimal("18405.25"), Decimal("18413.75")),
        (Decimal("18413.75"), Decimal("18421.50"), Decimal("18409.75"), Decimal("18418.25")),
    ]
    return [
        Candle(
            symbol=SYMBOL,
            timeframe=BASE_TIMEFRAME,
            ts_utc=T0 + timedelta(minutes=idx),
            open=open_,
            high=high,
            low=low,
            close=close,
            volume=Decimal("100"),
            source="fixture",
        )
        for idx, (open_, high, low, close) in enumerate(bars)
    ]
