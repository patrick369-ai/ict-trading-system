"""``audit_log`` writer for notification layer events.

Per ``docs/m2/notification_layer_contract.md`` §6.4 every enqueue / send /
DLQ-transition writes one ``audit_log`` row through the storage layer's
:class:`AuditLogRepo`. The helper is intentionally narrow: caller-side
``payload`` must already be metadata-only (spec invariant: no PII / no
webhook URL), and ``error_message`` is truncated to 512 chars.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from ict_trader.storage.db import StorageEngine, transactional_session
from ict_trader.storage.repositories import AuditLogRepo
from ict_trader.storage.types import AuditLogEntry

__all__ = [
    "AUDIT_STAGE",
    "ERROR_MESSAGE_TRUNCATE",
    "record_notification_event",
]


AUDIT_STAGE = "notification"
ERROR_MESSAGE_TRUNCATE = 512


async def record_notification_event(
    *,
    storage_engine: StorageEngine,
    subject_kind: str,
    outcome: str,
    correlation_id: UUID | None,
    subject_id: UUID | None = None,
    failure_reason: str | None = None,
    context: dict[str, Any] | None = None,
    recorded_at: datetime | None = None,
) -> None:
    """Append one ``audit_log`` row for a notification listener event.

    ``subject_kind`` distinguishes ``notification_queue`` (enqueue / send)
    rows from ``notification_dlq`` (terminal failure) rows in the
    ``audit_log`` table — that lets a SQL JOIN trace one event from
    producer through dispatch to dead-letter without ambiguity.
    """

    payload: dict[str, Any] = {}
    if context:
        payload.update(context)
    if "error_message" in payload and isinstance(payload["error_message"], str):
        payload["error_message"] = payload["error_message"][:ERROR_MESSAGE_TRUNCATE]

    entry = AuditLogEntry(
        stage=AUDIT_STAGE,
        subject_kind=subject_kind,
        subject_id=subject_id,
        outcome=outcome,
        failure_reason=failure_reason,
        correlation_id=correlation_id,
        recorded_at=_ensure_utc(recorded_at or datetime.now(UTC)),
        context=payload,
    )
    async with transactional_session(storage_engine) as session:
        repo = AuditLogRepo(session)
        await repo.append(entry)


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
