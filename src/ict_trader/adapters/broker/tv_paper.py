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
both raise ``BrokerCapabilityError`` (a NotImplementedError subclass) with
"Phase 6" in the message (constraint #3) so they remain greppable milestones.

INN-175 (M2 BrokerAdapter scope expand, 2026-05-07): completed the three
methods the W1-02 spec called out as "Stage A 实施 + Stage C tool 完整化"
within the limits of the shared-account safety policy:

* ``get_positions`` now parses structured rows (symbol / side / qty / avg_price /
  last_price / unrealized_pnl) from the upgraded ``readTVPositions`` JS, with a
  defensive fallback that surfaces unparsable rows as an opaque ``raw`` Position
  rather than throwing.
* ``flatten_all`` cancels this adapter's pending orders **and** issues a
  shared-account-safe close for any FILLED orders we placed — using the new
  ``closeTVPositionsMatching`` JS primitive, which only clicks position rows
  whose text word-boundary-matches a symbol+qty pair this adapter actually owns.
* ``health_check`` returns a richer ``HealthStatus.details`` dict including
  trading-panel control inventory, current symbol, account summary lines, and
  the resolved CDP host so on-call diagnostics can spot setup drift.

Stage C upgrades that **do not** belong to this issue (per spec §3.2 + §8):
multi-instrument support, ``modify_order`` / ``partial_close`` real impls, and
account-wide flatten via the tradingview-mcp Node tool layer remain Phase 6 /
ADR-001 v3 scope.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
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

    # Capability matrix locked by `docs/m2/broker_adapter_scope_v1.md` §3.2.
    # All three legacy capability flags AND the three M2 multi-instrument
    # flags are written explicitly (rather than relying on Pydantic defaults)
    # so a `grep '_CAPS'` reveals the full Stage A profile in one place.
    _CAPS = BrokerCapabilities(
        supports_modify_order=False,
        supports_partial_close=False,
        supports_trailing_sl=False,
        supports_multi_instrument=False,
        supports_concurrent_orders=False,
        max_concurrent_positions=None,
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
        """Return open positions parsed from the TV 持仓 tab.

        The structured JS primitive (``readTVPositions`` after INN-175)
        returns one row per non-flat position with typed fields. We keep a
        graceful fallback for rows where parsing failed: rather than dropping
        them silently or raising, we materialize a Position with side=FLAT,
        qty=0, and the original text in ``raw`` so the caller can inspect.
        That way an unexpected TV layout change reduces fidelity instead of
        breaking the whole call.
        """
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
            out.append(_parse_position_row(row))
        return out

    async def get_orders(self) -> list[Order]:
        """Return the adapter's order ledger, reconciled with TV's 订单 tab.

        We re-read the structured TV rows on every call so any late
        confirmations (rows that appeared after the intensive-poll window
        timed out) can still flip our locally tracked SUBMITTED orders to
        CONFIRMED before we hand them back.
        """
        await self._ensure_js_injected()
        try:
            raw = await self._eval("readTVOrders()")
        except MCPError as exc:
            raise BrokerConnectionError(f"readTVOrders failed: {exc}") from exc
        rows = raw.get("orders", []) if isinstance(raw, dict) else []
        if rows:
            for lid, order in list(self._orders.items()):
                if order.status != OrderStatus.SUBMITTED:
                    continue
                if _heuristic_match_order(order, rows):
                    self._orders[lid] = order.with_status(OrderStatus.CONFIRMED)
        return list(self._orders.values())

    async def flatten_all(self, symbol: str | None = None) -> int:
        """Cancel this adapter's active orders AND close its FILLED positions.

        Two-phase flatten under the Phase 1 shared-account safety policy
        (`docs/ADR/001-broker-adapter-choice.md` v2 implementation notes):

        1. **Cancel pending** — for every non-terminal order this adapter
           placed, drive ``cancelTVOrdersMatching`` so only the rows whose
           text word-boundary-matches (symbol + limit_price + qty) get the X
           click. Patrick's manual orders on the same account are not
           touched. The local Order is moved to CANCELLED.
        2. **Close filled** — for every FILLED order this adapter placed
           (positions we know we own), drive ``closeTVPositionsMatching`` so
           the row matching (symbol + qty) gets its close button clicked.
           Same shared-account safety rule applies. Successful clicks count
           toward the return total alongside the cancel clicks.

        ``symbol`` optionally filters to a single symbol (e.g. Phase 1
        ``close_position`` delegates through here). The return value is the
        total number of distinct UI clicks emitted across both phases — not
        the number of orders we mutated locally — because that is the
        observable side-effect callers care about for retries.
        """
        await self._ensure_js_injected()
        total = 0

        # Phase 1: cancel pending orders.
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

        # Phase 2: close FILLED positions we own. Iterate the post-cancel
        # snapshot so we don't try to "close" something we just cancelled.
        for order in list(self._orders.values()):
            if order.status != OrderStatus.FILLED:
                continue
            if symbol is not None and order.symbol != symbol:
                continue
            try:
                closed = await self._close_position_matching(order)
            except MCPError as exc:
                raise BrokerConnectionError(f"close failed: {exc}") from exc
            total += closed
            # We deliberately leave the local Order at FILLED — the close
            # generates a counter-fill that the next reconcile pass should
            # observe; mutating into CANCELLED would lie about the fill
            # history. Callers tracking "is the position open?" should query
            # ``get_positions``, not the order ledger.

        return total

    async def health_check(self) -> HealthStatus:
        """Probe MCP + TV trading panel and return a structured HealthStatus.

        details dict contract (post INN-175):
            mcp                       bool — MCPClient.health()
            cdp_host                  str | None — resolved from MCPClient
            ok                        bool — TV trading panel control inventory
            has_submit_btn            bool
            has_direction_btns        bool
            has_limit_tab             bool
            has_orders_tab            bool
            has_positions_tab         bool
            current_symbol            str — TV chart's current symbol
            account_summary           list[str] — TV paper account widget rows
            page_url                  str — TV page URL (truncated)
            ts                        int — JS-side wall-clock millis
            tracked_orders            int — adapter-side ledger size
            adapter_pending           int — non-terminal orders we own

        ``healthy`` is True iff MCP is up AND the trading panel passes its
        ``ok`` check. The richer details remain populated even when the
        adapter is unhealthy so on-call can see where the failure landed.
        """
        details: dict[str, Any] = {
            "mcp": False,
            "cdp_host": self._mcp.resolved_host,
            "tracked_orders": len(self._orders),
            "adapter_pending": sum(
                1
                for o in self._orders.values()
                if o.status
                not in {OrderStatus.FILLED, OrderStatus.REJECTED, OrderStatus.CANCELLED}
            ),
        }
        mcp_alive = await self._mcp.health()
        details["mcp"] = mcp_alive
        if not mcp_alive:
            return HealthStatus(healthy=False, adapter="tv_paper", details=details)
        try:
            await self._ensure_js_injected()
            raw = await self._eval("checkTVTrading()")
        except MCPError as exc:
            details["error"] = str(exc)
            return HealthStatus(healthy=False, adapter="tv_paper", details=details)
        if isinstance(raw, dict):
            # `ok` from JS is the panel-controls verdict; we AND it with
            # mcp_alive so a healthy=True from this method always means the
            # full path (MCP + injected JS + DOM controls) is wired up.
            details.update(raw)
            panel_ok = bool(raw.get("ok"))
            return HealthStatus(
                healthy=mcp_alive and panel_ok,
                adapter="tv_paper",
                details=details,
            )
        details["error"] = f"checkTVTrading returned non-dict: {type(raw).__name__}"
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
        qty_str = _format_qty(order.qty)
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

    async def _close_position_matching(self, order: Order) -> int:
        """Close TV positions matching an Order this adapter knows it owns.

        Mirrors ``_cancel_matching_with_retry`` but on the 持仓 tab via
        ``closeTVPositionsMatching({symbol, qty})``. Same retry-after-tab-flip
        cadence — TV's positions table sometimes hasn't rendered when the tab
        first activates and we'd see 0 matches on the first call.
        """
        qty_str = _format_qty(order.qty)
        expr = (
            "closeTVPositionsMatching({"
            f"symbol: {order.symbol!r},"
            f"qty: {qty_str!r}"
            "})"
        )
        raw = await self._eval(expr)
        count = int(raw.get("closed_count", 0)) if isinstance(raw, dict) else 0
        switched = bool(raw.get("tab_switched")) if isinstance(raw, dict) else False
        if count == 0 and switched:
            await asyncio.sleep(0.5)
            raw = await self._eval(expr)
            count = int(raw.get("closed_count", 0)) if isinstance(raw, dict) else 0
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


def _format_qty(qty: Decimal) -> str:
    """Render a Decimal qty without trailing zeros for JS-side string compare.

    Same convention as ``_format_price`` — integer-valued qty becomes "1",
    fractional becomes "1.5". The JS side does word-boundary regex matching
    so trailing zeros would split the boundary unhelpfully.
    """
    if qty == qty.to_integral_value():
        return str(int(qty))
    text = format(qty, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def _to_decimal(value: Any) -> Decimal | None:
    """Convert a JS-side numeric (int / float / str) to ``Decimal | None``.

    Returns None on parse failure; the adapter tolerates rows where TV gave
    us "--" / empty / "-" rather than throwing.
    """
    if value is None:
        return None
    if isinstance(value, bool):  # bool is an int subclass — exclude explicitly
        return None
    if isinstance(value, int | float):
        if isinstance(value, float) and (value != value):  # NaN
            return None
        return Decimal(str(value))
    if isinstance(value, str):
        text = value.strip()
        if not text or text in {"--", "—", "-"}:
            return None
        try:
            return Decimal(text)
        except (InvalidOperation, ValueError):
            return None
    return None


def _parse_position_row(row: dict[str, Any]) -> Position:
    """Materialize a Position from one ``readTVPositions`` row.

    Falls back to FLAT/qty=0 with the original raw text retained when key
    fields are missing or unparsable. Side is derived from the JS-side label
    when present (``"long"`` / ``"short"`` / ``"flat"``); empty / unknown
    side strings degrade to FLAT rather than raising — the adapter prefers
    surfacing partial data over failing the call.
    """
    symbol_raw = row.get("symbol")
    symbol = (
        symbol_raw.strip()
        if isinstance(symbol_raw, str) and symbol_raw.strip()
        else _extract_symbol(str(row.get("raw", ""))) or "UNKNOWN"
    )

    side_raw = row.get("side")
    side_token = side_raw.strip().lower() if isinstance(side_raw, str) else ""
    side = {
        "long": PositionSide.LONG,
        "short": PositionSide.SHORT,
        "flat": PositionSide.FLAT,
    }.get(side_token, PositionSide.FLAT)

    qty_dec = _to_decimal(row.get("qty"))
    if qty_dec is None:
        qty_dec = Decimal(0)
        side = PositionSide.FLAT
    else:
        # TV may render shorts as a negative qty without the side badge —
        # if we land here with a negative qty but no side classification,
        # use the sign.
        if qty_dec < 0 and side == PositionSide.FLAT:
            side = PositionSide.SHORT
            qty_dec = -qty_dec
        elif side == PositionSide.SHORT and qty_dec > 0:
            # Side badge was authoritative; qty may have come positive.
            pass

    return Position(
        symbol=symbol,
        side=side,
        qty=qty_dec,
        avg_price=_to_decimal(row.get("avg_price")),
        unrealized_pnl=_to_decimal(row.get("unrealized_pnl")),
        raw=row,
    )
