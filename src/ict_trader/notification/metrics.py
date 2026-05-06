"""Prometheus metrics for the notification layer.

Per ``docs/m2/notification_layer_contract.md`` §6.1.

The seven metric families are registered against
``prometheus_client.REGISTRY`` (the global default registry) the first
time this module is imported. Re-importing in tests reuses the existing
collectors instead of double-registering, which would otherwise raise
``ValueError`` from ``prometheus_client``.

Label cardinality is bounded by spec invariant: ``event_kind`` /
``urgency`` / ``channel`` / ``outcome`` are all lowercase + underscore,
and producers must reuse a small finite set (spec §3.3 / §1.3.1).
"""

from __future__ import annotations

from typing import Any

from prometheus_client import REGISTRY, CollectorRegistry, Counter, Gauge, Histogram

from ict_trader.notification.types import (
    NotificationEnqueueResult,
    NotificationMessage,
    NotificationUrgency,
)

__all__ = [
    "NotificationMetrics",
    "create_notification_metrics",
]


_LATENCY_BUCKETS: tuple[float, ...] = (0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 30.0)


class NotificationMetrics:
    """Bundle of seven prometheus collectors."""

    def __init__(
        self,
        *,
        queue_depth: Gauge,
        dlq_depth: Gauge,
        send_latency_seconds: Histogram,
        retry_count_total: Counter,
        send_outcome_total: Counter,
        worker_running: Gauge,
        enqueue_total: Counter,
    ) -> None:
        self.queue_depth = queue_depth
        self.dlq_depth = dlq_depth
        self.send_latency_seconds = send_latency_seconds
        self.retry_count_total = retry_count_total
        self.send_outcome_total = send_outcome_total
        self.worker_running = worker_running
        self.enqueue_total = enqueue_total

    def observe_send(
        self,
        message: NotificationMessage,
        *,
        outcome: str,
        elapsed_seconds: float,
    ) -> None:
        """Record latency + outcome for a single ``adapter.send`` call."""

        self.send_latency_seconds.labels(channel=message.channel).observe(
            elapsed_seconds,
        )
        self.send_outcome_total.labels(
            channel=message.channel,
            event_kind=message.event_kind,
            urgency=message.urgency.value,
            outcome=outcome,
        ).inc()

    def observe_retry(self, message: NotificationMessage) -> None:
        """Record one retry write-back (transient failure path)."""

        self.retry_count_total.labels(
            channel=message.channel,
            event_kind=message.event_kind,
            urgency=message.urgency.value,
        ).inc()

    def observe_enqueue(
        self,
        request_event_kind: str,
        urgency: NotificationUrgency,
        result: NotificationEnqueueResult,
    ) -> None:
        """Record one enqueue attempt (accepted + dedup labels)."""

        self.enqueue_total.labels(
            event_kind=request_event_kind,
            urgency=urgency.value,
            accepted="true" if result.accepted else "false",
            dedup="true" if result.dedup else "false",
        ).inc()

    def set_queue_depth(self, depth: int) -> None:
        self.queue_depth.set(depth)

    def set_dlq_depth(self, depth: int) -> None:
        self.dlq_depth.set(depth)

    def set_worker_running(self, running: bool) -> None:
        self.worker_running.set(1 if running else 0)


def create_notification_metrics(
    *,
    registry: CollectorRegistry | None = None,
) -> NotificationMetrics:
    """Register (or look up) the seven notification metric families.

    Re-import-safe: the second call against the same registry returns
    a :class:`NotificationMetrics` bundle pointing at the existing
    collectors instead of raising ``ValueError`` for duplicate names.
    """

    target_registry = registry if registry is not None else REGISTRY

    queue_depth = _get_or_create(
        registry=target_registry,
        factory=Gauge,
        name="notification_queue_depth",
        documentation="Pending rows in ``notification_queue``.",
    )
    dlq_depth = _get_or_create(
        registry=target_registry,
        factory=Gauge,
        name="notification_dlq_depth",
        documentation="Unresolved rows in ``notification_dlq``.",
    )
    send_latency_seconds = _get_or_create(
        registry=target_registry,
        factory=Histogram,
        name="notification_send_latency_seconds",
        documentation="Wall-clock latency of one ``ChannelAdapter.send`` call.",
        labelnames=("channel",),
        buckets=_LATENCY_BUCKETS,
    )
    retry_count_total = _get_or_create(
        registry=target_registry,
        factory=Counter,
        name="notification_retry_count_total",
        documentation="Cumulative transient-failure retry write-backs.",
        labelnames=("channel", "event_kind", "urgency"),
    )
    send_outcome_total = _get_or_create(
        registry=target_registry,
        factory=Counter,
        name="notification_send_outcome_total",
        documentation="Cumulative ``adapter.send`` outcomes.",
        labelnames=("channel", "event_kind", "urgency", "outcome"),
    )
    worker_running = _get_or_create(
        registry=target_registry,
        factory=Gauge,
        name="notification_worker_running",
        documentation="1 if the ``PgQueueWorker`` loop is running, else 0.",
    )
    enqueue_total = _get_or_create(
        registry=target_registry,
        factory=Counter,
        name="notification_enqueue_total",
        documentation="Cumulative ``NotificationClient.enqueue`` calls.",
        labelnames=("event_kind", "urgency", "accepted", "dedup"),
    )

    return NotificationMetrics(
        queue_depth=queue_depth,
        dlq_depth=dlq_depth,
        send_latency_seconds=send_latency_seconds,
        retry_count_total=retry_count_total,
        send_outcome_total=send_outcome_total,
        worker_running=worker_running,
        enqueue_total=enqueue_total,
    )


def _get_or_create(
    *,
    registry: CollectorRegistry,
    factory: Any,
    name: str,
    documentation: str,
    labelnames: tuple[str, ...] = (),
    buckets: tuple[float, ...] | None = None,
) -> Any:
    """Look up an existing collector by name, else create it.

    The default ``CollectorRegistry`` raises if you re-register the same
    name; this wrapper makes the metrics module safe to import multiple
    times in unit tests.
    """

    existing = getattr(registry, "_names_to_collectors", {}).get(name)
    if existing is not None:
        return existing

    kwargs: dict[str, Any] = {"registry": registry}
    if labelnames:
        kwargs["labelnames"] = labelnames
    if buckets is not None:
        kwargs["buckets"] = buckets
    return factory(name, documentation, **kwargs)
