"""Unit tests for TVPaperBrokerAdapter — INN-175 completeness coverage.

Mock surface: a ``FakeMCPClient`` stand-in replaces the real ``MCPClient`` and
implements just enough of its interface (``call`` / ``health`` /
``resolved_host``) for the adapter to drive its ui_evaluate-shaped state
machine without spinning up Node + CDP. The fake records every expression
sent to ``ui_evaluate`` and answers from a script of pre-staged responses.

Why no real MCP roundtrip here: the ``@requires_tv`` integration test in
``tests/integration/test_tv_paper_broker_e2e.py`` already exercises the
real Node ↔ DOM path. This file isolates the Python adapter logic — the
parts that turn JS-side dicts into Pydantic Position/Order, drive the
SUBMITTED→CONFIRMED transition, and gate flatten_all under the shared-
account safety policy.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest

from ict_trader.adapters.broker import (
    BrokerCapabilityError,
    BrokerConnectionError,
    BrokerOrderError,
    IllegalStatusTransitionError,
    Order,
    OrderSide,
    OrderStatus,
    PositionSide,
    TVAdapterConfig,
    TVPaperBrokerAdapter,
)
from ict_trader.adapters.broker.tv_paper import (
    _extract_symbol,
    _format_price,
    _format_qty,
    _heuristic_match_order,
    _parse_position_row,
    _to_decimal,
)
from ict_trader.adapters.mcp.client import MCPError


class FakeMCPClient:
    """Minimal MCPClient stand-in.

    `responses` is a list[Any] returned in order from `call("ui_evaluate", ...)`;
    when exhausted, the last value repeats. Set entries to an `MCPError`
    instance to simulate a transport-layer failure on that call.

    The recorded `expressions` are useful for asserting that the adapter
    constructed the right JS expression for a given Python operation.
    """

    def __init__(
        self,
        responses: list[Any] | None = None,
        *,
        health_value: bool = True,
        resolved_host: str | None = "127.0.0.1",
    ) -> None:
        self._responses = list(responses or [])
        self._idx = 0
        self.expressions: list[str] = []
        self._health_value = health_value
        self.resolved_host = resolved_host

    async def call(self, tool: str, arguments: dict[str, Any] | None = None) -> Any:
        if tool != "ui_evaluate":
            raise AssertionError(f"unexpected MCP tool {tool!r}")
        expr = (arguments or {}).get("expression", "")
        self.expressions.append(expr)
        if not self._responses:
            return None
        if self._idx < len(self._responses):
            value = self._responses[self._idx]
            self._idx += 1
        else:
            value = self._responses[-1]
        if isinstance(value, MCPError):
            raise value
        # Wrap in {result: ...} envelope occasionally to match real shape.
        return {"result": value}

    async def health(self) -> bool:
        return self._health_value


def _make_config() -> TVAdapterConfig:
    # Tight intervals so unit tests don't sit on the real Strategy A 0.5s
    # cadence — the intensive_confirm task is mostly disabled in unit tests
    # by short-circuit conditions, but using 0.0 / 0.0 means even if it ran
    # the test wouldn't sleep.
    return TVAdapterConfig(
        intensive_interval_seconds=0.0,
        intensive_timeout_seconds=0.0,
        reconcile_interval_seconds=30.0,
    )


def _make_adapter(
    fake: FakeMCPClient | None = None,
    *,
    js_already_injected: bool = True,
) -> tuple[TVPaperBrokerAdapter, FakeMCPClient]:
    fake = fake or FakeMCPClient()
    adapter = TVPaperBrokerAdapter(fake, _make_config())  # type: ignore[arg-type]
    if js_already_injected:
        # Bypass the place_order.js injection roundtrip so tests can stage
        # exactly the responses they care about. Real adapters run injection
        # on the first MCP call; the integration test exercises that path.
        adapter._js_injected = True
    return adapter, fake


def _make_order(
    *,
    symbol: str = "MNQ",
    side: OrderSide = OrderSide.BUY,
    qty: Decimal = Decimal("1"),
    limit_price: Decimal = Decimal("19850"),
    tp_price: Decimal = Decimal("19900"),
    sl_price: Decimal = Decimal("19800"),
) -> Order:
    return Order(
        symbol=symbol,
        side=side,
        qty=qty,
        limit_price=limit_price,
        tp_price=tp_price,
        sl_price=sl_price,
    )


# ---------------------------------------------------------------------------
# capabilities
# ---------------------------------------------------------------------------


def test_capabilities_legacy_three_false() -> None:
    """Original three Phase 1 caps remain False (ADR-001 v2 frozen)."""
    adapter, _ = _make_adapter()
    caps = adapter.capabilities
    assert caps.supports_modify_order is False
    assert caps.supports_partial_close is False
    assert caps.supports_trailing_sl is False


def test_capabilities_m2_three_explicit_phase1_defaults() -> None:
    """W1-02 spec §3.2 lock: three new fields explicit + matching Phase 1."""
    adapter, _ = _make_adapter()
    caps = adapter.capabilities
    assert caps.supports_multi_instrument is False
    assert caps.supports_concurrent_orders is False
    assert caps.max_concurrent_positions is None


def test_capabilities_is_frozen_pydantic() -> None:
    """frozen=True on the BrokerCapabilities Pydantic model — mutation forbidden."""
    from pydantic import ValidationError

    adapter, _ = _make_adapter()
    with pytest.raises(ValidationError):
        adapter.capabilities.supports_modify_order = True


# ---------------------------------------------------------------------------
# capability-gated NotImplementedError markers
# ---------------------------------------------------------------------------


async def test_modify_order_raises_phase6() -> None:
    adapter, _ = _make_adapter()
    with pytest.raises(BrokerCapabilityError, match="Phase 6"):
        await adapter.modify_order(uuid4(), limit_price=Decimal("100"))


async def test_partial_close_raises_phase6() -> None:
    adapter, _ = _make_adapter()
    with pytest.raises(BrokerCapabilityError, match="Phase 6"):
        await adapter.partial_close("MNQ", Decimal("1"))


def test_capability_error_is_notimplementederror_subclass() -> None:
    """Patrick constraint #3: BrokerCapabilityError must remain greppable."""
    assert issubclass(BrokerCapabilityError, NotImplementedError)


# ---------------------------------------------------------------------------
# state machine invariants
# ---------------------------------------------------------------------------


def test_order_state_machine_no_skip() -> None:
    order = _make_order()
    submitted = order.with_status(OrderStatus.SUBMITTED)
    with pytest.raises(IllegalStatusTransitionError):
        submitted.with_status(OrderStatus.FILLED)
    confirmed = submitted.with_status(OrderStatus.CONFIRMED)
    filled = confirmed.with_status(OrderStatus.FILLED, fill_price=Decimal("19850"))
    assert filled.status is OrderStatus.FILLED
    with pytest.raises(IllegalStatusTransitionError):
        filled.with_status(OrderStatus.CANCELLED)


# ---------------------------------------------------------------------------
# heuristic helpers
# ---------------------------------------------------------------------------


def test_format_price_strips_trailing_zeros() -> None:
    assert _format_price(Decimal("19850.00")) == "19850"
    assert _format_price(Decimal("19850.250")) == "19850.25"
    assert _format_price(Decimal("0.00050")) == "0.0005"


def test_format_qty_int_and_decimal() -> None:
    assert _format_qty(Decimal("1")) == "1"
    assert _format_qty(Decimal("1.5")) == "1.5"
    assert _format_qty(Decimal("2.000")) == "2"


def test_extract_symbol_picks_first_uppercase_token() -> None:
    assert _extract_symbol("MNQ 19850 1") == "MNQ"
    assert _extract_symbol("买入 NQ 19850") == "NQ"
    assert _extract_symbol("12345 67") is None


def test_heuristic_match_order_matches_all_three_fields() -> None:
    order = _make_order()
    rows = ["MNQ 19850 1 限价 等待中"]
    assert _heuristic_match_order(order, rows) is True


def test_heuristic_match_order_rejects_on_missing_symbol() -> None:
    order = _make_order(symbol="MNQ")
    rows = ["NQ 19850 1 限价"]  # NQ not MNQ
    assert _heuristic_match_order(order, rows) is False


def test_heuristic_match_order_rejects_on_missing_price() -> None:
    order = _make_order(limit_price=Decimal("19850"))
    rows = ["MNQ 20000 1 限价"]
    assert _heuristic_match_order(order, rows) is False


def test_heuristic_match_order_rejects_on_missing_qty() -> None:
    """qty must appear as a substring; a digit not in the row → no match.

    Note: matching is intentionally loose (substring, not word-boundary) for
    Phase 1; this test pins that documented behavior. Use a qty digit that
    cannot appear inside the row's price/etc — "7" with a row of all-low
    digits.
    """
    order = _make_order(qty=Decimal("7"))
    rows = ["MNQ 19850 5 限价"]
    assert _heuristic_match_order(order, rows) is False


def test_heuristic_match_order_empty_rows() -> None:
    assert _heuristic_match_order(_make_order(), []) is False


# ---------------------------------------------------------------------------
# _to_decimal numeric coercion
# ---------------------------------------------------------------------------


def test_to_decimal_handles_int_float_str_none() -> None:
    assert _to_decimal(1) == Decimal(1)
    assert _to_decimal(1.5) == Decimal("1.5")
    assert _to_decimal("19850.25") == Decimal("19850.25")
    assert _to_decimal(None) is None


def test_to_decimal_returns_none_for_dash_and_empty() -> None:
    assert _to_decimal("--") is None
    assert _to_decimal("—") is None
    assert _to_decimal("") is None
    assert _to_decimal("   ") is None


def test_to_decimal_returns_none_for_garbage() -> None:
    assert _to_decimal("not a number") is None
    assert _to_decimal(True) is None  # bool excluded explicitly
    assert _to_decimal(float("nan")) is None


# ---------------------------------------------------------------------------
# _parse_position_row parsing
# ---------------------------------------------------------------------------


def test_parse_position_row_full_long() -> None:
    row = {
        "symbol": "MNQ",
        "side": "long",
        "qty": 2,
        "avg_price": "19850.25",
        "last_price": "19860.00",
        "unrealized_pnl": "20.50",
        "raw": "MNQ 买入 2 19850.25 19860 20.50",
    }
    pos = _parse_position_row(row)
    assert pos.symbol == "MNQ"
    assert pos.side is PositionSide.LONG
    assert pos.qty == Decimal(2)
    assert pos.avg_price == Decimal("19850.25")
    assert pos.unrealized_pnl == Decimal("20.50")


def test_parse_position_row_short_via_negative_qty() -> None:
    row = {
        "symbol": "BTC",
        "side": "",
        "qty": -1,
        "avg_price": None,
        "last_price": None,
        "unrealized_pnl": None,
        "raw": "BTC 卖出 -1",
    }
    pos = _parse_position_row(row)
    assert pos.side is PositionSide.SHORT
    assert pos.qty == Decimal(1)
    assert pos.avg_price is None


def test_parse_position_row_missing_qty_falls_back_to_flat() -> None:
    row = {"symbol": "MNQ", "side": "long", "qty": "--", "raw": "MNQ -- header maybe"}
    pos = _parse_position_row(row)
    assert pos.side is PositionSide.FLAT
    assert pos.qty == Decimal(0)


def test_parse_position_row_unknown_symbol_falls_back_to_extract() -> None:
    row = {"symbol": "", "side": "long", "qty": 1, "raw": "MNQ 19850 1"}
    pos = _parse_position_row(row)
    assert pos.symbol == "MNQ"


def test_parse_position_row_unknown_symbol_with_no_text_returns_unknown() -> None:
    row = {"symbol": None, "side": "flat", "qty": None, "raw": "12345"}
    pos = _parse_position_row(row)
    assert pos.symbol == "UNKNOWN"
    assert pos.side is PositionSide.FLAT
    assert pos.qty == Decimal(0)


# ---------------------------------------------------------------------------
# place_order
# ---------------------------------------------------------------------------


async def test_place_order_rejects_when_missing_bracket_fields() -> None:
    adapter, _ = _make_adapter()
    bad = Order(symbol="MNQ", side=OrderSide.BUY, qty=Decimal(1))
    with pytest.raises(BrokerOrderError, match="bracket-only"):
        await adapter.place_order(bad)


async def test_place_order_success_marks_submitted() -> None:
    fake = FakeMCPClient(responses=[{"ok": True, "submit_text": "确认"}])
    adapter, _ = _make_adapter(fake)
    response = await adapter.place_order(_make_order())
    assert response.accepted is True
    assert response.status is OrderStatus.SUBMITTED
    # 1 expression: the placeTVBracketOrder call itself.
    assert any(e.startswith("placeTVBracketOrder") for e in fake.expressions)


async def test_place_order_failure_marks_rejected() -> None:
    fake = FakeMCPClient(responses=[{"ok": False, "error": "side button not found"}])
    adapter, _ = _make_adapter(fake)
    response = await adapter.place_order(_make_order())
    assert response.accepted is False
    assert response.status is OrderStatus.REJECTED
    assert response.message == "side button not found"
    tracked = adapter._orders[response.local_id]
    assert tracked.status is OrderStatus.REJECTED


async def test_place_order_mcp_error_raises_connection_error() -> None:
    fake = FakeMCPClient(responses=[MCPError("transport down")])
    adapter, _ = _make_adapter(fake)
    with pytest.raises(BrokerConnectionError, match="ui_evaluate"):
        await adapter.place_order(_make_order())


async def test_place_order_expression_encodes_all_fields() -> None:
    fake = FakeMCPClient(responses=[{"ok": True, "submit_text": "确认"}])
    adapter, _ = _make_adapter(fake)
    order = _make_order(
        side=OrderSide.SELL,
        qty=Decimal(2),
        limit_price=Decimal("19850.25"),
        tp_price=Decimal("19800.00"),
        sl_price=Decimal("19900.00"),
    )
    await adapter.place_order(order)
    expr = fake.expressions[-1]
    assert "direction: 'sell'" in expr
    assert "limitPrice: 19850.25" in expr
    assert "qty: 2" in expr
    assert "tpPrice: 19800.00" in expr
    assert "slPrice: 19900.00" in expr


# ---------------------------------------------------------------------------
# cancel_order
# ---------------------------------------------------------------------------


async def test_cancel_order_unknown_id_returns_false() -> None:
    adapter, _ = _make_adapter()
    assert await adapter.cancel_order(uuid4()) is False


async def test_cancel_order_terminal_status_returns_false() -> None:
    adapter, _ = _make_adapter()
    order = _make_order().with_status(OrderStatus.SUBMITTED)
    final = order.with_status(OrderStatus.CONFIRMED).with_status(OrderStatus.CANCELLED)
    adapter._orders[final.local_id] = final
    assert await adapter.cancel_order(final.local_id) is False


async def test_cancel_order_success_drives_to_cancelled() -> None:
    fake = FakeMCPClient(responses=[{"ok": True, "cancelled_count": 1, "tab_switched": False}])
    adapter, _ = _make_adapter(fake)
    submitted = _make_order().with_status(OrderStatus.SUBMITTED)
    adapter._orders[submitted.local_id] = submitted
    assert await adapter.cancel_order(submitted.local_id) is True
    assert adapter._orders[submitted.local_id].status is OrderStatus.CANCELLED


# ---------------------------------------------------------------------------
# get_positions
# ---------------------------------------------------------------------------


async def test_get_positions_parses_structured_rows() -> None:
    fake = FakeMCPClient(
        responses=[
            {
                "ok": True,
                "positions": [
                    {
                        "symbol": "MNQ",
                        "side": "long",
                        "qty": 1,
                        "avg_price": "19850",
                        "last_price": "19855",
                        "unrealized_pnl": "10",
                    },
                    {
                        "symbol": "BTC",
                        "side": "short",
                        "qty": 2,
                        "avg_price": "60000",
                        "last_price": "59500",
                        "unrealized_pnl": "1000",
                    },
                ],
            }
        ]
    )
    adapter, _ = _make_adapter(fake)
    positions = await adapter.get_positions()
    assert len(positions) == 2
    long_pos = positions[0]
    assert long_pos.symbol == "MNQ"
    assert long_pos.side is PositionSide.LONG
    assert long_pos.qty == Decimal(1)
    assert long_pos.unrealized_pnl == Decimal(10)
    short_pos = positions[1]
    assert short_pos.side is PositionSide.SHORT


async def test_get_positions_empty_when_no_rows() -> None:
    fake = FakeMCPClient(responses=[{"ok": True, "positions": []}])
    adapter, _ = _make_adapter(fake)
    assert await adapter.get_positions() == []


async def test_get_positions_handles_non_dict_response() -> None:
    fake = FakeMCPClient(responses=[None])
    adapter, _ = _make_adapter(fake)
    assert await adapter.get_positions() == []


async def test_get_positions_skips_non_dict_rows() -> None:
    fake = FakeMCPClient(
        responses=[{"ok": True, "positions": [None, "garbage", {"symbol": "MNQ", "qty": 1}]}]
    )
    adapter, _ = _make_adapter(fake)
    out = await adapter.get_positions()
    assert len(out) == 1
    assert out[0].symbol == "MNQ"


async def test_get_positions_mcp_error_raises_connection_error() -> None:
    fake = FakeMCPClient(responses=[MCPError("disconnect")])
    adapter, _ = _make_adapter(fake)
    with pytest.raises(BrokerConnectionError, match="readTVPositions"):
        await adapter.get_positions()


# ---------------------------------------------------------------------------
# get_orders
# ---------------------------------------------------------------------------


async def test_get_orders_returns_local_ledger() -> None:
    fake = FakeMCPClient(responses=[{"ok": True, "orders": []}])
    adapter, _ = _make_adapter(fake)
    submitted = _make_order().with_status(OrderStatus.SUBMITTED)
    adapter._orders[submitted.local_id] = submitted
    out = await adapter.get_orders()
    assert len(out) == 1
    assert out[0].local_id == submitted.local_id


async def test_get_orders_reconciles_submitted_to_confirmed() -> None:
    """A late-arriving TV row should flip a still-SUBMITTED order to CONFIRMED."""
    matching_row = "MNQ 19850 1 限价 等待中"
    fake = FakeMCPClient(responses=[{"ok": True, "orders": [matching_row]}])
    adapter, _ = _make_adapter(fake)
    submitted = _make_order().with_status(OrderStatus.SUBMITTED)
    adapter._orders[submitted.local_id] = submitted
    out = await adapter.get_orders()
    tracked = next(o for o in out if o.local_id == submitted.local_id)
    assert tracked.status is OrderStatus.CONFIRMED


# ---------------------------------------------------------------------------
# flatten_all
# ---------------------------------------------------------------------------


async def test_flatten_all_skips_terminal_orders() -> None:
    fake = FakeMCPClient(responses=[])
    adapter, _ = _make_adapter(fake)
    cancelled = (
        _make_order().with_status(OrderStatus.SUBMITTED).with_status(OrderStatus.CONFIRMED).with_status(OrderStatus.CANCELLED)
    )
    rejected = _make_order().with_status(OrderStatus.REJECTED)
    adapter._orders[cancelled.local_id] = cancelled
    adapter._orders[rejected.local_id] = rejected
    total = await adapter.flatten_all()
    # No active orders → no UI clicks → no MCP roundtrips.
    assert total == 0
    assert fake.expressions == []


async def test_flatten_all_filters_by_symbol() -> None:
    fake = FakeMCPClient(
        responses=[
            {"ok": True, "cancelled_count": 1, "tab_switched": False},
        ]
    )
    adapter, _ = _make_adapter(fake)
    target = _make_order(symbol="MNQ").with_status(OrderStatus.SUBMITTED)
    other = _make_order(symbol="BTC").with_status(OrderStatus.SUBMITTED)
    adapter._orders[target.local_id] = target
    adapter._orders[other.local_id] = other
    total = await adapter.flatten_all(symbol="MNQ")
    assert total == 1
    # Only one cancel call was issued (the MNQ one).
    cancel_calls = [e for e in fake.expressions if "cancelTVOrdersMatching" in e]
    assert len(cancel_calls) == 1
    assert "MNQ" in cancel_calls[0]
    assert adapter._orders[target.local_id].status is OrderStatus.CANCELLED
    assert adapter._orders[other.local_id].status is OrderStatus.SUBMITTED


async def test_flatten_all_closes_filled_positions() -> None:
    fake = FakeMCPClient(
        responses=[
            # close_position_matching → 1 click on MNQ
            {"ok": True, "closed_count": 1, "tab_switched": False},
        ]
    )
    adapter, _ = _make_adapter(fake)
    filled = (
        _make_order(symbol="MNQ")
        .with_status(OrderStatus.SUBMITTED)
        .with_status(OrderStatus.CONFIRMED)
        .with_status(OrderStatus.FILLED, fill_price=Decimal("19850"))
    )
    adapter._orders[filled.local_id] = filled
    total = await adapter.flatten_all()
    assert total == 1
    close_calls = [e for e in fake.expressions if "closeTVPositionsMatching" in e]
    assert len(close_calls) == 1
    # Local order ledger keeps FILLED — see flatten_all docstring rationale.
    assert adapter._orders[filled.local_id].status is OrderStatus.FILLED


async def test_flatten_all_two_phase_order_then_position() -> None:
    fake = FakeMCPClient(
        responses=[
            {"ok": True, "cancelled_count": 1, "tab_switched": False},  # cancel pending
            {"ok": True, "closed_count": 1, "tab_switched": False},  # close filled
        ]
    )
    adapter, _ = _make_adapter(fake)
    pending = _make_order(symbol="MNQ").with_status(OrderStatus.SUBMITTED)
    filled = (
        _make_order(symbol="MNQ", limit_price=Decimal("19840"))
        .with_status(OrderStatus.SUBMITTED)
        .with_status(OrderStatus.CONFIRMED)
        .with_status(OrderStatus.FILLED, fill_price=Decimal("19840"))
    )
    adapter._orders[pending.local_id] = pending
    adapter._orders[filled.local_id] = filled
    total = await adapter.flatten_all()
    assert total == 2  # 1 cancel + 1 close
    assert adapter._orders[pending.local_id].status is OrderStatus.CANCELLED
    assert adapter._orders[filled.local_id].status is OrderStatus.FILLED


async def test_flatten_all_mcp_error_in_close_path() -> None:
    """A transport error during the position-close phase wraps as ConnectionError."""
    fake = FakeMCPClient(responses=[MCPError("CDP closed during close")])
    adapter, _ = _make_adapter(fake)
    filled = (
        _make_order()
        .with_status(OrderStatus.SUBMITTED)
        .with_status(OrderStatus.CONFIRMED)
        .with_status(OrderStatus.FILLED)
    )
    adapter._orders[filled.local_id] = filled
    with pytest.raises(BrokerConnectionError, match="close failed"):
        await adapter.flatten_all()


# ---------------------------------------------------------------------------
# health_check
# ---------------------------------------------------------------------------


async def test_health_check_unhealthy_when_mcp_down() -> None:
    fake = FakeMCPClient(responses=[], health_value=False)
    adapter, _ = _make_adapter(fake)
    health = await adapter.health_check()
    assert health.healthy is False
    assert health.adapter == "tv_paper"
    assert health.details["mcp"] is False
    # No JS round-trip happens when MCP is down.
    assert fake.expressions == []


async def test_health_check_healthy_with_full_panel() -> None:
    fake = FakeMCPClient(
        responses=[
            {
                "ok": True,
                "has_submit_btn": True,
                "has_direction_btns": True,
                "has_limit_tab": True,
                "has_orders_tab": True,
                "has_positions_tab": True,
                "current_symbol": "CME_MINI:MNQ1!",
                "current_symbol_preview": "CME_MINI:MNQ1!",
                "account_summary": ["余额 100000", "净值 100200"],
                "page_url": "https://www.tradingview.com/chart/abc",
                "ts": 1700000000000,
            }
        ]
    )
    adapter, _ = _make_adapter(fake)
    health = await adapter.health_check()
    assert health.healthy is True
    assert health.details["cdp_host"] == "127.0.0.1"
    assert health.details["has_submit_btn"] is True
    assert health.details["account_summary"] == ["余额 100000", "净值 100200"]
    assert "tracked_orders" in health.details
    assert "adapter_pending" in health.details


async def test_health_check_panel_not_ok_marks_unhealthy() -> None:
    fake = FakeMCPClient(
        responses=[
            {
                "ok": False,
                "has_submit_btn": False,
                "has_direction_btns": True,
                "has_limit_tab": True,
                "has_orders_tab": True,
                "has_positions_tab": True,
                "current_symbol": "",
                "current_symbol_preview": "",
                "account_summary": [],
                "page_url": "",
                "ts": 0,
            }
        ]
    )
    adapter, _ = _make_adapter(fake)
    health = await adapter.health_check()
    assert health.healthy is False
    assert health.details["has_submit_btn"] is False


async def test_health_check_mcp_error_during_eval_marks_unhealthy() -> None:
    fake = FakeMCPClient(responses=[MCPError("eval crashed")])
    adapter, _ = _make_adapter(fake)
    health = await adapter.health_check()
    assert health.healthy is False
    assert "error" in health.details


async def test_health_check_non_dict_eval_result_marks_unhealthy() -> None:
    fake = FakeMCPClient(responses=["not a dict"])
    adapter, _ = _make_adapter(fake)
    health = await adapter.health_check()
    assert health.healthy is False
    assert "non-dict" in health.details["error"]


async def test_health_check_includes_pending_count() -> None:
    fake = FakeMCPClient(
        responses=[
            {
                "ok": True,
                "has_submit_btn": True,
                "has_direction_btns": True,
                "has_limit_tab": True,
                "has_orders_tab": True,
                "has_positions_tab": True,
                "current_symbol": "MNQ1!",
                "current_symbol_preview": "MNQ1!",
                "account_summary": [],
                "page_url": "",
                "ts": 0,
            }
        ]
    )
    adapter, _ = _make_adapter(fake)
    submitted = _make_order().with_status(OrderStatus.SUBMITTED)
    cancelled = (
        _make_order(limit_price=Decimal("19840"))
        .with_status(OrderStatus.SUBMITTED)
        .with_status(OrderStatus.CONFIRMED)
        .with_status(OrderStatus.CANCELLED)
    )
    adapter._orders[submitted.local_id] = submitted
    adapter._orders[cancelled.local_id] = cancelled
    health = await adapter.health_check()
    assert health.details["tracked_orders"] == 2
    assert health.details["adapter_pending"] == 1


# ---------------------------------------------------------------------------
# close_position delegates
# ---------------------------------------------------------------------------


async def test_close_position_delegates_to_flatten_all() -> None:
    fake = FakeMCPClient(
        responses=[
            {"ok": True, "cancelled_count": 1, "tab_switched": False},
        ]
    )
    adapter, _ = _make_adapter(fake)
    submitted = _make_order(symbol="MNQ").with_status(OrderStatus.SUBMITTED)
    adapter._orders[submitted.local_id] = submitted
    total = await adapter.close_position("MNQ")
    assert total == 1
    cancel_calls = [e for e in fake.expressions if "cancelTVOrdersMatching" in e]
    assert len(cancel_calls) == 1
    assert "MNQ" in cancel_calls[0]


# ---------------------------------------------------------------------------
# JS file shape (regression — keep symbols visible to upstream tools)
# ---------------------------------------------------------------------------


def test_js_primitives_are_present_in_place_order_js() -> None:
    """`grep` smoke test: the four JS exports the adapter calls must exist."""
    from ict_trader.adapters.broker.tv_paper import _JS_PATH

    source = _JS_PATH.read_text()
    for name in (
        "placeTVBracketOrder",
        "cancelTVOrdersMatching",
        "readTVPositions",
        "readTVOrders",
        "checkTVTrading",
        "closeTVPositionsMatching",
    ):
        assert name in source, f"missing JS primitive: {name}"
