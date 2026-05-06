"""Scheduler S2 Prometheus metrics.

Per ``docs/m2/scheduler_layer_contract.md`` §8.1 the scheduler exposes
five metric families with **locked names and label sets**; new entries
or renames require a Contract Change Request.

| metric                              | type      | labels             |
| ----------------------------------- | --------- | ------------------ |
| ``scheduler_jobs_total``            | Counter   | ``name, status``   |
| ``scheduler_job_duration_seconds``  | Histogram | ``name``           |
| ``scheduler_next_run_timestamp``    | Gauge     | ``name``           |
| ``scheduler_state``                 | Gauge     | (none)             |
| ``scheduler_consecutive_failures``  | Gauge     | ``name``           |
| ``scheduler_job_misfire_total``     | Counter   | ``name``           |

Following the same pattern as ``ict_trader.storage.metrics``, this module
**defines but does not register** the metrics on import — registration is
``create_scheduler_metrics``'s job, called by the lifecycle service at
``start()``. Tests pass a dedicated :class:`prometheus_client.CollectorRegistry`
so concurrent test runs do not collide on the global registry.
"""

from __future__ import annotations

from dataclasses import dataclass

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

__all__ = [
    "JOB_STATUS_VALUES",
    "SCHEDULER_JOB_DURATION_BUCKETS_SECONDS",
    "SchedulerMetrics",
    "create_scheduler_metrics",
]


# Spec §8.1: Histogram buckets for ``scheduler_job_duration_seconds``.
SCHEDULER_JOB_DURATION_BUCKETS_SECONDS: tuple[float, ...] = (
    0.05,
    0.1,
    0.5,
    1.0,
    2.0,
    5.0,
    10.0,
    30.0,
    60.0,
    300.0,
    1800.0,
)


# Spec §8.1: enumerated ``status`` label values for ``scheduler_jobs_total``.
JOB_STATUS_VALUES: tuple[str, ...] = (
    "ok",
    "skipped",
    "no_op",
    "pending_skip",
    "error",
    "missed",
    "max_instances_reached",
)


@dataclass(frozen=True)
class SchedulerMetrics:
    """Bundle of the six scheduler metric families.

    Field names mirror the Prometheus metric names so callers can read
    ``metrics.scheduler_jobs_total`` without a separate name mapping.
    Constructed via :func:`create_scheduler_metrics`; never instantiated
    directly so registry / collector wiring stays in one place.
    """

    scheduler_jobs_total: Counter
    scheduler_job_duration_seconds: Histogram
    scheduler_next_run_timestamp: Gauge
    scheduler_state: Gauge
    scheduler_consecutive_failures: Gauge
    scheduler_job_misfire_total: Counter


def create_scheduler_metrics(
    registry: CollectorRegistry | None = None,
) -> SchedulerMetrics:
    """Construct (and register) the six scheduler metrics.

    Pass ``registry=prometheus_client.REGISTRY`` from the lifecycle
    service in production. Pass a fresh :class:`CollectorRegistry` from
    tests to avoid global-registry collisions.
    """

    return SchedulerMetrics(
        scheduler_jobs_total=Counter(
            "scheduler_jobs_total",
            "Total scheduler job invocations broken down by terminal status.",
            labelnames=("name", "status"),
            registry=registry,
        ),
        scheduler_job_duration_seconds=Histogram(
            "scheduler_job_duration_seconds",
            "Wall-clock duration between handler started_at and finished_at.",
            labelnames=("name",),
            buckets=SCHEDULER_JOB_DURATION_BUCKETS_SECONDS,
            registry=registry,
        ),
        scheduler_next_run_timestamp=Gauge(
            "scheduler_next_run_timestamp",
            "Unix timestamp of the next scheduled run for this job.",
            labelnames=("name",),
            registry=registry,
        ),
        scheduler_state=Gauge(
            "scheduler_state",
            "1 when AsyncIOSchedulerService is running, 0 when stopped.",
            registry=registry,
        ),
        scheduler_consecutive_failures=Gauge(
            "scheduler_consecutive_failures",
            "In-process consecutive-failure streak per job (resets on success).",
            labelnames=("name",),
            registry=registry,
        ),
        scheduler_job_misfire_total=Counter(
            "scheduler_job_misfire_total",
            "Number of EVENT_JOB_MISSED events observed per job.",
            labelnames=("name",),
            registry=registry,
        ),
    )
