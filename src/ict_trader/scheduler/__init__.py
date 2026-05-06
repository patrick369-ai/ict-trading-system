"""Scheduler public surface (S1 + S2).

S1 (PR #90) shipped the data shapes:

- ``JobHandler`` Protocol + ``JobContext`` / ``JobResult`` / ``JobInfo``
  Pydantic envelopes (``types``).
- ``JobRegistry`` + name regex (``registry`` / ``config``).
- ``ScheduleConfig`` + ``SystemContext`` yaml loader (``config``).
- ``SchedulerDeps`` v4 envelope (``deps``).
- ``PendingHandler`` placeholder (``handlers``).
- v0 ready handlers + ``build_registry`` (``jobs``).

S2 (this PR) lands the lifecycle wiring:

- ``AsyncIOSchedulerService`` (``service``) — start / shutdown /
  pause / resume / pause_job / resume_job / reschedule_job /
  list_jobs / get_next_run_time + PG ``SQLAlchemyJobStore``.
- ``SchedulerListenerSet`` (``listeners``) + ``SchedulerAlertRequest``
  — APScheduler ``EVENT_JOB_*`` handlers wired to Prometheus metrics,
  ``audit_log`` writes, and ``NotificationClient`` alerts (v4 form).
- ``SchedulerMetrics`` + ``create_scheduler_metrics`` (``metrics``).
- ``run_job_by_name`` + ``set_active_runtime`` /
  ``clear_active_runtime`` (``runner``) — the module-level callable
  APScheduler invokes for every job.
- ``record_scheduler_event`` (``audit``) — append-only ``audit_log``
  helper for listener events.
"""

from __future__ import annotations

from ict_trader.scheduler.audit import record_scheduler_event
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
from ict_trader.scheduler.listeners import (
    DEFAULT_CONSECUTIVE_FAIL_ALERT_THRESHOLD,
    NY_FLATTEN_JOB_NAME,
    SchedulerAlertRequest,
    SchedulerListenerSet,
)
from ict_trader.scheduler.metrics import (
    JOB_STATUS_VALUES,
    SCHEDULER_JOB_DURATION_BUCKETS_SECONDS,
    SchedulerMetrics,
    create_scheduler_metrics,
)
from ict_trader.scheduler.registry import JobRegistry
from ict_trader.scheduler.runner import (
    ActiveRuntime,
    clear_active_runtime,
    current_runtime,
    get_active_runtime,
    run_job_by_name,
    set_active_runtime,
)
from ict_trader.scheduler.service import (
    RUN_JOB_FUNC_REF,
    AsyncIOSchedulerService,
)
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
    "DEFAULT_CONSECUTIVE_FAIL_ALERT_THRESHOLD",
    "DEFAULT_TIMEZONE",
    "JOB_NAME_REGEX",
    "JOB_STATUS_VALUES",
    "NY_FLATTEN_JOB_NAME",
    "PENDING_JOB_OWNERS",
    "READY_JOB_BUILDERS",
    "RUN_JOB_FUNC_REF",
    "SCHEDULER_JOB_DURATION_BUCKETS_SECONDS",
    "ActiveRuntime",
    "AsyncIOSchedulerService",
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
    "SchedulerAlertRequest",
    "SchedulerDeps",
    "SchedulerListenerSet",
    "SchedulerMetrics",
    "SystemContext",
    "TriggerSpec",
    "build_registry",
    "clear_active_runtime",
    "create_scheduler_metrics",
    "current_runtime",
    "get_active_runtime",
    "record_scheduler_event",
    "run_job_by_name",
    "set_active_runtime",
]
