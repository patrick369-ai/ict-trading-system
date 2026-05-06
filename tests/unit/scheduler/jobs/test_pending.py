"""Unit tests for ``PendingHandler`` (spec §2.2)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.handlers import PendingHandler
from ict_trader.scheduler.types import JobContext, JobNotReadyError


@pytest.mark.asyncio
async def test_pending_handler_raises_job_not_ready(deps: SchedulerDeps) -> None:
    handler = PendingHandler("session_bias", owner_issue="INN-bias-session")
    context = JobContext(
        job_name="session_bias",
        job_id="session_bias",
        scheduled_run_time=datetime(2026, 5, 6, 11, 0, tzinfo=UTC),
        invoked_at=datetime(2026, 5, 6, 11, 0, 1, tzinfo=UTC),
        correlation_id=uuid4(),
        misfire_grace_time_seconds=600.0,
        deps=deps,
    )

    with pytest.raises(JobNotReadyError) as exc_info:
        await handler.run(context)

    message = str(exc_info.value)
    assert "session_bias" in message
    assert "INN-bias-session" in message


@pytest.mark.asyncio
async def test_pending_handler_owner_optional(deps: SchedulerDeps) -> None:
    handler = PendingHandler("future_job")
    context = JobContext(
        job_name="future_job",
        job_id="future_job",
        scheduled_run_time=datetime(2026, 5, 6, tzinfo=UTC),
        invoked_at=datetime(2026, 5, 6, tzinfo=UTC),
        correlation_id=uuid4(),
        misfire_grace_time_seconds=10.0,
        deps=deps,
    )
    with pytest.raises(JobNotReadyError, match="unassigned"):
        await handler.run(context)


def test_pending_handler_attribute_surface() -> None:
    handler = PendingHandler("session_bias", owner_issue="INN-x")
    assert handler.job_name == "session_bias"
    assert handler.owner_issue == "INN-x"
