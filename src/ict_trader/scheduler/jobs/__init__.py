"""Scheduler ``jobs`` package — wires v0 handlers into a ``JobRegistry``.

Per ``docs/m2/scheduler_layer_contract.md`` §2.2 + §2.3:

- v0 ready handlers (``daily_bias`` / ``health_check`` / ``ny_flatten``)
  remain in same-named modules in this package.
- INN-189 promotes the previously-pending handlers
  (``session_bias`` / ``orderflow`` / ``daily_review`` / ``weekly_review`` /
  ``cost_report``) to real-but-runner-optional implementations: every
  cron firing now executes a module-level ``Handler.run`` that audits
  the tick, calls into ``deps.<runner>`` when wired, and returns
  ``status="no_op"`` (rather than ``pending_skip``) when the downstream
  runner is still pending. ``PendingHandler`` is no longer registered
  for any yaml-listed job; it remains importable for future wiring.
- ``build_registry(deps)`` is called once at process startup by the S2
  lifecycle service and returns the populated ``JobRegistry`` ready to
  hand to ``run_job_by_name``.
"""

from __future__ import annotations

from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.handlers import PendingHandler
from ict_trader.scheduler.jobs import (
    cost_report,
    daily_bias,
    daily_review,
    health_check,
    ny_flatten,
    orderflow,
    session_bias,
    weekly_review,
)
from ict_trader.scheduler.registry import JobRegistry

__all__ = ["PENDING_JOB_OWNERS", "READY_JOB_BUILDERS", "build_registry"]


# Keep the (job_name, build) wiring centralized so ``build_registry``
# stays small. Each ready job module exports ``JOB_NAME`` + ``build``.
READY_JOB_BUILDERS = (
    (daily_bias.JOB_NAME, daily_bias.build),
    (health_check.JOB_NAME, health_check.build),
    (ny_flatten.JOB_NAME, ny_flatten.build),
    (session_bias.JOB_NAME, session_bias.build),
    (orderflow.JOB_NAME, orderflow.build),
    (daily_review.JOB_NAME, daily_review.build),
    (weekly_review.JOB_NAME, weekly_review.build),
    (cost_report.JOB_NAME, cost_report.build),
)


# Per spec §2.2 yaml table — owner_issue tracks the downstream INN-EXEC
# issue responsible for wiring the optional ``deps.<runner>`` slot each
# scheduler-side handler delegates to. The scheduler-side handler is
# fully implemented at this point; the entry below points at the
# integration / engine work, not at any remaining handler skeleton.
PENDING_JOB_OWNERS: dict[str, str] = {
    "session_bias": "INN-bias-session",
    "orderflow": "INN-orderflow",
    "daily_review": "INN-trade-review",
    "weekly_review": "INN-trade-review",
    "cost_report": "INN-llm-cost",
}


def build_registry(deps: SchedulerDeps) -> JobRegistry:
    """Construct + populate the v0 ``JobRegistry``.

    Registers every ready handler from :data:`READY_JOB_BUILDERS`, then
    falls back to ``PendingHandler`` for any yaml-listed job that does
    not have a real builder yet. INN-189 left the fallback in place
    purely as a guard rail for future yaml additions; in v0 every
    yaml-listed job has a real handler.
    """

    registry = JobRegistry()
    ready_names: set[str] = set()
    for job_name, builder in READY_JOB_BUILDERS:
        registry.register(job_name, builder(deps))
        ready_names.add(job_name)

    for entry in deps.schedule_config.jobs:
        if entry.job_name in ready_names:
            continue
        owner = PENDING_JOB_OWNERS.get(entry.job_name)
        registry.register(
            entry.job_name,
            PendingHandler(entry.job_name, owner_issue=owner),
        )
    return registry
