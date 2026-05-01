"""M1 Unicorn replay gate through setup, risk and order intent.

Run with:
    pytest tests/acceptance/test_m1_unicorn_full_flow_replay_gate.py
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from decimal import Decimal

import pytest

from ict_trader.entry_engine import TradeCandidate
from ict_trader.market_state import MarketStateSnapshot
from ict_trader.market_structure import Direction, EntityRef, MarketStructureEvent
from ict_trader.planning.flow import run_unicorn_trading_flow
from ict_trader.planning.models import TradingPlan
from ict_trader.order_engine.models import OrderIntent, OrderIntentStatus
from ict_trader.risk_engine.models import RiskDecision, RiskDecisionStatus
from ict_trader.setup_engine.models import SetupDecision, SetupDecisionStatus
from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture

_REQUIRED_DETECTOR_TYPES = frozenset(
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


def test_full_flow_bullish_unicorn_replay_reaches_ready_order() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    plan = fixture.build_trading_plan(snapshot)

    _assert_detector_fixture_ready(fixture.detector_events)
    _assert_snapshot_replay_ready(snapshot)

    result = run_unicorn_trading_flow(
        snapshot,
        plan,
        account_equity=Decimal("100000"),
        decided_at=snapshot.as_of,
    )

    setup_decision = _require_setup_confirmed(result.setup_decision)
    _assert_refs_resolve("setup", snapshot, setup_decision.evidence)

    trade_candidate = _require_trade_candidate(result.trade_candidate, setup_decision, plan)
    _assert_refs_resolve("setup", snapshot, trade_candidate.evidence)

    risk_decision = _require_risk_approved(result.risk_decision, trade_candidate)
    _require_ready_order(result.order_intent, trade_candidate, risk_decision)


def test_full_flow_without_plan_fails_closed_before_candidate_and_order() -> None:
    snapshot = m1_unicorn_bullish_replay_fixture().build_snapshot()

    result = run_unicorn_trading_flow(snapshot, None, decided_at=snapshot.as_of)

    if result.setup_decision is not None:
        _fail("setup", "no-plan replay must not produce SetupDecision")
    if result.trade_candidate is not None:
        _fail("setup", "no-plan replay must not produce TradeCandidate")
    if result.risk_decision is not None:
        _fail("risk", "no-plan replay must not reach RiskDecision")
    if result.order_intent is not None:
        _fail("order", "no-plan replay must not produce OrderIntent")
    if result.rejection_reasons != ["TradingPlan is required"]:
        _fail("setup", f"unexpected no-plan rejection: {result.rejection_reasons}")


def test_full_flow_empty_direction_plan_fails_closed_without_candidate_or_order() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    plan = fixture.build_trading_plan(snapshot, allowed_directions=[])

    result = run_unicorn_trading_flow(snapshot, plan, decided_at=snapshot.as_of)

    if result.setup_decision is None:
        _fail("setup", "empty-direction plan should produce fail-closed SetupDecision")
    if result.setup_decision.status != SetupDecisionStatus.NOT_APPLICABLE:
        _fail("setup", f"expected not_applicable, got {result.setup_decision.status.value}")
    if result.trade_candidate is not None:
        _fail("setup", "empty-direction plan must not produce TradeCandidate")
    if result.risk_decision is not None:
        _fail("risk", "empty-direction plan must not reach RiskDecision")
    if result.order_intent is not None:
        _fail("order", "empty-direction plan must not produce OrderIntent")
    if "TradingPlan.allowed_directions is empty" not in result.rejection_reasons:
        _fail("setup", f"missing empty-direction rejection: {result.rejection_reasons}")


def test_full_flow_risk_reject_does_not_produce_ready_or_submitted_order() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    plan = fixture.build_trading_plan(snapshot, allow_new_positions=False)

    result = run_unicorn_trading_flow(snapshot, plan, decided_at=snapshot.as_of)

    setup_decision = _require_setup_confirmed(result.setup_decision)
    _require_trade_candidate(result.trade_candidate, setup_decision, plan)

    risk_decision = result.risk_decision
    if risk_decision is None:
        _fail("risk", "risk-reject replay did not produce RiskDecision")
    if risk_decision.status != RiskDecisionStatus.REJECTED:
        _fail("risk", f"expected rejected risk, got {risk_decision.status.value}")
    if "risk_budget.allow_new_positions is false" not in risk_decision.rejection_reasons:
        _fail("risk", f"missing allow_new_positions rejection: {risk_decision.rejection_reasons}")

    order_intent = result.order_intent
    if order_intent is None:
        _fail("order", "risk-reject replay did not produce OrderIntent")
    if order_intent.status in {OrderIntentStatus.READY, OrderIntentStatus.SUBMITTED}:
        _fail("order", f"risk-reject replay produced executable order: {order_intent.status}")
    if order_intent.status != OrderIntentStatus.REJECTED:
        _fail("order", f"expected rejected order intent, got {order_intent.status.value}")
    if order_intent.quantity != Decimal("0"):
        _fail("order", f"rejected OrderIntent quantity must be 0, got {order_intent.quantity}")


def _assert_detector_fixture_ready(events: Iterable[MarketStructureEvent]) -> None:
    by_type = {event.event_type for event in events}
    missing = sorted(_REQUIRED_DETECTOR_TYPES - by_type)
    if missing:
        _fail("detector", f"fixture missing detector evidence: {missing}")


def _assert_snapshot_replay_ready(snapshot: MarketStateSnapshot) -> None:
    if snapshot.build_warnings:
        _fail("snapshot", f"snapshot build_warnings must be empty: {snapshot.build_warnings}")
    unresolved = [
        f"{path} -> {ref.context}:{ref.kind}:{ref.id}"
        for path, ref in _iter_snapshot_visible_refs(snapshot)
        if snapshot.resolve_ref(ref) is None
    ]
    if unresolved:
        _fail("snapshot", f"snapshot-visible refs do not resolve: {unresolved}")
    if snapshot.structure_map.current_direction != Direction.BULLISH:
        _fail(
            "snapshot",
            f"expected bullish snapshot direction, got {snapshot.structure_map.current_direction}",
        )


def _require_setup_confirmed(decision: SetupDecision | None) -> SetupDecision:
    if decision is None:
        _fail("setup", "flow did not produce SetupDecision")
    if decision.status != SetupDecisionStatus.CONFIRMED:
        _fail("setup", f"expected confirmed setup, got {decision.status.value}")
    if decision.direction != Direction.BULLISH:
        _fail("setup", f"expected bullish setup direction, got {decision.direction}")
    if not decision.evidence:
        _fail("setup", "confirmed SetupDecision must include evidence")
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
    if candidate.entry_price != Decimal("18407.50"):
        _fail("setup", f"unexpected entry_price: {candidate.entry_price}")
    if candidate.stop_price != Decimal("18398.50"):
        _fail("setup", f"unexpected stop_price: {candidate.stop_price}")
    if candidate.target_prices != [Decimal("18428.00")]:
        _fail("setup", f"unexpected target_prices: {candidate.target_prices}")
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


def _iter_snapshot_visible_refs(snapshot: MarketStateSnapshot) -> Iterator[tuple[str, EntityRef]]:
    for timeframe, state in snapshot.timeframe_states.items():
        prefix = f"timeframe_states[{timeframe.value}]"
        yield from _optional_ref(f"{prefix}.last_mss", state.last_mss)
        yield from _optional_ref(f"{prefix}.last_bos", state.last_bos)
        yield from _optional_ref(f"{prefix}.active_displacement", state.active_displacement)
        for idx, ref in enumerate(state.active_pda_refs):
            yield f"{prefix}.active_pda_refs[{idx}]", ref
        for idx, ref in enumerate(state.active_liquidity_refs):
            yield f"{prefix}.active_liquidity_refs[{idx}]", ref

    yield from _optional_ref("liquidity_map.nearest_bsl", snapshot.liquidity_map.nearest_bsl)
    yield from _optional_ref("liquidity_map.nearest_ssl", snapshot.liquidity_map.nearest_ssl)
    for idx, ref in enumerate(snapshot.liquidity_map.draw_candidates):
        yield f"liquidity_map.draw_candidates[{idx}]", ref
    for idx, ref in enumerate(snapshot.liquidity_map.recently_swept):
        yield f"liquidity_map.recently_swept[{idx}]", ref

    yield from _optional_ref("structure_map.last_shift", snapshot.structure_map.last_shift)
    yield from _optional_ref(
        "structure_map.last_continuation", snapshot.structure_map.last_continuation
    )
    for idx, ref in enumerate(snapshot.structure_map.active_breakers):
        yield f"structure_map.active_breakers[{idx}]", ref
    for idx, ref in enumerate(snapshot.structure_map.active_fvgs):
        yield f"structure_map.active_fvgs[{idx}]", ref
    for idx, ref in enumerate(snapshot.structure_map.active_order_blocks):
        yield f"structure_map.active_order_blocks[{idx}]", ref


def _optional_ref(path: str, ref: EntityRef | None) -> Iterator[tuple[str, EntityRef]]:
    if ref is not None:
        yield path, ref


def _fail(stage: str, message: str) -> None:
    pytest.fail(f"[{stage}] {message}", pytrace=False)
