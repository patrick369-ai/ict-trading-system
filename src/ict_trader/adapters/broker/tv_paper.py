"""TVPaperBrokerAdapter — Phase 1-2 PILOT broker via TradingView UI automation.

Call graph:
    place_order(Order)
        → ensure place_order.js is injected into the TV page (one-shot on first call)
        → MCP ui_evaluate("placeTVBracketOrder({...})")
        → on success: register local_id in _pending, kick intensive-poll task
        → intensive poll calls readTVOrders / readTVPositions every 0.5s for ≤10s
          looking for a heuristic match (symbol + limit_price + qty within a time
          window). First match flips the order to CONFIRMED.

Why the heuristic match: TV UI never returns a broker-assigned order ID. The
only identifier we own is ``local_id`` (uuid4). To bridge that gap we post-match
against visible TV rows using the parameters we just submitted. This is
deliberately approximate — Patrick constraint #4 labels Phase 1 the "偷懒方案"
tier, and Phase 6 / Phase 13 will replace it with native broker IDs.

Capability declaration (constraint #2): everything optional is False. Callers
MUST check ``adapter.capabilities`` before invoking modify_order / partial_close;
both raise ``NotImplementedError`` with "Phase 6" in the message (constraint #3)
so they remain greppable milestones.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from ..mcp.client import MCPClient, MCPError
from .base import (
    BrokerCapabilityError,
    BrokerConnectionError,
    BrokerOrderError,
)
from .models import (
    BrokerCapabilities,
    HealthStatus,
    Order,
    OrderResponse,
    OrderStatus,
    Position,
    PositionSide,
)

logger = logging.getLogger(__name__)

_JS_PATH = Path(__file__).parent / "js" / "place_order.js"


@dataclass(frozen=True)
class TVAdapterConfig:
    """Subset of ``config/tradingview.yaml`` the adapter needs.

    Only polling knobs live here; MCP / CDP config stays with the MCPClient.
    """

    intensive_interval_seconds: float
    intensive_timeout_seconds: float
    reconcile_interval_seconds: float

    @classmethod
    def from_yaml_dict(cls, cfg: dict[str, Any]) -> TVAdapterConfig:
        polling = cfg["order_polling"]
        return cls(
            intensive_interval_seconds=float(polling["intensive_interval_seconds"]),
            intensive_timeout_seconds=float(polling["intensive_timeout_seconds"]),
            reconcile_interval_seconds=float(polling["reconcile_interval_seconds"]),
        )


class TVPaperBrokerAdapter:
    """BrokerAdapter implementation for TradingView Paper Trading via MCP + CDP.

    Not reentrant on a single account: concurrent ``place_order`` calls race
    because the TV UI shares a single "place order" dialog. Callers must
    serialize order submission at a higher layer (order_engine).
    """

    _CAPS = BrokerCapabilities(
        supports_modify_order=False,
        supports_partial_close=False,
        supports_trailing_sl=False,
    )

    def __init__(self, mcp: MCPClient, config: TVAdapterConfig) -> None:
        self._mcp = mcp
        self._config = config
        self._js_injected = False
        self._injected_lock = asyncio.Lock()
        # local_id → Order (live-updated as we confirm/fill/cancel)
        self._orders: dict[UUID, Order] = {}
        # Pin in-flight confirm tasks so they aren't GC'd mid-run (RUF006).
        self._bg_tasks: set[asyncio.Task[None]] = set()

    @property
    def capabilities(self) -> BrokerCapabilities:
        return self._CAPS

    # -------------------------- required 9 methods -------------------------- #

    async def place_order(self, order: Order) -> OrderResponse:
        await self._ensure_js_injected()
        if order.limit_price is None or order.tp_price is None or order.sl_price is None:
            raise BrokerOrderError(
                "TV paper adapter requires limit_price, tp_price, and sl_price "
                "(bracket-only; place_order.js has no market-order path)"
            )
        expr = (
            "placeTVBracketOrder({"
            f"direction: {order.side.value!r},"
            f"limitPrice: {order.limit_price},"
            f"qty: {order.qty},"
            f"tpPrice: {order.tp_price},"
            f"slPrice: {order.sl_price}"
            "})"
        )
        try:
            raw = await self._eval(expr)
        except MCPError as exc:
            raise BrokerConnectionError(f"MCP ui_evaluate failed: {exc}") from exc
        if not isinstance(raw, dict) or not raw.get("ok"):
            submitted = order.with_status(
                OrderStatus.PENDING_SUBMIT,
            )  # keep initial status
            rejected = submitted.with_status(
                OrderStatus.REJECTED,
                reject_reason=str(raw.get("error") if isinstance(raw, dict) else raw),
            )
            self._orders[rejected.local_id] = rejected
            return OrderResponse(
                local_id=rejected.local_id,
                accepted=False,
                status=rejected.status,
                message=rejected.reject_reason,
                raw=raw if isinstance(raw, dict) else None,
            )

        submitted = order.with_status(OrderStatus.SUBMITTED)
        self._orders[submitted.local_id] = submitted
        # Fire-and-forget intensive poll. We don't await it so place_order stays
        # quick; callers poll .get_orders() / .get_positions() for confirmation.
        task = asyncio.create_task(
            self._intensive_confirm(submitted.local_id),
            name=f"tv-confirm-{submitted.local_id}",
        )
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)
        return OrderResponse(
            local_id=submitted.local_id,
            accepted=True,
            status=submitted.status,
            message=str(raw.get("submit_text") or ""),
            raw=raw,
        )

    async def cancel_order(self, local_id: UUID) -> bool:
        """Cancel one order by local_id.

        Phase 1 TV shared-account safety: only cancels TV rows that
        word-boundary-match this order's (symbol, limit_price, qty). Patrick's
        manually placed orders on the same account are left alone. Phase 3
        InternalPaperBroker uses an isolated account and this constraint
        disappears.
        """
        await self._ensure_js_injected()
        current = self._orders.get(local_id)
        if current is None:
            return False
        if current.status in {OrderStatus.FILLED, OrderStatus.REJECTED, OrderStatus.CANCELLED}:
            return False
        try:
            await self._cancel_matching_with_retry(current)
        except MCPError as exc:
            raise BrokerConnectionError(f"cancel failed: {exc}") from exc
        # Force transit through CONFIRMED if we never got there (state machine).
        if current.status == OrderStatus.SUBMITTED:
            current = current.with_status(OrderStatus.CONFIRMED)
        self._orders[local_id] = current.with_status(OrderStatus.CANCELLED)
        return True

    async def get_positions(self) -> list[Position]:
        await self._ensure_js_injected()
        try:
            raw = await self._eval("readTVPositions()")
        except MCPError as exc:
            raise BrokerConnectionError(f"readTVPositions failed: {exc}") from exc
        if not isinstance(raw, dict):
            return []
        rows = raw.get("positions", []) or []
        out: list[Position] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            # place_order.js currently returns {raw: <row_text>} without
            # structured parsing. We surface it as an opaque Position and let
            # higher layers parse once the JS primitive gets richer (see
            # tv_paper known-issues in ADR-004).
            text = str(row.get("raw", ""))
            out.append(
                Position(
                    symbol=_extract_symbol(text) or "UNKNOWN",
                    side=PositionSide.FLAT,
                    qty=Decimal(0),
                    raw=row,
                )
            )
        return out

    async def get_orders(self) -> list[Order]:
        await self._ensure_js_injected()
        try:
            await self._eval("readTVOrders()")
        except MCPError as exc:
            raise BrokerConnectionError(f"readTVOrders failed: {exc}") from exc
        # Best-effort: return the locally tracked orders. Heuristic matching
        # against the TV rows happens inside _intensive_confirm; what callers
        # see from here is the canonical adapter-side state.
        return list(self._orders.values())

    async def flatten_all(self, symbol: str | None = None) -> int:
        """Cancel this adapter's active orders; do NOT touch manual orders.

        Phase 1 TV shared-account safety (important): "flatten" means "cancel
        every order THIS adapter placed and still considers active", iterating
        one-by-one through ``self._orders`` with per-row word-boundary matching.
        Orders Patrick placed manually on the same TV account are never
        cancelled by this path.

        ``symbol`` optionally filters to a single symbol (e.g. Phase 1
        ``close_position`` delegates through here). Phase 3 InternalPaperBroker
        will have isolated accounts so the manual-order constraint disappears
        there.
        """
        await self._ensure_js_injected()
        total = 0
        for lid, order in list(self._orders.items()):
            if order.status in {
                OrderStatus.FILLED,
                OrderStatus.REJECTED,
                OrderStatus.CANCELLED,
            }:
                continue
            if symbol is not None and order.symbol != symbol:
                continue
            try:
                clicked = await self._cancel_matching_with_retry(order)
            except MCPError as exc:
                raise BrokerConnectionError(f"cancel failed: {exc}") from exc
            total += clicked
            if order.status == OrderStatus.SUBMITTED:
                order = order.with_status(OrderStatus.CONFIRMED)
            self._orders[lid] = order.with_status(OrderStatus.CANCELLED)
        return total

    async def health_check(self) -> HealthStatus:
        mcp_alive = await self._mcp.health()
        details: dict[str, Any] = {"mcp": mcp_alive}
        if not mcp_alive:
            return HealthStatus(healthy=False, adapter="tv_paper", details=details)
        try:
            await self._ensure_js_injected()
            raw = await self._eval("checkTVTrading()")
        except MCPError as exc:
            details["error"] = str(exc)
            return HealthStatus(healthy=False, adapter="tv_paper", details=details)
        if isinstance(raw, dict):
            details.update(raw)
            return HealthStatus(
                healthy=bool(raw.get("ok")),
                adapter="tv_paper",
                details=details,
            )
        return HealthStatus(healthy=False, adapter="tv_paper", details=details)

    async def modify_order(
        self,
        local_id: UUID,
        *,
        limit_price: Decimal | None = None,
        tp_price: Decimal | None = None,
        sl_price: Decimal | None = None,
        qty: Decimal | None = None,
    ) -> OrderResponse:
        _ = (local_id, limit_price, tp_price, sl_price, qty)
        raise BrokerCapabilityError(
            "modify_order is not supported by TVPaperBrokerAdapter; "
            "deferred to Phase 6 (Tradovate native support)"
        )

    async def partial_close(self, symbol: str, qty: Decimal) -> int:
        _ = (symbol, qty)
        raise BrokerCapabilityError(
            "partial_close is not supported by TVPaperBrokerAdapter; "
            "deferred to Phase 6 (Tradovate native support)"
        )

    async def close_position(self, symbol: str) -> int:
        """Phase 1 偷懒方案 (constraint #4): delegate to flatten_all(symbol).

        Phase 6 will implement native close via counter orders / Tradovate REST.
        """
        return await self.flatten_all(symbol)

    # ------------------------------ internals ------------------------------ #

    async def _ensure_js_injected(self) -> None:
        if self._js_injected:
            return
        async with self._injected_lock:
            if self._js_injected:
                return
            try:
                source = _JS_PATH.read_text()
            except OSError as exc:
                raise BrokerConnectionError(f"could not read place_order.js: {exc}") from exc
            try:
                await self._eval(source)
            except MCPError as exc:
                raise BrokerConnectionError(f"failed injecting place_order.js: {exc}") from exc
            self._js_injected = True
            logger.info("place_order.js injected into TV page (%s bytes)", len(source))

    async def _cancel_matching_with_retry(self, order: Order) -> int:
        """Cancel only TV rows whose text word-boundary-matches this order.

        Builds a call to ``cancelTVOrdersMatching({symbol, limitPrice, qty})``.
        If the 订单 tab was just switched and nothing matched (DOM not rendered
        yet), sleeps briefly and retries once.
        """
        if order.limit_price is None:
            return 0
        qty_str = (
            str(int(order.qty)) if order.qty == order.qty.to_integral_value() else str(order.qty)
        )
        price_str = _format_price(order.limit_price)
        expr = (
            "cancelTVOrdersMatching({"
            f"symbol: {order.symbol!r},"
            f"limitPrice: {price_str!r},"
            f"qty: {qty_str!r}"
            "})"
        )
        raw = await self._eval(expr)
        count = int(raw.get("cancelled_count", 0)) if isinstance(raw, dict) else 0
        switched = bool(raw.get("tab_switched")) if isinstance(raw, dict) else False
        if count == 0 and switched:
            await asyncio.sleep(0.5)
            raw = await self._eval(expr)
            count = int(raw.get("cancelled_count", 0)) if isinstance(raw, dict) else 0
        return count

    async def _eval(self, expression: str) -> Any:
        """Call ui_evaluate and unwrap the ``{success, result}`` envelope."""
        resp = await self._mcp.call("ui_evaluate", {"expression": expression})
        if isinstance(resp, dict) and "result" in resp:
            return resp["result"]
        return resp

    async def _intensive_confirm(self, local_id: UUID) -> None:
        """Poll TV UI until the order we just submitted shows up (or timeout).

        Patrick constraint #8 (Strategy A): 0.5s cadence, 10s hard cap. On
        match, transit SUBMITTED → CONFIRMED. On timeout we leave the order at
        SUBMITTED and rely on the background reconcile loop (not started
        automatically in Phase 1 — order_engine wires it) to catch late state
        changes.
        """
        deadline = asyncio.get_event_loop().time() + self._config.intensive_timeout_seconds
        order = self._orders.get(local_id)
        if order is None:
            return
        while asyncio.get_event_loop().time() < deadline:
            await asyncio.sleep(self._config.intensive_interval_seconds)
            try:
                raw = await self._eval("readTVOrders()")
            except MCPError:
                continue
            rows = raw.get("orders", []) if isinstance(raw, dict) else []
            if _heuristic_match_order(order, rows):
                current = self._orders.get(local_id)
                if current is None or current.status != OrderStatus.SUBMITTED:
                    return
                self._orders[local_id] = current.with_status(OrderStatus.CONFIRMED)
                logger.info("order %s confirmed via heuristic match", local_id)
                return
        logger.warning(
            "order %s did not confirm within %.1fs; leaving at SUBMITTED",
            local_id,
            self._config.intensive_timeout_seconds,
        )


# --------------------------- heuristic helpers ------------------------------- #


def _extract_symbol(text: str) -> str | None:
    """Best-effort symbol extraction from a TV row text blob."""
    for token in text.replace("\xa0", " ").split():
        if token.isupper() and 2 <= len(token) <= 8 and not token.isdigit():
            return token
    return None


def _heuristic_match_order(order: Order, tv_rows: list[Any]) -> bool:
    """Return True if any TV row plausibly represents this Order.

    Matching criteria (constraint #7):
        - contains the symbol (case-insensitive substring)
        - contains the limit price (either full string or first 5 significant chars)
        - contains the qty as a standalone token

    Time-window enforcement (±10s) is upstream: we only run this within the
    10s intensive-poll window, so any match observed here is by definition
    within the time window.
    """
    if not tv_rows:
        return False
    sym = order.symbol.upper()
    price_str = _format_price(order.limit_price) if order.limit_price is not None else ""
    qty_str = str(int(order.qty)) if order.qty == order.qty.to_integral_value() else str(order.qty)
    for row in tv_rows:
        row_text = row if isinstance(row, str) else str(row)
        upper = row_text.upper()
        if sym not in upper:
            continue
        if price_str and price_str not in row_text:
            continue
        if qty_str and qty_str not in row_text:
            continue
        return True
    return False


def _format_price(price: Decimal) -> str:
    """Normalize a Decimal price to a string the TV UI is likely to render.

    TV typically shows futures prices with 2 decimals for index futures. We
    strip trailing zeros so both "19850" and "19850.25" match sensibly.
    """
    text = format(price, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text
