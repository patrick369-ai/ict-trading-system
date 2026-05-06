"""PaperSimBrokerAdapter — Phase 3 in-process paper-trading broker.

Implements the 9-method ``BrokerAdapter`` Protocol (FROZEN per ADR-001 v2) over
an in-memory matching engine that supports any number of symbols concurrently
and reuses the same fill / SL / TP / EOD semantics as ``setup_engine.SetupSimulator``:

    * tap fill — bar range overlaps the order's ``limit_price`` (or ``bar.open``
      for ``MARKET`` orders) → instant CONFIRMED → FILLED in one bar.
    * SL has priority over TP on the same bar (conservative).
    * EOD force-close at NY 15:55 ET (ADR-009) closes every open leg in the
      symbol that bar belongs to and cancels any still-pending order.

Multi-instrument support is the headline difference from ``TVPaperBrokerAdapter``:
``place_order`` accepts any symbol present in the ``BrokerInstrumentRegistry``,
and ``get_positions`` returns one ``Position`` per symbol with non-zero net qty.
``flatten_all(symbol=...)`` closes a single symbol; ``flatten_all(None)`` closes
everything.

State is fully in-memory (v4 drop-Redis directive — paper trading is
session-bound; restart loses state by design). ``feed_bar`` is the single
entry point through which a replay / live driver drives the matching engine
forward; the 9 Protocol methods are async to match the contract but their
work is purely synchronous in-process.

``get_portfolio_summary`` is a stub that exposes the fields a Risk Engine needs
today (total_unrealized_pnl, per-symbol breakdown, total_concurrent_risk_pct);
its canonical shape will be locked once ``docs/m2/broker_layer_contract.md``
W1-02 lands. Field renames at that point are a follow-up issue.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from datetime import UTC, datetime, time
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from ...data_pipeline.models import Candle
from .base import BrokerCapabilityError, BrokerOrderError
from .instruments import BrokerInstrumentRegistry
from .models import (
    BrokerCapabilities,
    HealthStatus,
    Order,
    OrderResponse,
    OrderSide,
    OrderStatus,
    OrderType,
    PerSymbolPortfolio,
    PortfolioSummary,
    Position,
    PositionSide,
)

_NY_TZ = ZoneInfo("America/New_York")
_DEFAULT_EOD_TIME = time(15, 55)


@dataclass(frozen=True)
class PaperSimConfig:
    """Tunable knobs for PaperSimBrokerAdapter — defaults track ADR-009."""

    eod_close_time_ny: time = _DEFAULT_EOD_TIME


class CloseReason:
    """String constants for closed-leg attribution. Kept as plain strings (not
    StrEnum) so the broker layer doesn't import setup_engine TransitionReason —
    paper-sim is Adapter-side and stays decoupled from the entry pipeline."""

    SL_HIT = "sl_hit"
    TP_HIT = "tp_hit"
    EOD_FORCE_CLOSE = "eod_force_close"
    PARTIAL_CLOSE = "partial_close"
    FLATTEN = "flatten"
    CLOSE_POSITION = "close_position"


@dataclass
class _Leg:
    """One filled-order contribution to a symbol's open position.

    Mutable on purpose — partial fills against the bracket reduce
    ``remaining_qty`` while preserving ``original_qty`` for audit. Once
    ``remaining_qty == 0``, the leg is removed from the active list and
    appended to ``_closed_legs`` with the realized P&L computed.
    """

    local_id: UUID
    symbol: str
    side: OrderSide  # BUY = opens long, SELL = opens short
    original_qty: Decimal
    remaining_qty: Decimal
    fill_price: Decimal
    fill_ts: datetime
    sl_price: Decimal | None
    tp_price: Decimal | None


@dataclass
class _ClosedLeg:
    """Audit record for a leg whose remaining_qty has reached zero."""

    leg: _Leg
    closed_qty: Decimal
    close_price: Decimal
    close_ts: datetime
    reason: str
    realized_pnl: Decimal


def _is_long(side: OrderSide) -> bool:
    return side == OrderSide.BUY


class PaperSimBrokerAdapter:
    """In-memory paper-trading broker, multi-instrument, BrokerAdapter Protocol-compliant.

    Capability declaration:
        supports_modify_order      = True   (pending orders only — FILLED is
                                             terminal in the adapter state machine)
        supports_partial_close     = True   (FIFO across active legs)
        supports_trailing_sl       = False  (deferred to Phase 6)
        supports_multi_instrument  = True
        supports_concurrent_orders = True
        max_concurrent_positions   = None   (unlimited)

    Lifecycle:
        adapter = PaperSimBrokerAdapter(BrokerInstrumentRegistry.default_micro_futures())
        await adapter.place_order(order_a_mnq)
        await adapter.place_order(order_b_mes)
        adapter.feed_bar(mnq_bar1)   # may fill order_a, open position in MNQ
        adapter.feed_bar(mes_bar1)   # may fill order_b, open position in MES
        portfolio = adapter.get_portfolio_summary()
    """

    _CAPS = BrokerCapabilities(
        supports_modify_order=True,
        supports_partial_close=True,
        supports_trailing_sl=False,
        supports_multi_instrument=True,
        supports_concurrent_orders=True,
        max_concurrent_positions=None,
    )

    def __init__(
        self,
        registry: BrokerInstrumentRegistry,
        *,
        config: PaperSimConfig | None = None,
    ) -> None:
        self._registry = registry
        self._config = config or PaperSimConfig()

        self._orders: dict[UUID, Order] = {}
        self._active_legs: list[_Leg] = []
        self._closed_legs: list[_ClosedLeg] = []
        # Last-seen bar per symbol — used for mark-price + market fills.
        self._last_bar: dict[str, Candle] = {}

    # ------------------------------------------------------------------ #
    # BrokerAdapter Protocol — 9 methods                                 #
    # ------------------------------------------------------------------ #

    @property
    def capabilities(self) -> BrokerCapabilities:
        return self._CAPS

    async def place_order(self, order: Order) -> OrderResponse:
        if not self._registry.has(order.symbol):
            raise BrokerOrderError(
                f"unknown symbol {order.symbol!r}; "
                f"register it in BrokerInstrumentRegistry first "
                f"(known: {self._registry.symbols()})"
            )
        if order.qty <= 0:
            raise BrokerOrderError(f"order qty must be positive; got {order.qty}")
        if order.order_type == OrderType.LIMIT and order.limit_price is None:
            raise BrokerOrderError("LIMIT orders require limit_price")
        if order.local_id in self._orders:
            raise BrokerOrderError(
                f"order with local_id {order.local_id} already known to adapter"
            )

        # PENDING_SUBMIT → SUBMITTED → CONFIRMED in one place_order roundtrip
        # (paper-sim has no UI race). The state machine is still respected.
        submitted = order.with_status(OrderStatus.SUBMITTED)
        confirmed = submitted.with_status(OrderStatus.CONFIRMED)
        self._orders[confirmed.local_id] = confirmed
        return OrderResponse(
            local_id=confirmed.local_id,
            accepted=True,
            status=confirmed.status,
            message="paper-sim accepted",
        )

    async def cancel_order(self, local_id: UUID) -> bool:
        current = self._orders.get(local_id)
        if current is None:
            return False
        # Already terminal (FILLED is terminal — broker doesn't unwind a
        # filled bracket via cancel_order; use partial_close / close_position).
        if current.status in {
            OrderStatus.FILLED,
            OrderStatus.REJECTED,
            OrderStatus.CANCELLED,
        }:
            return False
        # Pending order can transit to CANCELLED only after CONFIRMED.
        if current.status == OrderStatus.SUBMITTED:
            current = current.with_status(OrderStatus.CONFIRMED)
        self._orders[local_id] = current.with_status(OrderStatus.CANCELLED)
        return True

    async def get_positions(self) -> list[Position]:
        out: list[Position] = []
        for symbol in sorted({leg.symbol for leg in self._active_legs}):
            pos = self._aggregate_position(symbol)
            if pos.qty > 0:
                out.append(pos)
        return out

    async def get_orders(self) -> list[Order]:
        return list(self._orders.values())

    async def flatten_all(self, symbol: str | None = None) -> int:
        """Cancel pending orders + close every open leg.

        Returns the number of *legs* closed plus *orders* cancelled — a single
        integer count is good enough for the Protocol contract. Use
        ``get_portfolio_summary`` for richer post-flatten state.
        """
        count = 0

        # 1. Cancel any pending orders (CONFIRMED state is the paper-sim
        #    "rest on book" status; SUBMITTED in transit is rare here).
        for lid, ord_ in list(self._orders.items()):
            if symbol is not None and ord_.symbol != symbol:
                continue
            if ord_.status in {OrderStatus.CONFIRMED, OrderStatus.SUBMITTED}:
                if ord_.status == OrderStatus.SUBMITTED:
                    self._orders[lid] = ord_.with_status(OrderStatus.CONFIRMED)
                self._orders[lid] = self._orders[lid].with_status(OrderStatus.CANCELLED)
                count += 1

        # 2. Close every active leg in scope at the last-known mark.
        scope = [leg for leg in self._active_legs if symbol is None or leg.symbol == symbol]
        for leg in scope:
            mark = self._last_bar.get(leg.symbol)
            close_price = mark.close if mark is not None else leg.fill_price
            close_ts = mark.ts_utc if mark is not None else datetime.now(UTC)
            self._close_leg(
                leg,
                qty=leg.remaining_qty,
                close_price=close_price,
                close_ts=close_ts,
                reason=CloseReason.FLATTEN,
            )
            count += 1

        return count

    async def health_check(self) -> HealthStatus:
        return HealthStatus(
            healthy=True,
            adapter="paper_sim",
            details={
                "open_legs": len(self._active_legs),
                "open_symbols": sorted({leg.symbol for leg in self._active_legs}),
                "pending_orders": sum(
                    1 for o in self._orders.values() if o.status == OrderStatus.CONFIRMED
                ),
            },
        )

    async def modify_order(
        self,
        local_id: UUID,
        *,
        limit_price: Decimal | None = None,
        tp_price: Decimal | None = None,
        sl_price: Decimal | None = None,
        qty: Decimal | None = None,
    ) -> OrderResponse:
        current = self._orders.get(local_id)
        if current is None:
            raise BrokerOrderError(f"unknown local_id {local_id}")
        # Only pending orders can be modified — FILLED is terminal in the
        # adapter state machine; modify_order on a filled order should go
        # through partial_close / close_position instead.
        if current.status != OrderStatus.CONFIRMED:
            raise BrokerCapabilityError(
                f"modify_order requires CONFIRMED status; got {current.status.value}"
            )
        if qty is not None and qty <= 0:
            raise BrokerOrderError(f"qty must be positive; got {qty}")

        updates: dict[str, Any] = {}
        if limit_price is not None:
            updates["limit_price"] = limit_price
        if tp_price is not None:
            updates["tp_price"] = tp_price
        if sl_price is not None:
            updates["sl_price"] = sl_price
        if qty is not None:
            updates["qty"] = qty
        if not updates:
            return OrderResponse(
                local_id=local_id,
                accepted=True,
                status=current.status,
                message="modify_order no-op (no fields supplied)",
            )

        new_order = current.model_copy(update=updates)
        self._orders[local_id] = new_order
        return OrderResponse(
            local_id=local_id,
            accepted=True,
            status=new_order.status,
            message=f"modified: {sorted(updates)}",
        )

    async def partial_close(self, symbol: str, qty: Decimal) -> int:
        """Reduce open size in ``symbol`` by ``qty`` (FIFO across active legs).

        Returns the number of contracts actually closed (may be less than
        requested if the open size is smaller). Realized P&L for the closed
        portion is computed against the symbol's last-mark close price.
        """
        if qty <= 0:
            raise BrokerOrderError(f"partial_close qty must be positive; got {qty}")
        mark = self._last_bar.get(symbol)
        if mark is None:
            raise BrokerOrderError(
                f"no mark price for {symbol}; feed at least one bar before partial_close"
            )

        remaining_to_close = qty
        closed_total = Decimal(0)
        # FIFO: oldest legs first. ``self._active_legs`` insertion order is the
        # fill order, so we iterate in place.
        for leg in list(self._active_legs):
            if leg.symbol != symbol or remaining_to_close <= 0:
                continue
            close_qty = min(leg.remaining_qty, remaining_to_close)
            self._close_leg(
                leg,
                qty=close_qty,
                close_price=mark.close,
                close_ts=mark.ts_utc,
                reason=CloseReason.PARTIAL_CLOSE,
            )
            remaining_to_close -= close_qty
            closed_total += close_qty
        return int(closed_total)

    async def close_position(self, symbol: str) -> int:
        return await self.flatten_all(symbol)

    # ------------------------------------------------------------------ #
    # Driver-facing API (not part of BrokerAdapter Protocol)             #
    # ------------------------------------------------------------------ #

    def feed_bar(self, candle: Candle) -> None:
        """Advance the matching engine by one bar.

        Order of operations per bar:
            1. EOD check — NY 15:55 ET force-close.
            2. Try to fill any pending order for this symbol whose limit_price
               is within the bar range (LIMIT) or unconditionally at ``bar.open``
               (MARKET).
            3. For each active leg in this symbol, check SL (priority) then TP
               against the bar range.
            4. Update last-mark price for unrealized P&L.
        """
        # 1. EOD: close everything in this symbol, cancel pendings on it.
        if self._is_eod_bar(candle):
            self._eod_force_close(candle)
            self._last_bar[candle.symbol] = candle
            return

        # 2. Fills.
        for lid, ord_ in list(self._orders.items()):
            if ord_.symbol != candle.symbol or ord_.status != OrderStatus.CONFIRMED:
                continue
            fill = self._try_fill(ord_, candle)
            if fill is None:
                continue
            fill_price, fill_qty = fill
            filled = ord_.with_status(
                OrderStatus.FILLED,
                fill_price=fill_price,
                fill_qty=fill_qty,
            )
            self._orders[lid] = filled
            self._active_legs.append(
                _Leg(
                    local_id=ord_.local_id,
                    symbol=ord_.symbol,
                    side=ord_.side,
                    original_qty=fill_qty,
                    remaining_qty=fill_qty,
                    fill_price=fill_price,
                    fill_ts=candle.ts_utc,
                    sl_price=ord_.sl_price,
                    tp_price=ord_.tp_price,
                )
            )

        # 3. SL / TP for active legs in this symbol. Same-bar SL takes
        #    priority over TP (conservative, mirrors SetupStateEngine).
        for leg in list(self._active_legs):
            if leg.symbol != candle.symbol:
                continue
            if self._bar_hits_sl(leg, candle):
                self._close_leg(
                    leg,
                    qty=leg.remaining_qty,
                    close_price=leg.sl_price if leg.sl_price is not None else candle.close,
                    close_ts=candle.ts_utc,
                    reason=CloseReason.SL_HIT,
                )
                continue
            if self._bar_hits_tp(leg, candle):
                self._close_leg(
                    leg,
                    qty=leg.remaining_qty,
                    close_price=leg.tp_price if leg.tp_price is not None else candle.close,
                    close_ts=candle.ts_utc,
                    reason=CloseReason.TP_HIT,
                )

        # 4. Mark.
        self._last_bar[candle.symbol] = candle

    def get_portfolio_summary(
        self,
        *,
        account_equity: Decimal | None = None,
    ) -> PortfolioSummary:
        """Aggregate snapshot — total unrealized + per-symbol + risk dollars.

        ``account_equity`` is optional; when provided, ``total_concurrent_risk_pct``
        is populated as ``total_risk_dollars / account_equity * 100``. The shape
        matches the M2 stub contract (see ``docs/m2/broker_layer_contract.md``
        once W1-02 lands).
        """
        per_symbol: dict[str, PerSymbolPortfolio] = {}
        for symbol in sorted({leg.symbol for leg in self._active_legs} | self._last_bar.keys()):
            per_symbol[symbol] = self._per_symbol_summary(symbol)

        total_unrealized = sum(
            (row.unrealized_pnl for row in per_symbol.values()),
            Decimal(0),
        )
        total_realized = sum(
            (closed.realized_pnl for closed in self._closed_legs),
            Decimal(0),
        )
        total_risk = sum((row.risk_dollars for row in per_symbol.values()), Decimal(0))
        risk_pct: Decimal | None = None
        if account_equity is not None and account_equity > 0:
            risk_pct = total_risk / account_equity * Decimal("100")

        return PortfolioSummary(
            total_unrealized_pnl=total_unrealized,
            total_realized_pnl=total_realized,
            total_risk_dollars=total_risk,
            total_concurrent_risk_pct=risk_pct,
            open_position_count=sum(1 for row in per_symbol.values() if row.qty > 0),
            per_symbol=per_symbol,
        )

    # ------------------------------------------------------------------ #
    # Internals                                                          #
    # ------------------------------------------------------------------ #

    def _is_eod_bar(self, bar: Candle) -> bool:
        return bar.ts_utc.astimezone(_NY_TZ).time() >= self._config.eod_close_time_ny

    def _eod_force_close(self, bar: Candle) -> None:
        # Cancel pending orders for this symbol.
        for lid, ord_ in list(self._orders.items()):
            if ord_.symbol != bar.symbol:
                continue
            if ord_.status in {OrderStatus.CONFIRMED, OrderStatus.SUBMITTED}:
                if ord_.status == OrderStatus.SUBMITTED:
                    self._orders[lid] = ord_.with_status(OrderStatus.CONFIRMED)
                self._orders[lid] = self._orders[lid].with_status(OrderStatus.CANCELLED)

        # Close every active leg in this symbol at bar.close.
        for leg in list(self._active_legs):
            if leg.symbol != bar.symbol:
                continue
            self._close_leg(
                leg,
                qty=leg.remaining_qty,
                close_price=bar.close,
                close_ts=bar.ts_utc,
                reason=CloseReason.EOD_FORCE_CLOSE,
            )

    def _try_fill(self, order: Order, bar: Candle) -> tuple[Decimal, Decimal] | None:
        """Return (fill_price, fill_qty) if the bar fills the order, else None."""
        if order.order_type == OrderType.MARKET:
            # Fill at bar.open (the next-tick approximation in v0).
            return bar.open, order.qty
        # LIMIT: tap fill — bar range overlaps the limit price.
        if order.limit_price is None:
            return None
        if bar.low <= order.limit_price <= bar.high:
            return order.limit_price, order.qty
        return None

    def _bar_hits_sl(self, leg: _Leg, bar: Candle) -> bool:
        if leg.sl_price is None:
            return False
        if _is_long(leg.side):
            return bar.low <= leg.sl_price
        return bar.high >= leg.sl_price

    def _bar_hits_tp(self, leg: _Leg, bar: Candle) -> bool:
        if leg.tp_price is None:
            return False
        if _is_long(leg.side):
            return bar.high >= leg.tp_price
        return bar.low <= leg.tp_price

    def _close_leg(
        self,
        leg: _Leg,
        *,
        qty: Decimal,
        close_price: Decimal,
        close_ts: datetime,
        reason: str,
    ) -> None:
        """Reduce ``leg.remaining_qty`` by ``qty`` and book a closed-leg record."""
        if qty <= 0:
            return
        actual = min(qty, leg.remaining_qty)
        if actual <= 0:
            return
        spec = self._registry.get(leg.symbol)
        if _is_long(leg.side):
            pnl_points = close_price - leg.fill_price
        else:
            pnl_points = leg.fill_price - close_price
        realized = pnl_points * spec.point_value * actual
        leg.remaining_qty -= actual
        self._closed_legs.append(
            _ClosedLeg(
                leg=leg,
                closed_qty=actual,
                close_price=close_price,
                close_ts=close_ts,
                reason=reason,
                realized_pnl=realized,
            )
        )
        if leg.remaining_qty <= 0:
            with contextlib.suppress(ValueError):
                self._active_legs.remove(leg)

    def _aggregate_position(self, symbol: str) -> Position:
        legs = [leg for leg in self._active_legs if leg.symbol == symbol]
        long_qty = sum((leg.remaining_qty for leg in legs if _is_long(leg.side)), Decimal(0))
        short_qty = sum((leg.remaining_qty for leg in legs if not _is_long(leg.side)), Decimal(0))
        net = long_qty - short_qty
        if net == 0:
            return Position(symbol=symbol, side=PositionSide.FLAT, qty=Decimal(0))

        side = PositionSide.LONG if net > 0 else PositionSide.SHORT
        # Avg price weighted by remaining_qty across same-direction legs.
        same_side = [leg for leg in legs if (net > 0) == _is_long(leg.side)]
        weighted = sum(
            (leg.fill_price * leg.remaining_qty for leg in same_side), Decimal(0)
        )
        same_side_qty = sum((leg.remaining_qty for leg in same_side), Decimal(0))
        avg_price = (weighted / same_side_qty) if same_side_qty > 0 else None

        spec = self._registry.get(symbol)
        mark = self._last_bar.get(symbol)
        unreal: Decimal | None = None
        if mark is not None and avg_price is not None:
            if side == PositionSide.LONG:
                pnl_points = mark.close - avg_price
            else:
                pnl_points = avg_price - mark.close
            unreal = pnl_points * spec.point_value * abs(net)

        return Position(
            symbol=symbol,
            side=side,
            qty=abs(net),
            avg_price=avg_price,
            unrealized_pnl=unreal,
        )

    def _per_symbol_summary(self, symbol: str) -> PerSymbolPortfolio:
        legs = [leg for leg in self._active_legs if leg.symbol == symbol]
        spec = self._registry.get(symbol)
        mark = self._last_bar.get(symbol)
        last_price = mark.close if mark is not None else None

        if not legs:
            realized = sum(
                (closed.realized_pnl for closed in self._closed_legs if closed.leg.symbol == symbol),
                Decimal(0),
            )
            return PerSymbolPortfolio(
                symbol=symbol,
                side=PositionSide.FLAT,
                qty=Decimal(0),
                avg_price=None,
                last_price=last_price,
                unrealized_pnl=Decimal(0),
                realized_pnl=realized,
                open_leg_count=0,
                risk_dollars=Decimal(0),
            )

        long_qty = sum((leg.remaining_qty for leg in legs if _is_long(leg.side)), Decimal(0))
        short_qty = sum((leg.remaining_qty for leg in legs if not _is_long(leg.side)), Decimal(0))
        net = long_qty - short_qty
        side = (
            PositionSide.LONG
            if net > 0
            else (PositionSide.SHORT if net < 0 else PositionSide.FLAT)
        )

        same_side = [leg for leg in legs if side != PositionSide.FLAT and (
            (side == PositionSide.LONG and _is_long(leg.side))
            or (side == PositionSide.SHORT and not _is_long(leg.side))
        )]
        weighted = sum((leg.fill_price * leg.remaining_qty for leg in same_side), Decimal(0))
        same_side_qty = sum((leg.remaining_qty for leg in same_side), Decimal(0))
        avg_price = (weighted / same_side_qty) if same_side_qty > 0 else None

        unreal = Decimal(0)
        if last_price is not None and avg_price is not None and side != PositionSide.FLAT:
            if side == PositionSide.LONG:
                pnl_points = last_price - avg_price
            else:
                pnl_points = avg_price - last_price
            unreal = pnl_points * spec.point_value * abs(net)

        # Risk dollars: sum of (|fill_price - sl_price| * remaining_qty * point_value)
        # across legs that have an SL set. Legs without SL contribute 0 (caller can
        # decide whether to treat that as "uncapped risk" elsewhere).
        risk = Decimal(0)
        for leg in legs:
            if leg.sl_price is None:
                continue
            risk += abs(leg.fill_price - leg.sl_price) * leg.remaining_qty * spec.point_value

        realized = sum(
            (closed.realized_pnl for closed in self._closed_legs if closed.leg.symbol == symbol),
            Decimal(0),
        )

        return PerSymbolPortfolio(
            symbol=symbol,
            side=side,
            qty=abs(net),
            avg_price=avg_price,
            last_price=last_price,
            unrealized_pnl=unreal,
            realized_pnl=realized,
            open_leg_count=len(legs),
            risk_dollars=risk,
        )


# Public re-exports.
__all__ = [
    "CloseReason",
    "PaperSimBrokerAdapter",
    "PaperSimConfig",
]


# Internal helper used by tests to mint a dummy uuid; kept here so the
# implementation stays self-contained.
def _mint_local_id() -> UUID:
    return uuid4()
