"""Storage-layer-internal Pydantic types.

Per ``docs/m2/storage_layer_contract.md`` §10.2 these three types live
inside the storage layer; they are **not** part of the M1 contract
surface (``docs/m1/contracts.md``). Repo callers consume / produce them
when there is no existing contract entity that already represents the
row shape:

- ``PositionLifecycleEvent`` — one ``PositionState`` state-machine
  transition (table ``position_lifecycle``); the M1 contract holds
  ``PositionState`` itself but does not name a separate per-event entity.
- ``AuditLogEntry`` — cross-stage decision trace (table ``audit_log``).
- ``LLMCallLogEntry`` — ``llm_provider_contract.md`` §7 telemetry
  persisted (table ``llm_call_log``). Distinct from the
  ``llm_provider_contract`` log-event Pydantic model because the storage
  shape carries DB-only fields (``id`` / ``recorded_at``).

All datetimes are timezone-aware UTC (storage spec §1.3 invariant 3).
``error_message`` on ``LLMCallLogEntry`` MUST NOT carry api keys / Redis
URL secrets (storage spec §2.2 + LLM provider contract §7); the
``redact_secret_substrings`` helper below assists callers that need to
sanitize before persistence.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("storage datetime fields must be timezone-aware")
    if value.utcoffset() != timedelta(0):
        raise ValueError("storage datetime fields must be UTC")
    return value


def ensure_utc_aware(value: datetime) -> datetime:
    """Re-attach UTC tzinfo to naive datetimes from SQLite ``DateTime(timezone=True)``.

    Production (PostgreSQL ``TIMESTAMPTZ``) returns aware UTC datetimes,
    so this is a no-op there. SQLite, used as the unit-test backend per
    spec §7.1, strips tzinfo on read; storage spec §1.3 invariant 3
    requires the contract->table->contract round-trip to preserve UTC,
    so repo row->entry mappings call this helper to keep the invariant
    intact regardless of backend.
    """

    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value


class PositionLifecycleEvent(BaseModel):
    """One ``position_lifecycle`` row.

    Maps 1:1 to ``docs/m2/storage_layer_contract.md`` §2.2
    ``position_lifecycle`` table.
    """

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    position_state_id: UUID
    order_intent_id: UUID
    symbol: str
    from_status: str | None = None
    to_status: str
    event_kind: str
    execution_report_id: UUID | None = None
    realized_pnl_delta: Decimal | None = None
    realized_pnl_running: Decimal | None = None
    transition_at: datetime
    notes: dict[str, Any] = Field(default_factory=dict)

    @field_validator("transition_at")
    @classmethod
    def _validate_transition_at(cls, value: datetime) -> datetime:
        return _ensure_utc(value)


class AuditLogEntry(BaseModel):
    """One ``audit_log`` row.

    Maps 1:1 to ``docs/m2/storage_layer_contract.md`` §2.2 ``audit_log``
    table. ``context`` is JSONB-backed semi-structured trace; per spec
    invariant 5 it MUST NOT carry whole contract entities.
    """

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    stage: str
    subject_kind: str
    subject_id: UUID | None = None
    outcome: str
    failure_reason: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    correlation_id: UUID | None = None
    recorded_at: datetime

    @field_validator("recorded_at")
    @classmethod
    def _validate_recorded_at(cls, value: datetime) -> datetime:
        return _ensure_utc(value)


class LLMCallLogEntry(BaseModel):
    """One ``llm_call_log`` row.

    Maps 1:1 to ``docs/m2/storage_layer_contract.md`` §2.2 ``llm_call_log``
    table. Per spec + ``llm_provider_contract.md`` §7, ``error_message``
    MUST NOT carry api keys, Redis URLs with credentials, or other
    secrets. Use ``redact_secret_substrings`` (or a caller-side helper)
    to scrub before constructing the entry.
    """

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    event: str
    provider: str
    model: str
    model_tier: str
    tier_short: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    prompt_cache_hit: bool | None = None
    response_cache_hit: bool = False
    latency_ms: int | None = None
    attempt: int = 1
    fallback_index: int = 0
    error_class: str | None = None
    error_message: str | None = None
    correlation_id: UUID | None = None
    message_id: str | None = None
    cost_usd: Decimal | None = None
    recorded_at: datetime

    @field_validator("recorded_at")
    @classmethod
    def _validate_recorded_at(cls, value: datetime) -> datetime:
        return _ensure_utc(value)


def redact_secret_substrings(message: str | None, secrets: list[str]) -> str | None:
    """Replace known secret substrings with ``***REDACTED***`` placeholders.

    Convenience for ``LLMCallLogEntry.error_message`` callers; keeping the
    helper here means storage tests can assert end-to-end that no api key
    leaks into the log row. Empty ``secrets`` list is a no-op; ``None``
    message returns ``None``.
    """

    if message is None:
        return None
    redacted = message
    for secret in secrets:
        if not secret:
            continue
        redacted = redacted.replace(secret, "***REDACTED***")
    return redacted


__all__ = [
    "AuditLogEntry",
    "LLMCallLogEntry",
    "PositionLifecycleEvent",
    "ensure_utc_aware",
    "redact_secret_substrings",
]
