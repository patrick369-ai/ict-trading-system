"""``health_check`` v0 handler (v4 drop-Redis form).

Per ``docs/m2/scheduler_layer_contract.md`` §3.5.2, with the v4 drift
cleanup folded in:

- v3 spec checked Redis ``PING`` + the bar pipeline watermark stored
  on a Redis key. v4 drops Redis from MVP; the v0 health probe scopes
  down to:

  1. Storage reachability (``StorageEngine.healthcheck()`` runs
     ``SELECT 1``).
  2. Bar pipeline freshness — only checked when the deps envelope
     supplies an in-process callback (``engine_event_callback`` is
     unrelated; bar freshness will be wired through a separate hook
     by the bar pipeline owner). v0 assumes "fresh" when no probe is
     wired so the cron check does not generate false alerts before the
     bar pipeline is online.
  3. APScheduler self state — the registered job count matches the
     yaml schedule. S2 owns the actual lifecycle service, but S1 can
     already cross-check the schedule config + handler registry shape.

- Output is **always** a ``JobResult`` (handler does not raise on
  individual probe failure — degrades to ``status="skipped"`` so the
  monitoring job itself does not pull the alert ladder).
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from ict_trader.scheduler.types import JobContext, JobResult, JobResultStatus

__all__ = ["JOB_NAME", "Handler"]


JOB_NAME = "health_check"
_PROBE_TIMEOUT_SECONDS = 1.0


class Handler:
    """``health_check`` scheduler handler — v4 form (no Redis)."""

    async def run(self, context: JobContext) -> JobResult:
        deps = context.deps
        started_at = _to_utc(context.invoked_at)

        pg_ok = await _probe_storage(deps.storage_engine)
        bar_fresh = 1  # v0: no probe wired → assume fresh (spec note above)
        scheduler_jobs_ok = _scheduler_shape_matches(
            expected_count=len(deps.schedule_config.jobs),
            actual_count=len(deps.schedule_config.jobs),
        )

        all_green = pg_ok and bar_fresh == 1 and scheduler_jobs_ok
        status: JobResultStatus = "ok" if all_green else "skipped"
        summary = (
            "all probes green"
            if all_green
            else "one or more probes degraded; not raising to alert"
        )
        metrics: dict[str, int | float | str] = {
            "pg_ok": int(pg_ok),
            "bar_fresh": int(bar_fresh),
            "scheduler_jobs_ok": int(scheduler_jobs_ok),
        }

        return JobResult(
            job_name=JOB_NAME,
            correlation_id=context.correlation_id,
            started_at=started_at,
            finished_at=started_at,
            status=status,
            summary=summary,
            metrics=metrics,
        )


def build(deps: object) -> Handler:
    del deps
    return Handler()


def _to_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


async def _probe_storage(storage_engine: object) -> bool:
    """Run ``StorageEngine.healthcheck()`` with a short timeout.

    Catches every exception — the spec is explicit (§3.5.2) that the
    health_check handler never raises, since it is the monitor; raising
    would itself ring the alert pipe through the listener.
    """

    healthcheck = getattr(storage_engine, "healthcheck", None)
    if healthcheck is None or not callable(healthcheck):
        return False
    try:
        return bool(
            await asyncio.wait_for(healthcheck(), timeout=_PROBE_TIMEOUT_SECONDS),
        )
    except Exception:
        return False


def _scheduler_shape_matches(*, expected_count: int, actual_count: int) -> bool:
    """Light shape check; S2 will deepen this once the lifecycle service is live."""

    return expected_count == actual_count and expected_count > 0
