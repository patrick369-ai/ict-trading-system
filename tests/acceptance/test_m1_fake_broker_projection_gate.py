"""M1 fake broker adapter evidence projection gate.

Run with:
    pytest tests/acceptance/test_m1_fake_broker_projection_gate.py
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

import pytest

# isort: off
from ict_trader.adapters.broker import (
    FakeBrokerEvidence,
    FakeBrokerEvidenceKind,
    FakeBrokerEvidenceStatus,
    OrderSide as BrokerOrderSide,
)
from ict_trader.execution_engine import (
    ExecutionReport,
    ExecutionReportStatus,
    ExecutionSource,
    project_fake_broker_evidence_sequence_to_execution_reports,
    project_fake_broker_evidence_to_execution_report,
)
from ict_trader.order_engine.models import OrderIntent, OrderIntentStatus
from ict_trader.planning import run_unicorn_trading_flow
from ict_trader.trade_manager import (
    PositionState,
    PositionStatus,
    TradeReview,
    build_position_state_from_execution_report,
    build_position_state_from_execution_reports,
    build_trade_review_skeleton,
    mark_position_closed,
)
from tests.fixtures.m1_unicorn_replay import (
    M1UnicornReplayFixture,
    m1_unicorn_bullish_replay_fixture,
)
# isort: on

if TYPE_CHECKING:
    from ict_trader.entry_engine import TradeCandidate
    from ict_trader.market_state import MarketStateSnapshot
    from ict_trader.planning import TradingPlan
    from ict_trader.risk_engine import RiskDecision
    from ict_trader.setup_engine import SetupDecision


def test_fake_broker_projection_reaches_trade_review_without_raw_leak() -> None:
    flow = _approved_flow()
    evidence = _broker_fill_evidence(
        flow.order_intent,
        quantity=flow.order_intent.quantity,
        private_native_order_id="ACCEPTANCE-NATIVE-LEAK",
        private_raw_payload={"raw": "ACCEPTANCE-RAW-LEAK"},
        private_dom_text="ACCEPTANCE-DOM-LEAK",
        private_adapter_state="ACCEPTANCE-STATE-LEAK",
    )

    report = project_fake_broker_evidence_to_execution_report(
        flow.order_intent,
        flow.risk_decision,
        evidence,
    )
    _require_filled_broker_report(report, flow.order_intent, evidence)

    opened = build_position_state_from_execution_report(
        flow.order_intent,
        flow.risk_decision,
        report,
    )
    _require_open_position_from_broker_report(opened, report, flow.order_intent)

    closed = mark_position_closed(
        opened,
        closed_at=flow.snapshot.as_of + timedelta(minutes=5),
        realized_pnl=Decimal("0"),
    )
    if report.ref not in closed.lifecycle_events:
        _fail("position", "closed PositionState lost broker execution_report lifecycle ref")

    review = build_trade_review_skeleton(
        flow.trading_plan,
        flow.setup_decision,
        flow.trade_candidate,
        flow.risk_decision,
        flow.order_intent,
        closed,
        reviewed_at=flow.snapshot.as_of + timedelta(minutes=6),
        execution_notes=[f"broker_execution_report:{report.id}"],
    )
    _require_trade_review(review, flow, closed, report)
    _assert_no_private_broker_leak(
        flow.order_intent,
        report,
        closed,
        review,
        leak_sentinels=[
            "ACCEPTANCE-NATIVE-LEAK",
            "ACCEPTANCE-RAW-LEAK",
            "ACCEPTANCE-DOM-LEAK",
            "ACCEPTANCE-STATE-LEAK",
        ],
    )


def test_fake_broker_partially_filled_report_drives_partial_position() -> None:
    flow = _approved_flow()
    submitted_order = _with_order_status(flow.order_intent, OrderIntentStatus.SUBMITTED)
    evidence = _broker_fill_evidence(
        submitted_order,
        status=FakeBrokerEvidenceStatus.PARTIALLY_FILLED,
        quantity=flow.order_intent.quantity / Decimal("2"),
    )

    report = project_fake_broker_evidence_to_execution_report(
        submitted_order,
        flow.risk_decision,
        evidence,
    )
    if report.status != ExecutionReportStatus.PARTIALLY_FILLED:
        _fail("execution", f"expected partially_filled broker report, got {report.status.value}")
    if report.source != ExecutionSource.BROKER:
        _fail("execution", f"expected broker source, got {report.source.value}")
    if report.raw_ref != evidence.ref:
        _fail("execution", "broker report raw_ref must point to fake adapter evidence")

    position = build_position_state_from_execution_report(
        submitted_order,
        flow.risk_decision,
        report,
    )
    if position.status != PositionStatus.PARTIAL:
        _fail("position", f"expected partial PositionState, got {position.status.value}")
    if report.ref not in position.lifecycle_events:
        _fail("position", "partial PositionState missing execution_report lifecycle ref")


def test_fake_broker_duplicate_fill_sequence_is_idempotent_for_report_and_position() -> None:
    flow = _approved_flow()
    submitted_order = _with_order_status(flow.order_intent, OrderIntentStatus.SUBMITTED)
    first_fill = _broker_fill_evidence(
        submitted_order,
        quantity=submitted_order.quantity,
        private_native_order_id="DUP-NATIVE-LEAK",
        private_raw_payload={"raw": "DUP-RAW-LEAK"},
        private_dom_text="DUP-DOM-LEAK",
        private_adapter_state="DUP-STATE-LEAK",
    )
    duplicate_fill = first_fill.model_copy(
        update={
            "id": first_fill.id,
            "observed_at": submitted_order.created_at + timedelta(minutes=2),
            "filled_at": submitted_order.created_at + timedelta(seconds=90),
        }
    )

    reports = project_fake_broker_evidence_sequence_to_execution_reports(
        submitted_order,
        flow.risk_decision,
        [duplicate_fill, first_fill, first_fill],
    )
    filled_reports = [
        report for report in reports if report.status == ExecutionReportStatus.FILLED
    ]
    if len(filled_reports) != 1:
        _fail("execution", f"expected one filled broker report, got {len(filled_reports)}")

    position = build_position_state_from_execution_reports(
        submitted_order,
        flow.risk_decision,
        [*reports, *reports],
    )
    if position.status != PositionStatus.OPEN:
        _fail("position", f"expected one open PositionState, got {position.status.value}")
    if position.lifecycle_events.count(filled_reports[0].ref) != 1:
        _fail("position", "duplicate broker fill report ref was applied more than once")

    _assert_no_private_broker_leak(
        submitted_order,
        filled_reports[0],
        position,
        leak_sentinels=[
            "DUP-NATIVE-LEAK",
            "DUP-RAW-LEAK",
            "DUP-DOM-LEAK",
            "DUP-STATE-LEAK",
        ],
    )


def test_fake_broker_out_of_order_cancel_before_fill_never_opens_position() -> None:
    flow = _approved_flow()
    submitted_order = _with_order_status(flow.order_intent, OrderIntentStatus.SUBMITTED)
    late_fill = _broker_fill_evidence(
        submitted_order,
        quantity=submitted_order.quantity,
    ).model_copy(
        update={
            "observed_at": submitted_order.created_at + timedelta(minutes=3),
            "filled_at": submitted_order.created_at + timedelta(minutes=2),
        }
    )
    cancelled = FakeBrokerEvidence(
        kind=FakeBrokerEvidenceKind.BROKER_ORDER_EVENT,
        order_intent_id=submitted_order.id,
        symbol=submitted_order.symbol,
        side=BrokerOrderSide(submitted_order.side.value),
        status=FakeBrokerEvidenceStatus.CANCELLED,
        observed_at=submitted_order.created_at + timedelta(minutes=1),
        private_native_order_id="OOO-CANCEL-NATIVE-LEAK",
        private_raw_payload={"raw": "OOO-CANCEL-RAW-LEAK"},
        private_dom_text="OOO-CANCEL-DOM-LEAK",
        private_adapter_state="OOO-CANCEL-STATE-LEAK",
    )

    reports = project_fake_broker_evidence_sequence_to_execution_reports(
        submitted_order,
        flow.risk_decision,
        [late_fill, cancelled],
    )
    if len(reports) != 1:
        _fail("execution", f"expected one terminal broker report, got {len(reports)}")
    if reports[0].status != ExecutionReportStatus.CANCELLED:
        _fail("execution", f"expected cancelled broker report, got {reports[0].status.value}")
    if reports[0].filled_at is not None or reports[0].filled_quantity is not None:
        _fail("execution", "cancel-before-fill sequence must not project fill fields")
    if reports[0].raw_ref != cancelled.ref:
        _fail("execution", "out-of-order terminal report raw_ref must trace cancel evidence")

    position = build_position_state_from_execution_reports(
        submitted_order,
        flow.risk_decision,
        reports,
    )
    if position.status != PositionStatus.CANCELLED:
        _fail("position", f"expected cancelled PositionState, got {position.status.value}")
    if position.opened_at is not None or position.avg_entry_price is not None:
        _fail("position", "cancel-before-fill sequence must not open a PositionState")
    if reports[0].ref not in position.lifecycle_events:
        _fail("position", "cancelled PositionState missing execution_report lifecycle ref")

    _assert_no_private_broker_leak(
        submitted_order,
        reports[0],
        position,
        leak_sentinels=[
            "OOO-CANCEL-NATIVE-LEAK",
            "OOO-CANCEL-RAW-LEAK",
            "OOO-CANCEL-DOM-LEAK",
            "OOO-CANCEL-STATE-LEAK",
        ],
    )


@pytest.mark.parametrize(
    ("evidence_status", "expected_report_status", "expected_position_status"),
    [
        (
            FakeBrokerEvidenceStatus.SUBMISSION_ACCEPTED,
            ExecutionReportStatus.ACCEPTED,
            PositionStatus.SUBMITTED,
        ),
        (
            FakeBrokerEvidenceStatus.ORDER_CONFIRMED,
            ExecutionReportStatus.ACCEPTED,
            PositionStatus.SUBMITTED,
        ),
        (
            FakeBrokerEvidenceStatus.CANCELLED,
            ExecutionReportStatus.CANCELLED,
            PositionStatus.CANCELLED,
        ),
        (
            FakeBrokerEvidenceStatus.EXPIRED,
            ExecutionReportStatus.EXPIRED,
            PositionStatus.INVALIDATED,
        ),
    ],
)
def test_fake_broker_non_fill_lifecycle_matrix_keeps_position_closed(
    evidence_status: FakeBrokerEvidenceStatus,
    expected_report_status: ExecutionReportStatus,
    expected_position_status: PositionStatus,
) -> None:
    flow = _approved_flow()
    submitted_order = _with_order_status(flow.order_intent, OrderIntentStatus.SUBMITTED)
    evidence = FakeBrokerEvidence(
        kind=FakeBrokerEvidenceKind.BROKER_ORDER_EVENT,
        order_intent_id=submitted_order.id,
        symbol=submitted_order.symbol,
        side=BrokerOrderSide(submitted_order.side.value),
        status=evidence_status,
        observed_at=flow.snapshot.as_of,
        private_native_order_id="NONFILL-NATIVE-LEAK",
        private_raw_payload={"raw": "NONFILL-RAW-LEAK"},
        private_dom_text="NONFILL-DOM-LEAK",
        private_adapter_state="NONFILL-STATE-LEAK",
    )

    report = project_fake_broker_evidence_to_execution_report(
        submitted_order,
        flow.risk_decision,
        evidence,
    )
    _require_non_fill_broker_report(report, submitted_order, evidence, expected_report_status)

    position = build_position_state_from_execution_report(
        submitted_order,
        flow.risk_decision,
        report,
    )
    if position.status != expected_position_status:
        _fail("position", f"expected {expected_position_status.value}, got {position.status.value}")
    if position.opened_at is not None or position.avg_entry_price is not None:
        _fail("position", "non-fill broker report must not open a PositionState")
    if report.ref not in position.lifecycle_events:
        _fail("position", "non-fill PositionState missing execution_report lifecycle ref")

    _assert_no_private_broker_leak(
        submitted_order,
        report,
        position,
        leak_sentinels=[
            "NONFILL-NATIVE-LEAK",
            "NONFILL-RAW-LEAK",
            "NONFILL-DOM-LEAK",
            "NONFILL-STATE-LEAK",
        ],
    )


def test_fake_broker_partially_filled_report_at_full_quantity_fails_closed() -> None:
    flow = _approved_flow()
    submitted_order = _with_order_status(flow.order_intent, OrderIntentStatus.SUBMITTED)
    evidence = _broker_fill_evidence(
        submitted_order,
        status=FakeBrokerEvidenceStatus.PARTIALLY_FILLED,
        quantity=submitted_order.quantity,
    )

    report = project_fake_broker_evidence_to_execution_report(
        submitted_order,
        flow.risk_decision,
        evidence,
    )
    if report.status != ExecutionReportStatus.REJECTED:
        _fail("execution", f"expected rejected partial guard report, got {report.status.value}")
    if "partially_filled broker evidence quantity must be below OrderIntent.quantity" not in (
        report.rejection_reasons
    ):
        _fail("execution", "partial fill at full quantity must fail closed with a reason")
    if report.filled_at is not None or report.filled_quantity is not None:
        _fail("execution", "rejected partial guard report must not include fill fields")
    if report.raw_ref != evidence.ref:
        _fail("execution", "rejected partial guard report raw_ref must trace adapter evidence")

    position = build_position_state_from_execution_report(
        submitted_order,
        flow.risk_decision,
        report,
    )
    if position.status != PositionStatus.INVALIDATED:
        _fail("position", f"expected invalidated PositionState, got {position.status.value}")
    if position.opened_at is not None:
        _fail("position", "rejected partial guard must not open a position")
    if report.ref not in position.lifecycle_events:
        _fail("position", "partial guard PositionState missing execution_report lifecycle ref")


@pytest.mark.parametrize(
    "evidence_status",
    [
        FakeBrokerEvidenceStatus.ADAPTER_REJECTED,
        FakeBrokerEvidenceStatus.BROKER_REJECTED,
        FakeBrokerEvidenceStatus.AMBIGUOUS,
    ],
)
def test_rejected_or_ambiguous_fake_broker_evidence_never_opens_position(
    evidence_status: FakeBrokerEvidenceStatus,
) -> None:
    flow = _approved_flow()
    evidence = FakeBrokerEvidence(
        kind=FakeBrokerEvidenceKind.BROKER_REJECTION,
        order_intent_id=flow.order_intent.id,
        symbol=flow.order_intent.symbol,
        side=BrokerOrderSide(flow.order_intent.side.value),
        status=evidence_status,
        observed_at=flow.snapshot.as_of,
        status_reasons=["adapter-local rejection or ambiguous state"],
        private_native_order_id="REJECTED-NATIVE-LEAK",
        private_raw_payload={"raw": "REJECTED-RAW-LEAK"},
        private_dom_text="REJECTED-DOM-LEAK",
        private_adapter_state="REJECTED-STATE-LEAK",
    )

    report = project_fake_broker_evidence_to_execution_report(
        flow.order_intent,
        flow.risk_decision,
        evidence,
    )
    if report.status != ExecutionReportStatus.REJECTED:
        _fail("execution", f"expected rejected broker report, got {report.status.value}")
    if report.filled_at is not None or report.filled_quantity is not None:
        _fail("execution", "rejected/ambiguous broker report must not include fill fields")
    if not report.rejection_reasons:
        _fail("execution", "rejected/ambiguous broker report requires rejection_reasons")
    if report.raw_ref != evidence.ref:
        _fail("execution", "rejected broker report raw_ref must trace adapter evidence")

    position = build_position_state_from_execution_report(
        flow.order_intent,
        flow.risk_decision,
        report,
    )
    if position.status != PositionStatus.INVALIDATED:
        _fail("position", f"expected invalidated PositionState, got {position.status.value}")
    if position.opened_at is not None:
        _fail("position", "rejected/ambiguous broker evidence must not open a position")
    if report.ref not in position.lifecycle_events:
        _fail("position", "invalidated PositionState missing execution_report lifecycle ref")

    _assert_no_private_broker_leak(
        flow.order_intent,
        report,
        position,
        leak_sentinels=[
            "REJECTED-NATIVE-LEAK",
            "REJECTED-RAW-LEAK",
            "REJECTED-DOM-LEAK",
            "REJECTED-STATE-LEAK",
        ],
    )


@dataclass(frozen=True)
class FlowObjects:
    fixture: M1UnicornReplayFixture
    snapshot: MarketStateSnapshot
    trading_plan: TradingPlan
    setup_decision: SetupDecision
    trade_candidate: TradeCandidate
    risk_decision: RiskDecision
    order_intent: OrderIntent


def _approved_flow() -> FlowObjects:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()
    plan = fixture.build_trading_plan(snapshot)
    result = run_unicorn_trading_flow(
        snapshot,
        plan,
        account_equity=Decimal("100000"),
        decided_at=snapshot.as_of,
    )

    if result.setup_decision is None:
        _fail("setup", "flow did not produce SetupDecision")
    if result.trade_candidate is None:
        _fail("setup", "confirmed setup did not produce TradeCandidate")
    if result.risk_decision is None:
        _fail("risk", "flow did not produce RiskDecision")
    if result.order_intent is None:
        _fail("order", "flow did not produce OrderIntent")
    if result.risk_decision.status != "approved":
        _fail("risk", f"expected approved risk, got {result.risk_decision.status.value}")
    if result.order_intent.status != OrderIntentStatus.READY:
        _fail("order", f"expected ready order, got {result.order_intent.status.value}")

    return FlowObjects(
        fixture=fixture,
        snapshot=snapshot,
        trading_plan=plan,
        setup_decision=result.setup_decision,
        trade_candidate=result.trade_candidate,
        risk_decision=result.risk_decision,
        order_intent=result.order_intent,
    )


def _broker_fill_evidence(
    order_intent: OrderIntent,
    *,
    status: FakeBrokerEvidenceStatus = FakeBrokerEvidenceStatus.FILLED,
    quantity: Decimal,
    private_native_order_id: str | None = None,
    private_raw_payload: dict[str, str] | None = None,
    private_dom_text: str | None = None,
    private_adapter_state: str | None = None,
) -> FakeBrokerEvidence:
    return FakeBrokerEvidence(
        kind=FakeBrokerEvidenceKind.BROKER_FILL,
        order_intent_id=order_intent.id,
        symbol=order_intent.symbol,
        side=BrokerOrderSide(order_intent.side.value),
        status=status,
        observed_at=order_intent.created_at + timedelta(minutes=1),
        filled_at=order_intent.created_at + timedelta(seconds=30),
        cumulative_filled_quantity=quantity,
        avg_fill_price=order_intent.entry_price + Decimal("0.25"),
        fees=Decimal("2.50"),
        slippage=Decimal("0.25"),
        private_native_order_id=private_native_order_id,
        private_raw_payload=private_raw_payload,
        private_dom_text=private_dom_text,
        private_adapter_state=private_adapter_state,
    )


def _require_filled_broker_report(
    report: ExecutionReport,
    order_intent: OrderIntent,
    evidence: FakeBrokerEvidence,
) -> None:
    if report.status != ExecutionReportStatus.FILLED:
        _fail("execution", f"expected filled broker report, got {report.status.value}")
    if report.source != ExecutionSource.BROKER:
        _fail("execution", f"expected broker source, got {report.source.value}")
    if report.raw_ref != evidence.ref:
        _fail("execution", "broker report raw_ref must point to fake adapter evidence")
    if report.raw_ref.context != "broker_adapter":
        _fail("execution", "broker report raw_ref.context must be broker_adapter")
    if report.order_intent_id != order_intent.id:
        _fail("execution", "ExecutionReport.order_intent_id does not match OrderIntent.id")
    if report.symbol != order_intent.symbol or report.side != order_intent.side:
        _fail("execution", "ExecutionReport symbol/side do not match OrderIntent")
    if report.filled_quantity != order_intent.quantity:
        _fail("execution", f"filled_quantity mismatch: {report.filled_quantity}")
    if report.avg_fill_price != evidence.avg_fill_price:
        _fail("execution", f"avg_fill_price mismatch: {report.avg_fill_price}")


def _require_non_fill_broker_report(
    report: ExecutionReport,
    order_intent: OrderIntent,
    evidence: FakeBrokerEvidence,
    expected_status: ExecutionReportStatus,
) -> None:
    if report.status != expected_status:
        _fail(
            "execution",
            f"expected {expected_status.value} broker report, got {report.status.value}",
        )
    if report.source != ExecutionSource.BROKER:
        _fail("execution", f"expected broker source, got {report.source.value}")
    if report.raw_ref != evidence.ref:
        _fail("execution", "non-fill broker report raw_ref must point to fake adapter evidence")
    if report.raw_ref.context != "broker_adapter":
        _fail("execution", "non-fill broker report raw_ref.context must be broker_adapter")
    if report.raw_ref.kind != FakeBrokerEvidenceKind.BROKER_ORDER_EVENT:
        _fail("execution", "non-fill broker report raw_ref.kind must be adapter evidence kind")
    if report.order_intent_id != order_intent.id:
        _fail("execution", "ExecutionReport.order_intent_id does not match OrderIntent.id")
    if report.symbol != order_intent.symbol or report.side != order_intent.side:
        _fail("execution", "ExecutionReport symbol/side do not match OrderIntent")
    if report.filled_at is not None or report.filled_quantity is not None:
        _fail("execution", "non-fill broker report must not include fill fields")
    if report.avg_fill_price is not None or report.fees is not None or report.slippage is not None:
        _fail("execution", "non-fill broker report must not include price, fee or slippage")


def _require_open_position_from_broker_report(
    position: PositionState,
    report: ExecutionReport,
    order_intent: OrderIntent,
) -> None:
    if position.status != PositionStatus.OPEN:
        _fail("position", f"expected open PositionState, got {position.status.value}")
    if position.order_intent_id != order_intent.id:
        _fail("position", "PositionState.order_intent_id does not match OrderIntent.id")
    if position.opened_at != report.filled_at:
        _fail("position", "PositionState.opened_at must come from broker ExecutionReport")
    if position.avg_entry_price != report.avg_fill_price:
        _fail("position", "PositionState.avg_entry_price must come from broker fill")
    if report.ref not in position.lifecycle_events:
        _fail("position", "open PositionState missing execution_report lifecycle ref")


def _require_trade_review(
    review: TradeReview,
    flow: FlowObjects,
    position_state: PositionState,
    report: ExecutionReport,
) -> None:
    if review.position_state_id != position_state.id:
        _fail("review", "TradeReview.position_state_id does not match PositionState.id")
    if review.plan_id != flow.trading_plan.id:
        _fail("review", "TradeReview.plan_id does not match TradingPlan.id")
    if review.setup_decision_id != flow.setup_decision.id:
        _fail("review", "TradeReview.setup_decision_id does not match SetupDecision.id")
    if review.candidate_id != flow.trade_candidate.id:
        _fail("review", "TradeReview.candidate_id does not match TradeCandidate.id")
    if review.risk_decision_id != flow.risk_decision.id:
        _fail("review", "TradeReview.risk_decision_id does not match RiskDecision.id")
    if review.order_intent_id != flow.order_intent.id:
        _fail("review", "TradeReview.order_intent_id does not match OrderIntent.id")
    if report.ref not in position_state.lifecycle_events:
        _fail("review", "TradeReview position_state cannot trace broker ExecutionReport")


def _assert_no_private_broker_leak(
    *contract_objects: object,
    leak_sentinels: list[str],
) -> None:
    for contract_object in contract_objects:
        if not hasattr(contract_object, "model_dump_json"):
            continue
        payload = contract_object.model_dump_json()
        leaked = [sentinel for sentinel in leak_sentinels if sentinel in payload]
        if leaked:
            _fail("execution", f"private broker payload leaked into contract object: {leaked}")


def _with_order_status(order_intent: OrderIntent, status: OrderIntentStatus) -> OrderIntent:
    payload = order_intent.model_dump()
    payload["status"] = status
    return OrderIntent(**payload)


def _fail(stage: str, message: str) -> None:
    pytest.fail(f"[{stage}] {message}", pytrace=False)
