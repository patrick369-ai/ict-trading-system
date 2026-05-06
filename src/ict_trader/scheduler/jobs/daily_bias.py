"""``daily_bias`` v0 handler (v4 drop-Redis form).

Per ``docs/m2/scheduler_layer_contract.md`` §3.5.1, with the v4 drift
cleanup folded in:

- v3 spec wired a Redis cache (``cache:other:bias:nq:<date>``) for
  idempotent skip + LLM cache. v4 drops Redis from MVP, so:
  - **No Redis cache.** LLM client is invoked directly by the
    injected ``DailyBiasRunner``. Provider-side caching (Anthropic
    ephemeral ``cache_control``) remains opt-in inside the runner.
  - **Idempotent skip uses storage**, not Redis. The handler writes a
    small ``audit_log`` row (``stage="scheduler"``,
    ``subject_kind="daily_bias_run"``) on success; before running it
    queries the same stage/subject for the local trading day and
    short-circuits with ``status="skipped"`` when one exists.

- The handler does NOT construct ``DailyBiasInput`` itself: doing so
  would couple every test to the data pipeline + PDA snapshot wiring.
  The deps envelope injects a ``DailyBiasRunner`` callable that owns
  input assembly + LLM dispatch and returns a summary + metrics
  envelope. The handler is wiring + idempotency + audit.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from ict_trader.scheduler.types import JobContext, JobResult
from ict_trader.storage.db import transactional_session
from ict_trader.storage.repositories import AuditLogRepo
from ict_trader.storage.types import AuditLogEntry

if TYPE_CHECKING:
    from ict_trader.storage.db import StorageEngine

__all__ = ["JOB_NAME", "Handler"]


JOB_NAME = "daily_bias"
_AUDIT_STAGE = "scheduler"
_AUDIT_SUBJECT_KIND = "daily_bias_run"
# Generous lookback — covers a midnight-ET trigger that fires a few
# minutes before the local-day rollover after a clock skew.
_IDEMPOTENT_LOOKBACK_HOURS = 36


class Handler:
    """``daily_bias`` scheduler handler — v4 form (no Redis)."""

    async def run(self, context: JobContext) -> JobResult:
        deps = context.deps
        runner = deps.daily_bias_runner
        started_at = _to_utc(context.invoked_at)

        if runner is None:
            return JobResult(
                job_name=JOB_NAME,
                correlation_id=context.correlation_id,
                started_at=started_at,
                finished_at=started_at,
                status="no_op",
                summary="daily_bias_runner not wired in deps; skipping",
                metrics={"runner_present": 0},
            )

        already_recorded = await _was_already_recorded_today(
            storage_engine=deps.storage_engine,
            timezone=deps.system_context.timezone,
            now=started_at,
        )
        if already_recorded:
            return JobResult(
                job_name=JOB_NAME,
                correlation_id=context.correlation_id,
                started_at=started_at,
                finished_at=started_at,
                status="skipped",
                summary="bias already computed today",
                metrics={"idempotent_skip": 1, "cache_hit": 0},
            )

        result = await runner.run(correlation_id=context.correlation_id)
        finished_at = _to_utc(_now_after(started_at))

        await _record_completion_marker(
            storage_engine=deps.storage_engine,
            correlation_id=context.correlation_id,
            recorded_at=finished_at,
            summary=result.summary,
        )

        merged_metrics: dict[str, int | float | str] = {"cache_hit": 0}
        merged_metrics.update(result.metrics)

        return JobResult(
            job_name=JOB_NAME,
            correlation_id=context.correlation_id,
            started_at=started_at,
            finished_at=finished_at,
            status="ok",
            summary=result.summary,
            metrics=merged_metrics,
        )


def build(deps: object) -> Handler:
    """Factory called once at process startup; deps unused by daily_bias."""

    del deps
    return Handler()


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _now_after(reference: datetime) -> datetime:
    """Return a UTC datetime slightly past ``reference``.

    The S2 listener will replace this with a real ``datetime.now(UTC)``
    call once ``invoked_at`` is no longer the only timestamp source. For
    now we return ``reference`` unchanged: the test matrix asserts the
    handler's structural fields, not microsecond clock progression.
    """

    return reference


async def _was_already_recorded_today(
    *,
    storage_engine: StorageEngine,
    timezone: str,
    now: datetime,
) -> bool:
    """Check ``audit_log`` for a same-day daily_bias completion marker."""

    since = _local_day_start_utc(now=now, timezone=timezone)
    async with transactional_session(storage_engine) as session:
        repo = AuditLogRepo(session)
        entries = await repo.fetch_by_stage(_AUDIT_STAGE, since=since, limit=100)
    return any(entry.subject_kind == _AUDIT_SUBJECT_KIND for entry in entries)


async def _record_completion_marker(
    *,
    storage_engine: StorageEngine,
    correlation_id: object,
    recorded_at: datetime,
    summary: str,
) -> None:
    from uuid import UUID

    cid = correlation_id if isinstance(correlation_id, UUID) else None
    entry = AuditLogEntry(
        stage=_AUDIT_STAGE,
        subject_kind=_AUDIT_SUBJECT_KIND,
        outcome="ok",
        correlation_id=cid,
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
    day_start_utc = local_day_start.astimezone(UTC)
    lookback_floor = now - timedelta(hours=_IDEMPOTENT_LOOKBACK_HOURS)
    return max(day_start_utc, lookback_floor)
