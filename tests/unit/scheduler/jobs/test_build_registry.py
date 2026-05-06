"""Unit tests for ``scheduler.jobs.build_registry`` (spec §2.3)."""

from __future__ import annotations

from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.handlers import PendingHandler
from ict_trader.scheduler.jobs import build_registry, daily_bias, health_check, ny_flatten


def test_build_registry_wires_ready_and_pending_jobs(deps: SchedulerDeps) -> None:
    registry = build_registry(deps)

    handlers = registry.all()
    assert set(handlers) == set(deps.schedule_config.job_names())

    # Ready handlers point at the real Handler classes.
    assert isinstance(handlers[daily_bias.JOB_NAME], daily_bias.Handler)
    assert isinstance(handlers[health_check.JOB_NAME], health_check.Handler)
    assert isinstance(handlers[ny_flatten.JOB_NAME], ny_flatten.Handler)

    # Pending handlers carry the placeholder + an owner_issue annotation.
    pending_names = {
        "session_bias",
        "orderflow",
        "daily_review",
        "weekly_review",
        "cost_report",
    }
    for name in pending_names:
        handler = handlers[name]
        assert isinstance(handler, PendingHandler)
        assert handler.job_name == name
        assert handler.owner_issue is not None
