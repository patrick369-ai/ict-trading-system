"""``ny_flatten`` v0 handler (v4 drop-Redis form).

Per ``docs/m2/scheduler_layer_contract.md`` §3.5.3, with the v4 drift
cleanup folded in:

- v3 spec used Redis for both idempotent skip
  (``cache:other:ny_flatten:<YYYY-MM-DD>``) and the fallback flatten
  request (``redis_pubsub.publish("events:position:flatten_request", ...)``).
  v4 drops Redis from MVP, so:

  - Idempotent skip uses ``audit_log`` (``stage="scheduler"``,
    ``subject_kind="ny_flatten_run"``).
  - Fallback path emits via ``deps.engine_event_callback`` (in-process
    asyncio callback) instead of ``redis_pubsub``. The payload still
    carries ``event="ny_flatten_requested"`` so future consumers can
    pivot the wire format without touching the scheduler.

- ``deps.position_manager`` is the preferred path: when wired, the
  handler calls ``flatten_all_open_positions(reason="ny_eod_flatten")``
  directly. ``trade_manager`` will land that interface in a separate
  INN-EXEC issue; until then the fallback path keeps cron coverage
  alive without bouncing the EOD risk control on a missing dep.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID
from zoneinfo import ZoneInfo

from ict_trader.scheduler.types import JobContext, JobResult
from ict_trader.storage.db import transactional_session
from ict_trader.storage.repositories import AuditLogRepo
from ict_trader.storage.types import AuditLogEntry

if TYPE_CHECKING:
    from ict_trader.storage.db import StorageEngine

__all__ = ["JOB_NAME", "Handler"]


JOB_NAME = "ny_flatten"
_AUDIT_STAGE = "scheduler"
_AUDIT_SUBJECT_KIND = "ny_flatten_run"
_FLATTEN_REASON = "ny_eod_flatten"
_FALLBACK_EVENT_NAME = "ny_flatten_requested"


class Handler:
    """``ny_flatten`` scheduler handler — v4 form (no Redis)."""

    async def run(self, context: JobContext) -> JobResult:
        deps = context.deps
        started_at = _to_utc(context.invoked_at)

        already_flattened = await _was_already_flattened_today(
            storage_engine=deps.storage_engine,
            timezone=deps.system_context.timezone,
            now=started_at,
        )
        if already_flattened:
            return JobResult(
                job_name=JOB_NAME,
                correlation_id=context.correlation_id,
                started_at=started_at,
                finished_at=started_at,
                status="skipped",
                summary="already flattened today",
                metrics={"idempotent_skip": 1, "fallback_path": 0},
            )

        position_manager = deps.position_manager
        if position_manager is not None:
            count = await position_manager.flatten_all_open_positions(
                reason=_FLATTEN_REASON,
            )
            await _record_completion_marker(
                storage_engine=deps.storage_engine,
                correlation_id=context.correlation_id,
                recorded_at=started_at,
                summary=f"flattened {count} open positions",
            )
            return JobResult(
                job_name=JOB_NAME,
                correlation_id=context.correlation_id,
                started_at=started_at,
                finished_at=started_at,
                status="ok",
                summary=f"flattened {count} open positions",
                metrics={"fallback_path": 0, "positions_flattened": int(count)},
            )

        callback = deps.engine_event_callback
        if callback is None:
            return JobResult(
                job_name=JOB_NAME,
                correlation_id=context.correlation_id,
                started_at=started_at,
                finished_at=started_at,
                status="no_op",
                summary=(
                    "neither position_manager nor engine_event_callback wired; "
                    "no flatten path available"
                ),
                metrics={"fallback_path": 1, "callback_present": 0},
            )

        await callback(
            {
                "event": _FALLBACK_EVENT_NAME,
                "reason": _FLATTEN_REASON,
                "correlation_id": str(context.correlation_id),
                "scheduled_run_time": context.scheduled_run_time.isoformat(),
            },
        )
        await _record_completion_marker(
            storage_engine=deps.storage_engine,
            correlation_id=context.correlation_id,
            recorded_at=started_at,
            summary="emitted flatten request; awaiting trade_manager handler",
        )
        return JobResult(
            job_name=JOB_NAME,
            correlation_id=context.correlation_id,
            started_at=started_at,
            finished_at=started_at,
            status="ok",
            summary="emitted flatten request; awaiting trade_manager handler",
            metrics={"fallback_path": 1, "callback_present": 1},
        )


def build(deps: object) -> Handler:
    del deps
    return Handler()


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


async def _was_already_flattened_today(
    *,
    storage_engine: StorageEngine,
    timezone: str,
    now: datetime,
) -> bool:
    since = _local_day_start_utc(now=now, timezone=timezone)
    async with transactional_session(storage_engine) as session:
        repo = AuditLogRepo(session)
        entries = await repo.fetch_by_stage(_AUDIT_STAGE, since=since, limit=100)
    return any(entry.subject_kind == _AUDIT_SUBJECT_KIND for entry in entries)


async def _record_completion_marker(
    *,
    storage_engine: StorageEngine,
    correlation_id: UUID,
    recorded_at: datetime,
    summary: str,
) -> None:
    entry = AuditLogEntry(
        stage=_AUDIT_STAGE,
        subject_kind=_AUDIT_SUBJECT_KIND,
        outcome="ok",
        correlation_id=correlation_id,
        recorded_at=recorded_at,
        context={"job_name": JOB_NAME, "summary": summary[:512]},
    )
    async with transactional_session(storage_engine) as session:
        repo = AuditLogRepo(session)
        await repo.append(entry)


def _local_day_start_utc(*, now: datetime, timezone: str) -> datetime:
    try:
        local_zone = ZoneInfo(timezone)
    except Exception:  # pragma: no cover - exotic tzdb absence
        local_zone = ZoneInfo("UTC")
    local_now = now.astimezone(local_zone)
    local_day_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    return local_day_start.astimezone(UTC)
