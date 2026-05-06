"""``NotificationChannelAdapter`` Protocol + send result types.

Per ``docs/m2/notification_layer_contract.md`` §5.1.

Adapters convert a :class:`NotificationMessage` into a channel-specific
transport call and report back a :class:`SendResult` with one of three
outcomes. Worker behaviour keys off ``outcome`` only — adapters never
mutate the queue / dlq tables themselves and never raise to signal
business state (raise = bug, caught by the worker's defensive wrapper).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict

from ict_trader.notification.types import NotificationMessage

__all__ = [
    "NotificationChannelAdapter",
    "SendOutcome",
    "SendResult",
]


class SendOutcome(StrEnum):
    """Tri-state outcome the worker keys off (spec §4.7 / §5.1)."""

    OK = "ok"
    TRANSIENT_FAILURE = "transient_failure"
    PERMANENT_FAILURE = "permanent_failure"


class SendResult(BaseModel):
    """Adapter report of one ``send(...)`` call."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    outcome: SendOutcome
    error_class: str | None = None
    error_message: str | None = None
    http_status: int | None = None


@runtime_checkable
class NotificationChannelAdapter(Protocol):
    """Structural interface every channel adapter satisfies."""

    @property
    def channel(self) -> str:
        """Channel name (matches ``NotificationMessage.channel``)."""

    async def send(self, message: NotificationMessage) -> SendResult:
        """Deliver one message and report the transport outcome."""

    async def aclose(self) -> None:
        """Release transport-side resources (``httpx.AsyncClient`` etc.)."""
