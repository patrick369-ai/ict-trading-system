"""Notification layer Pydantic v2 entities.

Per ``docs/m2/notification_layer_contract.md`` §3.1 the public producer
surface is three frozen entities + two ``StrEnum`` types:

- ``NotificationUrgency`` — info / warning / urgent / critical (the spec
  hard-locks this set; scheduler-side ``high`` is not part of the
  notification contract per spec §3.1 / §10.2 cross-spec drift).
- ``NotificationStatus`` — pending / claimed / sent / failed (transitional
  sentinel; worker normally moves rows to ``notification_dlq`` in the
  same transaction without the row ever sitting in ``failed``).
- ``NotificationMessage`` — full row shape returned by the repo / worker.
- ``NotificationEnqueueRequest`` — caller input shape; ``max_retry``
  optional (None → spec §3.5 ``urgency_to_max_retry`` default).
- ``NotificationEnqueueResult`` — caller-facing dedup-aware return.

All datetime fields are timezone-aware UTC (spec invariant 3); the
``_ensure_utc`` validator below mirrors the storage-layer helper rather
than importing it (storage is allowed to import notification, not the
other way around — keeps the dependency direction acyclic).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

__all__ = [
    "EVENT_KIND_MAX_LENGTH",
    "EVENT_KIND_PATTERN",
    "IDEMPOTENCY_KEY_MAX_LENGTH",
    "MAX_RETRY_UPPER_BOUND",
    "NotificationEnqueueRequest",
    "NotificationEnqueueResult",
    "NotificationMessage",
    "NotificationStatus",
    "NotificationUrgency",
]


EVENT_KIND_PATTERN = r"^[a-z][a-z0-9_]{0,63}$"
EVENT_KIND_MAX_LENGTH = 64
IDEMPOTENCY_KEY_MAX_LENGTH = 200
MAX_RETRY_UPPER_BOUND = 20


EventKindStr = Annotated[
    str,
    StringConstraints(min_length=1, max_length=EVENT_KIND_MAX_LENGTH, pattern=EVENT_KIND_PATTERN),
]
IdempotencyKeyStr = Annotated[
    str,
    StringConstraints(min_length=1, max_length=IDEMPOTENCY_KEY_MAX_LENGTH),
]


class NotificationUrgency(StrEnum):
    """Notification urgency levels (spec §3.1)."""

    INFO = "info"
    WARNING = "warning"
    URGENT = "urgent"
    CRITICAL = "critical"


class NotificationStatus(StrEnum):
    """Persisted row status; ``failed`` is a transitional sentinel."""

    PENDING = "pending"
    CLAIMED = "claimed"
    SENT = "sent"
    FAILED = "failed"


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("notification datetime fields must be timezone-aware")
    if value.utcoffset() != timedelta(0):
        raise ValueError("notification datetime fields must be UTC")
    return value


class NotificationMessage(BaseModel):
    """Persisted ``notification_queue`` row (worker / repo read shape)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    event_kind: EventKindStr
    urgency: NotificationUrgency
    channel: Literal["feishu"]
    payload: dict[str, Any]
    idempotency_key: IdempotencyKeyStr
    occurred_at: datetime
    enqueued_at: datetime
    next_retry_at: datetime
    retry_count: int = Field(ge=0)
    max_retry: int = Field(ge=0, le=MAX_RETRY_UPPER_BOUND)
    status: NotificationStatus
    claimed_at: datetime | None = None
    claimed_by: str | None = None
    last_error_class: str | None = None
    last_error_message: str | None = None
    last_attempted_at: datetime | None = None

    @field_validator("occurred_at", "enqueued_at", "next_retry_at")
    @classmethod
    def _validate_required_utc(cls, value: datetime) -> datetime:
        return _ensure_utc(value)

    @field_validator("claimed_at", "last_attempted_at")
    @classmethod
    def _validate_optional_utc(cls, value: datetime | None) -> datetime | None:
        return None if value is None else _ensure_utc(value)


class NotificationEnqueueRequest(BaseModel):
    """Producer-side input shape (spec §3.4 ``NotificationClient.enqueue``)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_kind: EventKindStr
    urgency: NotificationUrgency
    channel: Literal["feishu"] = "feishu"
    payload: dict[str, Any]
    idempotency_key: IdempotencyKeyStr
    occurred_at: datetime
    max_retry: int | None = Field(default=None, ge=0, le=MAX_RETRY_UPPER_BOUND)
    initial_delay_seconds: float = Field(ge=0.0, default=0.0)

    @field_validator("occurred_at")
    @classmethod
    def _validate_occurred_at(cls, value: datetime) -> datetime:
        return _ensure_utc(value)


class NotificationEnqueueResult(BaseModel):
    """Caller-facing dedup-aware enqueue outcome."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    notification_id: UUID
    accepted: bool
    dedup: bool = False
    failure_reason: str | None = None
