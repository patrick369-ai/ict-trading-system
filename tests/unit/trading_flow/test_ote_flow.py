"""Contract-focused tests for the M1 OTE trading flow."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import cast
from uuid import NAMESPACE_URL, uuid5

from ict_trader.data_pipeline.models import Timeframe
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
from ict_trader.order_engine import OrderIntentStatus
from ict_trader.planning import RiskBudget, TradingPlan, run_ote_trading_flow
from ict_trader.risk_engine import RiskDecisionStatus
from ict_trader.setup_engine import SetupDecisionStatus

SYMBOL = "MNQ"
TF = Timeframe.M1
T0 = datetime(2026, 5, 1, 13, 30, tzinfo=UTC)
_UNSET_DOL = object()


def test_ote_flow_without_plan_fails_closed() -> None:
    snapshot = _snapshot()

    result = run_ote_trading_flow(snapshot, None)

    assert result.setup_decision is None
    assert result.trade_candidate is None
    assert result.risk_decision is None
    assert result.order_intent is None
    assert result.rejection_reasons == ["TradingPlan is required"]


def test_ote_flow_plan_disallows_ote_fails_closed() -> None:
    snapshot = _snapshot()
    plan = _plan(snapshot, allowed_setups=[SetupModel.UNICORN])

    result = run_ote_trading_flow(snapshot, plan)

    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.NOT_APPLICABLE
    assert result.trade_candidate is None
    assert result.order_intent is None
    assert "TradingPlan.allowed_setups does not include OTE" in result.rejection_reasons


def test_ote_flow_direction_not_allowed_fails_closed() -> None:
    snapshot = _snapshot()
    plan = _plan(snapshot, allowed_directions=[Direction.BEARISH])

    result = run_ote_trading_flow(snapshot, plan)

    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.INVALIDATED
    assert result.trade_candidate is None
    assert result.order_intent is None
    assert any(
        "snapshot direction bullish is not allowed" in reason for reason in result.rejection_reasons
    )


def test_ote_flow_missing_ote_zone_fails_closed() -> None:
    snapshot = _snapshot(include_ote_zone=False)
    plan = _plan(snapshot)

    result = run_ote_trading_flow(snapshot, plan)

    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.NOT_APPLICABLE
    assert result.trade_candidate is None
    assert result.order_intent is None
    assert "confirmed ote_zone" in result.rejection_reasons


def test_ote_flow_non_overlapping_reaction_fails_closed() -> None:
    snapshot = _snapshot(
        reaction_price_zone=PriceZone(
            top=Decimal("18020.00"),
            bottom=Decimal("18010.00"),
            ce=Decimal("18015.00"),
        )
    )
    plan = _plan(snapshot)

    result = run_ote_trading_flow(snapshot, plan)

    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.NOT_APPLICABLE
    assert result.trade_candidate is None
    assert result.order_intent is None
    assert "confirmed fvg or order_block overlapping ote_zone" in result.rejection_reasons


def test_ote_flow_missing_target_liquidity_fails_closed() -> None:
    snapshot = _snapshot(include_target_liquidity=False)
    plan = _plan(snapshot, draw_on_liquidity=None)

    result = run_ote_trading_flow(snapshot, plan)

    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.NOT_APPLICABLE
    assert result.trade_candidate is None
    assert result.order_intent is None
    assert "TradingPlan.draw_on_liquidity is required" in result.rejection_reasons
    assert "confirmed opposing liquidity target" in result.rejection_reasons


def test_bullish_ote_fixture_produces_candidate_and_ready_order() -> None:
    snapshot = _snapshot()
    plan = _plan(snapshot)

    result = run_ote_trading_flow(snapshot, plan, account_equity=Decimal("100000"))

    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.CONFIRMED
    assert result.trade_candidate is not None
    assert result.trade_candidate.entry_price == Decimal("17959.000")
    assert result.trade_candidate.stop_price == Decimal("17898.75")
    assert result.trade_candidate.target_prices == [Decimal("18030.00")]
    assert result.risk_decision is not None
    assert result.risk_decision.status == RiskDecisionStatus.APPROVED
    assert result.order_intent is not None
    assert result.order_intent.status == OrderIntentStatus.READY
    assert result.order_intent.quantity > 0

    for ref in [*result.setup_decision.evidence, *result.trade_candidate.evidence]:
        assert snapshot.resolve_ref(ref) is not None


def test_ote_flow_order_block_reaction_can_confirm() -> None:
    snapshot = _snapshot(reaction_type="order_block")
    plan = _plan(snapshot)

    result = run_ote_trading_flow(snapshot, plan)

    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.CONFIRMED
    assert result.trade_candidate is not None
    assert any(ref.kind == "order_block" for ref in result.setup_decision.evidence)


def test_ote_risk_rejection_cannot_produce_ready_order() -> None:
    snapshot = _snapshot()
    plan = _plan(snapshot, allow_new_positions=False)

    result = run_ote_trading_flow(snapshot, plan)

    assert result.trade_candidate is not None
    assert result.risk_decision is not None
    assert result.risk_decision.status == RiskDecisionStatus.REJECTED
    assert result.order_intent is not None
    assert result.order_intent.status == OrderIntentStatus.REJECTED
    assert result.order_intent.status not in {
        OrderIntentStatus.READY,
        OrderIntentStatus.SUBMITTED,
    }
    assert result.order_intent.quantity == Decimal("0")


def _snapshot(
    *,
    include_ote_zone: bool = True,
    include_target_liquidity: bool = True,
    reaction_type: str = "fvg",
    reaction_price_zone: PriceZone | None = None,
) -> MarketStateSnapshot:
    events = [
        _event(
            "mss",
            EventFamily.STRUCTURE,
            offset=1,
            direction=Direction.BULLISH,
            price_level=Decimal("18008.00"),
        ),
    ]
    if include_ote_zone:
        events.append(
            _event(
                "ote_zone",
                EventFamily.PDA,
                offset=2,
                direction=Direction.BULLISH,
                price_zone=PriceZone(
                    top=Decimal("17976.00"),
                    bottom=Decimal("17942.00"),
                    ce=Decimal("17959.00"),
                ),
                quality_flags={
                    "sweet_spot_price": Decimal("17959.000"),
                    "leg_start_price": Decimal("17900.00"),
                },
            )
        )
    if reaction_type == "fvg":
        events.append(
            _event(
                "fvg",
                EventFamily.PDA,
                offset=3,
                direction=Direction.BULLISH,
                price_zone=reaction_price_zone
                or PriceZone(
                    top=Decimal("17970.00"),
                    bottom=Decimal("17950.00"),
                    ce=Decimal("17960.00"),
                ),
            )
        )
    elif reaction_type == "order_block":
        events.append(
            _event(
                "order_block",
                EventFamily.PDA,
                offset=3,
                direction=Direction.BULLISH,
                price_zone=reaction_price_zone
                or PriceZone(
                    top=Decimal("17968.00"),
                    bottom=Decimal("17945.00"),
                    ce=Decimal("17956.50"),
                ),
            )
        )
    if include_target_liquidity:
        events.append(
            _event(
                "bsl",
                EventFamily.LIQUIDITY,
                offset=4,
                direction=Direction.BULLISH,
                price_level=Decimal("18030.00"),
            )
        )

    return build_market_state_snapshot(
        symbol=SYMBOL,
        as_of=T0 + timedelta(minutes=5),
        base_timeframe=TF,
        data_watermark=T0 + timedelta(minutes=4),
        events=events,
        latest_price=Decimal("17990.00"),
    )


def _plan(
    snapshot: MarketStateSnapshot,
    *,
    allowed_directions: list[Direction] | None = None,
    allowed_setups: list[SetupModel] | None = None,
    draw_on_liquidity: EntityRef | Decimal | None | object = _UNSET_DOL,
    allow_new_positions: bool = True,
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
        risk_budget=RiskBudget(
            max_risk_pct_per_trade=Decimal("1"),
            max_daily_loss_pct=Decimal("3"),
            max_open_positions=1,
            allow_new_positions=allow_new_positions,
        ),
        created_at=snapshot.as_of,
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
    quality_flags: dict[str, bool | Decimal | str | None] | None = None,
) -> MarketStructureEvent:
    formed_at = T0 + timedelta(minutes=offset)
    return MarketStructureEvent(
        id=uuid5(NAMESPACE_URL, f"m1-ote-flow:{event_type}:{offset}:{direction.value}"),
        symbol=SYMBOL,
        timeframe=TF,
        family=family,
        event_type=event_type,
        direction=direction,
        status=status,
        formed_at=formed_at,
        confirmed_at=formed_at if status != EventStatus.CANDIDATE else None,
        price_level=price_level,
        price_zone=price_zone,
        quality_flags=quality_flags or {},
    )
