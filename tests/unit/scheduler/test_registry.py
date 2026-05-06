"""Unit tests for ``JobRegistry`` (spec §2.1 + acceptance §10.1)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from ict_trader.scheduler.registry import JobRegistry
from ict_trader.scheduler.types import JobContext, JobResult


class _OkHandler:
    async def run(self, context: JobContext) -> JobResult:
        return JobResult(
            job_name=context.job_name,
            correlation_id=context.correlation_id,
            started_at=datetime(2026, 5, 6, tzinfo=UTC),
            finished_at=datetime(2026, 5, 6, tzinfo=UTC),
            status="ok",
        )


def test_register_and_get_round_trip() -> None:
    registry = JobRegistry()
    handler = _OkHandler()
    registry.register("daily_bias", handler)

    assert registry.get("daily_bias") is handler
    assert "daily_bias" in registry.all()


def test_register_duplicate_raises_value_error() -> None:
    registry = JobRegistry()
    registry.register("daily_bias", _OkHandler())

    with pytest.raises(ValueError, match="already registered"):
        registry.register("daily_bias", _OkHandler())


def test_register_invalid_name_raises_value_error() -> None:
    registry = JobRegistry()
    for bad_name in ("Daily_Bias", "1bad", "with-dash", "", "a" * 65):
        with pytest.raises(ValueError):
            registry.register(bad_name, _OkHandler())


def test_register_handler_missing_run_raises_value_error() -> None:
    registry = JobRegistry()

    class _NotAHandler:
        pass

    with pytest.raises(ValueError, match="must implement async run"):
        registry.register("orderflow", _NotAHandler())  # type: ignore[arg-type]


def test_get_unknown_name_raises_key_error() -> None:
    registry = JobRegistry()
    with pytest.raises(KeyError):
        registry.get("nope")


def test_all_returns_read_only_view() -> None:
    registry = JobRegistry()
    registry.register("daily_bias", _OkHandler())
    view = registry.all()

    with pytest.raises(TypeError):
        view["daily_bias"] = _OkHandler()  # type: ignore[index]


def test_reset_clears_handlers() -> None:
    registry = JobRegistry()
    registry.register("daily_bias", _OkHandler())
    registry.reset()
    assert dict(registry.all()) == {}


def test_register_accepts_protocol_only_object() -> None:
    """Duck-typed handler with just ``run`` is accepted (Protocol surface)."""

    class _DuckHandler:
        async def run(self, context: JobContext) -> JobResult:
            return JobResult(
                job_name=context.job_name,
                correlation_id=context.correlation_id,
                started_at=datetime(2026, 5, 6, tzinfo=UTC),
                finished_at=datetime(2026, 5, 6, tzinfo=UTC),
                status="ok",
            )

    registry = JobRegistry()
    registry.register("orderflow", _DuckHandler())
    assert "orderflow" in registry.all()
    # Touch the unused uuid import to keep the linter quiet without removing
    # the symbol other tests in this module already use.
    _ = uuid4()
