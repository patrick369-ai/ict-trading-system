"""Prometheus metric definitions for the storage layer.

Per ``docs/m2/storage_layer_contract.md`` §8.2 + §10.3, the four storage
metric families have **locked names and label sets**; new entries / renames
require a Contract Change Request.

| metric                      | type      | labels                        |
| --------------------------- | --------- | ----------------------------- |
| ``db_connection_pool_size`` | Gauge     | ``state``                     |
| ``db_query_latency_seconds``| Histogram | ``repo, operation``           |
| ``db_hypertable_chunk_count``| Gauge    | ``hypertable``                |
| ``db_alembic_revision_info``| Gauge     | ``revision``                  |

Per spec §10.3 acceptance, this module **defines but does not register**
the metrics on import — registration is the CLI ``/metrics`` endpoint's
job (INN-EXEC-CLI2). Callers invoke :func:`create_storage_metrics` with
either ``prometheus_client.REGISTRY`` (production) or a dedicated
:class:`prometheus_client.CollectorRegistry` (tests / isolated scrape
endpoints).

The default ``state`` values for ``db_connection_pool_size`` mirror the
pool states SQLAlchemy reports (``checked_in`` / ``checked_out`` /
``overflow``); callers that emit observations are expected to label
with one of these three.
"""

from __future__ import annotations

from dataclasses import dataclass

from prometheus_client import CollectorRegistry, Gauge, Histogram

POOL_STATE_CHECKED_IN = "checked_in"
POOL_STATE_CHECKED_OUT = "checked_out"
POOL_STATE_OVERFLOW = "overflow"
POOL_STATES: tuple[str, ...] = (
    POOL_STATE_CHECKED_IN,
    POOL_STATE_CHECKED_OUT,
    POOL_STATE_OVERFLOW,
)

DB_QUERY_LATENCY_BUCKETS_SECONDS: tuple[float, ...] = (
    0.001,
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
)


@dataclass(frozen=True)
class StorageMetrics:
    """Bundle of the four storage-layer metric families.

    Field names mirror the Prometheus metric names exactly so callers
    can refer to them without memorizing a separate mapping. Constructed
    via :func:`create_storage_metrics`; never instantiated directly so
    the registry / collector wiring stays in one place.
    """

    db_connection_pool_size: Gauge
    db_query_latency_seconds: Histogram
    db_hypertable_chunk_count: Gauge
    db_alembic_revision_info: Gauge


def create_storage_metrics(
    registry: CollectorRegistry | None = None,
) -> StorageMetrics:
    """Construct (and optionally register) the four storage metrics.

    Pass ``registry=prometheus_client.REGISTRY`` from the CLI ``/metrics``
    endpoint at startup. Pass a fresh :class:`CollectorRegistry` from
    tests so concurrent test runs don't collide on the global registry.
    Pass ``None`` to define the metrics without registering anywhere
    (useful when collectors will be moved into a registry by the
    caller).
    """

    return StorageMetrics(
        db_connection_pool_size=Gauge(
            "db_connection_pool_size",
            "SQLAlchemy AsyncEngine connection pool size by state",
            labelnames=("state",),
            registry=registry,
        ),
        db_query_latency_seconds=Histogram(
            "db_query_latency_seconds",
            "Storage repository method wall-clock latency in seconds",
            labelnames=("repo", "operation"),
            buckets=DB_QUERY_LATENCY_BUCKETS_SECONDS,
            registry=registry,
        ),
        db_hypertable_chunk_count=Gauge(
            "db_hypertable_chunk_count",
            "TimescaleDB chunk count per hypertable",
            labelnames=("hypertable",),
            registry=registry,
        ),
        db_alembic_revision_info=Gauge(
            "db_alembic_revision_info",
            "1 when DB alembic head matches the code-side head, else 0",
            labelnames=("revision",),
            registry=registry,
        ),
    )


__all__ = [
    "DB_QUERY_LATENCY_BUCKETS_SECONDS",
    "POOL_STATES",
    "POOL_STATE_CHECKED_IN",
    "POOL_STATE_CHECKED_OUT",
    "POOL_STATE_OVERFLOW",
    "StorageMetrics",
    "create_storage_metrics",
]
