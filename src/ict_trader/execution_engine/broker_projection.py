"""Fake broker adapter evidence projection into the M1 ExecutionReport contract."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..adapters.broker.evidence import (
    FakeBrokerEvidence,
    FakeBrokerEvidenceKind,
    FakeBrokerEvidenceStatus,
)
from ..order_engine.models import OrderIntent, OrderIntentStatus
from ..risk_engine.models import RiskDecision, RiskDecisionStatus
from .models import ExecutionReport, ExecutionReportStatus, ExecutionSource

_BROKER_PROJECTABLE_ORDER_STATUSES = {
    OrderIntentStatus.READY,
    OrderIntentStatus.SUBMITTED,
}

_EVIDENCE_STATUS_TO_REPORT_STATUS: dict[
    FakeBrokerEvidenceStatus,
    ExecutionReportStatus,
] = {
    FakeBrokerEvidenceStatus.COMMAND_REQUESTED: ExecutionReportStatus.REJECTED,
    FakeBrokerEvidenceStatus.COMMAND_ACCEPTED: ExecutionReportStatus.ACCEPTED,
    FakeBrokerEvidenceStatus.COMMAND_REJECTED: ExecutionReportStatus.REJECTED,
    FakeBrokerEvidenceStatus.ADAPTER_REJECTED: ExecutionReportStatus.REJECTED,
    FakeBrokerEvidenceStatus.BROKER_REJECTED: ExecutionReportStatus.REJECTED,
    FakeBrokerEvidenceStatus.SUBMISSION_ACCEPTED: ExecutionReportStatus.ACCEPTED,
    FakeBrokerEvidenceStatus.ORDER_CONFIRMED: ExecutionReportStatus.ACCEPTED,
    FakeBrokerEvidenceStatus.PARTIALLY_FILLED: ExecutionReportStatus.PARTIALLY_FILLED,
    FakeBrokerEvidenceStatus.FILLED: ExecutionReportStatus.FILLED,
    FakeBrokerEvidenceStatus.CANCELLED: ExecutionReportStatus.CANCELLED,
    FakeBrokerEvidenceStatus.EXPIRED: ExecutionReportStatus.EXPIRED,
    FakeBrokerEvidenceStatus.AMBIGUOUS: ExecutionReportStatus.REJECTED,
}

_EVIDENCE_STATUS_ALLOWED_KINDS: dict[
    FakeBrokerEvidenceStatus,
    frozenset[FakeBrokerEvidenceKind],
] = {
    FakeBrokerEvidenceStatus.COMMAND_REQUESTED: frozenset(
        {FakeBrokerEvidenceKind.BROKER_SUBMISSION}
    ),
    FakeBrokerEvidenceStatus.COMMAND_ACCEPTED: frozenset(
        {FakeBrokerEvidenceKind.BROKER_SUBMISSION}
    ),
    FakeBrokerEvidenceStatus.COMMAND_REJECTED: frozenset(
        {FakeBrokerEvidenceKind.BROKER_REJECTION}
    ),
    FakeBrokerEvidenceStatus.ADAPTER_REJECTED: frozenset(
        {FakeBrokerEvidenceKind.BROKER_REJECTION}
    ),
    FakeBrokerEvidenceStatus.BROKER_REJECTED: frozenset(
        {FakeBrokerEvidenceKind.BROKER_REJECTION}
    ),
    FakeBrokerEvidenceStatus.SUBMISSION_ACCEPTED: frozenset(
        {
            FakeBrokerEvidenceKind.BROKER_SUBMISSION,
            FakeBrokerEvidenceKind.BROKER_ORDER_EVENT,
        }
    ),
    FakeBrokerEvidenceStatus.ORDER_CONFIRMED: frozenset(
        {
            FakeBrokerEvidenceKind.BROKER_ORDER,
            FakeBrokerEvidenceKind.BROKER_ORDER_EVENT,
        }
    ),
    FakeBrokerEvidenceStatus.PARTIALLY_FILLED: frozenset(
        {FakeBrokerEvidenceKind.BROKER_FILL}
    ),
    FakeBrokerEvidenceStatus.FILLED: frozenset({FakeBrokerEvidenceKind.BROKER_FILL}),
    FakeBrokerEvidenceStatus.CANCELLED: frozenset(
        {
            FakeBrokerEvidenceKind.BROKER_ORDER,
            FakeBrokerEvidenceKind.BROKER_ORDER_EVENT,
        }
    ),
    FakeBrokerEvidenceStatus.EXPIRED: frozenset(
        {
            FakeBrokerEvidenceKind.BROKER_ORDER,
            FakeBrokerEvidenceKind.BROKER_ORDER_EVENT,
        }
    ),
    FakeBrokerEvidenceStatus.AMBIGUOUS: frozenset(
        {FakeBrokerEvidenceKind.BROKER_REJECTION}
    ),
}


def project_fake_broker_evidence_to_execution_report(
    order_intent: OrderIntent,
    risk_decision: RiskDecision,
    evidence: FakeBrokerEvidence,
    *,
    reported_at: datetime | None = None,
) -> ExecutionReport:
    """Project adapter-local fake broker evidence into ``ExecutionReport``.

    The projection is fail-closed: broken risk/order gates or inconsistent
    adapter evidence become a rejected broker ``ExecutionReport`` with reasons,
    never a filled report.
    """

    report_time = reported_at or evidence.observed_at
    gate_rejections = _projection_gate_rejection_reasons(
        order_intent,
        risk_decision,
        evidence,
    )
    if gate_rejections:
        return _rejected_report(
            order_intent,
            evidence,
            reported_at=report_time,
            reasons=gate_rejections,
        )

    report_status = _EVIDENCE_STATUS_TO_REPORT_STATUS[evidence.status]
    consistency_rejections = _evidence_consistency_rejection_reasons(
        order_intent,
        evidence,
        report_status,
    )
    if consistency_rejections:
        return _rejected_report(
            order_intent,
            evidence,
            reported_at=report_time,
            reasons=consistency_rejections,
        )

    if report_status == ExecutionReportStatus.REJECTED:
        return _rejected_report(
            order_intent,
            evidence,
            reported_at=report_time,
            reasons=_non_fill_rejection_reasons(evidence),
        )

    if report_status in {
        ExecutionReportStatus.FILLED,
        ExecutionReportStatus.PARTIALLY_FILLED,
    }:
        return ExecutionReport(
            order_intent_id=order_intent.id,
            symbol=order_intent.symbol,
            side=order_intent.side,
            status=report_status,
            source=ExecutionSource.BROKER,
            reported_at=report_time,
            filled_at=evidence.filled_at,
            filled_quantity=evidence.cumulative_filled_quantity,
            avg_fill_price=evidence.avg_fill_price,
            fees=evidence.fees,
            slippage=evidence.slippage,
            raw_ref=evidence.ref,
        )

    return ExecutionReport(
        order_intent_id=order_intent.id,
        symbol=order_intent.symbol,
        side=order_intent.side,
        status=report_status,
        source=ExecutionSource.BROKER,
        reported_at=report_time,
        raw_ref=evidence.ref,
    )


def _projection_gate_rejection_reasons(
    order_intent: OrderIntent,
    risk_decision: RiskDecision,
    evidence: FakeBrokerEvidence,
) -> list[str]:
    reasons: list[str] = []
    if order_intent.risk_decision_id != risk_decision.id:
        reasons.append("OrderIntent.risk_decision_id must match RiskDecision.id")
    if risk_decision.status != RiskDecisionStatus.APPROVED:
        reasons.extend(risk_decision.rejection_reasons)
        reasons.append(f"RiskDecision.status is {risk_decision.status.value}")
    if order_intent.status not in _BROKER_PROJECTABLE_ORDER_STATUSES:
        reasons.append("only ready/submitted OrderIntent can enter broker projection")
    if order_intent.quantity <= 0:
        reasons.append("broker projection requires positive OrderIntent.quantity")
    if evidence.order_intent_id != order_intent.id:
        reasons.append("broker evidence order_intent_id must match OrderIntent.id")
    if evidence.symbol != order_intent.symbol:
        reasons.append("broker evidence symbol must match OrderIntent.symbol")
    if evidence.side.value != order_intent.side.value:
        reasons.append("broker evidence side must match OrderIntent.side")
    return reasons


def _evidence_consistency_rejection_reasons(
    order_intent: OrderIntent,
    evidence: FakeBrokerEvidence,
    report_status: ExecutionReportStatus,
) -> list[str]:
    allowed_kinds = _EVIDENCE_STATUS_ALLOWED_KINDS[evidence.status]
    if evidence.kind not in allowed_kinds:
        allowed = ", ".join(sorted(kind.value for kind in allowed_kinds))
        return [
            f"{evidence.status.value} broker evidence kind must be one of: {allowed}",
        ]
    if report_status == ExecutionReportStatus.FILLED:
        if evidence.cumulative_filled_quantity != order_intent.quantity:
            return ["filled broker evidence quantity must equal OrderIntent.quantity"]
    if report_status == ExecutionReportStatus.PARTIALLY_FILLED:
        if evidence.cumulative_filled_quantity is None:
            return ["partially_filled broker evidence requires fill quantity"]
        if evidence.cumulative_filled_quantity >= order_intent.quantity:
            return ["partially_filled broker evidence quantity must be below OrderIntent.quantity"]
    return []


def _non_fill_rejection_reasons(evidence: FakeBrokerEvidence) -> list[str]:
    if evidence.status == FakeBrokerEvidenceStatus.COMMAND_REQUESTED:
        return [
            "broker command request is not accepted execution evidence",
        ]
    if evidence.status == FakeBrokerEvidenceStatus.AMBIGUOUS:
        return [
            *evidence.status_reasons,
            "ambiguous broker evidence cannot prove a fill",
        ]
    return list(evidence.status_reasons)


def _rejected_report(
    order_intent: OrderIntent,
    evidence: FakeBrokerEvidence,
    *,
    reported_at: datetime,
    reasons: list[str],
) -> ExecutionReport:
    return ExecutionReport(
        order_intent_id=order_intent.id,
        symbol=order_intent.symbol,
        side=order_intent.side,
        status=ExecutionReportStatus.REJECTED,
        source=ExecutionSource.BROKER,
        reported_at=reported_at,
        rejection_reasons=_contract_safe_rejection_reasons(reasons, evidence),
        raw_ref=evidence.ref,
    )


def _contract_safe_rejection_reasons(
    reasons: list[str],
    evidence: FakeBrokerEvidence,
) -> list[str]:
    private_fragments = _private_broker_fragments(evidence)
    safe: list[str] = []
    withheld_private_reason = False

    for reason in reasons:
        if not reason.strip():
            continue
        if any(fragment in reason for fragment in private_fragments):
            withheld_private_reason = True
            continue
        safe.append(reason)

    if withheld_private_reason:
        safe.append("broker adapter diagnostic withheld from contract projection")
    if not safe:
        safe.append("broker evidence failed closed")
    return safe


def _private_broker_fragments(evidence: FakeBrokerEvidence) -> set[str]:
    fragments: set[str] = set()
    for value in (
        evidence.private_native_order_id,
        evidence.private_account_id,
        evidence.private_dom_text,
        evidence.private_adapter_state,
    ):
        _collect_private_fragment(fragments, value)
    _collect_private_fragment(fragments, evidence.private_raw_payload)
    return fragments


def _collect_private_fragment(fragments: set[str], value: Any) -> None:
    if value is None:
        return
    if isinstance(value, dict):
        _collect_private_fragment(fragments, repr(value))
        for key, item in value.items():
            _collect_private_fragment(fragments, key)
            _collect_private_fragment(fragments, item)
        return
    if isinstance(value, (list, tuple, set)):
        for item in value:
            _collect_private_fragment(fragments, item)
        return
    text = str(value)
    if len(text) >= 4:
        fragments.add(text)


__all__ = ["project_fake_broker_evidence_to_execution_report"]
