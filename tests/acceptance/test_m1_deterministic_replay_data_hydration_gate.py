"""M1 deterministic replay data hydration gate.

Run with:
    pytest tests/acceptance/test_m1_deterministic_replay_data_hydration_gate.py
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import timedelta
from decimal import Decimal

import pytest

# isort: off
# Keep planning.flow before order/risk modules; package imports currently have a cycle.
from ict_trader.core import SetupModel
from ict_trader.entry_engine import TradeCandidate
from ict_trader.market_state import MarketStateSnapshot, iter_snapshot_visible_refs
from ict_trader.market_structure import Direction, EntityRef
from ict_trader.planning.flow import (
    OTETradingFlowResult,
    UnicornTradingFlowResult,
    run_ote_trading_flow,
    run_unicorn_trading_flow,
)
from ict_trader.planning.models import TradingPlan
from ict_trader.order_engine.models import OrderIntent, OrderIntentStatus
from ict_trader.risk_engine.models import RiskDecision, RiskDecisionStatus
from ict_trader.setup_engine.models import SetupDecision, SetupDecisionStatus
from ict_trader.trade_manager import (
    PositionState,
    PositionStatus,
    TradeReview,
    build_position_state_from_order_intent,
    build_trade_review_skeleton,
    mark_position_closed,
    mark_position_open,
    mark_position_submitted,
)
from tests.fixtures.m1_ote_replay import M1OTEReplayFixture, m1_ote_bullish_replay_fixture
from tests.fixtures.m1_unicorn_replay import (
    M1UnicornReplayFixture,
    m1_unicorn_bullish_replay_fixture,
)
# isort: on

_UNICORN_REQUIRED_TYPES = frozenset(
    {
        "fvg",
        "breaker_block",
        "order_block",
        "mss",
        "displacement",
        "liquidity_sweep",
        "bsl",
        "ssl",
    }
)
_OTE_REQUIRED_TYPES = frozenset({"ote_zone", "fvg", "mss", "bsl"})


def test_unicorn_replay_data_hydrates_lifecycle_gate() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    plan = fixture.build_trading_plan(snapshot)

    _assert_data_hydration_ready(fixture)
    _assert_snapshot_ready(snapshot, fixture, _UNICORN_REQUIRED_TYPES)
    _assert_plan_ready(snapshot, plan, SetupModel.UNICORN)

    result = run_unicorn_trading_flow(
        snapshot,
        plan,
        account_equity=Decimal("100000"),
        decided_at=snapshot.as_of,
    )
    _assert_lifecycle_result(snapshot, plan, result, SetupModel.UNICORN)


def test_ote_replay_data_hydrates_lifecycle_gate() -> None:
    fixture = m1_ote_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    plan = fixture.build_trading_plan(snapshot)

    _assert_data_hydration_ready(fixture)
    _assert_snapshot_ready(snapshot, fixture, _OTE_REQUIRED_TYPES)
    _assert_plan_ready(snapshot, plan, SetupModel.OTE)

    result = run_ote_trading_flow(
        snapshot,
        plan,
        account_equity=Decimal("100000"),
        decided_at=snapshot.as_of,
    )
    _assert_lifecycle_result(snapshot, plan, result, SetupModel.OTE)


def _assert_data_hydration_ready(
    fixture: M1UnicornReplayFixture | M1OTEReplayFixture,
) -> None:
    if not fixture.replay_source_path.is_file():
        _fail("data", f"replay source file does not exist: {fixture.replay_source_path}")
    if not fixture.replay_source_id:
        _fail("data", "replay_source_id must be set")
    if fixture.candle_series.symbol != fixture.symbol:
        _fail("data", "CandleSeries.symbol does not match fixture symbol")
    if fixture.candle_series.timeframe != fixture.base_timeframe:
        _fail("data", "CandleSeries.timeframe does not match fixture base_timeframe")
    if fixture.recent_candles != fixture.candle_series.as_recent_candles():
        _fail("data", "recent_candles must be hydrated from CandleSeries")
    if fixture.data_watermark < fixture.candle_series.candles[-1].ts_utc:
        _fail("data", "data_watermark cannot be earlier than the latest replay candle")

    expected_source = f"replay_fixture:{fixture.replay_source_id}:{fixture.replay_scenario_id}"
    bad_sources = [
        candle.source
        for candle in fixture.candle_series.candles
        if candle.source != expected_source
    ]
    if bad_sources:
        _fail("data", f"replay candles have unexpected source tags: {bad_sources}")

    raw_ref_mismatches = [
        event.event_type
        for event in fixture.detector_events
        if event.raw_ref != fixture.candle_series_ref
    ]
    if raw_ref_mismatches:
        _fail(
            "data",
            "MarketStructureEvent.raw_ref must trace back to replay CandleSeries: "
            f"{raw_ref_mismatches}",
        )


def _assert_snapshot_ready(
    snapshot: MarketStateSnapshot,
    fixture: M1UnicornReplayFixture | M1OTEReplayFixture,
    required_types: frozenset[str],
) -> None:
    if snapshot.build_warnings:
        _fail("snapshot", f"snapshot build_warnings must be empty: {snapshot.build_warnings}")
    if snapshot.recent_candles != fixture.candle_series.as_recent_candles():
        _fail("snapshot", "MarketStateSnapshot.recent_candles must come from CandleSeries")
    if snapshot.latest_price != fixture.candle_series.candles[-1].close:
        _fail("snapshot", f"latest_price did not hydrate from candles: {snapshot.latest_price}")

    unresolved = [
        f"{path} -> {ref.context}:{ref.kind}:{ref.id}"
        for path, ref in iter_snapshot_visible_refs(snapshot)
        if snapshot.resolve_ref(ref) is None
    ]
    if unresolved:
        _fail("snapshot", f"snapshot-visible refs do not resolve: {unresolved}")

    event_types = {
        event.event_type for event in [*snapshot.active_events, *snapshot.recent_events]
    }
    missing = sorted(required_types - event_types)
    if missing:
        _fail("snapshot", f"hydrated replay snapshot missing required evidence: {missing}")
    if snapshot.structure_map.current_direction != Direction.BULLISH:
        _fail(
            "snapshot",
            f"expected bullish snapshot direction, got {snapshot.structure_map.current_direction}",
        )


def _assert_plan_ready(
    snapshot: MarketStateSnapshot,
    plan: TradingPlan,
    setup_model: SetupModel,
) -> None:
    if plan.symbol != snapshot.symbol:
        _fail("plan", "TradingPlan.symbol does not match MarketStateSnapshot.symbol")
    if setup_model not in plan.allowed_setups:
        _fail("plan", f"TradingPlan.allowed_setups must include {setup_model.value}")
    if snapshot.structure_map.current_direction not in plan.allowed_directions:
        _fail("plan", "TradingPlan.allowed_directions does not allow snapshot direction")
    if plan.draw_on_liquidity is None:
        _fail("plan", "TradingPlan.draw_on_liquidity is required")
    if (
        isinstance(plan.draw_on_liquidity, EntityRef)
        and snapshot.resolve_ref(plan.draw_on_liquidity) is None
    ):
        _fail("plan", "TradingPlan.draw_on_liquidity does not resolve in snapshot")


def _assert_lifecycle_result(
    snapshot: MarketStateSnapshot,
    plan: TradingPlan,
    result: UnicornTradingFlowResult | OTETradingFlowResult,
    setup_model: SetupModel,
) -> None:
    setup_decision = _require_setup_confirmed(result.setup_decision, setup_model)
    _assert_refs_resolve("setup", snapshot, setup_decision.evidence)

    trade_candidate = _require_trade_candidate(result.trade_candidate, setup_decision, plan)
    _assert_refs_resolve("setup", snapshot, trade_candidate.evidence)

    risk_decision = _require_risk_approved(result.risk_decision, trade_candidate)
    order_intent = _require_ready_order(result.order_intent, trade_candidate, risk_decision)

    planned = _require_planned_position(
        build_position_state_from_order_intent(order_intent, risk_decision),
        order_intent,
    )
    submitted = _require_submitted_position(mark_position_submitted(planned), planned)
    opened = _require_open_position(
        mark_position_open(
            submitted,
            order_intent,
            risk_decision,
            opened_at=snapshot.as_of,
        ),
        submitted,
        order_intent,
    )
    closed = _require_closed_position(
        mark_position_closed(
            opened,
            closed_at=snapshot.as_of + timedelta(minutes=5),
            realized_pnl=Decimal("0"),
        ),
        opened,
    )
    review = build_trade_review_skeleton(
        plan,
        setup_decision,
        trade_candidate,
        risk_decision,
        order_intent,
        closed,
        reviewed_at=snapshot.as_of + timedelta(minutes=6),
    )
    _require_trade_review(
        review,
        plan,
        setup_decision,
        trade_candidate,
        risk_decision,
        order_intent,
        closed,
    )


def _require_setup_confirmed(
    decision: SetupDecision | None,
    setup_model: SetupModel,
) -> SetupDecision:
    if decision is None:
        _fail("setup", "flow did not produce SetupDecision")
    if decision.setup_model != setup_model:
        _fail("setup", f"expected {setup_model.value} setup, got {decision.setup_model.value}")
    if decision.status != SetupDecisionStatus.CONFIRMED:
        _fail("setup", f"expected confirmed setup, got {decision.status.value}")
    if decision.direction != Direction.BULLISH:
        _fail("setup", f"expected bullish setup direction, got {decision.direction}")
    return decision


def _require_trade_candidate(
    candidate: TradeCandidate | None,
    decision: SetupDecision,
    plan: TradingPlan,
) -> TradeCandidate:
    if candidate is None:
        _fail("setup", "confirmed setup did not produce TradeCandidate")
    if candidate.setup_decision_id != decision.id:
        _fail("setup", "TradeCandidate.setup_decision_id does not match SetupDecision.id")
    if candidate.plan_id != plan.id:
        _fail("setup", "TradeCandidate.plan_id does not match TradingPlan.id")
    return candidate


def _require_risk_approved(
    decision: RiskDecision | None,
    candidate: TradeCandidate,
) -> RiskDecision:
    if decision is None:
        _fail("risk", "flow did not produce RiskDecision")
    if decision.candidate_id != candidate.id:
        _fail("risk", "RiskDecision.candidate_id does not match TradeCandidate.id")
    if decision.status != RiskDecisionStatus.APPROVED:
        _fail("risk", f"expected approved risk, got {decision.status.value}")
    if decision.position_size is None or decision.position_size <= 0:
        _fail(
            "risk",
            f"approved risk requires positive position_size, got {decision.position_size}",
        )
    return decision


def _require_ready_order(
    intent: OrderIntent | None,
    candidate: TradeCandidate,
    risk_decision: RiskDecision,
) -> OrderIntent:
    if intent is None:
        _fail("order", "flow did not produce OrderIntent")
    if intent.candidate_id != candidate.id:
        _fail("order", "OrderIntent.candidate_id does not match TradeCandidate.id")
    if intent.risk_decision_id != risk_decision.id:
        _fail("order", "OrderIntent.risk_decision_id does not match RiskDecision.id")
    if intent.status != OrderIntentStatus.READY:
        _fail("order", f"expected ready OrderIntent, got {intent.status.value}")
    if intent.quantity <= 0:
        _fail("order", f"ready OrderIntent requires positive quantity, got {intent.quantity}")
    return intent


def _require_planned_position(
    position: PositionState,
    order_intent: OrderIntent,
) -> PositionState:
    if position.order_intent_id != order_intent.id:
        _fail("position", "PositionState.order_intent_id does not match OrderIntent.id")
    if position.status != PositionStatus.PLANNED:
        _fail("position", f"expected planned position, got {position.status.value}")
    return position


def _require_submitted_position(
    position: PositionState,
    planned: PositionState,
) -> PositionState:
    if position.id != planned.id:
        _fail("position", "submitted PositionState changed id")
    if position.status != PositionStatus.SUBMITTED:
        _fail("position", f"expected submitted position, got {position.status.value}")
    return position


def _require_open_position(
    position: PositionState,
    submitted: PositionState,
    order_intent: OrderIntent,
) -> PositionState:
    if position.id != submitted.id:
        _fail("position", "open PositionState changed id")
    if position.status != PositionStatus.OPEN:
        _fail("position", f"expected open position, got {position.status.value}")
    if position.avg_entry_price != order_intent.entry_price:
        _fail("position", f"unexpected avg_entry_price: {position.avg_entry_price}")
    return position


def _require_closed_position(
    position: PositionState,
    opened: PositionState,
) -> PositionState:
    if position.id != opened.id:
        _fail("position", "closed PositionState changed id")
    if position.status != PositionStatus.CLOSED:
        _fail("position", f"expected closed position, got {position.status.value}")
    if position.opened_at != opened.opened_at:
        _fail("position", f"closed PositionState changed opened_at: {position.opened_at}")
    return position


def _require_trade_review(
    review: TradeReview,
    plan: TradingPlan,
    setup_decision: SetupDecision,
    trade_candidate: TradeCandidate,
    risk_decision: RiskDecision,
    order_intent: OrderIntent,
    position_state: PositionState,
) -> TradeReview:
    if review.position_state_id != position_state.id:
        _fail("review", "TradeReview.position_state_id does not match PositionState.id")
    if review.plan_id != plan.id:
        _fail("review", "TradeReview.plan_id does not match TradingPlan.id")
    if review.setup_decision_id != setup_decision.id:
        _fail("review", "TradeReview.setup_decision_id does not match SetupDecision.id")
    if review.candidate_id != trade_candidate.id:
        _fail("review", "TradeReview.candidate_id does not match TradeCandidate.id")
    if review.risk_decision_id != risk_decision.id:
        _fail("review", "TradeReview.risk_decision_id does not match RiskDecision.id")
    if review.order_intent_id != order_intent.id:
        _fail("review", "TradeReview.order_intent_id does not match OrderIntent.id")
    return review


def _assert_refs_resolve(
    stage: str,
    snapshot: MarketStateSnapshot,
    refs: Iterable[EntityRef],
) -> None:
    unresolved = [
        f"{ref.context}:{ref.kind}:{ref.id}"
        for ref in refs
        if snapshot.resolve_ref(ref) is None
    ]
    if unresolved:
        _fail(stage, f"evidence refs do not resolve in snapshot: {unresolved}")


def _fail(stage: str, message: str) -> None:
    pytest.fail(f"[{stage}] {message}", pytrace=False)
