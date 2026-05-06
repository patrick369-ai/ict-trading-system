"""Unit tests for scheduler ``types`` (JobContext / JobResult / JobInfo / errors)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.types import (
    JobContext,
    JobInfo,
    JobNotReadyError,
    JobResult,
)


def test_job_not_ready_error_subclasses_runtime_error() -> None:
    err = JobNotReadyError("pending")
    assert isinstance(err, RuntimeError)


def _aware_now() -> datetime:
    return datetime(2026, 5, 6, 12, 0, tzinfo=UTC)


def test_job_context_rejects_naive_datetime(deps: SchedulerDeps) -> None:
    with pytest.raises(ValidationError):
        JobContext(
            job_name="daily_bias",
            job_id="daily_bias",
            scheduled_run_time=datetime(2026, 5, 6, 12, 0),
            invoked_at=_aware_now(),
            correlation_id=uuid4(),
            misfire_grace_time_seconds=10.0,
            deps=deps,
        )


def test_job_context_round_trip(deps: SchedulerDeps) -> None:
    cid = uuid4()
    ctx = JobContext(
        job_name="daily_bias",
        job_id="daily_bias",
        scheduled_run_time=_aware_now(),
        invoked_at=_aware_now(),
        correlation_id=cid,
        misfire_grace_time_seconds=10.0,
        deps=deps,
    )
    assert ctx.job_name == "daily_bias"
    assert ctx.correlation_id == cid
    assert ctx.is_misfire_recovery is False


def test_job_context_is_frozen(deps: SchedulerDeps) -> None:
    ctx = JobContext(
        job_name="daily_bias",
        job_id="daily_bias",
        scheduled_run_time=_aware_now(),
        invoked_at=_aware_now(),
        correlation_id=uuid4(),
        misfire_grace_time_seconds=10.0,
        deps=deps,
    )
    with pytest.raises(ValidationError):
        ctx.job_name = "ny_flatten"


def test_job_result_extra_forbid() -> None:
    with pytest.raises(ValidationError):
        JobResult(  # type: ignore[call-arg]
            job_name="x",
            correlation_id=uuid4(),
            started_at=_aware_now(),
            finished_at=_aware_now(),
            status="ok",
            unknown_field=42,
        )


def test_job_result_status_literals() -> None:
    from typing import get_args

    from ict_trader.scheduler.types import JobResultStatus

    for status in get_args(JobResultStatus):
        result = JobResult(
            job_name="x",
            correlation_id=uuid4(),
            started_at=_aware_now(),
            finished_at=_aware_now(),
            status=status,
        )
        assert result.status == status


def test_job_result_rejects_invalid_status() -> None:
    with pytest.raises(ValidationError):
        JobResult(
            job_name="x",
            correlation_id=uuid4(),
            started_at=_aware_now(),
            finished_at=_aware_now(),
            status="error",  # type: ignore[arg-type]
        )


def test_job_info_optional_next_run_time() -> None:
    info = JobInfo(
        job_id="daily_bias",
        job_name="daily_bias",
        handler_class="Handler",
    )
    assert info.next_run_time is None
    assert info.is_pending_handler is False
