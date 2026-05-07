"""Dependency envelope consumed by ``build_health_app``.

Per ``docs/m2/cli_layer_contract.md`` §4.3 the ``/health`` endpoint
exposes five component segments — ``database``, ``scheduler``,
``bar_pipeline``, ``notification_worker`` and ``dead_man``. The shapes
each segment renders are pinned here so the endpoint factory stays a
pure mapping over typed inputs and the unit tests can fabricate every
degraded permutation without touching real PG / APScheduler / broker
state.

Each segment is exposed as a sync ``Callable[[], <Snapshot>]`` getter
so the daemon can keep mutating component state in place (scheduler
job list, notification worker drain timestamp) without rebuilding the
``HealthDeps`` envelope on every probe. The endpoint awaits / runs
these getters on demand and never caches results — ``/health`` is the
caller's source of truth.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from ict_trader.storage.health import StorageHealthSnapshot

StorageHealthGetter = Callable[[], Awaitable[StorageHealthSnapshot]]


class SchedulerHealth(BaseModel):
    """Scheduler component snapshot for ``/health``.

    Field shape mirrors spec §4.3 ``scheduler`` segment.
    """

    model_config = ConfigDict(frozen=True)

    running: bool
    jobs_total: int = Field(ge=0)
    jobs_pending: int = Field(ge=0)
    next_run_times: dict[str, datetime | None] = Field(default_factory=dict)


class BarPipelineHealth(BaseModel):
    """Bar-pipeline component snapshot for ``/health``.

    Spec §4.3 ``bar_pipeline``. ``wired=True`` once the daemon has a
    real ``BarPipelineRunner`` attached (capture replay or live broker
    WS); ``last_watermark`` advances every closed bar consumed.
    """

    model_config = ConfigDict(frozen=True)

    wired: bool
    last_watermark: datetime | None = None
    stale_seconds: float | None = None


class NotificationWorkerHealth(BaseModel):
    """Notification worker snapshot for ``/health``.

    Spec §4.3 ``notification_worker``. ``wired=False`` is the bootstrap
    state used while the optional ``PgQueueWorker`` is unavailable
    (per spec §1.2.10 try-import); ``running`` flips True once the
    worker's drain task is live.
    """

    model_config = ConfigDict(frozen=True)

    wired: bool
    running: bool = False
    last_drain_at: datetime | None = None


class DeadManHealth(BaseModel):
    """Dead-man heartbeat snapshot for ``/health``.

    Extends spec §4.3 with the W2 INN-174 R2 hard-gate component (5th
    probe per the wave-4 dispatch issue scope). ``running`` reflects
    the heartbeat task; ``last_heartbeat_at`` advances on every
    successful tick.
    """

    model_config = ConfigDict(frozen=True)

    wired: bool
    running: bool = False
    last_heartbeat_at: datetime | None = None
    stale_seconds: float | None = None


class HealthDeps(BaseModel):
    """Aggregate getters consumed by ``build_health_app``.

    The endpoint resolves each getter on every probe (per spec §4.3
    "read-only probe, latency budget < 200ms"); the daemon reuses the
    same envelope across probes and mutates component state in place.

    ``started_at_utc`` lets the endpoint compute ``uptime_seconds`` as
    ``now - started_at_utc`` so callers can read uptime without
    walking through the daemon's internal clock surface.
    """

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    started_at_utc: datetime
    storage_getter: StorageHealthGetter
    scheduler_getter: Callable[[], SchedulerHealth]
    bar_pipeline_getter: Callable[[], BarPipelineHealth]
    notification_worker_getter: Callable[[], NotificationWorkerHealth]
    dead_man_getter: Callable[[], DeadManHealth]


__all__ = [
    "BarPipelineHealth",
    "DeadManHealth",
    "HealthDeps",
    "NotificationWorkerHealth",
    "SchedulerHealth",
]
