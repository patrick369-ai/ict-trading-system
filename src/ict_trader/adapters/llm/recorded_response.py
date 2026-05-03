"""Local fake / recorded LLM response boundary for M1 narrative planning.

The functions in this module never call an LLM provider. They validate a
versioned, local response envelope and convert only structured fields into
``ProfileNarrativeInput`` before the existing planning builder is allowed to
produce a ``TradingPlan``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from ...core import SetupModel
from ...market_state import MarketStateSnapshot
from ...market_structure import Direction, EntityRef
from ...planning import (
    DailyProfile,
    MarketRegime,
    ProfileNarrativeInput,
    RiskBudget,
    SessionState,
    TradingPlanBuildResult,
    WeeklyProfile,
    build_trading_plan_from_profile_inputs,
)

RECORDED_LLM_NARRATIVE_SCHEMA_VERSION = "m1.recorded_llm_narrative.v1"
RECORDED_LLM_NARRATIVE_PROMPT_SCHEMA_VERSION = "m1.recorded_llm_narrative_prompt.v1"


class RecordedLLMResponseSource(StrEnum):
    """Allowed local fixture source labels for the LLM boundary."""

    FAKE = "fake"
    RECORDED = "recorded"


class RecordedLLMNarrativeRejectionCode(StrEnum):
    """Stable taxonomy for local fake / recorded LLM boundary rejection."""

    SCHEMA_INVALID = "recorded_llm.schema_invalid"
    ENVELOPE_MISMATCH = "recorded_llm.envelope_mismatch"
    STALE_ENVELOPE = "recorded_llm.stale_envelope"
    PROFILE_REQUIRED = "recorded_llm.profile_required"
    PROFILE_UNKNOWN = "recorded_llm.profile_unknown"
    PROFILE_INVALID = "recorded_llm.profile_invalid"
    DIRECTION_INVALID = "recorded_llm.direction_invalid"
    DIRECTION_CONFLICT = "recorded_llm.direction_conflict"
    DOL_INVALID = "recorded_llm.dol_invalid"
    DOL_UNRESOLVED = "recorded_llm.dol_unresolved"
    SETUP_ALLOWLIST = "recorded_llm.setup_allowlist"
    SESSION_INVALID = "recorded_llm.session_invalid"
    REGIME_INVALID = "recorded_llm.regime_invalid"
    PLAN_INVALID = "recorded_llm.plan_invalid"


class RecordedLLMNarrativePrompt(BaseModel):
    """Provider-agnostic local prompt envelope for narrative fixture review.

    The envelope captures structured boundary metadata only. Prompt text is
    intentionally outside this contract and is never executable trading input.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["m1.recorded_llm_narrative_prompt.v1"]
    prompt_id: str
    snapshot_id: UUID
    created_at: datetime
    response_schema_version: Literal["m1.recorded_llm_narrative.v1"]
    purpose: Literal["market_narrative_plan_input"] = "market_narrative_plan_input"
    allowed_setups: tuple[SetupModel, ...] = Field(default_factory=tuple)
    allowed_sessions: tuple[str, ...] = Field(default_factory=tuple)

    @field_validator("prompt_id")
    @classmethod
    def _require_prompt_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("prompt_id must be non-empty")
        return value

    @field_validator("created_at")
    @classmethod
    def _require_aware_created_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("created_at must be timezone-aware")
        return value


class RecordedLLMNarrativePayload(BaseModel):
    """Structured profile / narrative fields returned by a local LLM fixture."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    generated_at: datetime | None = None
    directional_bias: Direction | None = None
    draw_on_liquidity: Any = None
    confidence: float | None = None
    weekly_profile: WeeklyProfile | None = None
    daily_profile: DailyProfile | None = None
    session_state: SessionState | None = None
    market_regime: MarketRegime | None = None
    reasoning: str = ""
    invalidation_notes: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @field_validator("generated_at")
    @classmethod
    def _require_aware_generated_at(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("generated_at must be timezone-aware")
        return value

    @field_validator("confidence")
    @classmethod
    def _validate_confidence(cls, value: float | None) -> float | None:
        if value is not None and not 0 <= value <= 1:
            raise ValueError("confidence must be in [0, 1]")
        return value


class RecordedLLMNarrativeResponse(BaseModel):
    """Versioned local envelope for fake / recorded external LLM output."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["m1.recorded_llm_narrative.v1"]
    source: RecordedLLMResponseSource
    response_id: str
    prompt_id: str | None = None
    prompt_schema_version: Literal["m1.recorded_llm_narrative_prompt.v1"] | None = None
    snapshot_id: UUID
    captured_at: datetime
    profile: RecordedLLMNarrativePayload

    @field_validator("response_id")
    @classmethod
    def _require_response_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("response_id must be non-empty")
        return value

    @field_validator("prompt_id")
    @classmethod
    def _require_prompt_id(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("prompt_id must be non-empty")
        return value

    @field_validator("captured_at")
    @classmethod
    def _require_aware_captured_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("captured_at must be timezone-aware")
        return value


class RecordedLLMNarrativeValidationResult(BaseModel):
    """Auditable result of validating a fake / recorded LLM response."""

    model_config = ConfigDict(frozen=True)

    source: RecordedLLMResponseSource | None = None
    response_id: str | None = None
    snapshot_id: UUID | None = None
    profile_input: ProfileNarrativeInput | None = None
    rejection_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_result(self) -> RecordedLLMNarrativeValidationResult:
        if self.profile_input is None and not self.rejection_reasons:
            raise ValueError("rejected RecordedLLMNarrativeValidationResult requires reasons")
        if self.profile_input is not None and self.rejection_reasons:
            raise ValueError("accepted RecordedLLMNarrativeValidationResult cannot carry reasons")
        return self

    @property
    def accepted(self) -> bool:
        return self.profile_input is not None

    @property
    def rejected(self) -> bool:
        return self.profile_input is None


RecordedLLMNarrativeResponseLike = RecordedLLMNarrativeResponse | Mapping[str, Any]
RecordedLLMNarrativePromptLike = RecordedLLMNarrativePrompt | Mapping[str, Any]


def validate_recorded_llm_narrative_response(
    response: RecordedLLMNarrativeResponseLike,
    *,
    prompt: RecordedLLMNarrativePromptLike | None = None,
    snapshot: MarketStateSnapshot | None = None,
) -> RecordedLLMNarrativeValidationResult:
    """Validate local LLM response evidence into ``ProfileNarrativeInput``.

    Rejected responses never produce ``ProfileNarrativeInput``. Rejection
    reasons use contract-facing field names so the failure can be reviewed
    without inspecting provider-specific raw text or private adapter payloads.
    """

    envelope = _coerce_response(response)
    prompt_envelope = _coerce_prompt(prompt) if prompt is not None else None
    envelope_errors: list[str] = []
    if isinstance(envelope, list):
        envelope_errors.extend(envelope)
    if isinstance(prompt_envelope, list):
        envelope_errors.extend(prompt_envelope)
    if envelope_errors:
        return RecordedLLMNarrativeValidationResult(rejection_reasons=envelope_errors)

    if not isinstance(envelope, RecordedLLMNarrativeResponse):
        raise AssertionError("recorded LLM response should be validated or rejected")
    if prompt is not None and not isinstance(prompt_envelope, RecordedLLMNarrativePrompt):
        raise AssertionError("recorded LLM prompt should be validated or rejected")

    payload = envelope.profile
    rejection_reasons: list[str] = []
    warnings = list(payload.warnings)

    _validate_envelope_boundary(
        envelope=envelope,
        prompt=prompt_envelope,
        snapshot=snapshot,
        rejection_reasons=rejection_reasons,
    )
    _validate_required_profile_fields(payload, rejection_reasons)
    draw_on_liquidity = _parse_draw_on_liquidity(
        payload.draw_on_liquidity,
        rejection_reasons,
    )
    _validate_directional_consistency(payload, rejection_reasons)

    if rejection_reasons:
        return RecordedLLMNarrativeValidationResult(
            source=envelope.source,
            response_id=envelope.response_id,
            snapshot_id=envelope.snapshot_id,
            rejection_reasons=rejection_reasons,
            warnings=warnings,
        )

    if (
        payload.generated_at is None
        or payload.directional_bias is None
        or payload.confidence is None
    ):
        raise AssertionError("required recorded LLM fields should have been rejected")

    try:
        profile_input = ProfileNarrativeInput(
            generated_at=payload.generated_at,
            directional_bias=payload.directional_bias,
            draw_on_liquidity=draw_on_liquidity,
            confidence=payload.confidence,
            weekly_profile=payload.weekly_profile,
            daily_profile=payload.daily_profile,
            session_state=payload.session_state,
            market_regime=payload.market_regime,
            reasoning=payload.reasoning,
            invalidation_notes=list(payload.invalidation_notes),
            warnings=warnings,
        )
    except ValidationError as exc:
        return RecordedLLMNarrativeValidationResult(
            source=envelope.source,
            response_id=envelope.response_id,
            snapshot_id=envelope.snapshot_id,
            rejection_reasons=_format_validation_errors(
                "ProfileNarrativeInput",
                exc,
                code=RecordedLLMNarrativeRejectionCode.PROFILE_INVALID,
            ),
            warnings=warnings,
        )

    return RecordedLLMNarrativeValidationResult(
        source=envelope.source,
        response_id=envelope.response_id,
        snapshot_id=envelope.snapshot_id,
        profile_input=profile_input,
        warnings=warnings,
    )


def build_trading_plan_from_recorded_llm_response(
    *,
    snapshot: MarketStateSnapshot,
    response: RecordedLLMNarrativeResponseLike,
    prompt: RecordedLLMNarrativePromptLike | None = None,
    risk_budget: RiskBudget,
    allowed_setups: Iterable[SetupModel],
    current_session: str,
    allowed_sessions: Iterable[str],
    required_setups: Iterable[SetupModel] | None = None,
    trading_date: date | None = None,
    invalidation_rules: Iterable[str] | None = None,
    created_at: datetime | None = None,
) -> TradingPlanBuildResult:
    """Run the recorded LLM boundary before delegating to the plan builder."""

    validation = validate_recorded_llm_narrative_response(
        response,
        prompt=prompt,
        snapshot=snapshot,
    )
    if validation.rejected:
        return TradingPlanBuildResult(
            rejection_reasons=list(validation.rejection_reasons),
            warnings=list(validation.warnings),
        )

    profile_input = validation.profile_input
    if profile_input is None:
        raise AssertionError("accepted recorded LLM validation missing profile_input")

    result = build_trading_plan_from_profile_inputs(
        snapshot=snapshot,
        profile_input=profile_input,
        risk_budget=risk_budget,
        allowed_setups=allowed_setups,
        current_session=current_session,
        allowed_sessions=allowed_sessions,
        required_setups=required_setups,
        trading_date=trading_date,
        invalidation_rules=invalidation_rules,
        created_at=created_at,
    )
    if result.rejected:
        return TradingPlanBuildResult(
            narrative=result.narrative,
            rejection_reasons=_taxonomize_plan_rejection_reasons(result.rejection_reasons),
            warnings=list(result.warnings),
        )
    return result


def _coerce_response(
    response: RecordedLLMNarrativeResponseLike,
) -> RecordedLLMNarrativeResponse | list[str]:
    if isinstance(response, RecordedLLMNarrativeResponse):
        return response
    try:
        return RecordedLLMNarrativeResponse.model_validate(response)
    except ValidationError as exc:
        return _format_validation_errors("RecordedLLMResponse", exc)


def _coerce_prompt(
    prompt: RecordedLLMNarrativePromptLike,
) -> RecordedLLMNarrativePrompt | list[str]:
    if isinstance(prompt, RecordedLLMNarrativePrompt):
        return prompt
    try:
        return RecordedLLMNarrativePrompt.model_validate(prompt)
    except ValidationError as exc:
        return _format_validation_errors("RecordedLLMPrompt", exc)


def _validate_envelope_boundary(
    *,
    envelope: RecordedLLMNarrativeResponse,
    prompt: RecordedLLMNarrativePrompt | None,
    snapshot: MarketStateSnapshot | None,
    rejection_reasons: list[str],
) -> None:
    if (envelope.prompt_id is None) != (envelope.prompt_schema_version is None):
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
            "RecordedLLMResponse.prompt_id and prompt_schema_version must be provided together",
        )

    if prompt is not None:
        if envelope.prompt_id is None:
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
                "RecordedLLMResponse.prompt_id is required when prompt envelope is provided",
            )
        elif envelope.prompt_id != prompt.prompt_id:
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
                "RecordedLLMResponse.prompt_id does not match RecordedLLMPrompt.prompt_id",
            )
        if envelope.prompt_schema_version is None:
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
                "RecordedLLMResponse.prompt_schema_version is required when "
                "prompt envelope is provided",
            )
        elif envelope.prompt_schema_version != prompt.schema_version:
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
                "RecordedLLMResponse.prompt_schema_version does not match "
                "RecordedLLMPrompt.schema_version",
            )
        if envelope.schema_version != prompt.response_schema_version:
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
                "RecordedLLMResponse.schema_version does not match "
                "RecordedLLMPrompt.response_schema_version",
            )
        if envelope.snapshot_id != prompt.snapshot_id:
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
                "RecordedLLMResponse.snapshot_id does not match RecordedLLMPrompt.snapshot_id",
            )
        if envelope.captured_at < prompt.created_at:
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.STALE_ENVELOPE,
                "RecordedLLMResponse.captured_at is before RecordedLLMPrompt.created_at",
            )

    if snapshot is None:
        return

    if envelope.snapshot_id != snapshot.id:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
            "RecordedLLMResponse.snapshot_id does not match MarketStateSnapshot.id",
        )
    if prompt is not None and prompt.snapshot_id != snapshot.id:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
            "RecordedLLMPrompt.snapshot_id does not match MarketStateSnapshot.id",
        )
    if envelope.captured_at < snapshot.data_watermark:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.STALE_ENVELOPE,
            "RecordedLLMResponse.captured_at is older than MarketStateSnapshot.data_watermark",
        )
    if prompt is not None and prompt.created_at < snapshot.data_watermark:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.STALE_ENVELOPE,
            "RecordedLLMPrompt.created_at is older than MarketStateSnapshot.data_watermark",
        )
    generated_at = envelope.profile.generated_at
    if generated_at is not None and generated_at < snapshot.data_watermark:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.STALE_ENVELOPE,
            "RecordedLLMResponse.profile.generated_at is older than "
            "MarketStateSnapshot.data_watermark",
        )


def _validate_required_profile_fields(
    payload: RecordedLLMNarrativePayload,
    rejection_reasons: list[str],
) -> None:
    if payload.generated_at is None:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.PROFILE_REQUIRED,
            "RecordedLLMResponse.profile.generated_at is required",
        )
    if payload.directional_bias is None:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.DIRECTION_INVALID,
            "RecordedLLMResponse.profile.directional_bias is required",
        )
    elif payload.directional_bias == Direction.NEUTRAL:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.DIRECTION_INVALID,
            "RecordedLLMResponse.profile.directional_bias cannot be neutral",
        )
    if payload.confidence is None:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.PROFILE_REQUIRED,
            "RecordedLLMResponse.profile.confidence is required",
        )

    if payload.weekly_profile is None:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.PROFILE_REQUIRED,
            "RecordedLLMResponse.profile.weekly_profile is required",
        )
    elif payload.weekly_profile == WeeklyProfile.UNKNOWN:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.PROFILE_UNKNOWN,
            "RecordedLLMResponse.profile.weekly_profile cannot be unknown",
        )
    if payload.daily_profile is None:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.PROFILE_REQUIRED,
            "RecordedLLMResponse.profile.daily_profile is required",
        )
    elif payload.daily_profile == DailyProfile.UNKNOWN:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.PROFILE_UNKNOWN,
            "RecordedLLMResponse.profile.daily_profile cannot be unknown",
        )

    if payload.session_state is None:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.PROFILE_REQUIRED,
            "RecordedLLMResponse.profile.session_state is required",
        )
    if payload.market_regime is None:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.PROFILE_REQUIRED,
            "RecordedLLMResponse.profile.market_regime is required",
        )
    elif payload.market_regime == MarketRegime.UNKNOWN:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.PROFILE_UNKNOWN,
            "RecordedLLMResponse.profile.market_regime cannot be unknown",
        )


def _parse_draw_on_liquidity(
    value: Any,
    rejection_reasons: list[str],
) -> EntityRef | Decimal | None:
    if value is None:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.DOL_INVALID,
            "RecordedLLMResponse.profile.draw_on_liquidity is required",
        )
        return None
    if isinstance(value, EntityRef):
        return value
    if isinstance(value, Mapping):
        try:
            return EntityRef.model_validate(value)
        except ValidationError as exc:
            rejection_reasons.extend(
                _format_validation_errors(
                    "RecordedLLMResponse.profile.draw_on_liquidity",
                    exc,
                    code=RecordedLLMNarrativeRejectionCode.DOL_INVALID,
                )
            )
            return None
    if isinstance(value, bool):
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.DOL_INVALID,
            "RecordedLLMResponse.profile.draw_on_liquidity has unsupported type bool",
        )
        return None
    if isinstance(value, Decimal):
        if value.is_finite():
            return value
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.DOL_INVALID,
            "RecordedLLMResponse.profile.draw_on_liquidity Decimal must be finite",
        )
        return None
    if isinstance(value, int | float | str):
        text = str(value).strip()
        if not text:
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.DOL_INVALID,
                "RecordedLLMResponse.profile.draw_on_liquidity cannot be empty",
            )
            return None
        try:
            target = Decimal(text)
        except (InvalidOperation, ValueError):
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.DOL_INVALID,
                "RecordedLLMResponse.profile.draw_on_liquidity cannot be parsed "
                "as Decimal or EntityRef",
            )
            return None
        if not target.is_finite():
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.DOL_INVALID,
                "RecordedLLMResponse.profile.draw_on_liquidity Decimal must be finite",
            )
            return None
        return target

    _append_reason(
        rejection_reasons,
        RecordedLLMNarrativeRejectionCode.DOL_INVALID,
        "RecordedLLMResponse.profile.draw_on_liquidity has unsupported type "
        f"{type(value).__name__}",
    )
    return None


def _validate_directional_consistency(
    payload: RecordedLLMNarrativePayload,
    rejection_reasons: list[str],
) -> None:
    directional_bias = payload.directional_bias
    if directional_bias not in {Direction.BULLISH, Direction.BEARISH}:
        return

    for field_name, implied_direction in _payload_implied_directions(payload):
        if implied_direction != directional_bias:
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.DIRECTION_CONFLICT,
                f"RecordedLLMResponse.profile.{field_name} conflicts with directional_bias",
            )

    session_state = payload.session_state
    if session_state is None:
        return
    if session_state.direction is None:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.DIRECTION_INVALID,
            "RecordedLLMResponse.profile.session_state.direction is required",
        )
    elif session_state.direction == Direction.NEUTRAL:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.DIRECTION_INVALID,
            "RecordedLLMResponse.profile.session_state.direction cannot be neutral",
        )
    elif session_state.direction != directional_bias:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.DIRECTION_CONFLICT,
            "RecordedLLMResponse.profile.session_state.direction conflicts with directional_bias",
        )


def _payload_implied_directions(
    payload: RecordedLLMNarrativePayload,
) -> list[tuple[str, Direction]]:
    out: list[tuple[str, Direction]] = []
    for field_name, value in (
        ("weekly_profile", payload.weekly_profile),
        ("daily_profile", payload.daily_profile),
        ("market_regime", payload.market_regime),
    ):
        implied = _implied_direction(value)
        if implied is not None:
            out.append((field_name, implied))
    return out


def _implied_direction(
    value: WeeklyProfile | DailyProfile | MarketRegime | None,
) -> Direction | None:
    if value is None:
        return None
    if value == MarketRegime.DELIVERY_TO_PREMIUM:
        return Direction.BULLISH
    if value == MarketRegime.DELIVERY_TO_DISCOUNT:
        return Direction.BEARISH
    if "BULLISH" in value.value:
        return Direction.BULLISH
    if "BEARISH" in value.value:
        return Direction.BEARISH
    return None


def _format_validation_errors(
    prefix: str,
    exc: ValidationError,
    *,
    code: RecordedLLMNarrativeRejectionCode = (
        RecordedLLMNarrativeRejectionCode.SCHEMA_INVALID
    ),
) -> list[str]:
    reasons: list[str] = []
    for error in exc.errors():
        loc = ".".join(str(part) for part in error["loc"])
        field = f"{prefix}.{loc}" if loc else prefix
        _append_reason(reasons, code, f"{field}: {error['msg']}")
    return reasons


def _append_reason(
    rejection_reasons: list[str],
    code: RecordedLLMNarrativeRejectionCode,
    detail: str,
) -> None:
    rejection_reasons.append(f"{code.value}: {detail}")


def _taxonomize_plan_rejection_reasons(rejection_reasons: list[str]) -> list[str]:
    return [
        f"{_classify_plan_rejection_reason(reason).value}: {reason}"
        for reason in rejection_reasons
    ]


def _classify_plan_rejection_reason(
    reason: str,
) -> RecordedLLMNarrativeRejectionCode:
    if "allowed_setups" in reason:
        return RecordedLLMNarrativeRejectionCode.SETUP_ALLOWLIST
    if "draw_on_liquidity EntityRef cannot be resolved" in reason:
        return RecordedLLMNarrativeRejectionCode.DOL_UNRESOLVED
    if "draw_on_liquidity Decimal cannot be traced" in reason:
        return RecordedLLMNarrativeRejectionCode.DOL_UNRESOLVED
    if "draw_on_liquidity Decimal source is not executable" in reason:
        return RecordedLLMNarrativeRejectionCode.DOL_UNRESOLVED
    if "draw_on_liquidity" in reason:
        return RecordedLLMNarrativeRejectionCode.DOL_INVALID
    if "SessionState" in reason or "current_session" in reason or "session_no_trade" in reason:
        return RecordedLLMNarrativeRejectionCode.SESSION_INVALID
    if "market_regime" in reason:
        return RecordedLLMNarrativeRejectionCode.REGIME_INVALID
    if "direction" in reason or "directional_bias" in reason:
        return RecordedLLMNarrativeRejectionCode.DIRECTION_INVALID
    if "weekly_profile" in reason or "daily_profile" in reason:
        return RecordedLLMNarrativeRejectionCode.PROFILE_INVALID
    return RecordedLLMNarrativeRejectionCode.PLAN_INVALID


__all__ = [
    "RECORDED_LLM_NARRATIVE_PROMPT_SCHEMA_VERSION",
    "RECORDED_LLM_NARRATIVE_SCHEMA_VERSION",
    "RecordedLLMNarrativePrompt",
    "RecordedLLMNarrativePromptLike",
    "RecordedLLMNarrativePayload",
    "RecordedLLMNarrativeRejectionCode",
    "RecordedLLMNarrativeResponse",
    "RecordedLLMNarrativeResponseLike",
    "RecordedLLMNarrativeValidationResult",
    "RecordedLLMResponseSource",
    "build_trading_plan_from_recorded_llm_response",
    "validate_recorded_llm_narrative_response",
]
