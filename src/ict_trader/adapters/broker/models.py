"""Broker adapter Pydantic data structures.

State machine (Patrick constraint #6):
    PENDING_SUBMIT → SUBMITTED → CONFIRMED → {FILLED | REJECTED | CANCELLED}

``Order.check_transition`` forbids SUBMITTED → FILLED directly; every fill must
go through CONFIRMED. This protects us from mistaking "TV UI accepted the
click" for "order actually rested on the book" — on TV UI, submit-click and
order-resting are separate events separated by an intensive-poll window.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


class OrderSide(StrEnum):
    BUY = "buy"
    SELL = "sell"


class OrderType(StrEnum):
    LIMIT = "limit"
    MARKET = "market"


class OrderStatus(StrEnum):
    PENDING_SUBMIT = "pending_submit"
    SUBMITTED = "submitted"
    CONFIRMED = "confirmed"
    FILLED = "filled"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


_ALLOWED_TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
    OrderStatus.PENDING_SUBMIT: frozenset({OrderStatus.SUBMITTED, OrderStatus.REJECTED}),
    OrderStatus.SUBMITTED: frozenset({OrderStatus.CONFIRMED, OrderStatus.REJECTED}),
    OrderStatus.CONFIRMED: frozenset({OrderStatus.FILLED, OrderStatus.CANCELLED}),
    OrderStatus.FILLED: frozenset(),
    OrderStatus.REJECTED: frozenset(),
    OrderStatus.CANCELLED: frozenset(),
}


class IllegalStatusTransitionError(ValueError):
    """Raised when Order.check_transition / with_status rejects a hop."""


class PositionSide(StrEnum):
    LONG = "long"
    SHORT = "short"
    FLAT = "flat"


class BrokerCapabilities(BaseModel):
    """Declares which optional BrokerAdapter methods the concrete impl supports.

    Phase 1 TV paper broker sets all three to False — modify_order, partial_close,
    trailing_sl are not implementable via simple DOM automation and are deferred
    to Phase 6 / Phase 13 (Tradovate). Callers MUST gate usage on these flags.
    """

    model_config = ConfigDict(frozen=True)

    supports_modify_order: bool = False
    supports_partial_close: bool = False
    supports_trailing_sl: bool = False


class Order(BaseModel):
    """Bracket order as seen by the adapter layer.

    ``local_id`` is the only stable identifier across the Python ↔ TV boundary
    because TV UI does not return a broker-assigned order ID. ``broker_ref``
    may later hold a heuristic-match token (symbol+price+qty+ts window, see
    TVPaperBrokerAdapter).
    """

    model_config = ConfigDict(validate_assignment=True)

    local_id: UUID = Field(default_factory=uuid4)
    broker_ref: str | None = None

    symbol: str
    side: OrderSide
    order_type: OrderType = OrderType.LIMIT
    qty: Decimal
    limit_price: Decimal | None = None
    tp_price: Decimal | None = None
    sl_price: Decimal | None = None

    status: OrderStatus = OrderStatus.PENDING_SUBMIT
    submitted_at: datetime | None = None
    confirmed_at: datetime | None = None
    filled_at: datetime | None = None

    fill_price: Decimal | None = None
    fill_qty: Decimal | None = None
    reject_reason: str | None = None

    @staticmethod
    def check_transition(old: OrderStatus, new: OrderStatus) -> None:
        """Raise IllegalStatusTransitionError if ``old -> new`` is not permitted.

        Same status is always allowed (no-op). Terminal states forbid any
        further transition — once FILLED/REJECTED/CANCELLED, the order
        is frozen.
        """
        if old == new:
            return
        allowed = _ALLOWED_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalStatusTransitionError(
                f"illegal order status transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def with_status(self, new: OrderStatus, **extra: Any) -> Order:
        """Return a copy with updated status, respecting the state machine."""
        self.check_transition(self.status, new)
        data = self.model_dump()
        data.update(extra)
        data["status"] = new
        now = datetime.now(UTC)
        if new == OrderStatus.SUBMITTED and data.get("submitted_at") is None:
            data["submitted_at"] = now
        if new == OrderStatus.CONFIRMED and data.get("confirmed_at") is None:
            data["confirmed_at"] = now
        if new == OrderStatus.FILLED and data.get("filled_at") is None:
            data["filled_at"] = now
        return Order(**data)


class OrderResponse(BaseModel):
    """Returned by ``BrokerAdapter.place_order``.

    ``accepted=True`` does NOT mean the order is live — it means the adapter
    successfully submitted the click. Call ``get_orders()`` or await the
    intensive-poll confirmation to verify the order rested on the book.
    """

    model_config = ConfigDict(frozen=True)

    local_id: UUID
    accepted: bool
    status: OrderStatus
    message: str | None = None
    raw: dict[str, Any] | None = None


class Position(BaseModel):
    model_config = ConfigDict(frozen=True)

    symbol: str
    side: PositionSide
    qty: Decimal
    avg_price: Decimal | None = None
    unrealized_pnl: Decimal | None = None
    raw: dict[str, Any] | None = None


class HealthStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    healthy: bool
    adapter: str
    details: dict[str, Any] = Field(default_factory=dict)
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
