"""Contract-focused tests for the M1 Unicorn trading flow."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import cast
from uuid import uuid4

from ict_trader.entry_engine import SetupModel
from ict_trader.market_state import MarketStateSnapshot, build_market_state_snapshot
from ict_trader.market_structure import Direction, EntityRef
from ict_trader.order_engine import OrderIntentStatus, build_order_intent
from ict_trader.planning import RiskBudget, TradingPlan, run_unicorn_trading_flow
from ict_trader.risk_engine import RiskDecision, RiskDecisionStatus
from ict_trader.setup_engine import SetupDecisionStatus
from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture

_UNSET_DOL = object()


def test_unicorn_flow_without_plan_fails_closed() -> None:
    snapshot = _snapshot()

    result = run_unicorn_trading_flow(snapshot, None)

    assert result.setup_decision is None
    assert result.trade_candidate is None
    assert result.risk_decision is None
    assert result.order_intent is None
    assert result.rejection_reasons == ["TradingPlan is required"]


def test_unicorn_flow_plan_disallows_unicorn_fails_closed() -> None:
    snapshot = _snapshot()
    plan = _plan(snapshot, allowed_setups=[SetupModel.OTE])

    result = run_unicorn_trading_flow(snapshot, plan)

    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.NOT_APPLICABLE
    assert result.trade_candidate is None
    assert result.order_intent is None
    assert "TradingPlan.allowed_setups does not include UNICORN" in result.rejection_reasons


def test_unicorn_flow_empty_direction_plan_fails_closed() -> None:
    snapshot = _snapshot()
    plan = _plan(snapshot, allowed_directions=[])

    result = run_unicorn_trading_flow(snapshot, plan)

    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.NOT_APPLICABLE
    assert result.trade_candidate is None
    assert result.order_intent is None
    assert "TradingPlan.allowed_directions is empty" in result.rejection_reasons


def test_unicorn_flow_unresolved_plan_dol_ref_fails_closed() -> None:
    snapshot = _snapshot()
    missing_ref = EntityRef(kind="bsl", id=uuid4(), context="market_structure")
    plan = _plan(snapshot, draw_on_liquidity=missing_ref)

    result = run_unicorn_trading_flow(snapshot, plan)

    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.NOT_APPLICABLE
    assert result.trade_candidate is None
    assert result.order_intent is None
    assert any("draw_on_liquidity EntityRef" in reason for reason in result.rejection_reasons)


def test_unicorn_flow_missing_plan_dol_fails_closed() -> None:
    snapshot = _snapshot()
    plan = _plan(snapshot, draw_on_liquidity=None)

    result = run_unicorn_trading_flow(snapshot, plan)

    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.NOT_APPLICABLE
    assert result.trade_candidate is None
    assert result.order_intent is None
    assert "TradingPlan.draw_on_liquidity is required" in result.rejection_reasons


def test_unicorn_flow_missing_fvg_fails_closed() -> None:
    snapshot = _snapshot_without_events("fvg")
    plan = _plan(snapshot)

    result = run_unicorn_trading_flow(snapshot, plan)

    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.NOT_APPLICABLE
    assert result.trade_candidate is None
    assert result.order_intent is None
    assert "confirmed bullish/bearish fvg" in result.rejection_reasons


def test_unicorn_flow_missing_prior_liquidity_sweep_fails_closed() -> None:
    snapshot = _snapshot_without_events("liquidity_sweep")
    plan = _plan(snapshot)

    result = run_unicorn_trading_flow(snapshot, plan)

    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.NOT_APPLICABLE
    assert result.trade_candidate is None
    assert result.order_intent is None
    assert "confirmed prior liquidity_sweep" in result.rejection_reasons


def test_unicorn_flow_session_not_allowed_fails_closed() -> None:
    snapshot = _snapshot()
    plan = _plan(snapshot, allowed_sessions=["NY_AM"])

    result = run_unicorn_trading_flow(snapshot, plan, current_session="LONDON")

    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.INVALIDATED
    assert result.trade_candidate is None
    assert result.order_intent is None
    assert any(
        "current session LONDON is not allowed" in reason for reason in result.rejection_reasons
    )


def test_unicorn_flow_no_trade_condition_fails_closed() -> None:
    snapshot = _snapshot()
    plan = _plan(snapshot, no_trade_conditions=["news blackout"])

    result = run_unicorn_trading_flow(snapshot, plan)

    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.INVALIDATED
    assert result.trade_candidate is None
    assert result.order_intent is None
    assert "no_trade_condition: news blackout" in result.rejection_reasons


def test_bullish_unicorn_fixture_produces_candidate_and_ready_order() -> None:
    snapshot = _snapshot()
    plan = _plan(snapshot)

    result = run_unicorn_trading_flow(snapshot, plan, account_equity=Decimal("100000"))

    assert result.setup_decision is not None
    assert result.setup_decision.status == SetupDecisionStatus.CONFIRMED
    assert result.trade_candidate is not None
    assert result.trade_candidate.entry_price == Decimal("18407.50")
    assert result.trade_candidate.stop_price == Decimal("18398.50")
    assert result.trade_candidate.target_prices == [Decimal("18428.00")]
    assert result.risk_decision is not None
    assert result.risk_decision.status == RiskDecisionStatus.APPROVED
    assert result.order_intent is not None
    assert result.order_intent.status == OrderIntentStatus.READY
    assert result.order_intent.quantity > 0

    for ref in [*result.setup_decision.evidence, *result.trade_candidate.evidence]:
        assert snapshot.resolve_ref(ref) is not None


def test_risk_rejection_cannot_produce_ready_order() -> None:
    snapshot = _snapshot()
    plan = _plan(snapshot, allow_new_positions=False)

    result = run_unicorn_trading_flow(snapshot, plan)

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


def test_needs_review_risk_decision_only_builds_draft_intent() -> None:
    snapshot = _snapshot()
    plan = _plan(snapshot)
    result = run_unicorn_trading_flow(snapshot, plan)
    assert result.trade_candidate is not None

    risk_decision = RiskDecision(
        candidate_id=result.trade_candidate.id,
        status=RiskDecisionStatus.NEEDS_REVIEW,
        decided_at=snapshot.as_of,
        rejection_reasons=["manual review required"],
    )

    intent = build_order_intent(result.trade_candidate, risk_decision, created_at=snapshot.as_of)

    assert intent.status == OrderIntentStatus.DRAFT
    assert intent.status not in {OrderIntentStatus.READY, OrderIntentStatus.SUBMITTED}
    assert intent.quantity == Decimal("0")


def _snapshot() -> MarketStateSnapshot:
    return m1_unicorn_bullish_replay_fixture().build_snapshot()


def _snapshot_without_events(*event_types: str) -> MarketStateSnapshot:
    fixture = m1_unicorn_bullish_replay_fixture()
    return build_market_state_snapshot(
        symbol=fixture.symbol,
        as_of=fixture.as_of,
        base_timeframe=fixture.base_timeframe,
        data_watermark=fixture.data_watermark,
        events=[event for event in fixture.detector_events if event.event_type not in event_types],
        recent_candles=fixture.recent_candles,
    )


def _plan(
    snapshot: MarketStateSnapshot,
    *,
    allowed_directions: list[Direction] | None = None,
    allowed_setups: list[SetupModel] | None = None,
    allowed_sessions: list[str] | None = None,
    draw_on_liquidity: EntityRef | Decimal | None | object = _UNSET_DOL,
    allow_new_positions: bool = True,
    no_trade_conditions: list[str] | None = None,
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
        allowed_setups=[SetupModel.UNICORN] if allowed_setups is None else allowed_setups,
        allowed_sessions=["NY"] if allowed_sessions is None else allowed_sessions,
        draw_on_liquidity=plan_dol,
        no_trade_conditions=no_trade_conditions or [],
        risk_budget=RiskBudget(
            max_risk_pct_per_trade=Decimal("1"),
            max_daily_loss_pct=Decimal("3"),
            max_open_positions=1,
            allow_new_positions=allow_new_positions,
        ),
        created_at=_aware(snapshot.as_of),
    )


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise AssertionError("fixture datetime must be aware")
    return value
