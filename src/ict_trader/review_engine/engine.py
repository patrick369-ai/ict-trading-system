"""``ReviewEngine`` v1 — post-trade + daily LLM-backed review.

Per ``docs/m2/review_engine_spec.md`` §1 / §2 / §4 / §5 — implements:

- ``run_post_trade_review(trade_id)`` — async; consumes a closed-trade
  chain (``PositionState`` + skeleton + plan + narrative + setup +
  candidate + risk + order intent + entry/exit ``ExecutionReport`` list),
  computes ``PostTradeMetrics`` (steps 1-3 of POST_TRADE_REVIEW_SOP) by
  pure code, calls the LLM for step 4 reflection, persists the resulting
  ``PostTradeReviewReport`` via ``TradeJournalRepo`` and returns it.
- ``run_daily_review(target_date)`` — async; aggregates the day's
  ``PostTradeReviewReport`` rows, computes ``DailyMetrics`` (steps 1-4 +
  step 6 of DAILY_REVIEW_SOP), calls the LLM for step 5 pattern
  discovery, persists ``DailyReviewReport`` and returns it.

Failure semantics (spec §1.1.8):

- Chain inputs missing → ``ReviewInputMissingError``; not persisted.
- ``PositionState.status`` non-terminal → ``ReviewInputStateError``.
- LLM provider chain exhausted / parse error → fail-soft: report still
  persists with empty reflection lists + ``warnings`` populated.
- PG write failure (non-idempotency) → ``ReviewPersistError``.

Phase 11+ ``BiasFeedbackProvider`` is **not** in scope for this engine
implementation (per INN-179 issue scope: "不实施 Phase 11+ feedback loop").
The journal repo's ``fetch_post_trade_reviews_by_date`` query is the
only public surface that future feedback work needs.
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from datetime import UTC, datetime
from datetime import date as date_type
from decimal import Decimal
from pathlib import Path
from typing import Protocol
from uuid import UUID, uuid4

from pydantic import ValidationError

from ..adapters.llm import LLMClient, LLMClientError, LLMResponse
from ..bias_engine.daily import BiasDirection
from ..execution_engine.models import (
    ExecutionExitReason,
    ExecutionIntentPhase,
    ExecutionReportStatus,
)
from ..market_structure.models import Direction
from ..trade_manager.models import PositionStatus
from .exceptions import ReviewInputMissingError, ReviewInputStateError
from .journal import TradeJournalRepo
from .models import (
    LESSON_LABEL_TAXONOMY_VERSION,
    BiasAccuracy,
    BiasAlignmentExPost,
    ChecklistOutcome,
    DailyLLMObservations,
    DailyMetrics,
    DailyReviewChain,
    DailyReviewReport,
    PostTradeLLMReflection,
    PostTradeMetrics,
    PostTradeReviewChain,
    PostTradeReviewReport,
    TradeOutcome,
    WeeklyTrackingDelta,
)

logger = logging.getLogger(__name__)


_DEFAULT_TICK_SIZE = Decimal("0.25")
"""NQ tick size; multi-instrument routing is out of scope (spec §1.2.3)."""

_DEFAULT_POINT_VALUE = Decimal("2")
"""MNQ point value mirroring ``trade_manager/lifecycle.py`` constant.

Used purely as a fallback when the caller has not supplied
``risk_decision.max_loss_amount`` and the chain has no other anchor for
sizing. The ``actual_rr`` formula prefers ``max_loss_amount`` when
present so this constant only kicks in for legacy fixtures.
"""

_CHECKLIST_TOTAL_ITEMS = 8


# ---------------------------------------------------------------------------
# Chain provider Protocol
# ---------------------------------------------------------------------------


class ReviewChainProvider(Protocol):
    """Adapter the engine uses to fetch the entity chain for a given trade.

    The Protocol exists so the engine can stay decoupled from the
    upstream repos (TradingPlanRepo / SetupDecisionRepo / etc.) which
    are owned by other contexts. INN-179 ships a thin in-memory test
    implementation; the production wiring belongs to a future
    follow-up issue (R1.5 / R2 in the spec's INN-EXEC plan).
    """

    async def fetch_post_trade_chain(
        self, trade_id: UUID
    ) -> PostTradeReviewChain | None: ...

    async def fetch_daily_review_chain(
        self, target_date: date_type
    ) -> DailyReviewChain | None: ...


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------


class ReviewEngine:
    """LLM-backed Review Engine v1 (post-trade + daily)."""

    engine_version: str = "v1"

    def __init__(
        self,
        *,
        llm_client: LLMClient,
        journal_repo: TradeJournalRepo,
        chain_provider: ReviewChainProvider,
        prompts_path: Path | str | None = None,
        post_trade_model_tier: str = "post_trade_review",
        daily_model_tier: str = "daily_review",
        prompt_cache: bool = True,
    ) -> None:
        self._llm = llm_client
        self._journal = journal_repo
        self._chains = chain_provider
        self._prompts_path = (
            Path(prompts_path) if prompts_path else _default_prompts_path()
        )
        self._post_trade_model_tier = post_trade_model_tier
        self._daily_model_tier = daily_model_tier
        self._prompt_cache = prompt_cache
        self._template_cache: dict[str, str] = {}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def run_post_trade_review(
        self,
        trade_id: UUID,
        *,
        correlation_id: UUID | None = None,
        dry_run: bool = False,
    ) -> PostTradeReviewReport:
        """Run one post-trade review for a closed/cancelled/invalidated trade.

        Returns the existing ``PostTradeReviewReport`` if one was already
        persisted for ``trade_id`` (idempotency path; spec §1.1.7).
        Otherwise computes metrics + calls the LLM + persists + returns.
        """
        existing = await self._journal.fetch_post_trade_review(trade_id)
        if existing is not None:
            logger.info(
                "post_trade_review idempotent skip", extra={"trade_id": str(trade_id)}
            )
            return existing

        chain = await self._chains.fetch_post_trade_chain(trade_id)
        if chain is None:
            raise ReviewInputMissingError(
                f"chain entities for trade_id={trade_id} not resolvable"
            )
        if chain.position_state.status not in {
            PositionStatus.CLOSED,
            PositionStatus.CANCELLED,
            PositionStatus.INVALIDATED,
        }:
            raise ReviewInputStateError(
                f"PositionState.status={chain.position_state.status.value} not in "
                "{closed, cancelled, invalidated}"
            )

        metrics = self._compute_post_trade_metrics(chain)
        warnings: list[str] = []
        reflection = PostTradeLLMReflection()
        llm_provider: str | None = None
        cache_hit = False
        # Skip LLM for cancelled / invalidated — there is nothing to reflect.
        if metrics.outcome not in {TradeOutcome.CANCELLED, TradeOutcome.INVALIDATED}:
            reflection, llm_provider, cache_hit, llm_warnings = (
                await self._call_post_trade_llm(metrics, chain)
            )
            warnings.extend(llm_warnings)

        review_date = _resolve_review_date(chain)
        report = PostTradeReviewReport(
            trade_review_id=chain.trade_review_skeleton.id,
            position_state_id=chain.position_state.id,
            trade_id=trade_id,
            plan_id=chain.trading_plan.id,
            setup_decision_id=chain.setup_decision.id,
            candidate_id=chain.trade_candidate.id,
            risk_decision_id=chain.risk_decision.id,
            order_intent_id=chain.order_intent.id,
            symbol=chain.position_state.symbol,
            review_date=review_date,
            reviewed_at=datetime.now(UTC),
            correlation_id=correlation_id or uuid4(),
            outcome=metrics.outcome,
            realized_pnl=metrics.realized_pnl,
            actual_rr=metrics.actual_rr,
            planned_rr=metrics.planned_rr,
            rr_delta=metrics.rr_delta,
            setup_quality_score=metrics.setup_quality_score,
            bias_alignment_ex_post=metrics.bias_alignment_ex_post,
            checklist_outcome=metrics.checklist_outcome,
            checklist_passed_items=metrics.checklist_passed_items,
            checklist_failed_items=list(metrics.checklist_failed_items),
            entry_deviation_ticks=metrics.entry_deviation_ticks,
            sl_deviation_ticks=metrics.sl_deviation_ticks,
            tp_deviation_ticks=metrics.tp_deviation_ticks,
            htf_narrative_match=metrics.htf_narrative_match,
            reflection_highlights=list(reflection.reflection_highlights),
            reflection_errors=list(reflection.reflection_errors),
            reflection_improvements=list(reflection.reflection_improvements),
            lesson_labels=list(reflection.lesson_labels),
            harness_label=reflection.harness_label,
            llm_provider=llm_provider,
            llm_model_tier=self._post_trade_model_tier,
            llm_response_cache_hit=cache_hit,
            warnings=warnings,
        )

        if not dry_run:
            await self._journal.append_post_trade_review(report)

        return report

    async def run_daily_review(
        self,
        target_date: date_type,
        *,
        correlation_id: UUID | None = None,
        dry_run: bool = False,
    ) -> DailyReviewReport:
        """Run one daily review for an ET trading day."""
        existing = await self._journal.fetch_daily_review(target_date)
        if existing is not None:
            logger.info(
                "daily_review idempotent skip",
                extra={"target_date": target_date.isoformat()},
            )
            return existing

        chain = await self._chains.fetch_daily_review_chain(target_date)
        if chain is None:
            raise ReviewInputMissingError(
                f"daily review chain for date={target_date} not resolvable"
            )

        metrics = self._compute_daily_metrics(chain)
        warnings: list[str] = []
        observations = DailyLLMObservations()
        llm_provider: str | None = None
        cache_hit = False
        if metrics.trade_count > 0:
            observations, llm_provider, cache_hit, llm_warnings = (
                await self._call_daily_llm(metrics, chain)
            )
            warnings.extend(llm_warnings)
        # 0-trade day: still allow caller to capture next_day_focus by
        # invoking the LLM with the empty post_trade list. Done above
        # would just cost tokens; keep the no-LLM path for now.

        if metrics.pnl_reconciliation_drift is not None:
            warnings.append(
                f"pnl_drift:{metrics.daily_pnl}_vs_"
                f"{chain.daily_pnl_state_realized}"
            )

        report = DailyReviewReport(
            target_date=target_date,
            reviewed_at=datetime.now(UTC),
            correlation_id=correlation_id or uuid4(),
            trade_count=metrics.trade_count,
            win_count=metrics.win_count,
            loss_count=metrics.loss_count,
            breakeven_count=metrics.breakeven_count,
            invalidated_count=metrics.invalidated_count,
            cancelled_count=metrics.cancelled_count,
            win_rate=metrics.win_rate,
            daily_pnl=metrics.daily_pnl,
            daily_bias_accuracy=metrics.bias_accuracy,
            bias_direction_planned=metrics.bias_direction_planned,
            bias_direction_realized=metrics.bias_direction_realized,
            primary_dol_hit=metrics.primary_dol_hit,
            dol_targets_achievement=dict(metrics.dol_targets_achievement),
            matched_daily_profile=metrics.matched_daily_profile,
            matched_weekday_behavior=metrics.matched_weekday_behavior,
            session_pnl_breakdown=dict(metrics.session_pnl_breakdown),
            entry_model_breakdown=dict(metrics.entry_model_breakdown),
            pnl_reconciliation_drift=metrics.pnl_reconciliation_drift,
            matched_expected_profile=observations.matched_expected_profile,
            repeated_error_scenarios=list(observations.repeated_error_scenarios),
            next_day_focus=observations.next_day_focus,
            key_observations=list(observations.key_observations),
            aggregated_lesson_labels=(
                list(observations.aggregated_lesson_labels)
                if observations.aggregated_lesson_labels
                else list(metrics.aggregated_lesson_labels)
            ),
            llm_provider=llm_provider,
            llm_model_tier=self._daily_model_tier,
            llm_response_cache_hit=cache_hit,
            warnings=warnings,
            weekly_tracking_delta=WeeklyTrackingDelta(
                date=target_date,
                weekday=target_date.weekday(),
                daily_pnl=metrics.daily_pnl,
                trade_count=metrics.trade_count,
                win_count=metrics.win_count,
                bias_correct=_bias_accuracy_to_bool(metrics.bias_accuracy),
                primary_dol_hit=metrics.primary_dol_hit,
                matched_daily_profile=metrics.matched_daily_profile,
                top_lesson_label=metrics.top_lesson_label,
            ),
        )

        if not dry_run:
            await self._journal.append_daily_review(report)

        return report

    # ------------------------------------------------------------------
    # Pure metric computation
    # ------------------------------------------------------------------

    def _compute_post_trade_metrics(
        self, chain: PostTradeReviewChain
    ) -> PostTradeMetrics:
        outcome = _resolve_outcome(chain)
        realized_pnl = _resolve_realized_pnl(chain, outcome)

        if outcome == TradeOutcome.CANCELLED:
            return PostTradeMetrics(
                checklist_outcome=ChecklistOutcome.NOT_APPLICABLE,
                checklist_passed_items=0,
                checklist_failed_items=[],
                bias_alignment_ex_post=BiasAlignmentExPost.N_A,
                htf_narrative_match=None,
                outcome=outcome,
                realized_pnl=realized_pnl,
                setup_quality_score=None,
            )
        if outcome == TradeOutcome.INVALIDATED:
            return PostTradeMetrics(
                checklist_outcome=ChecklistOutcome.NOT_APPLICABLE,
                checklist_passed_items=0,
                checklist_failed_items=[],
                bias_alignment_ex_post=BiasAlignmentExPost.N_A,
                htf_narrative_match=None,
                outcome=outcome,
                realized_pnl=realized_pnl,
                setup_quality_score=None,
            )

        checklist_passed, checklist_failed = _evaluate_checklist(chain)
        checklist_outcome = _checklist_outcome_for(checklist_passed)

        bias_alignment, htf_match = _evaluate_bias_alignment(chain, outcome)

        risk_amount = _compute_risk_amount(chain)
        actual_rr = _safe_div(realized_pnl, risk_amount) if risk_amount else None
        planned_rr = _compute_planned_rr(chain)
        rr_delta = (
            actual_rr - planned_rr
            if actual_rr is not None and planned_rr is not None
            else None
        )

        direction_sign = _direction_sign(chain)
        entry_deviation = _entry_deviation_ticks(chain, direction_sign)
        sl_deviation = (
            _sl_deviation_ticks(chain, direction_sign)
            if outcome == TradeOutcome.LOSS
            else None
        )
        tp_deviation = (
            _tp_deviation_ticks(chain, direction_sign)
            if outcome == TradeOutcome.WIN
            else None
        )

        quality_score = _compute_setup_quality_score(
            checklist_passed=checklist_passed,
            bias_alignment=bias_alignment,
            chain=chain,
            actual_rr=actual_rr,
            planned_rr=planned_rr,
        )

        return PostTradeMetrics(
            checklist_outcome=checklist_outcome,
            checklist_passed_items=checklist_passed,
            checklist_failed_items=list(checklist_failed),
            entry_deviation_ticks=entry_deviation,
            actual_rr=actual_rr,
            planned_rr=planned_rr,
            rr_delta=rr_delta,
            sl_deviation_ticks=sl_deviation,
            tp_deviation_ticks=tp_deviation,
            bias_alignment_ex_post=bias_alignment,
            htf_narrative_match=htf_match,
            outcome=outcome,
            realized_pnl=realized_pnl,
            setup_quality_score=quality_score,
        )

    def _compute_daily_metrics(self, chain: DailyReviewChain) -> DailyMetrics:
        trades = chain.post_trade_reviews
        win_count = sum(1 for r in trades if r.outcome == TradeOutcome.WIN)
        loss_count = sum(1 for r in trades if r.outcome == TradeOutcome.LOSS)
        breakeven_count = sum(
            1 for r in trades if r.outcome == TradeOutcome.BREAKEVEN
        )
        invalidated_count = sum(
            1 for r in trades if r.outcome == TradeOutcome.INVALIDATED
        )
        cancelled_count = sum(
            1 for r in trades if r.outcome == TradeOutcome.CANCELLED
        )
        trade_count = len(trades)
        daily_pnl = sum((r.realized_pnl for r in trades), Decimal("0"))
        win_rate: Decimal | None = None
        if win_count + loss_count > 0:
            win_rate = (
                Decimal(win_count) / Decimal(win_count + loss_count)
            ).quantize(Decimal("0.0001"))

        # entry-model breakdown: setup_decision_id is opaque to us at this
        # layer (each setup carries its model in setup_decision.setup_model
        # but the report doesn't surface it directly). The chain caller
        # already has access to the SetupDecision so this projection
        # remains best-effort: we surface per-outcome PnL bucketed by
        # ``checklist_outcome`` instead, which is recoverable from the
        # report itself and avoids reaching back into the SetupDecision.
        entry_model_breakdown: dict[str, dict[str, Decimal]] = {}
        for report in trades:
            bucket = entry_model_breakdown.setdefault(
                report.checklist_outcome.value,
                {"count": Decimal("0"), "pnl": Decimal("0")},
            )
            bucket["count"] = bucket["count"] + Decimal("1")
            bucket["pnl"] = bucket["pnl"] + report.realized_pnl

        # bias accuracy
        bias_accuracy = _resolve_daily_bias_accuracy(
            chain.daily_bias_direction,
            chain.realized_bias_direction,
            trade_count=trade_count,
        )

        # aggregated lesson labels (top frequency from per-trade lesson_labels)
        label_counter: Counter[str] = Counter()
        for report in trades:
            for label in report.lesson_labels:
                label_counter[label] += 1
        aggregated = [label for label, _ in label_counter.most_common(5)]
        top_label = aggregated[0] if aggregated else None

        # pnl reconciliation drift
        drift: Decimal | None = None
        if chain.daily_pnl_state_realized is not None:
            delta = daily_pnl - chain.daily_pnl_state_realized
            drift = delta if delta != Decimal("0") else None

        return DailyMetrics(
            target_date=chain.target_date,
            weekday=chain.target_date.weekday(),
            trade_count=trade_count,
            win_count=win_count,
            loss_count=loss_count,
            breakeven_count=breakeven_count,
            invalidated_count=invalidated_count,
            cancelled_count=cancelled_count,
            win_rate=win_rate,
            daily_pnl=daily_pnl,
            entry_model_breakdown=entry_model_breakdown,
            dol_targets_achievement=dict(chain.dol_targets_achievement),
            primary_dol_hit=chain.primary_dol_hit,
            bias_accuracy=bias_accuracy,
            bias_direction_planned=chain.daily_bias_direction,
            bias_direction_realized=chain.realized_bias_direction,
            session_pnl_breakdown=dict(chain.session_pnl_breakdown),
            matched_daily_profile=chain.matched_daily_profile,
            matched_weekday_behavior=chain.matched_weekday_behavior,
            aggregated_lesson_labels=aggregated,
            top_lesson_label=top_label,
            pnl_reconciliation_drift=drift,
        )

    # ------------------------------------------------------------------
    # Prompt rendering + LLM dispatch
    # ------------------------------------------------------------------

    def _render_review_prompt(
        self,
        *,
        sop_step: str,
        payload: dict[str, object],
    ) -> tuple[str, str]:
        if sop_step not in {"post_trade_step4", "daily_step5"}:
            raise ValueError(
                f"sop_step must be 'post_trade_step4' or 'daily_step5'; got "
                f"{sop_step!r}"
            )
        template = self._load_template(sop_step)
        body = json.dumps(payload, default=str, indent=2, sort_keys=True)
        if sop_step == "post_trade_step4":
            heading = "## 本次 trade chain (JSON)"
        else:
            heading = "## 当日 metrics + post_trade_reviews (JSON)"
        user_block = (
            f"{heading}\n\n```json\n{body}\n```\n\n"
            "仅返回 JSON 对象匹配 schema。"
        )
        return template, user_block

    def _load_template(self, sop_step: str) -> str:
        cached = self._template_cache.get(sop_step)
        if cached is not None:
            return cached
        filename = (
            "post_trade_review_v0.md"
            if sop_step == "post_trade_step4"
            else "daily_review_v0.md"
        )
        text = (self._prompts_path / filename).read_text(encoding="utf-8")
        self._template_cache[sop_step] = text
        return text

    async def _call_post_trade_llm(
        self,
        metrics: PostTradeMetrics,
        chain: PostTradeReviewChain,
    ) -> tuple[PostTradeLLMReflection, str | None, bool, list[str]]:
        payload = _build_post_trade_payload(metrics, chain)
        system, user = self._render_review_prompt(
            sop_step="post_trade_step4", payload=payload
        )
        try:
            response = await self._llm.complete(
                system=system,
                user=user,
                model_tier=self._post_trade_model_tier,
                prompt_cache=self._prompt_cache,
            )
        except LLMClientError as exc:
            logger.warning("post_trade_review LLM chain exhausted: %s", exc)
            return (
                PostTradeLLMReflection(),
                None,
                False,
                [f"llm_chain_exhausted: {exc!s}"],
            )

        reflection, parse_warnings = _parse_post_trade_response(response)
        return (
            reflection,
            response.provider,
            bool(response.prompt_cache_hit),
            parse_warnings,
        )

    async def _call_daily_llm(
        self,
        metrics: DailyMetrics,
        chain: DailyReviewChain,
    ) -> tuple[DailyLLMObservations, str | None, bool, list[str]]:
        payload = _build_daily_payload(metrics, chain)
        system, user = self._render_review_prompt(
            sop_step="daily_step5", payload=payload
        )
        try:
            response = await self._llm.complete(
                system=system,
                user=user,
                model_tier=self._daily_model_tier,
                prompt_cache=self._prompt_cache,
            )
        except LLMClientError as exc:
            logger.warning("daily_review LLM chain exhausted: %s", exc)
            return (
                DailyLLMObservations(),
                None,
                False,
                [f"llm_chain_exhausted: {exc!s}"],
            )

        observations, parse_warnings = _parse_daily_response(response)
        return (
            observations,
            response.provider,
            bool(response.prompt_cache_hit),
            parse_warnings,
        )


# ---------------------------------------------------------------------------
# Pure helpers — outcome / pnl / checklist / alignment / RR
# ---------------------------------------------------------------------------


def _resolve_outcome(chain: PostTradeReviewChain) -> TradeOutcome:
    status = chain.position_state.status
    if status == PositionStatus.CANCELLED:
        return TradeOutcome.CANCELLED
    if status == PositionStatus.INVALIDATED:
        return TradeOutcome.INVALIDATED
    pnl = chain.realized_pnl
    if pnl > Decimal("0"):
        return TradeOutcome.WIN
    if pnl < Decimal("0"):
        return TradeOutcome.LOSS
    return TradeOutcome.BREAKEVEN


def _resolve_realized_pnl(
    chain: PostTradeReviewChain,
    outcome: TradeOutcome,
) -> Decimal:
    if outcome in {TradeOutcome.CANCELLED, TradeOutcome.INVALIDATED}:
        return Decimal("0")
    return chain.realized_pnl


def _evaluate_checklist(
    chain: PostTradeReviewChain,
) -> tuple[int, list[str]]:
    """Approximate the A+ 8-point checklist from chain entities.

    The checklist is the SOP-locked sequence of pre-trade gates; here we
    infer per-item pass/fail from the structural data the engine already
    has access to. Each item maps to a single boolean derived from the
    chain — no LLM, no implicit defaults.
    """
    skeleton = chain.trade_review_skeleton
    candidate = chain.trade_candidate
    setup_decision = chain.setup_decision
    plan = chain.trading_plan
    narrative = chain.market_narrative
    risk_decision = chain.risk_decision

    failed: list[str] = []
    passed = 0

    # 1. plan exists with non-empty allowed_directions / allowed_setups.
    if plan.allowed_directions and plan.allowed_setups:
        passed += 1
    else:
        failed.append("plan_directions_or_setups_missing")

    # 2. setup_decision was confirmed.
    if setup_decision.status.value == "confirmed":
        passed += 1
    else:
        failed.append("setup_not_confirmed")

    # 3. setup_decision direction is in plan.allowed_directions.
    if (
        setup_decision.direction is not None
        and setup_decision.direction in plan.allowed_directions
    ):
        passed += 1
    else:
        failed.append("setup_direction_outside_plan")

    # 4. candidate confluence_score >= 0.5 (or absent → fail).
    if (
        candidate.confluence_score is not None
        and candidate.confluence_score >= Decimal("0.5")
    ):
        passed += 1
    else:
        failed.append("confluence_score_below_threshold")

    # 5. risk_decision approved.
    if risk_decision.status.value == "approved":
        passed += 1
    else:
        failed.append("risk_not_approved")

    # 6. narrative confidence >= 0.5.
    if narrative.confidence >= 0.5:
        passed += 1
    else:
        failed.append("narrative_confidence_below_0_5")

    # 7. candidate direction matches narrative.directional_bias (excluding
    #    NEUTRAL — counter-trend executions surface in lesson_labels).
    if (
        narrative.directional_bias != Direction.NEUTRAL
        and candidate.direction == narrative.directional_bias
    ):
        passed += 1
    else:
        failed.append("candidate_counter_to_narrative")

    # 8. plan_adherence skeleton hint (paper-run runner sets to "approved"
    #    when the trade went all the way through SL/TP without manual
    #    intervention; v0 default "pending_review" fails).
    if skeleton.plan_adherence not in {"pending_review", "skipped"}:
        passed += 1
    else:
        failed.append("plan_adherence_pending")

    return passed, failed


def _checklist_outcome_for(passed: int) -> ChecklistOutcome:
    if passed == _CHECKLIST_TOTAL_ITEMS:
        return ChecklistOutcome.ALL_PASS
    if _CHECKLIST_TOTAL_ITEMS - passed >= 4:
        return ChecklistOutcome.BYPASSED
    return ChecklistOutcome.PARTIAL


def _evaluate_bias_alignment(
    chain: PostTradeReviewChain, outcome: TradeOutcome
) -> tuple[BiasAlignmentExPost, bool | None]:
    if outcome in {TradeOutcome.CANCELLED, TradeOutcome.INVALIDATED}:
        return BiasAlignmentExPost.N_A, None

    narrative_dir = chain.market_narrative.directional_bias
    candidate_dir = chain.trade_candidate.direction
    if narrative_dir == Direction.NEUTRAL:
        return BiasAlignmentExPost.PARTIALLY_ALIGNED, None
    if narrative_dir == candidate_dir:
        if outcome == TradeOutcome.WIN:
            return BiasAlignmentExPost.ALIGNED, True
        if outcome == TradeOutcome.LOSS:
            return BiasAlignmentExPost.PARTIALLY_ALIGNED, False
        return BiasAlignmentExPost.PARTIALLY_ALIGNED, None
    if outcome == TradeOutcome.WIN:
        return BiasAlignmentExPost.MISALIGNED, False
    return BiasAlignmentExPost.MISALIGNED, False


def _compute_risk_amount(chain: PostTradeReviewChain) -> Decimal | None:
    risk = chain.risk_decision.max_loss_amount
    if risk is not None and risk > Decimal("0"):
        return risk
    intent = chain.order_intent
    diff = abs(intent.entry_price - intent.stop_price)
    if diff <= Decimal("0") or intent.quantity <= Decimal("0"):
        return None
    return diff * intent.quantity * _DEFAULT_POINT_VALUE


def _compute_planned_rr(chain: PostTradeReviewChain) -> Decimal | None:
    intent = chain.order_intent
    if not intent.target_prices:
        return None
    farthest_target = (
        max(intent.target_prices)
        if intent.side.value == "buy"
        else min(intent.target_prices)
    )
    risk = abs(intent.entry_price - intent.stop_price)
    if risk <= Decimal("0"):
        return None
    direction_sign = Decimal("1") if intent.side.value == "buy" else Decimal("-1")
    return ((farthest_target - intent.entry_price) / risk) * direction_sign


def _direction_sign(chain: PostTradeReviewChain) -> Decimal:
    return (
        Decimal("1") if chain.order_intent.side.value == "buy" else Decimal("-1")
    )


def _entry_deviation_ticks(
    chain: PostTradeReviewChain, direction_sign: Decimal
) -> int | None:
    fills = [
        report
        for report in chain.entry_execution_reports
        if report.intent_phase == ExecutionIntentPhase.ENTRY
        and report.status
        in {ExecutionReportStatus.FILLED, ExecutionReportStatus.PARTIALLY_FILLED}
        and report.avg_fill_price is not None
    ]
    if not fills:
        return None
    avg = sum(
        (report.avg_fill_price for report in fills if report.avg_fill_price),
        Decimal("0"),
    ) / Decimal(len(fills))
    diff = (avg - chain.trade_candidate.entry_price) * direction_sign
    return int((diff / _DEFAULT_TICK_SIZE).to_integral_value())


def _sl_deviation_ticks(
    chain: PostTradeReviewChain, direction_sign: Decimal
) -> int | None:
    sl_fills = [
        report
        for report in chain.exit_execution_reports
        if report.exit_reason == ExecutionExitReason.SL_HIT
        and report.avg_fill_price is not None
    ]
    if not sl_fills:
        return None
    diff = (
        sl_fills[0].avg_fill_price - chain.order_intent.stop_price  # type: ignore[operator]
    ) * direction_sign
    return int((diff / _DEFAULT_TICK_SIZE).to_integral_value())


def _tp_deviation_ticks(
    chain: PostTradeReviewChain, direction_sign: Decimal
) -> int | None:
    tp_fills = [
        report
        for report in chain.exit_execution_reports
        if report.exit_reason in {ExecutionExitReason.TP1_HIT, ExecutionExitReason.TP2_HIT}
        and report.avg_fill_price is not None
    ]
    if not tp_fills:
        return None
    planned_tp = chain.order_intent.target_prices[0]
    diff = (
        tp_fills[0].avg_fill_price - planned_tp  # type: ignore[operator]
    ) * direction_sign
    return int((diff / _DEFAULT_TICK_SIZE).to_integral_value())


def _compute_setup_quality_score(
    *,
    checklist_passed: int,
    bias_alignment: BiasAlignmentExPost,
    chain: PostTradeReviewChain,
    actual_rr: Decimal | None,
    planned_rr: Decimal | None,
) -> Decimal | None:
    """Spec §4.5 weighted setup_quality_score.

    Components are best-effort projections of the structural data
    available in the chain — htf_authority and killzone are not
    explicitly carried by the M1 contract entities, so they fall back
    to neutral 0.5 (a "we don't know" mid-point that does not bias the
    overall score in either direction).
    """
    htf_authority = Decimal("0.5")  # neutral fallback, see docstring
    bias_score = {
        BiasAlignmentExPost.ALIGNED: Decimal("1"),
        BiasAlignmentExPost.PARTIALLY_ALIGNED: Decimal("0.5"),
        BiasAlignmentExPost.MISALIGNED: Decimal("0"),
        BiasAlignmentExPost.N_A: Decimal("0.5"),
    }[bias_alignment]
    checklist_score = Decimal(checklist_passed) / Decimal(_CHECKLIST_TOTAL_ITEMS)
    killzone_in = Decimal("0.5")  # neutral fallback
    confluence = (
        chain.trade_candidate.confluence_score
        if chain.trade_candidate.confluence_score is not None
        else Decimal("0")
    )

    # dol_distance_score: uses the actual_rr / planned_rr ratio as a
    # reasonable stand-in for "how close did the trade come to its
    # planned DOL". 1.0 = on target, 0.0 = farthest miss.
    dol_distance: Decimal
    if actual_rr is not None and planned_rr is not None and planned_rr != Decimal("0"):
        dol_distance = max(
            Decimal("0"),
            min(
                Decimal("1"),
                Decimal("1") - abs(actual_rr - planned_rr) / Decimal("2"),
            ),
        )
    else:
        dol_distance = Decimal("0.5")

    weights = (
        Decimal("0.25"),
        Decimal("0.20"),
        Decimal("0.15"),
        Decimal("0.10"),
        Decimal("0.15"),
        Decimal("0.15"),
    )
    components = (
        htf_authority,
        bias_score,
        checklist_score,
        killzone_in,
        dol_distance,
        confluence,
    )
    score = sum(
        (w * c for w, c in zip(weights, components, strict=True)),
        Decimal("0"),
    ).quantize(Decimal("0.0001"))
    return max(Decimal("0"), min(Decimal("1"), score))


def _safe_div(numerator: Decimal, denominator: Decimal | None) -> Decimal | None:
    if denominator is None or denominator == Decimal("0"):
        return None
    return (numerator / denominator).quantize(Decimal("0.0001"))


def _resolve_review_date(chain: PostTradeReviewChain) -> date_type:
    closed = chain.position_state.closed_at
    if closed is not None:
        return closed.date()
    skeleton_ts = chain.trade_review_skeleton.reviewed_at
    return skeleton_ts.date()


def _resolve_daily_bias_accuracy(
    planned: BiasDirection,
    realized: BiasDirection,
    *,
    trade_count: int,
) -> BiasAccuracy:
    if planned == BiasDirection.NEUTRAL:
        return BiasAccuracy.UNKNOWN
    if realized == BiasDirection.NEUTRAL:
        return BiasAccuracy.UNKNOWN
    if planned == realized:
        return BiasAccuracy.CORRECT
    return BiasAccuracy.INCORRECT


def _bias_accuracy_to_bool(accuracy: BiasAccuracy) -> bool | None:
    if accuracy == BiasAccuracy.CORRECT:
        return True
    if accuracy == BiasAccuracy.PARTIALLY_CORRECT:
        return True
    if accuracy == BiasAccuracy.INCORRECT:
        return False
    return None


# ---------------------------------------------------------------------------
# LLM payload builders + parsers
# ---------------------------------------------------------------------------


def _build_post_trade_payload(
    metrics: PostTradeMetrics, chain: PostTradeReviewChain
) -> dict[str, object]:
    return {
        "post_trade_metrics": metrics.model_dump(mode="json"),
        "trade_chain": {
            "trading_plan": chain.trading_plan.model_dump(mode="json"),
            "narrative": chain.market_narrative.model_dump(mode="json"),
            "setup_decision": chain.setup_decision.model_dump(mode="json"),
            "trade_candidate": chain.trade_candidate.model_dump(mode="json"),
            "risk_decision": chain.risk_decision.model_dump(mode="json"),
            "order_intent": chain.order_intent.model_dump(mode="json"),
            "execution_reports": [
                report.model_dump(mode="json")
                for report in [
                    *chain.entry_execution_reports,
                    *chain.exit_execution_reports,
                ]
            ],
            "position_state": chain.position_state.model_dump(mode="json"),
        },
        "daily_bias_snapshot": chain.daily_bias_snapshot or {},
    }


def _build_daily_payload(
    metrics: DailyMetrics, chain: DailyReviewChain
) -> dict[str, object]:
    return {
        "target_date": chain.target_date.isoformat(),
        "daily_metrics": metrics.model_dump(mode="json"),
        "daily_bias_snapshot": {
            "planned": metrics.bias_direction_planned.value,
            "realized": metrics.bias_direction_realized.value,
            "narrative": chain.daily_bias_narrative,
        },
        "post_trade_reviews": [
            report.model_dump(mode="json")
            for report in chain.post_trade_reviews
        ],
    }


def _parse_post_trade_response(
    response: LLMResponse,
) -> tuple[PostTradeLLMReflection, list[str]]:
    blob = _extract_json_blob(response.text)
    try:
        reflection = PostTradeLLMReflection.model_validate_json(blob)
    except ValidationError as exc:
        logger.warning("post_trade_review JSON parse failed: %s", exc)
        return (
            PostTradeLLMReflection(),
            [f"parse_error: {exc.errors()[:3]}"],
        )
    return reflection, []


def _parse_daily_response(
    response: LLMResponse,
) -> tuple[DailyLLMObservations, list[str]]:
    blob = _extract_json_blob(response.text)
    try:
        observations = DailyLLMObservations.model_validate_json(blob)
    except ValidationError as exc:
        logger.warning("daily_review JSON parse failed: %s", exc)
        return (
            DailyLLMObservations(),
            [f"parse_error: {exc.errors()[:3]}"],
        )
    return observations, []


def _extract_json_blob(raw: str) -> str:
    """Strip ``json`` fences and leading/trailing prose around a JSON object."""
    text = raw.strip()
    if "```json" in text:
        start = text.find("```json") + len("```json")
        end = text.find("```", start)
        if end > start:
            return text[start:end].strip()
    first = text.find("{")
    last = text.rfind("}")
    if first >= 0 and last > first:
        return text[first : last + 1]
    return text


def _default_prompts_path() -> Path:
    return Path(__file__).resolve().parent / "prompts"


# ---------------------------------------------------------------------------
# Engine version metadata
# ---------------------------------------------------------------------------

REVIEW_ENGINE_TAXONOMY_VERSION: str = LESSON_LABEL_TAXONOMY_VERSION


__all__ = [
    "REVIEW_ENGINE_TAXONOMY_VERSION",
    "ReviewChainProvider",
    "ReviewEngine",
]
