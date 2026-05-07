"""``session_bias`` v0 handler.

Per ``docs/m2/scheduler_layer_contract.md`` §2.2 the cron table fires
``session_bias`` three times per ET day (London / NY AM / NY PM) to
refresh the session-tier narrative. The S2 listener owns alert wiring;
the handler is responsible for:

- Looking up the active session window (London / NY AM / NY PM) from the
  scheduled trigger time.
- Calling ``deps.session_bias_runner.run(session=..., correlation_id=...)``
  when wired and merging the runner-emitted metrics into ``JobResult``.
- Falling back to ``status="no_op"`` with a useful summary when the
  runner is not yet wired (the LLM session bias engine ships separately
  per ``bias_layer_contract.md`` §5; until that batch lands the cron
  job still books an audit row so downstream review surfaces can detect
  the run).

Idempotency: the handler reads ``audit_log`` for a same-session-window
``session_bias_run`` row before invoking the runner; per-session uniqueness
prevents APScheduler ``coalesce=True`` + restart recovery from double-running
the LLM.
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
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


JOB_NAME = "session_bias"
_AUDIT_STAGE = "scheduler"
_AUDIT_SUBJECT_KIND = "session_bias_run"

# Per ``config/schedule.yaml`` the three cron firings are at 02:00 / 07:00
# / 13:00 America/New_York; the handler maps the trigger time to the
# session label so audit rows + summaries stay legible.
_SESSION_WINDOWS: tuple[tuple[str, time], ...] = (
    ("london", time(hour=2, minute=0)),
    ("ny_am", time(hour=7, minute=0)),
    ("ny_pm", time(hour=13, minute=0)),
)


class Handler:
    """``session_bias`` scheduler handler — v0 form."""

    async def run(self, context: JobContext) -> JobResult:
        deps = context.deps
        started_at = _to_utc(context.invoked_at)
        session_label = _resolve_session_label(
            scheduled_run_time=context.scheduled_run_time,
            timezone=deps.system_context.timezone,
        )

        already_recorded = await _was_session_already_run(
            storage_engine=deps.storage_engine,
            timezone=deps.system_context.timezone,
            now=started_at,
            session=session_label,
        )
        if already_recorded:
            return JobResult(
                job_name=JOB_NAME,
                correlation_id=context.correlation_id,
                started_at=started_at,
                finished_at=started_at,
                status="skipped",
                summary=f"session_bias for {session_label} already computed today",
                metrics={
                    "idempotent_skip": 1,
                    "session": session_label,
                },
            )

        runner = _get_session_bias_runner(deps)
        if runner is None:
            return JobResult(
                job_name=JOB_NAME,
                correlation_id=context.correlation_id,
                started_at=started_at,
                finished_at=started_at,
                status="no_op",
                summary=(
                    f"session_bias_runner not wired in deps; awaiting "
                    f"INN-bias-session integration (session={session_label})"
                ),
                metrics={"runner_present": 0, "session": session_label},
            )

        runner_result = await runner.run(
            session=session_label,
            correlation_id=context.correlation_id,
        )
        finished_at = _to_utc(datetime.now(tz=UTC))

        await _record_completion_marker(
            storage_engine=deps.storage_engine,
            correlation_id=context.correlation_id,
            recorded_at=finished_at,
            session=session_label,
            summary=runner_result.summary,
        )

        merged_metrics: dict[str, int | float | str] = {
            "session": session_label,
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
    """Factory called once at process startup; deps unused by session_bias."""

    del deps
    return Handler()


def _get_session_bias_runner(deps: Any) -> Any | None:
    """Return ``deps.session_bias_runner`` when present.

    The deps envelope (``scheduler.deps.SchedulerDeps``) does not yet
    declare a ``session_bias_runner`` slot in v0 — the runner ships with
    INN-bias-session. ``getattr`` lets this handler be wired now and
    naturally pick up the runner when the deps envelope grows the slot
    without forcing a contract churn here.
    """

    return getattr(deps, "session_bias_runner", None)


def _resolve_session_label(*, scheduled_run_time: datetime, timezone: str) -> str:
    """Map the scheduled trigger time to the session label.

    The scheduled time is UTC-aware (per ``JobContext`` validator); we
    convert to the system timezone (``America/New_York`` by default)
    then look up the closest match in the cron table. If the time is
    not within a few minutes of any configured firing the handler
    treats it as ``unknown`` so the audit row still survives.
    """

    try:
        local_zone = ZoneInfo(timezone)
    except Exception:  # pragma: no cover - exotic tzdb absence
        local_zone = ZoneInfo("UTC")
    local_dt = scheduled_run_time.astimezone(local_zone)
    local_time = local_dt.time().replace(microsecond=0)
    for label, expected in _SESSION_WINDOWS:
        if abs(_minutes_between(local_time, expected)) <= 30:
            return label
    return "unknown"


def _minutes_between(left: time, right: time) -> int:
    left_total = left.hour * 60 + left.minute
    right_total = right.hour * 60 + right.minute
    return left_total - right_total


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


async def _was_session_already_run(
    *,
    storage_engine: StorageEngine,
    timezone: str,
    now: datetime,
    session: str,
) -> bool:
    since = _local_day_start_utc(now=now, timezone=timezone)
    async with transactional_session(storage_engine) as session_db:
        repo = AuditLogRepo(session_db)
        entries = await repo.fetch_by_stage(_AUDIT_STAGE, since=since, limit=200)
    for entry in entries:
        if entry.subject_kind != _AUDIT_SUBJECT_KIND:
            continue
        if entry.context.get("session") == session:
            return True
    return False


async def _record_completion_marker(
    *,
    storage_engine: StorageEngine,
    correlation_id: UUID,
    recorded_at: datetime,
    session: str,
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
            "session": session,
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
