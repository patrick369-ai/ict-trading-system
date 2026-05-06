"""Unit tests for ``scheduler.metrics``.

Per ``docs/m2/scheduler_layer_contract.md`` §8.1, the six scheduler
metric families have **locked names and label sets**; the tests below
fail loud the moment a rename or label-set drift slips into a PR.
"""

from __future__ import annotations

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

from ict_trader.scheduler.metrics import (
    JOB_STATUS_VALUES,
    SCHEDULER_JOB_DURATION_BUCKETS_SECONDS,
    SchedulerMetrics,
    create_scheduler_metrics,
)


def test_create_scheduler_metrics_returns_six_families() -> None:
    registry = CollectorRegistry()
    metrics = create_scheduler_metrics(registry)
    assert isinstance(metrics, SchedulerMetrics)
    assert isinstance(metrics.scheduler_jobs_total, Counter)
    assert isinstance(metrics.scheduler_job_duration_seconds, Histogram)
    assert isinstance(metrics.scheduler_next_run_timestamp, Gauge)
    assert isinstance(metrics.scheduler_state, Gauge)
    assert isinstance(metrics.scheduler_consecutive_failures, Gauge)
    assert isinstance(metrics.scheduler_job_misfire_total, Counter)


def test_metric_names_match_spec() -> None:
    registry = CollectorRegistry()
    metrics = create_scheduler_metrics(registry)
    # ``Counter`` adds a ``_total`` suffix internally; the public name
    # the spec locks is the full name including ``_total``.
    assert (
        metrics.scheduler_jobs_total._name  # type: ignore[attr-defined]
        == "scheduler_jobs"
    )
    assert (
        metrics.scheduler_job_duration_seconds._name  # type: ignore[attr-defined]
        == "scheduler_job_duration_seconds"
    )
    assert (
        metrics.scheduler_next_run_timestamp._name  # type: ignore[attr-defined]
        == "scheduler_next_run_timestamp"
    )
    assert metrics.scheduler_state._name == "scheduler_state"  # type: ignore[attr-defined]
    assert (
        metrics.scheduler_consecutive_failures._name  # type: ignore[attr-defined]
        == "scheduler_consecutive_failures"
    )
    assert (
        metrics.scheduler_job_misfire_total._name  # type: ignore[attr-defined]
        == "scheduler_job_misfire"
    )


def test_label_sets_match_spec() -> None:
    registry = CollectorRegistry()
    metrics = create_scheduler_metrics(registry)
    assert metrics.scheduler_jobs_total._labelnames == ("name", "status")  # type: ignore[attr-defined]
    assert metrics.scheduler_job_duration_seconds._labelnames == ("name",)  # type: ignore[attr-defined]
    assert metrics.scheduler_next_run_timestamp._labelnames == ("name",)  # type: ignore[attr-defined]
    assert metrics.scheduler_state._labelnames == ()  # type: ignore[attr-defined]
    assert metrics.scheduler_consecutive_failures._labelnames == ("name",)  # type: ignore[attr-defined]
    assert metrics.scheduler_job_misfire_total._labelnames == ("name",)  # type: ignore[attr-defined]


def test_histogram_buckets_match_spec() -> None:
    expected = (0.05, 0.1, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0, 300.0, 1800.0)
    assert expected == SCHEDULER_JOB_DURATION_BUCKETS_SECONDS


def test_job_status_values_cover_listener_branches() -> None:
    # Every status the listener can emit must be enumerated so mypy /
    # downstream dashboards stay consistent.
    expected = {
        "ok",
        "skipped",
        "no_op",
        "pending_skip",
        "error",
        "missed",
        "max_instances_reached",
    }
    assert set(JOB_STATUS_VALUES) == expected


def test_counter_label_emission_works() -> None:
    """Sanity check that we can label & inc the counter as the listener does."""

    registry = CollectorRegistry()
    metrics = create_scheduler_metrics(registry)
    metrics.scheduler_jobs_total.labels(name="daily_bias", status="ok").inc()
    metrics.scheduler_jobs_total.labels(name="daily_bias", status="ok").inc()
    metrics.scheduler_jobs_total.labels(name="ny_flatten", status="error").inc()
    sample_value = registry.get_sample_value(
        "scheduler_jobs_total",
        {"name": "daily_bias", "status": "ok"},
    )
    assert sample_value == 2.0
    sample_value_err = registry.get_sample_value(
        "scheduler_jobs_total",
        {"name": "ny_flatten", "status": "error"},
    )
    assert sample_value_err == 1.0
