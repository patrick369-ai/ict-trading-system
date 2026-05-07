"""``orderflow`` v0 handler.

Per ``docs/m2/scheduler_layer_contract.md`` §2.2 the cron table fires
``orderflow`` every 15 minutes during the trading day. The handler is a
thin scheduler-side wrapper:

- Fan out a periodic refresh tick to the orderflow engine through
  ``deps.engine_event_callback`` so the in-process consumer (when
  wired) can pull the freshest book-pressure + delta snapshots.
- Audit-log the tick to keep the cron firing visible while the engine
  rolls in (per spec §2.2 owner ``INN-orderflow``).
- Always return ``status="ok"`` with engine-event metrics; per spec
  §3.3 ``no_op`` is reserved for "no work" rather than "no listener".
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID

from ict_trader.scheduler.types import JobContext, JobResult
from ict_trader.storage.db import transactional_session
from ict_trader.storage.repositories import AuditLogRepo
from ict_trader.storage.types import AuditLogEntry

if TYPE_CHECKING:
    from ict_trader.storage.db import StorageEngine

__all__ = ["JOB_NAME", "Handler"]


JOB_NAME = "orderflow"
_AUDIT_STAGE = "scheduler"
_AUDIT_SUBJECT_KIND = "orderflow_run"
_REFRESH_EVENT_NAME = "orderflow_refresh_requested"


class Handler:
    """``orderflow`` scheduler handler — v0 form."""

    async def run(self, context: JobContext) -> JobResult:
        deps = context.deps
        started_at = _to_utc(context.invoked_at)

        callback = deps.engine_event_callback
        callback_present = callback is not None

        if callback_present:
            assert callback is not None  # mypy narrow
            await callback(
                {
                    "event": _REFRESH_EVENT_NAME,
                    "correlation_id": str(context.correlation_id),
                    "scheduled_run_time": context.scheduled_run_time.isoformat(),
                    "invoked_at": started_at.isoformat(),
                },
            )

        finished_at = _to_utc(datetime.now(tz=UTC))
        await _record_completion_marker(
            storage_engine=deps.storage_engine,
            correlation_id=context.correlation_id,
            recorded_at=finished_at,
            callback_present=callback_present,
        )

        summary = (
            "emitted orderflow refresh tick"
            if callback_present
            else "no engine_event_callback wired; tick recorded for audit only"
        )
        return JobResult(
            job_name=JOB_NAME,
            correlation_id=context.correlation_id,
            started_at=started_at,
            finished_at=finished_at,
            status="ok",
            summary=summary,
            metrics={
                "callback_present": int(callback_present),
                "tick_emitted": int(callback_present),
            },
        )


def build(deps: object) -> Handler:
    del deps
    return Handler()


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


async def _record_completion_marker(
    *,
    storage_engine: StorageEngine,
    correlation_id: UUID,
    recorded_at: datetime,
    callback_present: bool,
) -> None:
    entry = AuditLogEntry(
        stage=_AUDIT_STAGE,
        subject_kind=_AUDIT_SUBJECT_KIND,
        outcome="ok",
        correlation_id=correlation_id,
        recorded_at=recorded_at,
        context={
            "job_name": JOB_NAME,
            "callback_present": int(callback_present),
        },
    )
    async with transactional_session(storage_engine) as session_db:
        repo = AuditLogRepo(session_db)
        await repo.append(entry)
