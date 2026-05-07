"""``weekly_review`` v0 handler.

Per ``docs/m2/scheduler_layer_contract.md`` §2.2 the cron table fires
``weekly_review`` every Friday at 17:00 ET. The handler shape mirrors
``daily_review`` — call ``deps.review_runner.run_weekly_review(...)``
when wired, otherwise audit the cron tick and return ``no_op``. The
trading-week label is the ISO-week ``YYYY-Www`` form so the audit row
can be queried unambiguously.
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


JOB_NAME = "weekly_review"
_AUDIT_STAGE = "scheduler"
_AUDIT_SUBJECT_KIND = "weekly_review_run"


class Handler:
    """``weekly_review`` scheduler handler — v0 form."""

    async def run(self, context: JobContext) -> JobResult:
        deps = context.deps
        started_at = _to_utc(context.invoked_at)
        trading_week_label = _resolve_trading_week_label(
            scheduled_run_time=context.scheduled_run_time,
            timezone=deps.system_context.timezone,
        )

        already_recorded = await _was_already_recorded(
            storage_engine=deps.storage_engine,
            week_label=trading_week_label,
            now=started_at,
        )
        if already_recorded:
            return JobResult(
                job_name=JOB_NAME,
                correlation_id=context.correlation_id,
                started_at=started_at,
                finished_at=started_at,
                status="skipped",
                summary=f"weekly_review for {trading_week_label} already executed",
                metrics={
                    "idempotent_skip": 1,
                    "trading_week": trading_week_label,
                },
            )

        runner = _get_review_runner(deps)
        if runner is None:
            await _record_completion_marker(
                storage_engine=deps.storage_engine,
                correlation_id=context.correlation_id,
                recorded_at=started_at,
                week_label=trading_week_label,
                summary="review_runner not wired; cron fired and recorded",
            )
            return JobResult(
                job_name=JOB_NAME,
                correlation_id=context.correlation_id,
                started_at=started_at,
                finished_at=started_at,
                status="no_op",
                summary=(
                    "review_runner not wired in deps; cron tick audited "
                    "and deferred to INN-trade-review"
                ),
                metrics={
                    "runner_present": 0,
                    "trading_week": trading_week_label,
                },
            )

        runner_result = await runner.run_weekly_review(
            week_label=trading_week_label,
            correlation_id=context.correlation_id,
        )
        finished_at = _to_utc(datetime.now(tz=UTC))
        await _record_completion_marker(
            storage_engine=deps.storage_engine,
            correlation_id=context.correlation_id,
            recorded_at=finished_at,
            week_label=trading_week_label,
            summary=runner_result.summary,
        )

        merged_metrics: dict[str, int | float | str] = {
            "trading_week": trading_week_label,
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
    return getattr(deps, "review_runner", None)


def _resolve_trading_week_label(*, scheduled_run_time: datetime, timezone: str) -> str:
    try:
        local_zone = ZoneInfo(timezone)
    except Exception:  # pragma: no cover - exotic tzdb absence
        local_zone = ZoneInfo("UTC")
    local_dt = scheduled_run_time.astimezone(local_zone).date()
    iso_year, iso_week, _ = local_dt.isocalendar()
    return f"{iso_year:04d}-W{iso_week:02d}"


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


async def _was_already_recorded(
    *,
    storage_engine: StorageEngine,
    week_label: str,
    now: datetime,
) -> bool:
    # Look 14 days back to safely cover the whole trading week even if
    # the scheduler restart happens after a cross-midnight delay.
    since = now - timedelta(days=14)
    async with transactional_session(storage_engine) as session_db:
        repo = AuditLogRepo(session_db)
        entries = await repo.fetch_by_stage(_AUDIT_STAGE, since=since, limit=400)
    for entry in entries:
        if entry.subject_kind != _AUDIT_SUBJECT_KIND:
            continue
        if entry.context.get("trading_week") == week_label:
            return True
    return False


async def _record_completion_marker(
    *,
    storage_engine: StorageEngine,
    correlation_id: UUID,
    recorded_at: datetime,
    week_label: str,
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
            "trading_week": week_label,
            "summary": summary[:512],
        },
    )
    async with transactional_session(storage_engine) as session_db:
        repo = AuditLogRepo(session_db)
        await repo.append(entry)


_ = date  # keep ``date`` import documented for future runner integration
