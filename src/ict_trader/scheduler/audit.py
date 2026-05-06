"""``audit_log`` writer for scheduler listener events.

Per ``docs/m2/scheduler_layer_contract.md`` §8.2 every listener fire
appends one row to the cross-stage ``audit_log`` table with
``stage="scheduler"``. The helper is async because it goes through
``transactional_session`` + :class:`AuditLogRepo` like every other
storage caller.

The helper is intentionally narrow: a single write per call. Listener
code already short-circuits on missing storage / mock storage in tests,
so this file does not own retry / batching semantics.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from ict_trader.storage.db import StorageEngine, transactional_session
from ict_trader.storage.repositories import AuditLogRepo
from ict_trader.storage.types import AuditLogEntry

__all__ = ["AUDIT_STAGE", "record_scheduler_event"]


AUDIT_STAGE = "scheduler"
_ERROR_MESSAGE_TRUNCATE = 512


async def record_scheduler_event(
    *,
    storage_engine: StorageEngine,
    event_kind: str,
    job_name: str,
    outcome: str,
    correlation_id: UUID | None = None,
    recorded_at: datetime | None = None,
    context: dict[str, Any] | None = None,
    error_class: str | None = None,
    error_message: str | None = None,
) -> None:
    """Append one ``audit_log`` row for a scheduler listener event.

    ``error_message`` is truncated to 512 characters per spec §8.2 to
    avoid leaking secrets / PII via long stack traces. Callers that need
    the full traceback rely on structlog (which never writes to PG).
    """

    payload: dict[str, Any] = {"job_name": job_name}
    if context:
        payload.update(context)
    if error_class is not None:
        payload["error_class"] = error_class
    if error_message is not None:
        payload["error_message"] = error_message[:_ERROR_MESSAGE_TRUNCATE]

    entry = AuditLogEntry(
        stage=AUDIT_STAGE,
        subject_kind=event_kind,
        outcome=outcome,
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
