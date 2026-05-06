"""Scheduler ``jobs`` package — wires v0 handlers into a ``JobRegistry``.

Per ``docs/m2/scheduler_layer_contract.md`` §2.2 + §2.3:

- v0 ready handlers (``daily_bias`` / ``health_check`` / ``ny_flatten``)
  live in same-named modules in this package.
- v0 pending handlers (``session_bias`` / ``orderflow`` / ``daily_review`` /
  ``weekly_review`` / ``cost_report``) are wired with the
  ``PendingHandler`` placeholder.
- ``build_registry(deps)`` is called once at process startup by the S2
  lifecycle service and returns the populated ``JobRegistry`` ready to
  hand to ``run_job_by_name``.
"""

from __future__ import annotations

from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.handlers import PendingHandler
from ict_trader.scheduler.jobs import daily_bias, health_check, ny_flatten
from ict_trader.scheduler.registry import JobRegistry

__all__ = ["PENDING_JOB_OWNERS", "READY_JOB_BUILDERS", "build_registry"]


# Keep the (job_name, build) wiring centralized so ``build_registry``
# stays small. Each ready job module exports ``JOB_NAME`` + ``build``.
READY_JOB_BUILDERS = (
    (daily_bias.JOB_NAME, daily_bias.build),
    (health_check.JOB_NAME, health_check.build),
    (ny_flatten.JOB_NAME, ny_flatten.build),
)


# Per spec §2.2 yaml table — owner_issue points the audit trail at the
# downstream INN-EXEC issue responsible for replacing the placeholder
# with a real handler.
PENDING_JOB_OWNERS: dict[str, str] = {
    "session_bias": "INN-bias-session",
    "orderflow": "INN-orderflow",
    "daily_review": "INN-trade-review",
    "weekly_review": "INN-trade-review",
    "cost_report": "INN-llm-cost",
}


def build_registry(deps: SchedulerDeps) -> JobRegistry:
    """Construct + populate the v0 ``JobRegistry``.

    Registers the three ready handlers, then registers a
    ``PendingHandler`` for every job name present in
    ``deps.schedule_config`` that does not yet have a real handler.
    Yaml-only jobs without an entry in ``PENDING_JOB_OWNERS`` are still
    registered (with ``owner_issue=None``) so schedule wiring is never
    blocked by a missed map update.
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
