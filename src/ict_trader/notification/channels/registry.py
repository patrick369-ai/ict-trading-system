"""``ChannelAdapterRegistry`` + ``build_adapter_registry`` factory.

Per ``docs/m2/notification_layer_contract.md`` §5.4 the worker pulls
adapters from a process-local registry keyed by channel name. v0 wires
only ``feishu``; new channels register here without touching the
worker (spec §5.2 / §1.2.1).

``build_adapter_registry(notification_config)`` is the CLI lifecycle
factory that constructs the v0 adapters from a validated
:class:`NotificationConfig` (spec §5.4 + §7.4 fail-closed semantics).
"""

from __future__ import annotations

import logging

from ict_trader.notification.channels.base import NotificationChannelAdapter
from ict_trader.notification.channels.feishu import FeishuWebhookAdapter
from ict_trader.notification.config import NotificationConfig

__all__ = [
    "ChannelAdapterRegistry",
    "ChannelNotRegisteredError",
    "build_adapter_registry",
]


_logger = logging.getLogger("ict_trader.notification.channels.registry")


class ChannelNotRegisteredError(KeyError):
    """Raised when ``ChannelAdapterRegistry.get`` cannot find a channel."""


class ChannelAdapterRegistry:
    """Process-local channel-name → adapter map."""

    def __init__(self) -> None:
        self._adapters: dict[str, NotificationChannelAdapter] = {}

    def register(self, adapter: NotificationChannelAdapter) -> None:
        """Add ``adapter`` under ``adapter.channel``; reject duplicates."""

        channel = adapter.channel
        if channel in self._adapters:
            raise ValueError(
                f"channel {channel!r} already registered; "
                "instantiate one registry per process",
            )
        self._adapters[channel] = adapter

    def get(self, channel: str) -> NotificationChannelAdapter:
        """Return the adapter registered for ``channel``."""

        try:
            return self._adapters[channel]
        except KeyError as exc:
            raise ChannelNotRegisteredError(
                f"channel {channel!r} is not registered "
                f"(registered: {sorted(self._adapters)})",
            ) from exc

    def channels(self) -> tuple[str, ...]:
        """Return the registered channel names (sorted, for stability)."""

        return tuple(sorted(self._adapters))

    async def aclose_all(self) -> None:
        """Close every registered adapter; swallow individual errors."""

        for channel, adapter in list(self._adapters.items()):
            try:
                await adapter.aclose()
            except Exception as exc:
                _logger.warning(
                    "channel_adapter_aclose_failed",
                    extra={"channel": channel, "exc": repr(exc)},
                )


def build_adapter_registry(config: NotificationConfig) -> ChannelAdapterRegistry:
    """Wire the v0 adapters from a validated config (spec §5.4)."""

    registry = ChannelAdapterRegistry()
    feishu = FeishuWebhookAdapter(webhook_url=config.feishu.webhook)
    registry.register(feishu)
    return registry
