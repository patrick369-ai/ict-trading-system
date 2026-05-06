"""Channel adapters for the notification layer.

v0 ships only :class:`FeishuWebhookAdapter`. New channels (Telegram /
Slack / Email / SMS) extend the spec §5.2 table and add a sibling module
here without touching the worker.
"""

from __future__ import annotations

from ict_trader.notification.channels.base import (
    NotificationChannelAdapter,
    SendOutcome,
    SendResult,
)
from ict_trader.notification.channels.feishu import FeishuWebhookAdapter
from ict_trader.notification.channels.registry import (
    ChannelAdapterRegistry,
    build_adapter_registry,
)

__all__ = [
    "ChannelAdapterRegistry",
    "FeishuWebhookAdapter",
    "NotificationChannelAdapter",
    "SendOutcome",
    "SendResult",
    "build_adapter_registry",
]
