"""``cost_report`` v0 handler.

Per ``docs/m2/scheduler_layer_contract.md`` §2.2 the cron table fires
``cost_report`` once per month on the 1st at 00:00 ET. The handler
aggregates LLM cost telemetry from ``llm_call_log`` for the previous
calendar month and books a single ``audit_log`` row containing the
totals so the cost dashboard / Patrick monthly review has a stable
data source while the dedicated cost engine ships
(``INN-llm-cost`` per spec §2.2 owner table).

When ``deps.llm_cost_runner`` is wired the handler delegates the
aggregation; otherwise it does an in-place ``SUM`` on
``llm_call_log.input_tokens`` / ``output_tokens`` so the report is
useful even before the dedicated runner lands.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from ict_trader.scheduler.types import JobContext, JobResult
from ict_trader.storage.db import transactional_session
from ict_trader.storage.models.llm_call_log import LLMCallLogORM
from ict_trader.storage.repositories import AuditLogRepo
from ict_trader.storage.types import AuditLogEntry

if TYPE_CHECKING:
    from ict_trader.storage.db import StorageEngine

__all__ = ["JOB_NAME", "Handler"]


JOB_NAME = "cost_report"
_AUDIT_STAGE = "scheduler"
_AUDIT_SUBJECT_KIND = "cost_report_run"


class Handler:
    """``cost_report`` scheduler handler — v0 form."""

    async def run(self, context: JobContext) -> JobResult:
        deps = context.deps
        started_at = _to_utc(context.invoked_at)
        report_month = _resolve_report_month(
            scheduled_run_time=context.scheduled_run_time,
            timezone=deps.system_context.timezone,
        )

        already_recorded = await _was_month_already_recorded(
            storage_engine=deps.storage_engine,
            report_month=report_month,
            now=started_at,
        )
        if already_recorded:
            return JobResult(
                job_name=JOB_NAME,
                correlation_id=context.correlation_id,
                started_at=started_at,
                finished_at=started_at,
                status="skipped",
                summary=f"cost_report for {report_month.isoformat()} already executed",
                metrics={
                    "idempotent_skip": 1,
                    "report_month": report_month.isoformat(),
                },
            )

        runner = _get_cost_runner(deps)
        if runner is not None:
            runner_result = await runner.run_monthly(
                report_month=report_month,
                correlation_id=context.correlation_id,
            )
            summary = runner_result.summary
            extra_metrics = dict(runner_result.metrics)
            extra_metrics["runner_present"] = 1
        else:
            summary, extra_metrics = await _aggregate_costs_inline(
                storage_engine=deps.storage_engine,
                report_month=report_month,
                timezone=deps.system_context.timezone,
            )
            extra_metrics["runner_present"] = 0

        finished_at = _to_utc(datetime.now(tz=UTC))
        await _record_completion_marker(
            storage_engine=deps.storage_engine,
            correlation_id=context.correlation_id,
            recorded_at=finished_at,
            report_month=report_month,
            summary=summary,
            metrics=extra_metrics,
        )

        merged_metrics: dict[str, int | float | str] = {
            "report_month": report_month.isoformat(),
        }
        merged_metrics.update(extra_metrics)

        return JobResult(
            job_name=JOB_NAME,
            correlation_id=context.correlation_id,
            started_at=started_at,
            finished_at=finished_at,
            status="ok",
            summary=summary,
            metrics=merged_metrics,
        )


def build(deps: object) -> Handler:
    del deps
    return Handler()


def _get_cost_runner(deps: Any) -> Any | None:
    return getattr(deps, "llm_cost_runner", None)


def _resolve_report_month(*, scheduled_run_time: datetime, timezone: str) -> date:
    """Return the first day of the *previous* calendar month.

    The cron fires on the 1st at 00:00 ET; the report covers the month
    that just closed, so we step one day back from the local midnight to
    land inside the previous month and snap to its first day.
    """

    try:
        local_zone = ZoneInfo(timezone)
    except Exception:  # pragma: no cover - exotic tzdb absence
        local_zone = ZoneInfo("UTC")
    local_dt = scheduled_run_time.astimezone(local_zone)
    one_day_back = local_dt.date() - timedelta(days=1)
    return one_day_back.replace(day=1)


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _month_bounds_utc(*, report_month: date, timezone: str) -> tuple[datetime, datetime]:
    try:
        local_zone = ZoneInfo(timezone)
    except Exception:  # pragma: no cover - exotic tzdb absence
        local_zone = ZoneInfo("UTC")
    start_local = datetime.combine(report_month, datetime.min.time(), tzinfo=local_zone)
    if report_month.month == 12:
        next_month = report_month.replace(year=report_month.year + 1, month=1)
    else:
        next_month = report_month.replace(month=report_month.month + 1)
    end_local = datetime.combine(next_month, datetime.min.time(), tzinfo=local_zone)
    return start_local.astimezone(UTC), end_local.astimezone(UTC)


async def _was_month_already_recorded(
    *,
    storage_engine: StorageEngine,
    report_month: date,
    now: datetime,
) -> bool:
    since = now - timedelta(days=40)
    async with transactional_session(storage_engine) as session_db:
        repo = AuditLogRepo(session_db)
        entries = await repo.fetch_by_stage(_AUDIT_STAGE, since=since, limit=400)
    target = report_month.isoformat()
    for entry in entries:
        if entry.subject_kind != _AUDIT_SUBJECT_KIND:
            continue
        if entry.context.get("report_month") == target:
            return True
    return False


async def _aggregate_costs_inline(
    *,
    storage_engine: StorageEngine,
    report_month: date,
    timezone: str,
) -> tuple[str, dict[str, int | float | str]]:
    """Sum llm_call_log tokens / row count for the month bounds."""

    start_utc, end_utc = _month_bounds_utc(
        report_month=report_month,
        timezone=timezone,
    )
    stmt = select(
        func.count(LLMCallLogORM.id),
        func.coalesce(func.sum(LLMCallLogORM.input_tokens), 0),
        func.coalesce(func.sum(LLMCallLogORM.output_tokens), 0),
    ).where(
        LLMCallLogORM.recorded_at >= start_utc,
        LLMCallLogORM.recorded_at < end_utc,
    )
    async with transactional_session(storage_engine) as session_db:
        result = await session_db.execute(stmt)
        row = result.one()
    call_count = int(row[0] or 0)
    input_tokens = int(row[1] or 0)
    output_tokens = int(row[2] or 0)
    summary = (
        f"cost_report month={report_month.isoformat()} calls={call_count} "
        f"input_tokens={input_tokens} output_tokens={output_tokens}"
    )
    metrics: dict[str, int | float | str] = {
        "calls": call_count,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
    }
    return summary, metrics


async def _record_completion_marker(
    *,
    storage_engine: StorageEngine,
    correlation_id: UUID,
    recorded_at: datetime,
    report_month: date,
    summary: str,
    metrics: dict[str, int | float | str],
) -> None:
    context_payload: dict[str, Any] = {
        "job_name": JOB_NAME,
        "report_month": report_month.isoformat(),
        "summary": summary[:512],
    }
    context_payload.update({k: v for k, v in metrics.items() if k != "report_month"})
    entry = AuditLogEntry(
        stage=_AUDIT_STAGE,
        subject_kind=_AUDIT_SUBJECT_KIND,
        outcome="ok",
        correlation_id=correlation_id,
        recorded_at=recorded_at,
        context=context_payload,
    )
    async with transactional_session(storage_engine) as session_db:
        repo = AuditLogRepo(session_db)
        await repo.append(entry)
