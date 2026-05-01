"""M1 Unicorn replay gate through position lifecycle and trade review.

Run with:
    pytest tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

# isort: off
# Keep planning.flow before order/risk modules; package imports currently have a cycle.
from ict_trader.entry_engine import TradeCandidate
from ict_trader.market_state import MarketStateSnapshot
from ict_trader.market_structure import Direction, EntityRef, MarketStructureEvent
from ict_trader.planning.flow import run_unicorn_trading_flow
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
from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture
# isort: on

_REQUIRED_DETECTOR_TYPES = frozenset(
    {
        "fvg",
        "displacement",
        "liquidity_sweep",
        "bsl",
        "ssl",
    }
)
_REQUIRED_BREAKER_TYPES = frozenset({"breaker_block", "order_block"})
_REQUIRED_SHIFT_TYPES = frozenset({"mss", "bos"})


def test_lifecycle_bullish_unicorn_replay_reaches_trade_review() -> None:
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
        snapshot.as_of,
    )
    closed_at = snapshot.as_of + timedelta(minutes=5)
    closed = _require_closed_position(
        mark_position_closed(
            opened,
            closed_at=closed_at,
            realized_pnl=Decimal("205.00"),
        ),
        opened,
        closed_at,
    )

    review = build_trade_review_skeleton(
        plan,
        setup_decision,
        trade_candidate,
        risk_decision,
        order_intent,
        closed,
        reviewed_at=closed_at + timedelta(minutes=1),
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


def test_lifecycle_risk_reject_replay_does_not_open_position() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    plan = fixture.build_trading_plan(snapshot, allow_new_positions=False)

    result = run_unicorn_trading_flow(
        snapshot,
        plan,
        account_equity=Decimal("100000"),
        decided_at=snapshot.as_of,
    )

    setup_decision = _require_setup_confirmed(result.setup_decision)
    trade_candidate = _require_trade_candidate(result.trade_candidate, setup_decision, plan)

    risk_decision = result.risk_decision
    if risk_decision is None:
        _fail("risk", "risk-reject lifecycle replay did not produce RiskDecision")
    if risk_decision.candidate_id != trade_candidate.id:
        _fail("risk", "RiskDecision.candidate_id does not match TradeCandidate.id")
    if risk_decision.status != RiskDecisionStatus.REJECTED:
        _fail("risk", f"expected rejected risk, got {risk_decision.status.value}")

    order_intent = result.order_intent
    if order_intent is None:
        _fail("order", "risk-reject lifecycle replay did not produce OrderIntent")
    if order_intent.status != OrderIntentStatus.REJECTED:
        _fail("order", f"expected rejected OrderIntent, got {order_intent.status.value}")

    invalidated = build_position_state_from_order_intent(order_intent, risk_decision)
    if invalidated.status != PositionStatus.INVALIDATED:
        _fail("position", f"expected invalidated position, got {invalidated.status.value}")
    if invalidated.opened_at is not None:
        _fail("position", f"risk-reject position must not open, got {invalidated.opened_at}")

    try:
        mark_position_open(
            invalidated,
            order_intent,
            risk_decision,
            opened_at=snapshot.as_of,
        )
    except ValueError as exc:
        if "non-approved RiskDecision cannot open a position" not in str(exc):
            _fail("position", f"unexpected open guard error: {exc}")
    else:
        _fail("position", "non-approved RiskDecision opened a PositionState")


def test_lifecycle_review_rejects_broken_traceability_chain() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    plan = fixture.build_trading_plan(snapshot)
    result = run_unicorn_trading_flow(
        snapshot,
        plan,
        account_equity=Decimal("100000"),
        decided_at=snapshot.as_of,
    )

    setup_decision = _require_setup_confirmed(result.setup_decision)
    trade_candidate = _require_trade_candidate(result.trade_candidate, setup_decision, plan)
    risk_decision = _require_risk_approved(result.risk_decision, trade_candidate)
    order_intent = _require_ready_order(result.order_intent, trade_candidate, risk_decision)
    closed = _closed_position(snapshot, order_intent, risk_decision)

    payload = closed.model_dump()
    payload["order_intent_id"] = setup_decision.id
    broken_position = PositionState(**payload)

    try:
        build_trade_review_skeleton(
            plan,
            setup_decision,
            trade_candidate,
            risk_decision,
            order_intent,
            broken_position,
            reviewed_at=snapshot.as_of + timedelta(minutes=6),
        )
    except ValueError as exc:
        if "PositionState.order_intent_id must match OrderIntent.id" not in str(exc):
            _fail("review", f"unexpected review traceability error: {exc}")
    else:
        _fail("review", "TradeReview accepted a broken PositionState -> OrderIntent link")


def _assert_detector_fixture_ready(events: Iterable[MarketStructureEvent]) -> None:
    by_type = {event.event_type for event in events}
    missing = sorted(_REQUIRED_DETECTOR_TYPES - by_type)
    if not by_type & _REQUIRED_BREAKER_TYPES:
        missing.append("breaker_block|order_block")
    if not by_type & _REQUIRED_SHIFT_TYPES:
        missing.append("mss|bos")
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


def _require_planned_position(
    position: PositionState,
    order_intent: OrderIntent,
) -> PositionState:
    if position.order_intent_id != order_intent.id:
        _fail("position", "PositionState.order_intent_id does not match OrderIntent.id")
    if position.symbol != order_intent.symbol:
        _fail("position", f"PositionState.symbol mismatch: {position.symbol}")
    if position.status != PositionStatus.PLANNED:
        _fail("position", f"expected planned position, got {position.status.value}")
    if position.opened_at is not None:
        _fail("position", f"planned PositionState must not include opened_at: {position}")
    return position


def _require_submitted_position(
    position: PositionState,
    planned: PositionState,
) -> PositionState:
    if position.id != planned.id:
        _fail("position", "submitted PositionState changed id")
    if position.status != PositionStatus.SUBMITTED:
        _fail("position", f"expected submitted position, got {position.status.value}")
    if position.opened_at is not None:
        _fail("position", f"submitted PositionState must not include opened_at: {position}")
    return position


def _require_open_position(
    position: PositionState,
    previous: PositionState,
    order_intent: OrderIntent,
    opened_at: datetime,
) -> PositionState:
    if position.id != previous.id:
        _fail("position", "open PositionState changed id")
    if position.status != PositionStatus.OPEN:
        _fail("position", f"expected open position, got {position.status.value}")
    if position.opened_at != opened_at:
        _fail("position", f"unexpected opened_at: {position.opened_at}")
    if position.avg_entry_price != order_intent.entry_price:
        _fail("position", f"unexpected avg_entry_price: {position.avg_entry_price}")
    if position.closed_at is not None:
        _fail("position", f"open PositionState must not include closed_at: {position.closed_at}")
    return position


def _require_closed_position(
    position: PositionState,
    opened: PositionState,
    closed_at: datetime,
) -> PositionState:
    if position.id != opened.id:
        _fail("position", "closed PositionState changed id")
    if position.status != PositionStatus.CLOSED:
        _fail("position", f"expected closed position, got {position.status.value}")
    if position.opened_at != opened.opened_at:
        _fail("position", f"closed PositionState changed opened_at: {position.opened_at}")
    if position.closed_at != closed_at:
        _fail("position", f"unexpected closed_at: {position.closed_at}")
    if position.realized_pnl != Decimal("205.00"):
        _fail("position", f"unexpected realized_pnl: {position.realized_pnl}")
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
    if review.plan_adherence != "pending_review":
        _fail("review", f"unexpected plan_adherence: {review.plan_adherence}")
    return review


def _closed_position(
    snapshot: MarketStateSnapshot,
    order_intent: OrderIntent,
    risk_decision: RiskDecision,
) -> PositionState:
    planned = build_position_state_from_order_intent(order_intent, risk_decision)
    opened = mark_position_open(
        planned,
        order_intent,
        risk_decision,
        opened_at=snapshot.as_of,
    )
    return mark_position_closed(
        opened,
        closed_at=snapshot.as_of + timedelta(minutes=5),
        realized_pnl=Decimal("205.00"),
    )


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
