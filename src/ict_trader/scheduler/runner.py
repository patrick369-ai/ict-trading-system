"""Module-level callable that APScheduler invokes for every job.

Per ``docs/m2/scheduler_layer_contract.md`` §4.3:

> handler reference 序列化用 APScheduler 默认 ``pickle``;spec **不允许**
> lambda / closure 注册;所有 handler 必须是 module-level Class instance,
> 且 ``JobRegistry`` 在进程启动时重建(Job 反序列化时通过 ``lookup`` 走
> registry,不存 handler instance)。这一点要求 ``add_job`` 时用字符串
> reference ``"ict_trader.scheduler.runner:run_job_by_name"`` + ``args=[job_name]``,
> handler 派发由 ``run_job_by_name(job_name)`` 在 ``AsyncIOScheduler``
> 内部调用 ``JobRegistry.get(job_name).run(context)``.

The active runtime is set at process start by
:meth:`AsyncIOSchedulerService.start` and cleared on shutdown. Tests
that exercise the runner directly use :func:`set_active_runtime` /
:func:`clear_active_runtime`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from ict_trader.scheduler.deps import SchedulerDeps
from ict_trader.scheduler.registry import JobRegistry
from ict_trader.scheduler.types import JobContext, JobResult

__all__ = [
    "ActiveRuntime",
    "clear_active_runtime",
    "current_runtime",
    "get_active_runtime",
    "run_job_by_name",
    "set_active_runtime",
]


@dataclass(frozen=True, slots=True)
class ActiveRuntime:
    """Process-singleton wiring that the runner needs to dispatch a job.

    Held in a module-private slot rather than a contextvar because
    APScheduler's executor calls into a fully synchronous-from-its-PoV
    function reference; the contextvar set on the lifecycle entry
    coroutine would not be inherited by the executor task.
    """

    deps: SchedulerDeps
    registry: JobRegistry


_active_runtime: ActiveRuntime | None = None


def set_active_runtime(runtime: ActiveRuntime) -> None:
    """Install the active runtime. Idempotent if the value is identical."""

    global _active_runtime
    if _active_runtime is runtime:
        return
    if _active_runtime is not None:
        raise RuntimeError(
            "scheduler runtime already active; call clear_active_runtime() first",
        )
    _active_runtime = runtime


def clear_active_runtime() -> None:
    """Drop the active runtime reference. Test + lifecycle helper."""

    global _active_runtime
    _active_runtime = None


def get_active_runtime() -> ActiveRuntime:
    """Return the active runtime or raise ``RuntimeError`` if none is set."""

    if _active_runtime is None:
        raise RuntimeError(
            "scheduler runtime not active; AsyncIOSchedulerService.start() must "
            "be called before run_job_by_name dispatches",
        )
    return _active_runtime


def current_runtime() -> ActiveRuntime | None:
    """Return the active runtime without raising. Test inspector."""

    return _active_runtime


async def run_job_by_name(job_name: str) -> JobResult:
    """Look up ``job_name`` in the active registry and run its handler.

    APScheduler stores ``args=[job_name]`` for each job row, so the
    callable signature stays string-only — pickle never sees a class
    reference, which keeps the jobstore round-trippable across process
    upgrades (spec §4.3).
    """

    runtime = get_active_runtime()
    handler = runtime.registry.get(job_name)
    now = datetime.now(UTC)
    context = JobContext(
        job_name=job_name,
        job_id=job_name,
        scheduled_run_time=now,
        invoked_at=now,
        correlation_id=uuid4(),
        misfire_grace_time_seconds=0.0,
        is_misfire_recovery=False,
        deps=runtime.deps,
    )
    return await handler.run(context)
