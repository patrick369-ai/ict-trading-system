"""Shared chain fixtures for the review_engine unit tests.

The Review Engine consumes ``PostTradeReviewChain`` envelopes assembled
from M1 contract entities. This module builds deterministic chains for
each terminal ``PositionStatus`` (closed-win / closed-loss / closed-be /
cancelled / invalidated) so tests can focus on the engine + repo
behavior without re-deriving the chain wiring per test.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from ict_trader.adapters.llm import LLMResponse
from ict_trader.core.setup import SetupModel
from ict_trader.entry_engine.models import TradeCandidate
from ict_trader.execution_engine.models import (
    ExecutionExitReason,
    ExecutionIntentPhase,
    ExecutionReport,
    ExecutionReportStatus,
    ExecutionSource,
)
from ict_trader.market_structure.models import Direction, EntityRef
from ict_trader.order_engine.models import (
    OrderIntent,
    OrderIntentStatus,
    OrderSide,
    OrderType,
)
from ict_trader.planning.models import (
    MarketNarrative,
    RiskBudget,
    TradingPlan,
)
from ict_trader.review_engine.models import PostTradeReviewChain
from ict_trader.risk_engine.models import RiskDecision, RiskDecisionStatus
from ict_trader.setup_engine.models import SetupDecision, SetupDecisionStatus
from ict_trader.trade_manager.models import (
    PositionState,
    PositionStatus,
    TradeReview,
)

_BASE_TS = datetime(2026, 5, 6, 13, 0, tzinfo=UTC)
_REVIEW_TS = datetime(2026, 5, 6, 16, 30, tzinfo=UTC)


def make_post_trade_chain(
    *,
    outcome: str = "win",
    snapshot_id: UUID | None = None,
    plan_id: UUID | None = None,
    candidate_id: UUID | None = None,
    setup_decision_id: UUID | None = None,
    risk_decision_id: UUID | None = None,
    order_intent_id: UUID | None = None,
    realized_pnl: Decimal | None = None,
    direction: Direction = Direction.BULLISH,
    narrative_bias: Direction | None = None,
    confluence_score: Decimal = Decimal("0.7"),
    narrative_confidence: float = 0.7,
    skeleton_plan_adherence: str = "approved",
    set_invalidated: bool = False,
    closed_at: datetime | None = None,
    sl_fill_price: Decimal | None = None,
    tp_fill_price: Decimal | None = None,
) -> PostTradeReviewChain:
    """Construct a fully-resolved chain for one trade.

    Defaults produce a clean closed-win NQ trade with all 8 checklist
    items satisfied. Callers tweak ``outcome`` to switch the realized
    PnL sign / status, and the rest of the chain stays consistent.
    """
    snapshot = snapshot_id or uuid4()
    plan = plan_id or uuid4()
    setup = setup_decision_id or uuid4()
    candidate = candidate_id or uuid4()
    risk = risk_decision_id or uuid4()
    intent = order_intent_id or uuid4()
    narrative_bias_value = narrative_bias or direction

    entry_price = Decimal("19200.00")
    stop_price = Decimal("19180.00") if direction == Direction.BULLISH else Decimal("19220.00")
    target_prices = (
        [Decimal("19240.00"), Decimal("19260.00")]
        if direction == Direction.BULLISH
        else [Decimal("19160.00"), Decimal("19140.00")]
    )

    plan_entity = TradingPlan(
        id=plan,
        symbol="NQ",
        trading_date=date(2026, 5, 6),
        narrative_id=snapshot,
        allowed_directions=[direction],
        allowed_setups=[SetupModel.UNICORN],
        allowed_sessions=["ny_am"],
        risk_budget=RiskBudget(
            max_risk_pct_per_trade=Decimal("0.5"),
            max_open_positions=2,
            allow_new_positions=True,
        ),
        created_at=_BASE_TS,
    )

    narrative = MarketNarrative(
        id=snapshot,
        snapshot_id=snapshot,
        generated_at=_BASE_TS,
        directional_bias=narrative_bias_value,
        confidence=narrative_confidence,
        reasoning="HTF bias bullish; PDA shifted to internal range",
    )

    setup_evidence_ref = EntityRef(
        kind="setup_evidence",
        id=uuid4(),
        context="test_fixture",
    )
    setup_decision = SetupDecision(
        id=setup,
        snapshot_id=snapshot,
        plan_id=plan,
        setup_model=SetupModel.UNICORN,
        status=SetupDecisionStatus.CONFIRMED,
        direction=direction,
        decided_at=_BASE_TS,
        evidence=[setup_evidence_ref],
    )

    candidate_entity = TradeCandidate(
        id=candidate,
        setup_decision_id=setup,
        plan_id=plan,
        symbol="NQ",
        direction=direction,
        entry_price=entry_price,
        stop_price=stop_price,
        target_prices=target_prices,
        confluence_score=confluence_score,
        created_at=_BASE_TS,
    )

    risk_decision = RiskDecision(
        id=risk,
        candidate_id=candidate,
        status=RiskDecisionStatus.APPROVED,
        decided_at=_BASE_TS,
        account_risk_pct=Decimal("0.4"),
        position_size=Decimal("1"),
        max_loss_amount=Decimal("40"),
    )

    side = OrderSide.BUY if direction == Direction.BULLISH else OrderSide.SELL
    order_intent = OrderIntent(
        id=intent,
        candidate_id=candidate,
        risk_decision_id=risk,
        symbol="NQ",
        side=side,
        order_type=OrderType.LIMIT,
        quantity=Decimal("1"),
        entry_price=entry_price,
        stop_price=stop_price,
        target_prices=target_prices,
        time_in_force="DAY",
        status=OrderIntentStatus.READY,
        created_at=_BASE_TS,
    )

    candle_ref = EntityRef(kind="candle", id=uuid4(), context="market_data")

    if outcome == "win":
        position_status = PositionStatus.CLOSED
        chain_realized = realized_pnl or Decimal("80")
        opened_at = _BASE_TS
        closed = closed_at or (_BASE_TS.replace(hour=14))
        avg_entry = entry_price
        entry_reports = [
            ExecutionReport(
                order_intent_id=intent,
                symbol="NQ",
                side=side,
                status=ExecutionReportStatus.FILLED,
                source=ExecutionSource.PAPER_SIM,
                reported_at=_BASE_TS,
                filled_at=_BASE_TS,
                filled_quantity=Decimal("1"),
                avg_fill_price=avg_entry,
                intent_phase=ExecutionIntentPhase.ENTRY,
            )
        ]
        exit_reports = [
            ExecutionReport(
                order_intent_id=intent,
                symbol="NQ",
                side=side,
                status=ExecutionReportStatus.FILLED,
                source=ExecutionSource.PAPER_SIM,
                reported_at=closed,
                filled_at=closed,
                filled_quantity=Decimal("1"),
                avg_fill_price=tp_fill_price or target_prices[0],
                intent_phase=ExecutionIntentPhase.EXIT,
                exit_reason=ExecutionExitReason.TP1_HIT,
                triggered_by=candle_ref,
            )
        ]
    elif outcome == "loss":
        position_status = PositionStatus.CLOSED
        chain_realized = realized_pnl or Decimal("-40")
        opened_at = _BASE_TS
        closed = closed_at or _BASE_TS.replace(hour=14)
        avg_entry = entry_price
        entry_reports = [
            ExecutionReport(
                order_intent_id=intent,
                symbol="NQ",
                side=side,
                status=ExecutionReportStatus.FILLED,
                source=ExecutionSource.PAPER_SIM,
                reported_at=_BASE_TS,
                filled_at=_BASE_TS,
                filled_quantity=Decimal("1"),
                avg_fill_price=avg_entry,
                intent_phase=ExecutionIntentPhase.ENTRY,
            )
        ]
        exit_reports = [
            ExecutionReport(
                order_intent_id=intent,
                symbol="NQ",
                side=side,
                status=ExecutionReportStatus.FILLED,
                source=ExecutionSource.PAPER_SIM,
                reported_at=closed,
                filled_at=closed,
                filled_quantity=Decimal("1"),
                avg_fill_price=sl_fill_price or stop_price,
                intent_phase=ExecutionIntentPhase.EXIT,
                exit_reason=ExecutionExitReason.SL_HIT,
                triggered_by=candle_ref,
            )
        ]
    elif outcome == "breakeven":
        position_status = PositionStatus.CLOSED
        chain_realized = Decimal("0")
        opened_at = _BASE_TS
        closed = closed_at or _BASE_TS.replace(hour=14)
        avg_entry = entry_price
        entry_reports = [
            ExecutionReport(
                order_intent_id=intent,
                symbol="NQ",
                side=side,
                status=ExecutionReportStatus.FILLED,
                source=ExecutionSource.PAPER_SIM,
                reported_at=_BASE_TS,
                filled_at=_BASE_TS,
                filled_quantity=Decimal("1"),
                avg_fill_price=avg_entry,
                intent_phase=ExecutionIntentPhase.ENTRY,
            )
        ]
        exit_reports = [
            ExecutionReport(
                order_intent_id=intent,
                symbol="NQ",
                side=side,
                status=ExecutionReportStatus.FILLED,
                source=ExecutionSource.PAPER_SIM,
                reported_at=closed,
                filled_at=closed,
                filled_quantity=Decimal("1"),
                avg_fill_price=entry_price,
                intent_phase=ExecutionIntentPhase.EXIT,
                exit_reason=ExecutionExitReason.EOD_FORCE_CLOSE,
                triggered_by=candle_ref,
            )
        ]
    elif outcome == "cancelled":
        position_status = PositionStatus.CANCELLED
        chain_realized = Decimal("0")
        opened_at = None
        closed = None
        avg_entry = None
        entry_reports = [
            ExecutionReport(
                order_intent_id=intent,
                symbol="NQ",
                side=side,
                status=ExecutionReportStatus.CANCELLED,
                source=ExecutionSource.PAPER_SIM,
                reported_at=_BASE_TS,
                filled_at=None,
                filled_quantity=None,
                avg_fill_price=None,
                intent_phase=ExecutionIntentPhase.ENTRY,
            )
        ]
        exit_reports = []
    elif outcome == "invalidated":
        position_status = PositionStatus.INVALIDATED
        chain_realized = Decimal("0")
        opened_at = None
        closed = None
        avg_entry = None
        entry_reports = [
            ExecutionReport(
                order_intent_id=intent,
                symbol="NQ",
                side=side,
                status=ExecutionReportStatus.REJECTED,
                source=ExecutionSource.PAPER_SIM,
                reported_at=_BASE_TS,
                filled_at=None,
                filled_quantity=None,
                avg_fill_price=None,
                intent_phase=ExecutionIntentPhase.ENTRY,
                rejection_reasons=["risk_rejected"],
            )
        ]
        exit_reports = []
    else:
        raise ValueError(f"unknown outcome fixture: {outcome!r}")

    if set_invalidated and position_status != PositionStatus.INVALIDATED:
        position_status = PositionStatus.OPEN
        opened_at = _BASE_TS
        closed = None
        avg_entry = entry_price

    position_state = PositionState(
        order_intent_id=intent,
        symbol="NQ",
        status=position_status,
        opened_at=opened_at,
        closed_at=closed,
        avg_entry_price=avg_entry,
        realized_pnl=chain_realized,
    )

    skeleton = TradeReview(
        position_state_id=position_state.id,
        plan_id=plan,
        setup_decision_id=setup,
        candidate_id=candidate,
        risk_decision_id=risk,
        order_intent_id=intent,
        reviewed_at=_REVIEW_TS,
        plan_adherence=skeleton_plan_adherence,
    )

    return PostTradeReviewChain(
        position_state=position_state,
        trade_review_skeleton=skeleton,
        trading_plan=plan_entity,
        market_narrative=narrative,
        setup_decision=setup_decision,
        trade_candidate=candidate_entity,
        risk_decision=risk_decision,
        order_intent=order_intent,
        entry_execution_reports=entry_reports,
        exit_execution_reports=exit_reports,
        realized_pnl=chain_realized,
        actual_duration_bars=12,
        daily_bias_snapshot={"directional_bias": narrative_bias_value.value},
    )


class FakeLLMClient:
    """Minimal stand-in for ``LLMClient`` used by review_engine tests."""

    def __init__(
        self,
        *,
        text: str | None = None,
        responses: list[LLMResponse] | None = None,
        raise_exc: Exception | None = None,
    ) -> None:
        if responses is not None:
            self._responses = list(responses)
        elif text is not None:
            self._responses = [
                LLMResponse(
                    text=text,
                    model="claude-sonnet-4-6",
                    provider="anthropic_primary",
                    prompt_cache_hit=False,
                )
            ]
        else:
            self._responses = []
        self._raise_exc = raise_exc
        self.calls: list[dict[str, object]] = []

    async def complete(
        self,
        *,
        system: str,
        user: str,
        model_tier: str,
        prompt_cache: bool = True,
    ) -> LLMResponse:
        self.calls.append(
            {
                "system": system,
                "user": user,
                "model_tier": model_tier,
                "prompt_cache": prompt_cache,
            }
        )
        if self._raise_exc is not None:
            raise self._raise_exc
        if not self._responses:
            return LLMResponse(
                text="{}",
                model="claude-sonnet-4-6",
                provider="anthropic_primary",
            )
        return self._responses.pop(0)


__all__ = ["FakeLLMClient", "make_post_trade_chain"]
