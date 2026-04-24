"""Unit tests for the broker adapter contract and state machine.

Intentionally mock-light (Patrick constraint): no MCP mocking of place_order
round-trips here — that's covered by the live @requires_tv integration tests.
These tests verify the *shape* of the adapter: capabilities, NotImplementedError
markers, and the status-transition invariant.
"""

from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import pytest

from ict_trader.adapters.broker import (
    BrokerCapabilityError,
    IllegalStatusTransitionError,
    Order,
    OrderSide,
    OrderStatus,
    TVAdapterConfig,
    TVPaperBrokerAdapter,
)
from ict_trader.adapters.mcp.client import MCPClient, MCPConfig


def _make_adapter() -> TVPaperBrokerAdapter:
    mcp = MCPClient(
        MCPConfig(
            server_path="/tmp/unused-in-unit-tests",
            node_command="node",
            cdp_host="127.0.0.1",
            cdp_port=9222,
            host_detect_strategies=[],
            call_timeout_seconds=5,
            max_reconnect_attempts=1,
            reconnect_delay_seconds=1,
        )
    )
    cfg = TVAdapterConfig(
        intensive_interval_seconds=0.5,
        intensive_timeout_seconds=10,
        reconcile_interval_seconds=30,
    )
    return TVPaperBrokerAdapter(mcp, cfg)


def test_capabilities_all_false_in_phase1() -> None:
    """TV paper adapter declares no optional capability in Phase 1."""
    caps = _make_adapter().capabilities
    assert caps.supports_modify_order is False
    assert caps.supports_partial_close is False
    assert caps.supports_trailing_sl is False


async def test_not_implemented_modify_and_partial_close() -> None:
    """modify_order and partial_close must raise with 'Phase 6' in the message."""
    adapter = _make_adapter()
    lid = uuid4()
    with pytest.raises(BrokerCapabilityError, match="Phase 6"):
        await adapter.modify_order(lid, limit_price=Decimal("100"))
    with pytest.raises(BrokerCapabilityError, match="Phase 6"):
        await adapter.partial_close("MNQ", Decimal("1"))


def test_order_status_no_skip() -> None:
    """The state machine forbids SUBMITTED → FILLED without passing CONFIRMED."""
    order = Order(
        symbol="MNQ",
        side=OrderSide.BUY,
        qty=Decimal("1"),
        limit_price=Decimal("19850"),
        tp_price=Decimal("19900"),
        sl_price=Decimal("19800"),
    )
    submitted = order.with_status(OrderStatus.SUBMITTED)

    # Illegal skip: SUBMITTED → FILLED
    with pytest.raises(IllegalStatusTransitionError):
        submitted.with_status(OrderStatus.FILLED)

    # Legal path: SUBMITTED → CONFIRMED → FILLED
    confirmed = submitted.with_status(OrderStatus.CONFIRMED)
    filled = confirmed.with_status(OrderStatus.FILLED, fill_price=Decimal("19850"))
    assert filled.status is OrderStatus.FILLED
    assert filled.fill_price == Decimal("19850")

    # Terminal states are frozen: FILLED → anything is illegal.
    with pytest.raises(IllegalStatusTransitionError):
        filled.with_status(OrderStatus.CANCELLED)
