"""End-to-end integration tests for TVPaperBrokerAdapter.

These tests require:
    - TradingView Desktop open with a chart and the paper-trading panel visible
    - Chrome launched with --remote-debugging-port=9222 (CDP)
    - tradingview-mcp reachable at the configured server_path

Run with::

    pytest -m requires_tv tests/integration/test_tv_paper_broker_e2e.py

Use a tiny qty and very far TP/SL to avoid accidental fills.
"""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path

import pytest

from ict_trader.adapters.broker import (
    Order,
    OrderSide,
    OrderStatus,
    TVPaperBrokerAdapter,
)
from ict_trader.adapters.broker.factory import build_tv_paper_adapter, load_tv_config

_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "tradingview.yaml"

# Bracket far away from NQ price — adjust if fills happen in practice.
_FAR_BUY_ORDER = Order(
    symbol="MNQ",
    side=OrderSide.BUY,
    qty=Decimal("1"),
    limit_price=Decimal("10000"),
    tp_price=Decimal("10100"),
    sl_price=Decimal("9900"),
)


@pytest.fixture
async def live_adapter() -> AsyncIterator[TVPaperBrokerAdapter]:
    mcp, adapter = build_tv_paper_adapter(load_tv_config(_CONFIG_PATH))
    await mcp.start()
    try:
        yield adapter
    finally:
        # Best-effort cleanup before tear-down. Safe on shared accounts because
        # flatten_all only touches rows this adapter placed.
        with contextlib.suppress(Exception):
            await adapter.flatten_all()
        await mcp.close()


@pytest.mark.requires_tv
async def test_health_check(live_adapter: TVPaperBrokerAdapter) -> None:
    health = await live_adapter.health_check()
    assert health.adapter == "tv_paper"
    assert health.details.get("mcp") is True
    # Don't hard-assert healthy=True: it depends on TV panel state. Just verify
    # we got a structured response back from the full ui_evaluate round-trip.
    assert "has_submit_btn" in health.details or "error" in health.details


@pytest.mark.requires_tv
async def test_place_and_cancel(live_adapter: TVPaperBrokerAdapter) -> None:
    response = await live_adapter.place_order(_FAR_BUY_ORDER)
    assert response.accepted is True
    assert response.status is OrderStatus.SUBMITTED

    cancelled = await live_adapter.cancel_order(response.local_id)
    assert cancelled is True

    # After cancel, the tracked order must reflect terminal CANCELLED state.
    orders = await live_adapter.get_orders()
    tracked = next(o for o in orders if o.local_id == response.local_id)
    assert tracked.status is OrderStatus.CANCELLED


@pytest.mark.requires_tv
async def test_place_and_flatten(live_adapter: TVPaperBrokerAdapter) -> None:
    response = await live_adapter.place_order(_FAR_BUY_ORDER)
    assert response.accepted is True

    count = await live_adapter.flatten_all()
    # count may be 0 if TV's toast debounce already retired the order; the
    # contract is that flatten_all returns an int and drives local state to
    # CANCELLED regardless.
    assert isinstance(count, int)

    orders = await live_adapter.get_orders()
    tracked = next(o for o in orders if o.local_id == response.local_id)
    assert tracked.status is OrderStatus.CANCELLED
