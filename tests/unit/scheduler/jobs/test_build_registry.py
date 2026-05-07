"""Unit tests for ``scheduler.jobs.build_registry`` (spec §2.3)."""

from __future__ import annotations

from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.jobs import (
    build_registry,
    cost_report,
    daily_bias,
    daily_review,
    health_check,
    ny_flatten,
    orderflow,
    session_bias,
    weekly_review,
)


def test_build_registry_wires_ready_handlers_for_every_yaml_job(
    deps: SchedulerDeps,
) -> None:
    """INN-189 promoted every yaml-listed handler to a real implementation.

    The registry now points at the per-job ``Handler`` class for every
    name in ``schedule.yaml``; ``PendingHandler`` is no longer registered
    for any of the v0 cron entries (it stays importable for future yaml
    additions that land before their handler module).
    """

    registry = build_registry(deps)

    handlers = registry.all()
    assert set(handlers) == set(deps.schedule_config.job_names())

    # The original three "ready" handlers — unchanged shape.
    assert isinstance(handlers[daily_bias.JOB_NAME], daily_bias.Handler)
    assert isinstance(handlers[health_check.JOB_NAME], health_check.Handler)
    assert isinstance(handlers[ny_flatten.JOB_NAME], ny_flatten.Handler)

    # The five INN-189-promoted handlers — each its own ``Handler`` class.
    assert isinstance(handlers[session_bias.JOB_NAME], session_bias.Handler)
    assert isinstance(handlers[orderflow.JOB_NAME], orderflow.Handler)
    assert isinstance(handlers[daily_review.JOB_NAME], daily_review.Handler)
    assert isinstance(handlers[weekly_review.JOB_NAME], weekly_review.Handler)
    assert isinstance(handlers[cost_report.JOB_NAME], cost_report.Handler)
