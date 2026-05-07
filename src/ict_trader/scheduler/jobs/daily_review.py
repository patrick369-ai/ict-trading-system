"""``daily_review`` v0 handler.

Per ``docs/m2/scheduler_layer_contract.md`` §2.2 the cron table fires
``daily_review`` once per ET day at 16:00. The handler:

- Computes the local trading day ``YYYY-MM-DD`` from the trigger time.
- If a ``deps.review_runner`` is present, calls
  ``await review_runner.run_daily_review(trading_day=..., correlation_id=...)``
  to drive the post-trade review engine (per ``review_engine_spec.md``).
- Falls back to ``status="no_op"`` with a clear summary when the runner
  is not yet wired so the cron firing audits the run without blocking
  daemon health.
- Idempotency check via ``audit_log`` ``daily_review_run`` row stamped
  with the trading day in ``context``.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID
from zoneinfo import ZoneInfo

from ict_trader.scheduler.types import JobContext, JobResult
from ict_trader.storage.db import transactional_session
from ict_trader.storage.repositories import AuditLogRepo
from ict_trader.storage.types import AuditLogEntry

if TYPE_CHECKING:
    from ict_trader.storage.db import StorageEngine

__all__ = ["JOB_NAME", "Handler"]


JOB_NAME = "daily_review"
_AUDIT_STAGE = "scheduler"
_AUDIT_SUBJECT_KIND = "daily_review_run"


class Handler:
    """``daily_review`` scheduler handler — v0 form."""

    async def run(self, context: JobContext) -> JobResult:
        deps = context.deps
        started_at = _to_utc(context.invoked_at)
        trading_day = _resolve_trading_day(
            scheduled_run_time=context.scheduled_run_time,
            timezone=deps.system_context.timezone,
        )

        already_recorded = await _was_already_recorded(
            storage_engine=deps.storage_engine,
            timezone=deps.system_context.timezone,
            now=started_at,
            trading_day=trading_day,
        )
        if already_recorded:
            return JobResult(
                job_name=JOB_NAME,
                correlation_id=context.correlation_id,
                started_at=started_at,
                finished_at=started_at,
                status="skipped",
                summary=f"daily_review for {trading_day} already executed",
                metrics={"idempotent_skip": 1, "trading_day": trading_day.isoformat()},
            )

        runner = _get_review_runner(deps)
        if runner is None:
            await _record_completion_marker(
                storage_engine=deps.storage_engine,
                correlation_id=context.correlation_id,
                recorded_at=started_at,
                trading_day=trading_day,
                summary="review_runner not wired; cron fired and recorded",
            )
            return JobResult(
                job_name=JOB_NAME,
                correlation_id=context.correlation_id,
                started_at=started_at,
                finished_at=started_at,
                status="no_op",
                summary=(
                    "review_runner not wired in deps; cron tick audited and "
                    "deferred to INN-trade-review"
                ),
                metrics={
                    "runner_present": 0,
                    "trading_day": trading_day.isoformat(),
                },
            )

        runner_result = await runner.run_daily_review(
            trading_day=trading_day,
            correlation_id=context.correlation_id,
        )
        finished_at = _to_utc(datetime.now(tz=UTC))
        await _record_completion_marker(
            storage_engine=deps.storage_engine,
            correlation_id=context.correlation_id,
            recorded_at=finished_at,
            trading_day=trading_day,
            summary=runner_result.summary,
        )

        merged_metrics: dict[str, int | float | str] = {
            "trading_day": trading_day.isoformat(),
            "runner_present": 1,
        }
        merged_metrics.update(runner_result.metrics)
        return JobResult(
            job_name=JOB_NAME,
            correlation_id=context.correlation_id,
            started_at=started_at,
            finished_at=finished_at,
            status="ok",
            summary=runner_result.summary,
            metrics=merged_metrics,
        )


def build(deps: object) -> Handler:
    del deps
    return Handler()


def _get_review_runner(deps: Any) -> Any | None:
    """Return ``deps.review_runner`` when wired, else ``None``."""

    return getattr(deps, "review_runner", None)


def _resolve_trading_day(*, scheduled_run_time: datetime, timezone: str) -> date:
    try:
        local_zone = ZoneInfo(timezone)
    except Exception:  # pragma: no cover - exotic tzdb absence
        local_zone = ZoneInfo("UTC")
    return scheduled_run_time.astimezone(local_zone).date()


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


async def _was_already_recorded(
    *,
    storage_engine: StorageEngine,
    timezone: str,
    now: datetime,
    trading_day: date,
) -> bool:
    since = _local_day_start_utc(now=now, timezone=timezone)
    async with transactional_session(storage_engine) as session_db:
        repo = AuditLogRepo(session_db)
        entries = await repo.fetch_by_stage(_AUDIT_STAGE, since=since, limit=200)
    target = trading_day.isoformat()
    for entry in entries:
        if entry.subject_kind != _AUDIT_SUBJECT_KIND:
            continue
        if entry.context.get("trading_day") == target:
            return True
    return False


async def _record_completion_marker(
    *,
    storage_engine: StorageEngine,
    correlation_id: UUID,
    recorded_at: datetime,
    trading_day: date,
    summary: str,
) -> None:
    entry = AuditLogEntry(
        stage=_AUDIT_STAGE,
        subject_kind=_AUDIT_SUBJECT_KIND,
        outcome="ok",
        correlation_id=correlation_id,
        recorded_at=recorded_at,
        context={
            "job_name": JOB_NAME,
            "trading_day": trading_day.isoformat(),
            "summary": summary[:512],
        },
    )
    async with transactional_session(storage_engine) as session_db:
        repo = AuditLogRepo(session_db)
        await repo.append(entry)


def _local_day_start_utc(*, now: datetime, timezone: str) -> datetime:
    try:
        local_zone = ZoneInfo(timezone)
    except Exception:  # pragma: no cover - exotic tzdb absence
        local_zone = ZoneInfo("UTC")
    local_now = now.astimezone(local_zone)
    local_day_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    day_start_utc = local_day_start.astimezone(UTC)
    return min(day_start_utc, now - timedelta(hours=24))
