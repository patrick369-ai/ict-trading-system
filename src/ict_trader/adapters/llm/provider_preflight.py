"""Offline fake provider preflight for local LLM narrative fixtures.

This module validates adapter-local fixture envelopes only. It never reads
provider configuration, provider credentials, environment secrets, SDK state,
prompt cache, billing state, or network availability.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from ...market_state import MarketStateSnapshot
from .recorded_response import (
    RECORDED_LLM_NARRATIVE_PROMPT_SCHEMA_VERSION,
    RECORDED_LLM_NARRATIVE_SCHEMA_VERSION,
    RecordedLLMNarrativePrompt,
    RecordedLLMNarrativePromptLike,
    RecordedLLMNarrativeRejectionCode,
    RecordedLLMNarrativeResponse,
    RecordedLLMNarrativeResponseLike,
)

OFFLINE_LLM_PROVIDER_PREFLIGHT_SCHEMA_VERSION = "m1.offline_llm_provider_preflight.v1"
OFFLINE_LLM_REDACTION_SENTINEL = "m1.offline_llm.redacted.v1"


class OfflineLLMProviderPreflight(BaseModel):
    """Sanitized local fake-provider request envelope for fixture preflight."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["m1.offline_llm_provider_preflight.v1"]
    request_id: str
    provider_kind: Literal["fake_provider", "recorded_provider"] = "fake_provider"
    network_access: Literal[False] = False
    redaction_sentinel: Literal["m1.offline_llm.redacted.v1"]
    prompt: RecordedLLMNarrativePrompt
    expected_response_ids: tuple[str, ...] = Field(default_factory=tuple)

    @field_validator("request_id")
    @classmethod
    def _require_request_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("request_id must be non-empty")
        return value

    @field_validator("expected_response_ids")
    @classmethod
    def _require_ordered_response_ids(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not value:
            raise ValueError("expected_response_ids must be non-empty")
        if any(not response_id.strip() for response_id in value):
            raise ValueError("expected_response_ids cannot contain empty values")
        if len(set(value)) != len(value):
            raise ValueError("expected_response_ids cannot contain duplicates")
        return value


class OfflineLLMProviderPreflightResult(BaseModel):
    """Adapter-local result for offline fake provider fixture preflight."""

    model_config = ConfigDict(frozen=True)

    request_id: str | None = None
    response_ids: tuple[str, ...] = Field(default_factory=tuple)
    rejection_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @property
    def accepted(self) -> bool:
        return not self.rejection_reasons

    @property
    def rejected(self) -> bool:
        return bool(self.rejection_reasons)


OfflineLLMProviderPreflightLike = OfflineLLMProviderPreflight | Mapping[str, Any]


def preflight_offline_llm_provider_fixture(
    *,
    request: OfflineLLMProviderPreflightLike,
    prompt: RecordedLLMNarrativePromptLike | None = None,
    responses: Iterable[RecordedLLMNarrativeResponseLike],
    snapshot: MarketStateSnapshot | None = None,
) -> OfflineLLMProviderPreflightResult:
    """Fail closed before local fake / recorded responses enter plan validation."""

    response_list = list(responses)
    redaction_reasons = _redaction_gate_rejections(request, response_list)
    if redaction_reasons:
        return OfflineLLMProviderPreflightResult(rejection_reasons=redaction_reasons)

    envelope_or_errors = _coerce_preflight_request(request)
    response_or_errors = _coerce_responses(response_list)
    prompt_or_errors = _coerce_prompt(prompt) if prompt is not None else None

    schema_errors: list[str] = []
    if isinstance(envelope_or_errors, list):
        schema_errors.extend(envelope_or_errors)
    if isinstance(response_or_errors, list):
        schema_errors.extend(response_or_errors)
    if isinstance(prompt_or_errors, list):
        schema_errors.extend(prompt_or_errors)
    if schema_errors:
        return OfflineLLMProviderPreflightResult(rejection_reasons=schema_errors)

    if not isinstance(envelope_or_errors, OfflineLLMProviderPreflight):
        raise AssertionError("preflight request should be validated or rejected")
    if not isinstance(response_or_errors, tuple) or not all(
        isinstance(response, RecordedLLMNarrativeResponse)
        for response in response_or_errors
    ):
        raise AssertionError("preflight responses should be validated or rejected")
    if prompt is not None and not isinstance(prompt_or_errors, RecordedLLMNarrativePrompt):
        raise AssertionError("preflight prompt should be validated or rejected")

    envelope = envelope_or_errors
    typed_responses = list(response_or_errors)
    response_ids = tuple(response.response_id for response in typed_responses)

    rejection_reasons: list[str] = []
    _validate_prompt_compatibility(
        envelope=envelope,
        orchestration_prompt=prompt_or_errors
        if isinstance(prompt_or_errors, RecordedLLMNarrativePrompt)
        else None,
        snapshot=snapshot,
        rejection_reasons=rejection_reasons,
    )
    _validate_response_order(
        expected_response_ids=envelope.expected_response_ids,
        response_ids=response_ids,
        rejection_reasons=rejection_reasons,
    )
    _validate_response_compatibility(
        envelope=envelope,
        responses=typed_responses,
        snapshot=snapshot,
        rejection_reasons=rejection_reasons,
    )

    return OfflineLLMProviderPreflightResult(
        request_id=envelope.request_id,
        response_ids=response_ids,
        rejection_reasons=rejection_reasons,
    )


def _coerce_preflight_request(
    request: OfflineLLMProviderPreflightLike,
) -> OfflineLLMProviderPreflight | list[str]:
    if isinstance(request, OfflineLLMProviderPreflight):
        return request
    try:
        return OfflineLLMProviderPreflight.model_validate(request)
    except ValidationError as exc:
        return _format_validation_errors("OfflineLLMProviderPreflight", exc)


def _coerce_prompt(
    prompt: RecordedLLMNarrativePromptLike,
) -> RecordedLLMNarrativePrompt | list[str]:
    if isinstance(prompt, RecordedLLMNarrativePrompt):
        return prompt
    try:
        return RecordedLLMNarrativePrompt.model_validate(prompt)
    except ValidationError as exc:
        return _format_validation_errors("RecordedLLMPrompt", exc)


def _coerce_responses(
    responses: list[RecordedLLMNarrativeResponseLike],
) -> tuple[RecordedLLMNarrativeResponse, ...] | list[str]:
    if not responses:
        return [
            _reason(
                RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
                "OfflineLLMProviderPreflight.responses is empty",
            )
        ]

    typed: list[RecordedLLMNarrativeResponse] = []
    errors: list[str] = []
    for index, response in enumerate(responses):
        if isinstance(response, RecordedLLMNarrativeResponse):
            typed.append(response)
            continue
        try:
            typed.append(RecordedLLMNarrativeResponse.model_validate(response))
        except ValidationError as exc:
            errors.extend(
                _format_validation_errors(
                    f"RecordedLLMResponse[{index}]",
                    exc,
                )
            )
    return errors if errors else tuple(typed)


def _validate_prompt_compatibility(
    *,
    envelope: OfflineLLMProviderPreflight,
    orchestration_prompt: RecordedLLMNarrativePrompt | None,
    snapshot: MarketStateSnapshot | None,
    rejection_reasons: list[str],
) -> None:
    prompt = envelope.prompt
    if prompt.schema_version != RECORDED_LLM_NARRATIVE_PROMPT_SCHEMA_VERSION:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
            "OfflineLLMProviderPreflight.prompt schema is not compatible",
        )
    if prompt.response_schema_version != RECORDED_LLM_NARRATIVE_SCHEMA_VERSION:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
            "OfflineLLMProviderPreflight.response schema is not compatible",
        )

    if orchestration_prompt is not None and prompt != orchestration_prompt:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
            "OfflineLLMProviderPreflight.prompt does not match orchestration prompt",
        )

    if snapshot is None:
        return
    if prompt.snapshot_id != snapshot.id:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
            "OfflineLLMProviderPreflight.prompt.snapshot_id does not match "
            "MarketStateSnapshot.id",
        )
    if prompt.created_at < snapshot.data_watermark:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.STALE_ENVELOPE,
            "OfflineLLMProviderPreflight.prompt.created_at is older than "
            "MarketStateSnapshot.data_watermark",
        )


def _validate_response_order(
    *,
    expected_response_ids: tuple[str, ...],
    response_ids: tuple[str, ...],
    rejection_reasons: list[str],
) -> None:
    if response_ids != expected_response_ids:
        _append_reason(
            rejection_reasons,
            RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
            "OfflineLLMProviderPreflight response fixture order does not match "
            "expected_response_ids",
        )


def _validate_response_compatibility(
    *,
    envelope: OfflineLLMProviderPreflight,
    responses: list[RecordedLLMNarrativeResponse],
    snapshot: MarketStateSnapshot | None,
    rejection_reasons: list[str],
) -> None:
    prompt = envelope.prompt
    seen_response_ids: set[str] = set()
    for response in responses:
        if response.response_id in seen_response_ids:
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
                "OfflineLLMProviderPreflight responses contain duplicate response_id",
            )
        seen_response_ids.add(response.response_id)

        if response.schema_version != prompt.response_schema_version:
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
                "RecordedLLMResponse.schema_version does not match "
                "OfflineLLMProviderPreflight.prompt.response_schema_version",
            )
        if response.prompt_id != prompt.prompt_id:
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
                "RecordedLLMResponse.prompt_id does not match "
                "OfflineLLMProviderPreflight.prompt.prompt_id",
            )
        if response.prompt_schema_version != prompt.schema_version:
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
                "RecordedLLMResponse.prompt_schema_version does not match "
                "OfflineLLMProviderPreflight.prompt.schema_version",
            )
        if response.snapshot_id != prompt.snapshot_id:
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
                "RecordedLLMResponse.snapshot_id does not match "
                "OfflineLLMProviderPreflight.prompt.snapshot_id",
            )
        if response.captured_at < prompt.created_at:
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.STALE_ENVELOPE,
                "RecordedLLMResponse.captured_at is before "
                "OfflineLLMProviderPreflight.prompt.created_at",
            )

        if snapshot is None:
            continue
        if response.snapshot_id != snapshot.id:
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.ENVELOPE_MISMATCH,
                "RecordedLLMResponse.snapshot_id does not match MarketStateSnapshot.id",
            )
        if response.captured_at < snapshot.data_watermark:
            _append_reason(
                rejection_reasons,
                RecordedLLMNarrativeRejectionCode.STALE_ENVELOPE,
                "RecordedLLMResponse.captured_at is older than "
                "MarketStateSnapshot.data_watermark",
            )


def _redaction_gate_rejections(
    request: OfflineLLMProviderPreflightLike,
    responses: list[RecordedLLMNarrativeResponseLike],
) -> list[str]:
    for value in (request, *responses):
        if _contains_forbidden_provider_field(value):
            return [
                _reason(
                    RecordedLLMNarrativeRejectionCode.SCHEMA_INVALID,
                    "OfflineLLMProviderPreflight contains forbidden provider-only "
                    "or unredacted fixture field",
                )
            ]
    return []


def _contains_forbidden_provider_field(value: Any) -> bool:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="python")
    if isinstance(value, Mapping):
        for key, nested in value.items():
            if _is_forbidden_provider_key(str(key)):
                return True
            if _contains_forbidden_provider_field(nested):
                return True
    elif isinstance(value, list | tuple):
        return any(_contains_forbidden_provider_field(item) for item in value)
    return False


def _is_forbidden_provider_key(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    forbidden_exact = {
        "api_key",
        "account",
        "account_id",
        "billing",
        "cost",
        "credential",
        "credentials",
        "metadata",
        "prompt_cache",
        "raw",
        "raw_payload",
        "raw_prompt",
        "raw_provider_payload",
        "raw_response",
        "retry",
        "sdk",
        "secret",
        "token",
    }
    if normalized in forbidden_exact:
        return True
    if normalized.startswith("raw_"):
        return True
    if normalized.endswith("_account"):
        return True
    return any(term in normalized for term in ("api_key", "credential", "secret", "token"))


def _format_validation_errors(
    prefix: str,
    exc: ValidationError,
) -> list[str]:
    reasons: list[str] = []
    for error in exc.errors():
        loc_parts = tuple(str(part) for part in error["loc"])
        if any(_is_forbidden_provider_key(part) for part in loc_parts):
            field = f"{prefix}.forbidden_provider_field"
            message = "forbidden provider-only or unredacted fixture field"
        else:
            loc = ".".join(loc_parts)
            field = f"{prefix}.{loc}" if loc else prefix
            message = str(error["msg"])
        _append_reason(
            reasons,
            RecordedLLMNarrativeRejectionCode.SCHEMA_INVALID,
            f"{field}: {message}",
        )
    return reasons


def _reason(code: RecordedLLMNarrativeRejectionCode, detail: str) -> str:
    return f"{code.value}: {detail}"


def _append_reason(
    rejection_reasons: list[str],
    code: RecordedLLMNarrativeRejectionCode,
    detail: str,
) -> None:
    rejection_reasons.append(_reason(code, detail))


__all__ = [
    "OFFLINE_LLM_PROVIDER_PREFLIGHT_SCHEMA_VERSION",
    "OFFLINE_LLM_REDACTION_SENTINEL",
    "OfflineLLMProviderPreflight",
    "OfflineLLMProviderPreflightLike",
    "OfflineLLMProviderPreflightResult",
    "preflight_offline_llm_provider_fixture",
]
