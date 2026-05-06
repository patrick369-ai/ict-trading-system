"""``ChannelAdapterRegistry`` unit checks (spec §5.4)."""

from __future__ import annotations

import pytest

from ict_trader.notification.channels.base import (
    NotificationChannelAdapter,
    SendOutcome,
    SendResult,
)
from ict_trader.notification.channels.registry import (
    ChannelAdapterRegistry,
    ChannelNotRegisteredError,
    build_adapter_registry,
)
from ict_trader.notification.config import NotificationConfig
from ict_trader.notification.types import NotificationMessage, NotificationUrgency


class _FakeAdapter:
    """Hand-rolled stand-in (Protocol structural typing — no inheritance)."""

    def __init__(self, channel: str) -> None:
        self.channel = channel
        self.closed = False

    async def send(self, message: NotificationMessage) -> SendResult:
        del message
        return SendResult(outcome=SendOutcome.OK)

    async def aclose(self) -> None:
        self.closed = True


class TestChannelAdapterRegistry:
    def test_register_and_get(self) -> None:
        registry = ChannelAdapterRegistry()
        adapter: NotificationChannelAdapter = _FakeAdapter("feishu")
        registry.register(adapter)
        assert registry.get("feishu") is adapter
        assert registry.channels() == ("feishu",)

    def test_duplicate_register_raises(self) -> None:
        registry = ChannelAdapterRegistry()
        registry.register(_FakeAdapter("feishu"))
        with pytest.raises(ValueError, match="already registered"):
            registry.register(_FakeAdapter("feishu"))

    def test_get_unknown_channel_raises(self) -> None:
        registry = ChannelAdapterRegistry()
        registry.register(_FakeAdapter("feishu"))
        with pytest.raises(ChannelNotRegisteredError):
            registry.get("telegram")

    @pytest.mark.asyncio
    async def test_aclose_all_swallows_errors(self) -> None:
        class BoomAdapter(_FakeAdapter):
            async def aclose(self) -> None:
                raise RuntimeError("boom")

        registry = ChannelAdapterRegistry()
        adapter = _FakeAdapter("feishu")
        boom = BoomAdapter("telegram")
        registry.register(adapter)
        registry.register(boom)
        # Must not raise even when one adapter fails to close.
        await registry.aclose_all()
        assert adapter.closed is True


class TestBuildAdapterRegistry:
    def test_wires_feishu_adapter(self, notification_config: NotificationConfig) -> None:
        registry = build_adapter_registry(notification_config)
        assert registry.channels() == ("feishu",)
        adapter = registry.get("feishu")
        assert adapter.channel == "feishu"

    def test_factory_validates_webhook_present(
        self,
        notification_config: NotificationConfig,
    ) -> None:
        del notification_config  # fixture used only to confirm valid path works
        # Empty webhook is rejected at NotificationConfig validation,
        # which keeps build_adapter_registry from ever seeing it; verify
        # the FeishuWebhookAdapter constructor itself also rejects.
        from ict_trader.notification.channels.feishu import FeishuWebhookAdapter

        with pytest.raises(ValueError, match="non-empty"):
            FeishuWebhookAdapter(webhook_url="")


def _build_message() -> NotificationMessage:
    from datetime import UTC, datetime
    from uuid import uuid4

    from ict_trader.notification.types import NotificationStatus

    return NotificationMessage(
        id=uuid4(),
        event_kind="setup_armed",
        urgency=NotificationUrgency.WARNING,
        channel="feishu",
        payload={},
        idempotency_key="setup_armed:abc",
        occurred_at=datetime(2026, 5, 6, 12, 0, tzinfo=UTC),
        enqueued_at=datetime(2026, 5, 6, 12, 0, tzinfo=UTC),
        next_retry_at=datetime(2026, 5, 6, 12, 0, tzinfo=UTC),
        retry_count=0,
        max_retry=3,
        status=NotificationStatus.PENDING,
    )


@pytest.mark.asyncio
async def test_protocol_satisfied_structurally() -> None:
    adapter = _FakeAdapter("feishu")
    assert isinstance(adapter, NotificationChannelAdapter)
    result = await adapter.send(_build_message())
    assert result.outcome is SendOutcome.OK
