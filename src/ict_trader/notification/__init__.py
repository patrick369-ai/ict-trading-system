"""Notification layer package.

Per ``docs/m2/notification_layer_contract.md`` §9.1 the public surface is:

- producer entities (``types``): ``NotificationMessage`` /
  ``NotificationEnqueueRequest`` / ``NotificationEnqueueResult`` /
  ``NotificationUrgency`` / ``NotificationStatus``;
- producer client (``client``): :class:`NotificationClient`;
- worker (``worker``): :class:`PgQueueWorker`;
- channel adapters (``channels``): :class:`FeishuWebhookAdapter` +
  :class:`ChannelAdapterRegistry` + :func:`build_adapter_registry`;
- config (``config``): :class:`NotificationConfig` +
  :class:`WorkerConfig` + :class:`NotificationDefaults`;
- metrics (``metrics``): :func:`create_notification_metrics`.
"""

from __future__ import annotations

from ict_trader.notification.channels import (
    ChannelAdapterRegistry,
    FeishuWebhookAdapter,
    NotificationChannelAdapter,
    SendOutcome,
    SendResult,
    build_adapter_registry,
)
from ict_trader.notification.client import NotificationClient
from ict_trader.notification.config import (
    NotificationConfig,
    NotificationDedupConfig,
    NotificationDefaults,
    WorkerConfig,
)
from ict_trader.notification.metrics import (
    NotificationMetrics,
    create_notification_metrics,
)
from ict_trader.notification.types import (
    NotificationEnqueueRequest,
    NotificationEnqueueResult,
    NotificationMessage,
    NotificationStatus,
    NotificationUrgency,
)
from ict_trader.notification.worker import PgQueueWorker

__all__ = [
    "ChannelAdapterRegistry",
    "FeishuWebhookAdapter",
    "NotificationChannelAdapter",
    "NotificationClient",
    "NotificationConfig",
    "NotificationDedupConfig",
    "NotificationDefaults",
    "NotificationEnqueueRequest",
    "NotificationEnqueueResult",
    "NotificationMessage",
    "NotificationMetrics",
    "NotificationStatus",
    "NotificationUrgency",
    "PgQueueWorker",
    "SendOutcome",
    "SendResult",
    "WorkerConfig",
    "build_adapter_registry",
    "create_notification_metrics",
]
