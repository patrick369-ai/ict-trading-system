"""Offline prompt / response orchestration for local LLM narrative fixtures.

This module never calls an LLM provider. It deterministically evaluates
versioned local prompt / response envelopes through the existing recorded
response boundary, then exposes the accepted ``TradingPlanBuildResult`` or a
taxonomy-stable aggregate rejection.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from ...core import SetupModel
from ...market_state import MarketStateSnapshot
from ...planning import (
    ProfileNarrativeInput,
    RiskBudget,
    TradingPlanBuildResult,
)
from .provider_preflight import (
    OfflineLLMProviderPreflightLike,
    preflight_offline_llm_provider_fixture,
)
from .recorded_response import (
    RecordedLLMNarrativePromptLike,
    RecordedLLMNarrativeRejectionCode,
    RecordedLLMNarrativeResponseLike,
    RecordedLLMNarrativeValidationResult,
    RecordedLLMResponseSource,
    build_trading_plan_from_recorded_llm_response,
    validate_recorded_llm_narrative_response,
)


class OfflineLLMNarrativePlanAttempt(BaseModel):
    """One local response envelope evaluation inside the offline harness."""

    model_config = ConfigDict(frozen=True)

    response_index: int
    source: RecordedLLMResponseSource | None = None
    response_id: str | None = None
    validation_result: RecordedLLMNarrativeValidationResult
    plan_result: TradingPlanBuildResult

    @property
    def profile_input(self) -> ProfileNarrativeInput | None:
        """Structured input projected from the local response, if valid."""

        return self.validation_result.profile_input

    @property
    def accepted(self) -> bool:
        return self.plan_result.accepted

    @property
    def rejected(self) -> bool:
        return self.plan_result.rejected


class OfflineLLMNarrativePlanResult(BaseModel):
    """Final deterministic result for local offline LLM orchestration."""

    model_config = ConfigDict(frozen=True)

    attempts: tuple[OfflineLLMNarrativePlanAttempt, ...] = Field(default_factory=tuple)
    selected_response_index: int | None = None
    selected_response_id: str | None = None
    selected_source: RecordedLLMResponseSource | None = None
    plan_result: TradingPlanBuildResult

    @property
    def accepted(self) -> bool:
        return self.plan_result.accepted

    @property
    def rejected(self) -> bool:
        return self.plan_result.rejected

    @property
    def profile_input(self) -> ProfileNarrativeInput | None:
        if self.selected_response_index is None:
            return None
        for attempt in self.attempts:
            if attempt.response_index == self.selected_response_index:
                return attempt.profile_input
        return None


def orchestrate_offline_llm_narrative_plan(
    *,
    snapshot: MarketStateSnapshot,
    prompt: RecordedLLMNarrativePromptLike,
    responses: Iterable[RecordedLLMNarrativeResponseLike],
    risk_budget: RiskBudget,
    allowed_setups: Iterable[SetupModel],
    current_session: str,
    allowed_sessions: Iterable[str],
    provider_request: OfflineLLMProviderPreflightLike | None = None,
    required_setups: Iterable[SetupModel] | None = None,
    trading_date: date | None = None,
    invalidation_rules: Iterable[str] | None = None,
    created_at: datetime | None = None,
) -> OfflineLLMNarrativePlanResult:
    """Evaluate local fake / recorded LLM envelopes into a plan result.

    Responses are evaluated in the exact order supplied. The first response
    that reaches an accepted ``TradingPlanBuildResult`` is selected. If every
    response rejects, the returned result aggregates taxonomy-prefixed plan
    reasons and still exposes each attempt for audit.
    """

    response_list = list(responses)
    setup_list = list(allowed_setups)
    session_list = list(allowed_sessions)
    required_setup_list = list(required_setups or [])
    invalidation_rule_list = list(invalidation_rules or [])

    if provider_request is not None:
        preflight_result = preflight_offline_llm_provider_fixture(
            request=provider_request,
            prompt=prompt,
            responses=response_list,
            snapshot=snapshot,
        )
        if preflight_result.rejected:
            return OfflineLLMNarrativePlanResult(
                plan_result=TradingPlanBuildResult(
                    rejection_reasons=list(preflight_result.rejection_reasons),
                    warnings=list(preflight_result.warnings),
                )
            )

    if not response_list:
        return OfflineLLMNarrativePlanResult(
            plan_result=TradingPlanBuildResult(
                rejection_reasons=[
                    (
                        f"{RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH.value}: "
                        "OfflineLLMNarrativePlan.responses is empty"
                    )
                ]
            )
        )

    attempts: list[OfflineLLMNarrativePlanAttempt] = []
    for response_index, response in enumerate(response_list):
        validation_result = validate_recorded_llm_narrative_response(
            response,
            prompt=prompt,
            snapshot=snapshot,
        )
        plan_result = build_trading_plan_from_recorded_llm_response(
            snapshot=snapshot,
            response=response,
            prompt=prompt,
            risk_budget=risk_budget,
            allowed_setups=setup_list,
            current_session=current_session,
            allowed_sessions=session_list,
            required_setups=required_setup_list,
            trading_date=trading_date,
            invalidation_rules=invalidation_rule_list,
            created_at=created_at,
        )
        attempt = OfflineLLMNarrativePlanAttempt(
            response_index=response_index,
            source=validation_result.source,
            response_id=validation_result.response_id,
            validation_result=validation_result,
            plan_result=plan_result,
        )
        attempts.append(attempt)
        if plan_result.accepted:
            return OfflineLLMNarrativePlanResult(
                attempts=tuple(attempts),
                selected_response_index=response_index,
                selected_response_id=validation_result.response_id,
                selected_source=validation_result.source,
                plan_result=plan_result,
            )

    return OfflineLLMNarrativePlanResult(
        attempts=tuple(attempts),
        plan_result=TradingPlanBuildResult(
            rejection_reasons=_aggregate_rejection_reasons(attempts),
            warnings=_aggregate_warnings(attempts),
        ),
    )


def _aggregate_rejection_reasons(
    attempts: list[OfflineLLMNarrativePlanAttempt],
) -> list[str]:
    reasons: list[str] = []
    for attempt in attempts:
        reasons.extend(
            _annotate_attempt_value(reason, attempt)
            for reason in attempt.plan_result.rejection_reasons
        )
    return reasons


def _aggregate_warnings(attempts: list[OfflineLLMNarrativePlanAttempt]) -> list[str]:
    warnings: list[str] = []
    for attempt in attempts:
        warnings.extend(
            _annotate_attempt_value(warning, attempt)
            for warning in attempt.plan_result.warnings
        )
    return warnings


def _annotate_attempt_value(
    value: str,
    attempt: OfflineLLMNarrativePlanAttempt,
) -> str:
    parts = [f"response_index={attempt.response_index}"]
    if attempt.response_id is not None:
        parts.append(f"response_id={attempt.response_id}")
    return f"{value} ({', '.join(parts)})"


__all__ = [
    "OfflineLLMNarrativePlanAttempt",
    "OfflineLLMNarrativePlanResult",
    "orchestrate_offline_llm_narrative_plan",
]
