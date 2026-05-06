"""Scheduler S1 public surface.

Per ``docs/m2/scheduler_layer_contract.md`` v0 §10.1, S1 ships:

- ``JobHandler`` Protocol + ``JobContext`` / ``JobResult`` / ``JobInfo``
  Pydantic envelopes (``types``).
- ``JobRegistry`` + name regex (``registry`` / ``config``).
- ``ScheduleConfig`` + ``SystemContext`` yaml loader (``config``).
- ``SchedulerDeps`` v4 envelope (``deps``).
- ``PendingHandler`` placeholder (``handlers``).
- v0 ready handlers + ``build_registry`` (``jobs``).

S2 lands ``AsyncIOSchedulerService`` lifecycle / listener / metrics /
audit + ``run_job_by_name`` runner — none of which are exported from
this package yet.
"""

from __future__ import annotations

from ict_trader.scheduler.config import (
    DEFAULT_BAR_FRESHNESS_THRESHOLD_SECONDS,
    DEFAULT_TIMEZONE,
    JOB_NAME_REGEX,
    JobScheduleEntry,
    ScheduleConfig,
    SystemContext,
    TriggerSpec,
)
from ict_trader.scheduler.deps import (
    NotificationClientProtocol,
    SchedulerDeps,
)
from ict_trader.scheduler.handlers import PendingHandler
from ict_trader.scheduler.jobs import (
    PENDING_JOB_OWNERS,
    READY_JOB_BUILDERS,
    build_registry,
)
from ict_trader.scheduler.registry import JobRegistry
from ict_trader.scheduler.types import (
    DailyBiasRunner,
    EngineEventCallback,
    JobContext,
    JobHandler,
    JobInfo,
    JobNotReadyError,
    JobResult,
    JobResultStatus,
    PositionManagerProtocol,
)

__all__ = [
    "DEFAULT_BAR_FRESHNESS_THRESHOLD_SECONDS",
    "DEFAULT_TIMEZONE",
    "JOB_NAME_REGEX",
    "PENDING_JOB_OWNERS",
    "READY_JOB_BUILDERS",
    "DailyBiasRunner",
    "EngineEventCallback",
    "JobContext",
    "JobHandler",
    "JobInfo",
    "JobNotReadyError",
    "JobRegistry",
    "JobResult",
    "JobResultStatus",
    "JobScheduleEntry",
    "NotificationClientProtocol",
    "PendingHandler",
    "PositionManagerProtocol",
    "ScheduleConfig",
    "SchedulerDeps",
    "SystemContext",
    "TriggerSpec",
    "build_registry",
]
