"""Feishu (Lark) incoming-webhook channel adapter.

Per ``docs/m2/notification_layer_contract.md`` §5.3 / §5.5.

v0 supports only ``msg_type=text``; ``[CRITICAL]`` / ``[URGENT]`` /
``[WARNING]`` / ``[INFO]`` urgency tags are encoded as a text prefix
rather than via Feishu's interactive ``@all`` syntax (deferred per
spec §1.2.3).

Failure classification (spec §5.3.2):

| condition                                    | outcome                |
| -------------------------------------------- | ---------------------- |
| HTTP 200 + body ``{"code": 0}``              | ``OK``                 |
| HTTP 200 + body ``{"code": ≠0}``             | ``PERMANENT_FAILURE``  |
| HTTP 4xx (excluding 408 / 429)               | ``PERMANENT_FAILURE``  |
| HTTP 408 / 429 / 5xx                         | ``TRANSIENT_FAILURE``  |
| ``httpx.NetworkError`` / ``httpx.TimeoutException`` | ``TRANSIENT_FAILURE`` |
| any other unexpected exception               | ``TRANSIENT_FAILURE``  |

The ``webhook_url`` is treated as a secret: it is never logged,
returned as part of ``SendResult.error_message``, or interpolated into
exception strings.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from ict_trader.notification.channels.base import (
    NotificationChannelAdapter,
    SendOutcome,
    SendResult,
)
from ict_trader.notification.types import NotificationMessage, NotificationUrgency

__all__ = ["DEFAULT_TIMEOUT", "FeishuWebhookAdapter"]


_logger = logging.getLogger("ict_trader.notification.channels.feishu")
_ERROR_MESSAGE_TRUNCATE = 512
_RESERVED_PAYLOAD_KEYS = frozenset({"correlation_id", "occurred_at"})


DEFAULT_TIMEOUT = httpx.Timeout(connect=5.0, read=10.0, write=10.0, pool=5.0)


class FeishuWebhookAdapter(NotificationChannelAdapter):
    """Adapter that POSTs ``msg_type=text`` payloads to a Feishu webhook URL."""

    channel = "feishu"

    def __init__(
        self,
        *,
        webhook_url: str,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        if not webhook_url:
            raise ValueError("FeishuWebhookAdapter requires a non-empty webhook_url")
        self._webhook_url = webhook_url
        self._owns_client = http_client is None
        self._http: httpx.AsyncClient = http_client or httpx.AsyncClient(
            timeout=DEFAULT_TIMEOUT,
        )

    async def send(self, message: NotificationMessage) -> SendResult:
        body_text = self._format_body(message)
        try:
            response = await self._http.post(
                self._webhook_url,
                json={"msg_type": "text", "content": {"text": body_text}},
                timeout=DEFAULT_TIMEOUT,
            )
        except httpx.TimeoutException as exc:
            return _transient(exc)
        except httpx.NetworkError as exc:
            return _transient(exc)
        except Exception as exc:
            _logger.warning(
                "feishu_send_unexpected_exception",
                extra={
                    "exc_class": type(exc).__name__,
                    "event_kind": message.event_kind,
                },
            )
            return _transient(exc)
        return self._classify_response(response)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._http.aclose()

    # ------------------------------------------------------------------

    def _format_body(self, message: NotificationMessage) -> str:
        prefix = f"[{_urgency_tag(message.urgency)}] {message.event_kind}"
        lines: list[str] = [prefix]

        body_override = message.payload.get("body")
        if isinstance(body_override, str) and body_override:
            lines.append(body_override)
        else:
            for key, value in message.payload.items():
                if value is None:
                    continue
                if key in _RESERVED_PAYLOAD_KEYS:
                    continue
                lines.append(f"{key}={_render_value(value)}")

        lines.append(f"correlation_id={message.id}")
        lines.append(f"occurred_at={message.occurred_at.isoformat()}")
        return "\n".join(lines)

    def _classify_response(self, response: httpx.Response) -> SendResult:
        status = response.status_code
        if status == 200:
            try:
                body = response.json()
            except (json.JSONDecodeError, ValueError):
                body = None
            if isinstance(body, dict):
                code = body.get("code")
                if code == 0:
                    return SendResult(outcome=SendOutcome.OK, http_status=200)
                if code is not None and code != 0:
                    msg = str(body.get("msg", "unknown"))
                    return SendResult(
                        outcome=SendOutcome.PERMANENT_FAILURE,
                        error_class="FeishuBusinessError",
                        error_message=f"feishu code={code} msg={msg}"[:_ERROR_MESSAGE_TRUNCATE],
                        http_status=200,
                    )
            return SendResult(
                outcome=SendOutcome.PERMANENT_FAILURE,
                error_class="FeishuMalformedResponse",
                error_message="HTTP 200 with no decodable Feishu code",
                http_status=200,
            )

        if status in {408, 429} or 500 <= status < 600:
            return SendResult(
                outcome=SendOutcome.TRANSIENT_FAILURE,
                error_class="FeishuTransientHTTP",
                error_message=f"HTTP {status}",
                http_status=status,
            )
        if 400 <= status < 500:
            return SendResult(
                outcome=SendOutcome.PERMANENT_FAILURE,
                error_class="FeishuClientHTTP",
                error_message=f"HTTP {status}",
                http_status=status,
            )

        return SendResult(
            outcome=SendOutcome.TRANSIENT_FAILURE,
            error_class="FeishuUnexpectedHTTP",
            error_message=f"HTTP {status}",
            http_status=status,
        )


def _urgency_tag(urgency: NotificationUrgency) -> str:
    return urgency.value.upper()


def _render_value(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float, bool)):
        return str(value)
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    except (TypeError, ValueError):
        return repr(value)


def _transient(exc: BaseException) -> SendResult:
    return SendResult(
        outcome=SendOutcome.TRANSIENT_FAILURE,
        error_class=type(exc).__name__,
        error_message=repr(exc)[:_ERROR_MESSAGE_TRUNCATE],
    )
