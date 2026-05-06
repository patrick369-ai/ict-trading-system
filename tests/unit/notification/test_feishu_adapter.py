"""``FeishuWebhookAdapter`` send + classification (spec §5.3)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
import respx

from ict_trader.notification.channels.base import SendOutcome
from ict_trader.notification.channels.feishu import FeishuWebhookAdapter
from ict_trader.notification.types import (
    NotificationMessage,
    NotificationStatus,
    NotificationUrgency,
)

_WEBHOOK = "https://example.invalid/webhook"


def _message(urgency: NotificationUrgency = NotificationUrgency.WARNING) -> NotificationMessage:
    return NotificationMessage(
        id=uuid4(),
        event_kind="position_sl_hit",
        urgency=urgency,
        channel="feishu",
        payload={
            "position_id": "pos-1",
            "symbol": "NQ",
            "realized_pnl": -150.0,
            "ignored_none_field": None,
        },
        idempotency_key="position_sl_hit:pos-1",
        occurred_at=datetime(2026, 5, 6, 12, 0, tzinfo=UTC),
        enqueued_at=datetime(2026, 5, 6, 12, 0, tzinfo=UTC),
        next_retry_at=datetime(2026, 5, 6, 12, 0, tzinfo=UTC),
        retry_count=0,
        max_retry=3,
        status=NotificationStatus.PENDING,
    )


@pytest.mark.asyncio
async def test_format_body_prefixes_urgency_tag_and_drops_none() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"code": 0}))
    async with httpx.AsyncClient(transport=transport) as client:
        adapter = FeishuWebhookAdapter(webhook_url=_WEBHOOK, http_client=client)
        body = adapter._format_body(_message(NotificationUrgency.CRITICAL))
    assert body.startswith("[CRITICAL] position_sl_hit\n")
    assert "position_id=pos-1" in body
    assert "ignored_none_field" not in body
    assert "correlation_id=" in body
    assert body.rstrip().endswith("occurred_at=2026-05-06T12:00:00+00:00")


@pytest.mark.asyncio
async def test_body_override_uses_payload_body() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"code": 0}))
    async with httpx.AsyncClient(transport=transport) as client:
        adapter = FeishuWebhookAdapter(webhook_url=_WEBHOOK, http_client=client)
        message = _message().model_copy(update={"payload": {"body": "hello\nworld"}})
        body = adapter._format_body(message)
    assert "[WARNING] position_sl_hit\nhello\nworld\n" in body


@pytest.mark.asyncio
async def test_send_ok_when_feishu_returns_code_zero() -> None:
    async with respx.mock, httpx.AsyncClient() as client:
        respx.post(_WEBHOOK).mock(
            return_value=httpx.Response(200, json={"code": 0, "msg": "success"}),
        )
        adapter = FeishuWebhookAdapter(webhook_url=_WEBHOOK, http_client=client)
        result = await adapter.send(_message())
    assert result.outcome is SendOutcome.OK
    assert result.http_status == 200


@pytest.mark.asyncio
async def test_send_permanent_failure_when_code_non_zero() -> None:
    async with respx.mock, httpx.AsyncClient() as client:
        respx.post(_WEBHOOK).mock(
            return_value=httpx.Response(200, json={"code": 1, "msg": "invalid token"}),
        )
        adapter = FeishuWebhookAdapter(webhook_url=_WEBHOOK, http_client=client)
        result = await adapter.send(_message())
    assert result.outcome is SendOutcome.PERMANENT_FAILURE
    assert result.error_class == "FeishuBusinessError"


@pytest.mark.asyncio
async def test_send_permanent_failure_on_4xx() -> None:
    async with respx.mock, httpx.AsyncClient() as client:
        respx.post(_WEBHOOK).mock(return_value=httpx.Response(404))
        adapter = FeishuWebhookAdapter(webhook_url=_WEBHOOK, http_client=client)
        result = await adapter.send(_message())
    assert result.outcome is SendOutcome.PERMANENT_FAILURE
    assert result.http_status == 404


@pytest.mark.asyncio
async def test_send_transient_failure_on_429_rate_limit() -> None:
    async with respx.mock, httpx.AsyncClient() as client:
        respx.post(_WEBHOOK).mock(return_value=httpx.Response(429))
        adapter = FeishuWebhookAdapter(webhook_url=_WEBHOOK, http_client=client)
        result = await adapter.send(_message())
    assert result.outcome is SendOutcome.TRANSIENT_FAILURE
    assert result.http_status == 429


@pytest.mark.asyncio
async def test_send_transient_failure_on_5xx() -> None:
    async with respx.mock, httpx.AsyncClient() as client:
        respx.post(_WEBHOOK).mock(return_value=httpx.Response(503))
        adapter = FeishuWebhookAdapter(webhook_url=_WEBHOOK, http_client=client)
        result = await adapter.send(_message())
    assert result.outcome is SendOutcome.TRANSIENT_FAILURE
    assert result.http_status == 503


@pytest.mark.asyncio
async def test_send_transient_failure_on_network_error() -> None:
    async with respx.mock, httpx.AsyncClient() as client:
        respx.post(_WEBHOOK).mock(side_effect=httpx.ConnectError("dns"))
        adapter = FeishuWebhookAdapter(webhook_url=_WEBHOOK, http_client=client)
        result = await adapter.send(_message())
    assert result.outcome is SendOutcome.TRANSIENT_FAILURE
    assert result.error_class == "ConnectError"


@pytest.mark.asyncio
async def test_send_transient_failure_on_timeout() -> None:
    async with respx.mock, httpx.AsyncClient() as client:
        respx.post(_WEBHOOK).mock(side_effect=httpx.ReadTimeout("slow"))
        adapter = FeishuWebhookAdapter(webhook_url=_WEBHOOK, http_client=client)
        result = await adapter.send(_message())
    assert result.outcome is SendOutcome.TRANSIENT_FAILURE
    assert result.error_class == "ReadTimeout"


@pytest.mark.asyncio
async def test_send_permanent_failure_on_200_with_no_decodable_body() -> None:
    async with respx.mock, httpx.AsyncClient() as client:
        respx.post(_WEBHOOK).mock(return_value=httpx.Response(200, text="<html>ok</html>"))
        adapter = FeishuWebhookAdapter(webhook_url=_WEBHOOK, http_client=client)
        result = await adapter.send(_message())
    assert result.outcome is SendOutcome.PERMANENT_FAILURE
    assert result.error_class == "FeishuMalformedResponse"


@pytest.mark.asyncio
async def test_owned_client_is_closed_on_aclose() -> None:
    adapter = FeishuWebhookAdapter(webhook_url=_WEBHOOK)
    await adapter.aclose()
    assert adapter._http.is_closed


@pytest.mark.asyncio
async def test_borrowed_client_is_not_closed_on_aclose() -> None:
    async with httpx.AsyncClient() as client:
        adapter = FeishuWebhookAdapter(webhook_url=_WEBHOOK, http_client=client)
        await adapter.aclose()
        assert client.is_closed is False
