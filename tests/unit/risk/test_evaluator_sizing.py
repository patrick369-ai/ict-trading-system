"""Sizing math regression tests for risk_engine.evaluate_trade_candidate.

Spec reference: docs/m1/contracts.md §6.3.1.

Critical regression: position_size must be `floor(max_loss / (risk_per_unit * point_value))`
in integer contracts, not `max_loss / risk_per_unit` in raw point ratio.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from ict_trader.entry_engine.models import TradeCandidate
from ict_trader.market_structure import Direction
from ict_trader.planning.models import RiskBudget
from ict_trader.risk_engine import RiskDecisionStatus, evaluate_trade_candidate


def _candidate(*, entry: str, stop: str, tp: str = "21000.00") -> TradeCandidate:
    return TradeCandidate(
        setup_decision_id=uuid4(),
        plan_id=uuid4(),
        symbol="NQ",
        direction=Direction.BULLISH,
        entry_price=Decimal(entry),
        stop_price=Decimal(stop),
        target_prices=[Decimal(tp)],
        created_at=datetime.now(UTC),
    )


def _budget() -> RiskBudget:
    return RiskBudget(
        max_risk_pct_per_trade=Decimal("1"),
        max_open_positions=3,
        allow_new_positions=True,
    )


def test_sizing_uses_point_value_and_floors_to_integer_contracts() -> None:
    # 100k account, 1% risk = $1000 max loss
    # SL distance = 20800 - 20780 = 20 points
    # NQ point_value = $20 → $400 risk per contract
    # 1000 / 400 = 2.5 → floor → 2 contracts
    candidate = _candidate(entry="20800", stop="20780")
    decision = evaluate_trade_candidate(
        candidate, _budget(), account_equity=Decimal("100000"), point_value=Decimal("20")
    )
    assert decision.status == RiskDecisionStatus.APPROVED
    assert decision.position_size == Decimal(
        "2"
    ), f"expected 2 contracts (floor(1000 / (20 * 20))), got {decision.position_size}"
    assert decision.max_loss_amount == Decimal("1000")


def test_sizing_floors_to_zero_rejects_with_explicit_reason() -> None:
    # 1k account, 1% risk = $10 max loss; NQ $20/point, SL 20 points → $400/contract
    # 10 / 400 = 0.025 → floor → 0 → reject
    candidate = _candidate(entry="20800", stop="20780")
    decision = evaluate_trade_candidate(
        candidate, _budget(), account_equity=Decimal("1000"), point_value=Decimal("20")
    )
    assert decision.status == RiskDecisionStatus.REJECTED
    assert any("floored to 0" in r for r in decision.rejection_reasons)
    assert decision.position_size is None


def test_sizing_respects_micro_contract_point_value() -> None:
    # MNQ point_value = $2, same setup → $40 risk per contract
    # 1000 / 40 = 25 → 25 MNQ contracts
    candidate = _candidate(entry="20800", stop="20780")
    decision = evaluate_trade_candidate(
        candidate, _budget(), account_equity=Decimal("100000"), point_value=Decimal("2")
    )
    assert decision.status == RiskDecisionStatus.APPROVED
    assert decision.position_size == Decimal("25")


def test_default_point_value_is_mnq_with_disclosure_note() -> None:
    # default MNQ point_value=$2; SL 20 points * $2 = $40/contract
    # 1000 / 40 = 25 → 25 contracts
    candidate = _candidate(entry="20800", stop="20780")
    decision = evaluate_trade_candidate(candidate, _budget(), account_equity=Decimal("100000"))
    assert decision.status == RiskDecisionStatus.APPROVED
    assert decision.position_size == Decimal(
        "25"
    ), "default MNQ ($2/point) should produce 25 contracts for 20-point SL on 1k budget"
    assert any(
        "MNQ" in note and "CCR-0004" in note for note in decision.notes
    ), "default MNQ point_value should leave a disclosure note"


def test_sizing_rejects_invalid_point_value() -> None:
    candidate = _candidate(entry="20800", stop="20780")
    decision = evaluate_trade_candidate(
        candidate, _budget(), account_equity=Decimal("100000"), point_value=Decimal("0")
    )
    assert decision.status == RiskDecisionStatus.NEEDS_REVIEW
    assert any("point_value" in r for r in decision.rejection_reasons)


def test_position_size_is_integer_decimal_not_ratio() -> None:
    # Verify position_size is Decimal('2') exactly, not Decimal('2.5')
    candidate = _candidate(entry="20800", stop="20780")
    decision = evaluate_trade_candidate(
        candidate, _budget(), account_equity=Decimal("100000"), point_value=Decimal("20")
    )
    assert decision.position_size == Decimal("2")
    # Ensure it's not the pre-fix raw 2.5
    assert decision.position_size != Decimal("2.5")
