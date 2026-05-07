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
    STOP_LIMIT = "stop_limit"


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

    Phase 1 TV paper broker sets the original three to False — modify_order,
    partial_close, trailing_sl are not implementable via simple DOM automation
    and are deferred to Phase 6 / Phase 13 (Tradovate). Callers MUST gate usage
    on these flags.

    Phase 3+ adds three multi-instrument / concurrency descriptors so a Risk
    Engine can size routing decisions before a place_order roundtrip:

        ``supports_multi_instrument``  —  adapter can hold positions in more
            than one symbol concurrently. Phase 3 paper-sim is True; Phase 1
            TV-paper defaults to False because the live page is one symbol at
            a time.
        ``supports_concurrent_orders``  —  ``place_order`` is reentrant; two
            concurrent calls do not race on the same UI dialog. Phase 3 paper-
            sim is True; Phase 1 TV-paper defaults to False (callers serialize).
        ``max_concurrent_positions``  —  hard cap on simultaneously open
            positions (across all symbols). ``None`` means unlimited, which is
            the paper-sim default; production adapters override.
    """

    model_config = ConfigDict(frozen=True)

    supports_modify_order: bool = False
    supports_partial_close: bool = False
    supports_trailing_sl: bool = False
    supports_multi_instrument: bool = False
    supports_concurrent_orders: bool = False
    max_concurrent_positions: int | None = None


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


class PerSymbolPortfolio(BaseModel):
    """Per-symbol breakdown row inside a ``PortfolioSummary``.

    ``unrealized_pnl`` is in account currency (USD) when the adapter has a
    last-mark price for the symbol, else ``Decimal(0)`` for a flat row.
    ``risk_dollars`` is the sum of (``|entry - sl|`` * remaining_qty * point_value)
    across the symbol's open legs — the dollar amount at risk if every active
    SL fires simultaneously.
    """

    model_config = ConfigDict(frozen=True)

    symbol: str
    side: PositionSide
    qty: Decimal
    avg_price: Decimal | None = None
    last_price: Decimal | None = None
    unrealized_pnl: Decimal = Decimal(0)
    realized_pnl: Decimal = Decimal(0)
    open_leg_count: int = 0
    risk_dollars: Decimal = Decimal(0)


class PortfolioSummary(BaseModel):
    """Aggregate snapshot of all symbols held by a broker adapter.

    M2 Phase-3 stub contract: the architecture-lead's W1-02 broker_layer_contract
    will pin the canonical field set; until then, callers should treat
    ``total_concurrent_risk_pct`` as ``None`` whenever ``account_equity`` is not
    supplied to ``get_portfolio_summary``. Field names here are intentionally
    minimal so a Risk Engine can pre-check before placing the next order.
    """

    model_config = ConfigDict(frozen=True)

    total_unrealized_pnl: Decimal = Decimal(0)
    total_realized_pnl: Decimal = Decimal(0)
    total_risk_dollars: Decimal = Decimal(0)
    total_concurrent_risk_pct: Decimal | None = None
    open_position_count: int = 0
    per_symbol: dict[str, PerSymbolPortfolio] = Field(default_factory=dict)
    snapshot_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
