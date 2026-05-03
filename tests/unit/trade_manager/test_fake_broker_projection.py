"""Contract-focused tests for fake broker evidence projection."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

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
from ict_trader.market_structure.models import EntityRef
from ict_trader.order_engine.models import (
    OrderIntent,
    OrderIntentStatus,
    OrderSide,
    OrderType,
)
from ict_trader.risk_engine import RiskDecision, RiskDecisionStatus
from ict_trader.trade_manager import (
    PositionStatus,
    build_position_state_from_execution_report,
    build_position_state_from_execution_reports,
)
# isort: on

NOW = datetime(2026, 5, 2, 22, 30, tzinfo=UTC)


def test_filled_fake_broker_evidence_projects_to_broker_report_and_open_position() -> None:
    order_intent, risk_decision = _ready_order_and_approved_risk()
    evidence = _fill_evidence(
        order_intent,
        quantity=order_intent.quantity,
        private_native_order_id="TV-NATIVE-LEAK-SENTINEL",
        private_raw_payload={"native_order_id": "RAW-LEAK-SENTINEL"},
        private_dom_text="DOM-LEAK-SENTINEL",
        private_adapter_state="FILLED-LEAK-SENTINEL",
    )

    report = project_fake_broker_evidence_to_execution_report(
        order_intent,
        risk_decision,
        evidence,
    )
    position = build_position_state_from_execution_report(
        order_intent,
        risk_decision,
        report,
    )

    assert report.status == ExecutionReportStatus.FILLED
    assert report.source == ExecutionSource.BROKER
    assert report.raw_ref == evidence.ref
    assert report.raw_ref.context == "broker_adapter"
    assert report.raw_ref.kind == FakeBrokerEvidenceKind.BROKER_FILL
    assert report.order_intent_id == order_intent.id
    assert report.symbol == order_intent.symbol
    assert report.side == order_intent.side
    assert report.filled_quantity == order_intent.quantity
    assert report.avg_fill_price == evidence.avg_fill_price
    assert position.status == PositionStatus.OPEN
    assert position.opened_at == report.filled_at
    assert position.avg_entry_price == report.avg_fill_price
    assert report.ref in position.lifecycle_events

    _assert_no_private_broker_leak(
        order_intent,
        report,
        position,
        leak_sentinels=[
            "TV-NATIVE-LEAK-SENTINEL",
            "RAW-LEAK-SENTINEL",
            "DOM-LEAK-SENTINEL",
            "FILLED-LEAK-SENTINEL",
        ],
    )


def test_partially_filled_fake_broker_evidence_projects_to_partial_position() -> None:
    order_intent, risk_decision = _ready_order_and_approved_risk()
    evidence = _fill_evidence(
        order_intent,
        status=FakeBrokerEvidenceStatus.PARTIALLY_FILLED,
        quantity=Decimal("0.5"),
    )

    report = project_fake_broker_evidence_to_execution_report(
        order_intent,
        risk_decision,
        evidence,
    )
    position = build_position_state_from_execution_report(
        order_intent,
        risk_decision,
        report,
    )

    assert report.status == ExecutionReportStatus.PARTIALLY_FILLED
    assert report.filled_quantity == Decimal("0.5")
    assert position.status == PositionStatus.PARTIAL
    assert report.ref in position.lifecycle_events


def test_duplicate_fake_broker_fill_sequence_projects_one_report_and_one_open_position() -> None:
    order_intent, risk_decision = _ready_order_and_approved_risk()
    first_fill = _fill_evidence(order_intent, quantity=order_intent.quantity)
    duplicate_fill = first_fill.model_copy(
        update={
            "id": uuid4(),
            "observed_at": NOW + timedelta(minutes=2),
            "filled_at": NOW + timedelta(seconds=90),
        }
    )

    reports = project_fake_broker_evidence_sequence_to_execution_reports(
        order_intent,
        risk_decision,
        [first_fill, first_fill, duplicate_fill],
    )
    filled_reports = [
        report for report in reports if report.status == ExecutionReportStatus.FILLED
    ]
    position = build_position_state_from_execution_reports(
        order_intent,
        risk_decision,
        [*reports, *reports],
    )

    assert len(reports) == 1
    assert len(filled_reports) == 1
    assert filled_reports[0].raw_ref == first_fill.ref
    assert position.status == PositionStatus.OPEN
    assert position.opened_at == filled_reports[0].filled_at
    assert position.avg_entry_price == filled_reports[0].avg_fill_price
    assert position.lifecycle_events.count(filled_reports[0].ref) == 1


def test_duplicate_partial_fake_broker_sequence_projects_one_partial_position() -> None:
    order_intent, risk_decision = _ready_order_and_approved_risk()
    first_partial = _fill_evidence(
        order_intent,
        status=FakeBrokerEvidenceStatus.PARTIALLY_FILLED,
        quantity=Decimal("0.5"),
    )
    duplicate_partial = first_partial.model_copy(
        update={
            "id": uuid4(),
            "observed_at": NOW + timedelta(minutes=2),
            "filled_at": NOW + timedelta(seconds=90),
        }
    )

    reports = project_fake_broker_evidence_sequence_to_execution_reports(
        order_intent,
        risk_decision,
        [first_partial, duplicate_partial, first_partial],
    )
    partial_reports = [
        report
        for report in reports
        if report.status == ExecutionReportStatus.PARTIALLY_FILLED
    ]
    position = build_position_state_from_execution_reports(
        order_intent,
        risk_decision,
        [*reports, *reports],
    )

    assert len(reports) == 1
    assert len(partial_reports) == 1
    assert partial_reports[0].raw_ref == first_partial.ref
    assert position.status == PositionStatus.PARTIAL
    assert position.lifecycle_events.count(partial_reports[0].ref) == 1


def test_fake_broker_command_request_fails_closed_before_acceptance() -> None:
    order_intent, risk_decision = _ready_order_and_approved_risk(
        order_status=OrderIntentStatus.SUBMITTED,
    )
    evidence = _evidence(
        order_intent,
        kind=FakeBrokerEvidenceKind.BROKER_SUBMISSION,
        status=FakeBrokerEvidenceStatus.COMMAND_REQUESTED,
    )

    report = project_fake_broker_evidence_to_execution_report(
        order_intent,
        risk_decision,
        evidence,
    )
    position = build_position_state_from_execution_report(
        order_intent,
        risk_decision,
        report,
    )

    assert report.status == ExecutionReportStatus.REJECTED
    assert "broker command request is not accepted execution evidence" in (
        report.rejection_reasons
    )
    assert report.raw_ref == evidence.ref
    assert report.raw_ref.kind == FakeBrokerEvidenceKind.BROKER_SUBMISSION
    assert report.filled_quantity is None
    assert position.status == PositionStatus.INVALIDATED
    assert position.opened_at is None
    assert report.ref in position.lifecycle_events


def test_fake_broker_command_accepted_projects_to_accepted_without_opening_position() -> None:
    order_intent, risk_decision = _ready_order_and_approved_risk(
        order_status=OrderIntentStatus.SUBMITTED,
    )
    evidence = _evidence(
        order_intent,
        kind=FakeBrokerEvidenceKind.BROKER_SUBMISSION,
        status=FakeBrokerEvidenceStatus.COMMAND_ACCEPTED,
    )

    report = project_fake_broker_evidence_to_execution_report(
        order_intent,
        risk_decision,
        evidence,
    )
    position = build_position_state_from_execution_report(
        order_intent,
        risk_decision,
        report,
    )

    assert report.status == ExecutionReportStatus.ACCEPTED
    assert report.source == ExecutionSource.BROKER
    assert report.raw_ref == evidence.ref
    assert report.raw_ref.kind == FakeBrokerEvidenceKind.BROKER_SUBMISSION
    assert report.filled_at is None
    assert report.filled_quantity is None
    assert position.status == PositionStatus.SUBMITTED
    assert position.opened_at is None
    assert position.avg_entry_price is None
    assert report.ref in position.lifecycle_events


def test_out_of_order_accepted_fake_broker_sequence_projects_accepted_without_opening() -> None:
    order_intent, risk_decision = _ready_order_and_approved_risk(
        order_status=OrderIntentStatus.SUBMITTED,
    )
    command_accepted = _evidence(
        order_intent,
        kind=FakeBrokerEvidenceKind.BROKER_SUBMISSION,
        status=FakeBrokerEvidenceStatus.COMMAND_ACCEPTED,
    )
    order_confirmed = _evidence(
        order_intent,
        status=FakeBrokerEvidenceStatus.ORDER_CONFIRMED,
    ).model_copy(update={"observed_at": NOW + timedelta(minutes=2)})

    reports = project_fake_broker_evidence_sequence_to_execution_reports(
        order_intent,
        risk_decision,
        [order_confirmed, command_accepted],
    )
    position = build_position_state_from_execution_reports(
        order_intent,
        risk_decision,
        reports,
    )

    assert len(reports) == 1
    assert reports[0].status == ExecutionReportStatus.ACCEPTED
    assert reports[0].raw_ref == order_confirmed.ref
    assert reports[0].filled_quantity is None
    assert position.status == PositionStatus.SUBMITTED
    assert position.opened_at is None
    assert reports[0].ref in position.lifecycle_events


def test_fake_broker_command_rejected_sanitizes_private_rejection_reasons() -> None:
    order_intent, risk_decision = _ready_order_and_approved_risk()
    evidence = _evidence(
        order_intent,
        kind=FakeBrokerEvidenceKind.BROKER_REJECTION,
        status=FakeBrokerEvidenceStatus.COMMAND_REJECTED,
        status_reasons=[
            "adapter validation rejected unsupported order",
            "native order TV-NATIVE-REASON-LEAK failed",
            "account ACCT-REASON-LEAK rejected payload {'raw': 'RAW-REASON-LEAK'}",
        ],
        private_native_order_id="TV-NATIVE-REASON-LEAK",
        private_account_id="ACCT-REASON-LEAK",
        private_raw_payload={"raw": "RAW-REASON-LEAK"},
        private_dom_text="DOM-REASON-LEAK",
        private_adapter_state="STATE-REASON-LEAK",
    )

    report = project_fake_broker_evidence_to_execution_report(
        order_intent,
        risk_decision,
        evidence,
    )
    position = build_position_state_from_execution_report(
        order_intent,
        risk_decision,
        report,
    )

    assert report.status == ExecutionReportStatus.REJECTED
    assert "adapter validation rejected unsupported order" in report.rejection_reasons
    assert "broker adapter diagnostic withheld from contract projection" in (
        report.rejection_reasons
    )
    assert report.raw_ref == evidence.ref
    assert report.filled_quantity is None
    assert position.status == PositionStatus.INVALIDATED
    _assert_no_private_broker_leak(
        order_intent,
        report,
        position,
        leak_sentinels=[
            "TV-NATIVE-REASON-LEAK",
            "ACCT-REASON-LEAK",
            "RAW-REASON-LEAK",
            "DOM-REASON-LEAK",
            "STATE-REASON-LEAK",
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
def test_non_fill_fake_broker_evidence_does_not_open_position(
    evidence_status: FakeBrokerEvidenceStatus,
    expected_report_status: ExecutionReportStatus,
    expected_position_status: PositionStatus,
) -> None:
    order_intent, risk_decision = _ready_order_and_approved_risk(
        order_status=OrderIntentStatus.SUBMITTED,
    )
    evidence = _evidence(
        order_intent,
        status=evidence_status,
        private_native_order_id="NONFILL-NATIVE-LEAK-SENTINEL",
        private_raw_payload={"raw": "NONFILL-RAW-LEAK-SENTINEL"},
        private_dom_text="NONFILL-DOM-LEAK-SENTINEL",
        private_adapter_state="NONFILL-STATE-LEAK-SENTINEL",
    )

    report = project_fake_broker_evidence_to_execution_report(
        order_intent,
        risk_decision,
        evidence,
    )
    position = build_position_state_from_execution_report(
        order_intent,
        risk_decision,
        report,
    )

    assert report.status == expected_report_status
    assert report.raw_ref == evidence.ref
    assert report.raw_ref.context == "broker_adapter"
    assert report.raw_ref.kind == FakeBrokerEvidenceKind.BROKER_ORDER_EVENT
    assert report.filled_at is None
    assert report.filled_quantity is None
    assert report.avg_fill_price is None
    assert report.fees is None
    assert report.slippage is None
    assert position.status == expected_position_status
    assert position.opened_at is None
    assert position.avg_entry_price is None
    assert report.ref in position.lifecycle_events
    _assert_no_private_broker_leak(
        order_intent,
        report,
        position,
        leak_sentinels=[
            "NONFILL-NATIVE-LEAK-SENTINEL",
            "NONFILL-RAW-LEAK-SENTINEL",
            "NONFILL-DOM-LEAK-SENTINEL",
            "NONFILL-STATE-LEAK-SENTINEL",
        ],
    )


@pytest.mark.parametrize(
    ("terminal_status", "terminal_kind", "expected_report_status", "expected_position_status"),
    [
        (
            FakeBrokerEvidenceStatus.BROKER_REJECTED,
            FakeBrokerEvidenceKind.BROKER_REJECTION,
            ExecutionReportStatus.REJECTED,
            PositionStatus.INVALIDATED,
        ),
        (
            FakeBrokerEvidenceStatus.CANCELLED,
            FakeBrokerEvidenceKind.BROKER_ORDER_EVENT,
            ExecutionReportStatus.CANCELLED,
            PositionStatus.CANCELLED,
        ),
        (
            FakeBrokerEvidenceStatus.EXPIRED,
            FakeBrokerEvidenceKind.BROKER_ORDER_EVENT,
            ExecutionReportStatus.EXPIRED,
            PositionStatus.INVALIDATED,
        ),
    ],
)
def test_out_of_order_terminal_fake_broker_sequence_never_projects_late_fill(
    terminal_status: FakeBrokerEvidenceStatus,
    terminal_kind: FakeBrokerEvidenceKind,
    expected_report_status: ExecutionReportStatus,
    expected_position_status: PositionStatus,
) -> None:
    order_intent, risk_decision = _ready_order_and_approved_risk(
        order_status=OrderIntentStatus.SUBMITTED,
    )
    late_fill = _fill_evidence(
        order_intent,
        quantity=order_intent.quantity,
    ).model_copy(
        update={
            "observed_at": NOW + timedelta(minutes=2),
            "filled_at": NOW + timedelta(seconds=90),
        }
    )
    terminal_evidence = _evidence(
        order_intent,
        kind=terminal_kind,
        status=terminal_status,
        status_reasons=["terminal broker state before fill"],
    )

    reports = project_fake_broker_evidence_sequence_to_execution_reports(
        order_intent,
        risk_decision,
        [late_fill, terminal_evidence],
    )
    position = build_position_state_from_execution_reports(
        order_intent,
        risk_decision,
        reports,
    )

    assert len(reports) == 1
    assert reports[0].status == expected_report_status
    assert reports[0].raw_ref == terminal_evidence.ref
    assert reports[0].filled_at is None
    assert reports[0].filled_quantity is None
    assert reports[0].avg_fill_price is None
    assert position.status == expected_position_status
    assert position.opened_at is None
    assert reports[0].ref in position.lifecycle_events


@pytest.mark.parametrize(
    "evidence_status",
    [
        FakeBrokerEvidenceStatus.ADAPTER_REJECTED,
        FakeBrokerEvidenceStatus.BROKER_REJECTED,
        FakeBrokerEvidenceStatus.AMBIGUOUS,
    ],
)
def test_rejected_or_ambiguous_evidence_fails_closed_with_reasons(
    evidence_status: FakeBrokerEvidenceStatus,
) -> None:
    order_intent, risk_decision = _ready_order_and_approved_risk()
    evidence = _evidence(
        order_intent,
        kind=FakeBrokerEvidenceKind.BROKER_REJECTION,
        status=evidence_status,
        status_reasons=["adapter-local evidence cannot confirm fill"],
        private_native_order_id="REJECTION-NATIVE-LEAK-SENTINEL",
        private_raw_payload={"raw": "REJECTION-RAW-LEAK-SENTINEL"},
        private_dom_text="REJECTION-DOM-LEAK-SENTINEL",
        private_adapter_state="REJECTION-STATE-LEAK-SENTINEL",
    )

    report = project_fake_broker_evidence_to_execution_report(
        order_intent,
        risk_decision,
        evidence,
    )
    position = build_position_state_from_execution_report(
        order_intent,
        risk_decision,
        report,
    )

    assert report.status == ExecutionReportStatus.REJECTED
    assert report.rejection_reasons
    assert report.raw_ref == evidence.ref
    assert report.raw_ref.context == "broker_adapter"
    assert report.raw_ref.kind == FakeBrokerEvidenceKind.BROKER_REJECTION
    assert report.filled_at is None
    assert report.filled_quantity is None
    assert report.avg_fill_price is None
    assert report.fees is None
    assert report.slippage is None
    assert position.status == PositionStatus.INVALIDATED
    assert position.opened_at is None
    assert position.avg_entry_price is None
    assert report.ref in position.lifecycle_events
    _assert_no_private_broker_leak(
        order_intent,
        report,
        position,
        leak_sentinels=[
            "REJECTION-NATIVE-LEAK-SENTINEL",
            "REJECTION-RAW-LEAK-SENTINEL",
            "REJECTION-DOM-LEAK-SENTINEL",
            "REJECTION-STATE-LEAK-SENTINEL",
        ],
    )


def test_broker_projection_requires_approved_risk_and_ready_or_submitted_order() -> None:
    order_intent, risk_decision = _ready_order_and_approved_risk()
    evidence = _fill_evidence(order_intent, quantity=order_intent.quantity)

    rejected_risk = RiskDecision(
        id=risk_decision.id,
        candidate_id=risk_decision.candidate_id,
        status=RiskDecisionStatus.REJECTED,
        decided_at=NOW,
        rejection_reasons=["risk_budget.allow_new_positions is false"],
    )
    risk_report = project_fake_broker_evidence_to_execution_report(
        order_intent,
        rejected_risk,
        evidence,
    )
    assert risk_report.status == ExecutionReportStatus.REJECTED
    assert "RiskDecision.status is rejected" in risk_report.rejection_reasons
    assert risk_report.filled_quantity is None

    draft_order = _with_order_status(order_intent, OrderIntentStatus.DRAFT)
    draft_evidence = _fill_evidence(draft_order, quantity=draft_order.quantity)
    draft_report = project_fake_broker_evidence_to_execution_report(
        draft_order,
        risk_decision,
        draft_evidence,
    )
    assert draft_report.status == ExecutionReportStatus.REJECTED
    assert "only ready/submitted OrderIntent can enter broker projection" in (
        draft_report.rejection_reasons
    )
    assert draft_report.filled_quantity is None

    submitted_order = _with_order_status(order_intent, OrderIntentStatus.SUBMITTED)
    submitted_evidence = _fill_evidence(submitted_order, quantity=submitted_order.quantity)
    submitted_report = project_fake_broker_evidence_to_execution_report(
        submitted_order,
        risk_decision,
        submitted_evidence,
    )
    assert submitted_report.status == ExecutionReportStatus.FILLED


@pytest.mark.parametrize(
    "order_status",
    [
        OrderIntentStatus.DRAFT,
        OrderIntentStatus.CANCELLED,
        OrderIntentStatus.REJECTED,
    ],
)
def test_non_projectable_order_statuses_do_not_produce_filled_broker_report(
    order_status: OrderIntentStatus,
) -> None:
    order_intent, risk_decision = _ready_order_and_approved_risk()
    blocked_order = _with_order_status(order_intent, order_status)
    evidence = _fill_evidence(blocked_order, quantity=blocked_order.quantity)

    report = project_fake_broker_evidence_to_execution_report(
        blocked_order,
        risk_decision,
        evidence,
    )

    assert report.status == ExecutionReportStatus.REJECTED
    assert "only ready/submitted OrderIntent can enter broker projection" in (
        report.rejection_reasons
    )
    assert report.filled_at is None
    assert report.filled_quantity is None
    assert report.avg_fill_price is None


def test_inconsistent_fill_quantity_is_rejected_not_projected_as_fill() -> None:
    order_intent, risk_decision = _ready_order_and_approved_risk()
    evidence = _fill_evidence(order_intent, quantity=Decimal("0.5"))

    report = project_fake_broker_evidence_to_execution_report(
        order_intent,
        risk_decision,
        evidence,
    )

    assert report.status == ExecutionReportStatus.REJECTED
    assert "filled broker evidence quantity must equal OrderIntent.quantity" in (
        report.rejection_reasons
    )
    assert report.filled_quantity is None


def test_filled_status_with_non_fill_evidence_kind_fails_closed() -> None:
    order_intent, risk_decision = _ready_order_and_approved_risk()
    evidence = _fill_evidence(
        order_intent,
        kind=FakeBrokerEvidenceKind.BROKER_ORDER_EVENT,
        quantity=order_intent.quantity,
    )

    report = project_fake_broker_evidence_to_execution_report(
        order_intent,
        risk_decision,
        evidence,
    )
    position = build_position_state_from_execution_report(
        order_intent,
        risk_decision,
        report,
    )

    assert report.status == ExecutionReportStatus.REJECTED
    assert "filled broker evidence kind must be one of: broker_fill" in (
        report.rejection_reasons
    )
    assert report.raw_ref == evidence.ref
    assert report.filled_at is None
    assert report.filled_quantity is None
    assert report.avg_fill_price is None
    assert position.status == PositionStatus.INVALIDATED
    assert position.opened_at is None
    assert report.ref in position.lifecycle_events


@pytest.mark.parametrize("quantity", [Decimal("1"), Decimal("1.5")])
def test_partially_filled_evidence_at_or_above_order_quantity_fails_closed(
    quantity: Decimal,
) -> None:
    order_intent, risk_decision = _ready_order_and_approved_risk()
    evidence = _fill_evidence(
        order_intent,
        status=FakeBrokerEvidenceStatus.PARTIALLY_FILLED,
        quantity=quantity,
    )

    report = project_fake_broker_evidence_to_execution_report(
        order_intent,
        risk_decision,
        evidence,
    )
    position = build_position_state_from_execution_report(
        order_intent,
        risk_decision,
        report,
    )

    assert report.status == ExecutionReportStatus.REJECTED
    assert "partially_filled broker evidence quantity must be below OrderIntent.quantity" in (
        report.rejection_reasons
    )
    assert report.raw_ref == evidence.ref
    assert report.filled_at is None
    assert report.filled_quantity is None
    assert report.avg_fill_price is None
    assert position.status == PositionStatus.INVALIDATED
    assert position.opened_at is None
    assert report.ref in position.lifecycle_events


def test_broker_execution_report_contract_requires_raw_ref() -> None:
    order_intent, _risk_decision = _ready_order_and_approved_risk()

    with pytest.raises(ValueError, match="broker ExecutionReport requires raw_ref"):
        ExecutionReport(
            order_intent_id=order_intent.id,
            symbol=order_intent.symbol,
            side=order_intent.side,
            status=ExecutionReportStatus.ACCEPTED,
            source=ExecutionSource.BROKER,
            reported_at=NOW,
        )


def test_broker_execution_report_contract_requires_adapter_evidence_raw_ref_context() -> None:
    order_intent, _risk_decision = _ready_order_and_approved_risk()

    with pytest.raises(
        ValueError,
        match="broker ExecutionReport raw_ref must use broker_adapter context",
    ):
        ExecutionReport(
            order_intent_id=order_intent.id,
            symbol=order_intent.symbol,
            side=order_intent.side,
            status=ExecutionReportStatus.ACCEPTED,
            source=ExecutionSource.BROKER,
            reported_at=NOW,
            raw_ref=EntityRef(
                kind=FakeBrokerEvidenceKind.BROKER_ORDER_EVENT,
                id=uuid4(),
                context="broker",
            ),
        )


def _ready_order_and_approved_risk(
    *,
    order_status: OrderIntentStatus = OrderIntentStatus.READY,
) -> tuple[OrderIntent, RiskDecision]:
    candidate_id = uuid4()
    risk_decision = RiskDecision(
        candidate_id=candidate_id,
        status=RiskDecisionStatus.APPROVED,
        decided_at=NOW,
        account_risk_pct=Decimal("0.5"),
        position_size=Decimal("1"),
        max_loss_amount=Decimal("500"),
    )
    order_intent = OrderIntent(
        candidate_id=candidate_id,
        risk_decision_id=risk_decision.id,
        symbol="NQ",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        quantity=Decimal("1"),
        entry_price=Decimal("18380.25"),
        stop_price=Decimal("18360.25"),
        target_prices=[Decimal("18420.25")],
        time_in_force="GTC",
        status=order_status,
        created_at=NOW,
    )
    return order_intent, risk_decision


def _evidence(
    order_intent: OrderIntent,
    *,
    kind: FakeBrokerEvidenceKind = FakeBrokerEvidenceKind.BROKER_ORDER_EVENT,
    status: FakeBrokerEvidenceStatus = FakeBrokerEvidenceStatus.ORDER_CONFIRMED,
    status_reasons: list[str] | None = None,
    private_native_order_id: str | None = None,
    private_account_id: str | None = None,
    private_raw_payload: dict[str, str] | None = None,
    private_dom_text: str | None = None,
    private_adapter_state: str | None = None,
) -> FakeBrokerEvidence:
    return FakeBrokerEvidence(
        kind=kind,
        order_intent_id=order_intent.id,
        symbol=order_intent.symbol,
        side=BrokerOrderSide(order_intent.side.value),
        status=status,
        observed_at=NOW + timedelta(minutes=1),
        status_reasons=list(status_reasons or []),
        private_native_order_id=private_native_order_id,
        private_account_id=private_account_id,
        private_raw_payload=private_raw_payload,
        private_dom_text=private_dom_text,
        private_adapter_state=private_adapter_state,
    )


def _fill_evidence(
    order_intent: OrderIntent,
    *,
    kind: FakeBrokerEvidenceKind = FakeBrokerEvidenceKind.BROKER_FILL,
    status: FakeBrokerEvidenceStatus = FakeBrokerEvidenceStatus.FILLED,
    quantity: Decimal,
    private_native_order_id: str | None = None,
    private_raw_payload: dict[str, str] | None = None,
    private_dom_text: str | None = None,
    private_adapter_state: str | None = None,
) -> FakeBrokerEvidence:
    return FakeBrokerEvidence(
        kind=kind,
        order_intent_id=order_intent.id,
        symbol=order_intent.symbol,
        side=BrokerOrderSide(order_intent.side.value),
        status=status,
        observed_at=NOW + timedelta(minutes=1),
        filled_at=NOW + timedelta(seconds=30),
        cumulative_filled_quantity=quantity,
        avg_fill_price=order_intent.entry_price + Decimal("0.25"),
        fees=Decimal("2.50"),
        slippage=Decimal("0.25"),
        private_native_order_id=private_native_order_id,
        private_raw_payload=private_raw_payload,
        private_dom_text=private_dom_text,
        private_adapter_state=private_adapter_state,
    )


def _with_order_status(order_intent: OrderIntent, status: OrderIntentStatus) -> OrderIntent:
    payload = order_intent.model_dump()
    payload["status"] = status
    return OrderIntent(**payload)


def _assert_no_private_broker_leak(
    *contract_objects: object,
    leak_sentinels: list[str],
) -> None:
    for contract_object in contract_objects:
        payload = contract_object.model_dump_json()
        assert all(sentinel not in payload for sentinel in leak_sentinels)
