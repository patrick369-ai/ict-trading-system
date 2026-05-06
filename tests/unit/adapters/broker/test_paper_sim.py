"""Unit tests for ``PaperSimBrokerAdapter`` — Phase 3 in-memory broker backend.

Coverage targets the M2 ``[broker-impl]`` DoD:
    - 9-method ``BrokerAdapter`` Protocol surface (place / cancel / get_positions /
      get_orders / flatten_all / health_check / modify_order / partial_close /
      close_position).
    - Multi-instrument concurrency (MNQ + MES + MGC + MCL together).
    - Portfolio aggregation stub (per_symbol + total unrealized + risk_dollars).
    - Capability descriptor matches the Phase-3 spec.
    - EOD force-close + SL-priority same-bar semantics inherited from
      ``setup_engine.SetupStateEngine``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from ict_trader.adapters.broker import (
    BrokerAdapter,
    BrokerCapabilityError,
    BrokerInstrumentRegistry,
    BrokerOrderError,
    Order,
    OrderSide,
    OrderStatus,
    OrderType,
    PaperSimBrokerAdapter,
    PaperSimConfig,
    PositionSide,
)
from ict_trader.data_pipeline.models import Candle, Timeframe

# Bar timing — base 14:00 UTC = 10:00 EDT (April 30 2026 is DST).
BASE_TS = datetime(2026, 4, 30, 14, 0, tzinfo=UTC)


def _ts(m: int) -> datetime:
    return BASE_TS + timedelta(minutes=m)


def _candle(
    *,
    symbol: str,
    m: int,
    o: Decimal,
    h: Decimal,
    low: Decimal,
    c: Decimal,
) -> Candle:
    return Candle(
        symbol=symbol,
        timeframe=Timeframe.M5,
        ts_utc=_ts(m),
        open=o,
        high=h,
        low=low,
        close=c,
    )


def _adapter(*, config: PaperSimConfig | None = None) -> PaperSimBrokerAdapter:
    return PaperSimBrokerAdapter(
        BrokerInstrumentRegistry.default_micro_futures(),
        config=config,
    )


def _bull_mnq_order(
    *,
    qty: Decimal = Decimal("1"),
    limit: Decimal = Decimal("18000"),
    sl: Decimal = Decimal("17985"),
    tp: Decimal = Decimal("18030"),
) -> Order:
    return Order(
        symbol="MNQ",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        qty=qty,
        limit_price=limit,
        sl_price=sl,
        tp_price=tp,
    )


def _bear_mes_order(
    *,
    qty: Decimal = Decimal("1"),
    limit: Decimal = Decimal("5000"),
    sl: Decimal = Decimal("5012"),
    tp: Decimal = Decimal("4970"),
) -> Order:
    return Order(
        symbol="MES",
        side=OrderSide.SELL,
        order_type=OrderType.LIMIT,
        qty=qty,
        limit_price=limit,
        sl_price=sl,
        tp_price=tp,
    )


# ---------------------------------------------------------------------------
# Capabilities
# ---------------------------------------------------------------------------


def test_capabilities_match_paper_sim_spec() -> None:
    caps = _adapter().capabilities
    assert caps.supports_modify_order is True
    assert caps.supports_partial_close is True
    assert caps.supports_trailing_sl is False
    assert caps.supports_multi_instrument is True
    assert caps.supports_concurrent_orders is True
    assert caps.max_concurrent_positions is None


def test_adapter_runtime_checkable_protocol_compliant() -> None:
    """PaperSimBrokerAdapter satisfies BrokerAdapter Protocol at runtime."""
    assert isinstance(_adapter(), BrokerAdapter)


# ---------------------------------------------------------------------------
# place_order — validation + happy path
# ---------------------------------------------------------------------------


async def test_place_order_known_symbol_accepted() -> None:
    adapter = _adapter()
    order = _bull_mnq_order()
    resp = await adapter.place_order(order)
    assert resp.accepted is True
    assert resp.status is OrderStatus.CONFIRMED
    stored = (await adapter.get_orders())[0]
    assert stored.local_id == order.local_id
    assert stored.status is OrderStatus.CONFIRMED


async def test_place_order_unknown_symbol_rejected() -> None:
    adapter = _adapter()
    bad = Order(
        symbol="ZZZ",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        qty=Decimal("1"),
        limit_price=Decimal("100"),
        sl_price=Decimal("90"),
        tp_price=Decimal("110"),
    )
    with pytest.raises(BrokerOrderError, match="unknown symbol"):
        await adapter.place_order(bad)


async def test_place_order_zero_qty_rejected() -> None:
    adapter = _adapter()
    bad = _bull_mnq_order(qty=Decimal("0"))
    with pytest.raises(BrokerOrderError, match="qty must be positive"):
        await adapter.place_order(bad)


async def test_place_order_limit_without_price_rejected() -> None:
    adapter = _adapter()
    order = Order(
        symbol="MNQ",
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        qty=Decimal("1"),
        sl_price=Decimal("17985"),
        tp_price=Decimal("18030"),
    )
    with pytest.raises(BrokerOrderError, match="LIMIT orders require limit_price"):
        await adapter.place_order(order)


async def test_place_order_duplicate_local_id_rejected() -> None:
    adapter = _adapter()
    order = _bull_mnq_order()
    await adapter.place_order(order)
    with pytest.raises(BrokerOrderError, match="already known"):
        await adapter.place_order(order)


async def test_place_order_market_type_accepts_no_limit_price() -> None:
    adapter = _adapter()
    market = Order(
        symbol="MNQ",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        qty=Decimal("1"),
        sl_price=Decimal("17985"),
        tp_price=Decimal("18030"),
    )
    resp = await adapter.place_order(market)
    assert resp.accepted is True


# ---------------------------------------------------------------------------
# cancel_order
# ---------------------------------------------------------------------------


async def test_cancel_pending_order() -> None:
    adapter = _adapter()
    order = _bull_mnq_order()
    await adapter.place_order(order)
    cancelled = await adapter.cancel_order(order.local_id)
    assert cancelled is True
    stored = (await adapter.get_orders())[0]
    assert stored.status is OrderStatus.CANCELLED


async def test_cancel_unknown_local_id_returns_false() -> None:
    adapter = _adapter()
    assert await adapter.cancel_order(uuid4()) is False


async def test_cancel_filled_order_returns_false() -> None:
    """Filled orders are terminal in the adapter state machine — cancel is a no-op."""
    adapter = _adapter()
    order = _bull_mnq_order()
    await adapter.place_order(order)
    fill_bar = _candle(
        symbol="MNQ", m=0, o=Decimal("18002"), h=Decimal("18005"),
        low=Decimal("17999"), c=Decimal("18003"),
    )
    adapter.feed_bar(fill_bar)
    assert (await adapter.get_orders())[0].status is OrderStatus.FILLED
    assert await adapter.cancel_order(order.local_id) is False


async def test_cancel_already_cancelled_returns_false() -> None:
    adapter = _adapter()
    order = _bull_mnq_order()
    await adapter.place_order(order)
    assert await adapter.cancel_order(order.local_id) is True
    assert await adapter.cancel_order(order.local_id) is False


# ---------------------------------------------------------------------------
# get_positions / get_orders
# ---------------------------------------------------------------------------


async def test_get_positions_empty_when_nothing_filled() -> None:
    adapter = _adapter()
    assert await adapter.get_positions() == []


async def test_get_positions_returns_one_row_per_symbol() -> None:
    adapter = _adapter()
    mnq = _bull_mnq_order()
    mes = _bear_mes_order()
    await adapter.place_order(mnq)
    await adapter.place_order(mes)
    adapter.feed_bar(_candle(
        symbol="MNQ", m=0, o=Decimal("18002"), h=Decimal("18005"),
        low=Decimal("17999"), c=Decimal("18003"),
    ))
    adapter.feed_bar(_candle(
        symbol="MES", m=0, o=Decimal("4998"), h=Decimal("5005"),
        low=Decimal("4995"), c=Decimal("4999"),
    ))
    positions = await adapter.get_positions()
    syms = sorted(p.symbol for p in positions)
    assert syms == ["MES", "MNQ"]


async def test_get_positions_avg_price_weighted_across_legs() -> None:
    adapter = _adapter()
    o1 = _bull_mnq_order(qty=Decimal("1"), limit=Decimal("18000"))
    o2 = _bull_mnq_order(qty=Decimal("3"), limit=Decimal("18020"))
    await adapter.place_order(o1)
    await adapter.place_order(o2)
    # Bar tap-fills both legs (low=17995 < 18000 ≤ high=18025; same for 18020),
    # without hitting either TP (18030) or SL (17985).
    bar = _candle(
        symbol="MNQ", m=0, o=Decimal("18025"), h=Decimal("18025"),
        low=Decimal("17995"), c=Decimal("18025"),
    )
    adapter.feed_bar(bar)
    pos = (await adapter.get_positions())[0]
    # avg = (18000*1 + 18020*3) / 4 = (18000 + 54060) / 4 = 72060 / 4 = 18015
    assert pos.qty == Decimal("4")
    assert pos.avg_price == Decimal("18015")
    assert pos.side is PositionSide.LONG


async def test_get_orders_returns_all_states() -> None:
    adapter = _adapter()
    pending = _bull_mnq_order(limit=Decimal("17500"))  # won't fill in our bar
    will_fill = _bull_mnq_order(limit=Decimal("18000"))
    await adapter.place_order(pending)
    await adapter.place_order(will_fill)
    adapter.feed_bar(_candle(
        symbol="MNQ", m=0, o=Decimal("18002"), h=Decimal("18005"),
        low=Decimal("17999"), c=Decimal("18003"),
    ))
    orders = await adapter.get_orders()
    statuses = {o.local_id: o.status for o in orders}
    assert statuses[pending.local_id] is OrderStatus.CONFIRMED
    assert statuses[will_fill.local_id] is OrderStatus.FILLED


# ---------------------------------------------------------------------------
# Fill / SL / TP
# ---------------------------------------------------------------------------


async def test_feed_bar_tp_close_realizes_positive_pnl() -> None:
    adapter = _adapter()
    order = _bull_mnq_order()  # MNQ entry 18000, sl 17985, tp 18030
    await adapter.place_order(order)
    # Bar 1: tap fill at 18000
    adapter.feed_bar(_candle(
        symbol="MNQ", m=0, o=Decimal("18002"), h=Decimal("18005"),
        low=Decimal("17999"), c=Decimal("18003"),
    ))
    # Bar 2: hit TP at 18030
    adapter.feed_bar(_candle(
        symbol="MNQ", m=5, o=Decimal("18020"), h=Decimal("18035"),
        low=Decimal("18018"), c=Decimal("18028"),
    ))
    summary = adapter.get_portfolio_summary()
    # 30 points * $2/point * 1 contract = $60
    assert summary.total_realized_pnl == Decimal("60")
    assert (await adapter.get_positions()) == []


async def test_feed_bar_sl_close_realizes_negative_pnl() -> None:
    adapter = _adapter()
    await adapter.place_order(_bull_mnq_order())
    adapter.feed_bar(_candle(
        symbol="MNQ", m=0, o=Decimal("18002"), h=Decimal("18005"),
        low=Decimal("17999"), c=Decimal("18003"),
    ))
    adapter.feed_bar(_candle(
        symbol="MNQ", m=5, o=Decimal("18000"), h=Decimal("18002"),
        low=Decimal("17980"), c=Decimal("17990"),
    ))
    summary = adapter.get_portfolio_summary()
    # -15 points * $2 = -$30
    assert summary.total_realized_pnl == Decimal("-30")


async def test_feed_bar_sl_priority_over_tp_same_bar() -> None:
    """When a bar straddles both SL and TP, SL closes first (conservative)."""
    adapter = _adapter()
    await adapter.place_order(_bull_mnq_order())
    # First fill the order.
    adapter.feed_bar(_candle(
        symbol="MNQ", m=0, o=Decimal("18002"), h=Decimal("18005"),
        low=Decimal("17999"), c=Decimal("18003"),
    ))
    # Same-bar SL + TP — SL must take precedence.
    adapter.feed_bar(_candle(
        symbol="MNQ", m=5, o=Decimal("18010"), h=Decimal("18035"),
        low=Decimal("17980"), c=Decimal("18000"),
    ))
    summary = adapter.get_portfolio_summary()
    assert summary.total_realized_pnl == Decimal("-30")  # SL hit, not TP


async def test_short_position_pnl_inverse() -> None:
    adapter = _adapter()
    short = _bear_mes_order(limit=Decimal("5000"), sl=Decimal("5010"), tp=Decimal("4980"))
    await adapter.place_order(short)
    # Tap fill at 5000.
    adapter.feed_bar(_candle(
        symbol="MES", m=0, o=Decimal("5002"), h=Decimal("5005"),
        low=Decimal("4998"), c=Decimal("5001"),
    ))
    # TP hit (low <= 4980) — point_value = $5/point on MES.
    adapter.feed_bar(_candle(
        symbol="MES", m=5, o=Decimal("4995"), h=Decimal("5000"),
        low=Decimal("4975"), c=Decimal("4985"),
    ))
    summary = adapter.get_portfolio_summary()
    # 20 points profit (sell 5000, cover 4980) * $5 = $100
    assert summary.total_realized_pnl == Decimal("100")


# ---------------------------------------------------------------------------
# flatten_all + close_position
# ---------------------------------------------------------------------------


async def test_flatten_all_no_symbol_closes_everything() -> None:
    adapter = _adapter()
    await adapter.place_order(_bull_mnq_order())
    await adapter.place_order(_bear_mes_order())
    adapter.feed_bar(_candle(
        symbol="MNQ", m=0, o=Decimal("18002"), h=Decimal("18005"),
        low=Decimal("17999"), c=Decimal("18003"),
    ))
    adapter.feed_bar(_candle(
        symbol="MES", m=0, o=Decimal("4998"), h=Decimal("5005"),
        low=Decimal("4995"), c=Decimal("4999"),
    ))
    closed = await adapter.flatten_all()
    assert closed == 2
    assert (await adapter.get_positions()) == []


async def test_flatten_all_symbol_filtered() -> None:
    adapter = _adapter()
    await adapter.place_order(_bull_mnq_order())
    await adapter.place_order(_bear_mes_order())
    adapter.feed_bar(_candle(
        symbol="MNQ", m=0, o=Decimal("18002"), h=Decimal("18005"),
        low=Decimal("17999"), c=Decimal("18003"),
    ))
    adapter.feed_bar(_candle(
        symbol="MES", m=0, o=Decimal("4998"), h=Decimal("5005"),
        low=Decimal("4995"), c=Decimal("4999"),
    ))
    closed = await adapter.flatten_all("MNQ")
    assert closed == 1
    remaining = await adapter.get_positions()
    assert [p.symbol for p in remaining] == ["MES"]


async def test_flatten_all_cancels_pending_orders_too() -> None:
    adapter = _adapter()
    pending = _bull_mnq_order(limit=Decimal("17500"))  # never fills
    await adapter.place_order(pending)
    closed = await adapter.flatten_all()
    assert closed == 1
    stored = (await adapter.get_orders())[0]
    assert stored.status is OrderStatus.CANCELLED


async def test_close_position_delegates_to_flatten_all_symbol() -> None:
    adapter = _adapter()
    await adapter.place_order(_bull_mnq_order())
    adapter.feed_bar(_candle(
        symbol="MNQ", m=0, o=Decimal("18002"), h=Decimal("18005"),
        low=Decimal("17999"), c=Decimal("18003"),
    ))
    n = await adapter.close_position("MNQ")
    assert n == 1
    assert (await adapter.get_positions()) == []


# ---------------------------------------------------------------------------
# partial_close
# ---------------------------------------------------------------------------


async def test_partial_close_reduces_qty_and_realizes_pnl() -> None:
    adapter = _adapter()
    await adapter.place_order(_bull_mnq_order(qty=Decimal("4")))
    adapter.feed_bar(_candle(
        symbol="MNQ", m=0, o=Decimal("18002"), h=Decimal("18005"),
        low=Decimal("17999"), c=Decimal("18020"),  # mark = 18020 → +20 points
    ))
    closed = await adapter.partial_close("MNQ", Decimal("3"))
    assert closed == 3
    pos = (await adapter.get_positions())[0]
    assert pos.qty == Decimal("1")
    summary = adapter.get_portfolio_summary()
    # 20 points * $2 * 3 contracts = $120
    assert summary.total_realized_pnl == Decimal("120")


async def test_partial_close_zero_or_negative_rejected() -> None:
    adapter = _adapter()
    with pytest.raises(BrokerOrderError, match="must be positive"):
        await adapter.partial_close("MNQ", Decimal("0"))
    with pytest.raises(BrokerOrderError, match="must be positive"):
        await adapter.partial_close("MNQ", Decimal("-1"))


async def test_partial_close_without_mark_rejected() -> None:
    adapter = _adapter()
    with pytest.raises(BrokerOrderError, match="no mark price"):
        await adapter.partial_close("MNQ", Decimal("1"))


async def test_partial_close_qty_exceeds_open_caps_to_open() -> None:
    adapter = _adapter()
    await adapter.place_order(_bull_mnq_order(qty=Decimal("2")))
    adapter.feed_bar(_candle(
        symbol="MNQ", m=0, o=Decimal("18002"), h=Decimal("18005"),
        low=Decimal("17999"), c=Decimal("18020"),
    ))
    closed = await adapter.partial_close("MNQ", Decimal("10"))
    assert closed == 2  # capped at open qty
    assert (await adapter.get_positions()) == []


# ---------------------------------------------------------------------------
# modify_order
# ---------------------------------------------------------------------------


async def test_modify_order_pending_changes_limit_price() -> None:
    adapter = _adapter()
    order = _bull_mnq_order()
    await adapter.place_order(order)
    resp = await adapter.modify_order(order.local_id, limit_price=Decimal("17995"))
    assert resp.accepted is True
    stored = next(o for o in await adapter.get_orders() if o.local_id == order.local_id)
    assert stored.limit_price == Decimal("17995")


async def test_modify_order_filled_rejected_capability_error() -> None:
    adapter = _adapter()
    order = _bull_mnq_order()
    await adapter.place_order(order)
    adapter.feed_bar(_candle(
        symbol="MNQ", m=0, o=Decimal("18002"), h=Decimal("18005"),
        low=Decimal("17999"), c=Decimal("18003"),
    ))
    with pytest.raises(BrokerCapabilityError, match="requires CONFIRMED"):
        await adapter.modify_order(order.local_id, limit_price=Decimal("17995"))


async def test_modify_order_unknown_id_rejected() -> None:
    adapter = _adapter()
    with pytest.raises(BrokerOrderError, match="unknown local_id"):
        await adapter.modify_order(uuid4(), limit_price=Decimal("100"))


# ---------------------------------------------------------------------------
# health_check
# ---------------------------------------------------------------------------


async def test_health_check_always_healthy() -> None:
    adapter = _adapter()
    health = await adapter.health_check()
    assert health.healthy is True
    assert health.adapter == "paper_sim"


# ---------------------------------------------------------------------------
# Multi-instrument concurrency
# ---------------------------------------------------------------------------


async def test_multi_instrument_independent_fills_mnq_mes() -> None:
    """Same-bar fills on two symbols don't interact."""
    adapter = _adapter()
    await adapter.place_order(_bull_mnq_order())
    await adapter.place_order(_bear_mes_order())

    # MNQ fills, MES doesn't yet (no bar feed for MES).
    adapter.feed_bar(_candle(
        symbol="MNQ", m=0, o=Decimal("18002"), h=Decimal("18005"),
        low=Decimal("17999"), c=Decimal("18003"),
    ))
    positions = await adapter.get_positions()
    assert [p.symbol for p in positions] == ["MNQ"]

    # Now MES fills too.
    adapter.feed_bar(_candle(
        symbol="MES", m=0, o=Decimal("4998"), h=Decimal("5005"),
        low=Decimal("4995"), c=Decimal("4999"),
    ))
    positions = await adapter.get_positions()
    assert sorted(p.symbol for p in positions) == ["MES", "MNQ"]


async def test_multi_instrument_sl_independent_per_symbol() -> None:
    """SL hit on MNQ doesn't close MES position and vice versa."""
    adapter = _adapter()
    await adapter.place_order(_bull_mnq_order())
    await adapter.place_order(_bear_mes_order())
    adapter.feed_bar(_candle(
        symbol="MNQ", m=0, o=Decimal("18002"), h=Decimal("18005"),
        low=Decimal("17999"), c=Decimal("18003"),
    ))
    adapter.feed_bar(_candle(
        symbol="MES", m=0, o=Decimal("4998"), h=Decimal("5005"),
        low=Decimal("4995"), c=Decimal("4999"),
    ))
    # Hit MNQ SL only.
    adapter.feed_bar(_candle(
        symbol="MNQ", m=5, o=Decimal("17990"), h=Decimal("17995"),
        low=Decimal("17980"), c=Decimal("17988"),
    ))
    positions = await adapter.get_positions()
    assert [p.symbol for p in positions] == ["MES"]


async def test_multi_instrument_four_micros_independently_priced() -> None:
    """Verify all 4 micros from config/instruments.yaml route correctly with
    correct point values applied to realized P&L."""
    adapter = _adapter()
    orders = [
        Order(
            symbol="MNQ", side=OrderSide.BUY, order_type=OrderType.LIMIT,
            qty=Decimal("1"), limit_price=Decimal("18000"),
            sl_price=Decimal("17990"), tp_price=Decimal("18010"),
        ),
        Order(
            symbol="MES", side=OrderSide.BUY, order_type=OrderType.LIMIT,
            qty=Decimal("1"), limit_price=Decimal("5000"),
            sl_price=Decimal("4990"), tp_price=Decimal("5010"),
        ),
        Order(
            symbol="MGC", side=OrderSide.BUY, order_type=OrderType.LIMIT,
            qty=Decimal("1"), limit_price=Decimal("2400"),
            sl_price=Decimal("2390"), tp_price=Decimal("2410"),
        ),
        Order(
            symbol="MCL", side=OrderSide.BUY, order_type=OrderType.LIMIT,
            qty=Decimal("1"), limit_price=Decimal("80.00"),
            sl_price=Decimal("79.00"), tp_price=Decimal("81.00"),
        ),
    ]
    for o in orders:
        await adapter.place_order(o)

    # Fill each.
    adapter.feed_bar(_candle(symbol="MNQ", m=0, o=Decimal("18001"), h=Decimal("18005"), low=Decimal("17999"), c=Decimal("18001")))
    adapter.feed_bar(_candle(symbol="MES", m=0, o=Decimal("5001"), h=Decimal("5005"), low=Decimal("4999"), c=Decimal("5001")))
    adapter.feed_bar(_candle(symbol="MGC", m=0, o=Decimal("2401"), h=Decimal("2405"), low=Decimal("2399"), c=Decimal("2401")))
    adapter.feed_bar(_candle(symbol="MCL", m=0, o=Decimal("80.05"), h=Decimal("80.10"), low=Decimal("79.95"), c=Decimal("80.05")))

    # Hit TP on each.
    adapter.feed_bar(_candle(symbol="MNQ", m=5, o=Decimal("18005"), h=Decimal("18015"), low=Decimal("18000"), c=Decimal("18012")))
    adapter.feed_bar(_candle(symbol="MES", m=5, o=Decimal("5005"), h=Decimal("5015"), low=Decimal("5000"), c=Decimal("5012")))
    adapter.feed_bar(_candle(symbol="MGC", m=5, o=Decimal("2405"), h=Decimal("2415"), low=Decimal("2400"), c=Decimal("2412")))
    adapter.feed_bar(_candle(symbol="MCL", m=5, o=Decimal("80.50"), h=Decimal("81.05"), low=Decimal("80.00"), c=Decimal("81.00")))

    summary = adapter.get_portfolio_summary()
    # MNQ +10pt * $2 = $20, MES +10pt * $5 = $50, MGC +10pt * $10 = $100, MCL +1pt * $100 = $100
    assert summary.total_realized_pnl == Decimal("270")


# ---------------------------------------------------------------------------
# Portfolio aggregation
# ---------------------------------------------------------------------------


async def test_portfolio_summary_unrealized_sums_per_symbol() -> None:
    adapter = _adapter()
    await adapter.place_order(_bull_mnq_order())
    await adapter.place_order(_bear_mes_order())
    # Fill both.
    adapter.feed_bar(_candle(
        symbol="MNQ", m=0, o=Decimal("18002"), h=Decimal("18005"),
        low=Decimal("17999"), c=Decimal("18010"),  # +10pt unrealized * $2 = $20
    ))
    adapter.feed_bar(_candle(
        symbol="MES", m=0, o=Decimal("4998"), h=Decimal("5005"),
        low=Decimal("4995"), c=Decimal("4990"),  # short @5000, mark 4990 → +10pt * $5 = $50
    ))
    summary = adapter.get_portfolio_summary()
    assert summary.per_symbol["MNQ"].unrealized_pnl == Decimal("20")
    assert summary.per_symbol["MES"].unrealized_pnl == Decimal("50")
    assert summary.total_unrealized_pnl == Decimal("70")
    assert summary.open_position_count == 2


async def test_portfolio_summary_concurrent_risk_pct_with_account_equity() -> None:
    adapter = _adapter()
    # MNQ: SL distance 15 pts * $2 * 1 contract = $30 risk
    await adapter.place_order(_bull_mnq_order())
    adapter.feed_bar(_candle(
        symbol="MNQ", m=0, o=Decimal("18002"), h=Decimal("18005"),
        low=Decimal("17999"), c=Decimal("18003"),
    ))
    summary = adapter.get_portfolio_summary(account_equity=Decimal("3000"))
    assert summary.total_risk_dollars == Decimal("30")
    # 30 / 3000 * 100 = 1.0%
    assert summary.total_concurrent_risk_pct == Decimal("1")


async def test_portfolio_summary_no_open_positions_returns_zero() -> None:
    summary = _adapter().get_portfolio_summary()
    assert summary.total_unrealized_pnl == Decimal(0)
    assert summary.total_realized_pnl == Decimal(0)
    assert summary.open_position_count == 0
    assert summary.per_symbol == {}


# ---------------------------------------------------------------------------
# EOD force-close
# ---------------------------------------------------------------------------


async def test_feed_bar_eod_force_closes_open_legs() -> None:
    """ADR-009: NY 15:55 ET force-close every open leg in the symbol that
    EOD bar belongs to, at bar.close."""
    adapter = _adapter()
    await adapter.place_order(_bull_mnq_order())
    adapter.feed_bar(_candle(
        symbol="MNQ", m=0, o=Decimal("18002"), h=Decimal("18005"),
        low=Decimal("17999"), c=Decimal("18003"),
    ))
    # EOD bar — 19:55 UTC = 15:55 EDT.
    eod = Candle(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        ts_utc=datetime(2026, 4, 30, 19, 55, tzinfo=UTC),
        open=Decimal("18011"),
        high=Decimal("18012"),
        low=Decimal("18008"),
        close=Decimal("18010"),
    )
    adapter.feed_bar(eod)
    assert (await adapter.get_positions()) == []
    summary = adapter.get_portfolio_summary()
    # 10 points * $2 = $20
    assert summary.total_realized_pnl == Decimal("20")


async def test_feed_bar_eod_cancels_pending_orders() -> None:
    adapter = _adapter()
    pending = _bull_mnq_order(limit=Decimal("17500"))  # nothing fills
    await adapter.place_order(pending)
    eod = Candle(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        ts_utc=datetime(2026, 4, 30, 19, 55, tzinfo=UTC),
        open=Decimal("18011"),
        high=Decimal("18012"),
        low=Decimal("18008"),
        close=Decimal("18010"),
    )
    adapter.feed_bar(eod)
    stored = (await adapter.get_orders())[0]
    assert stored.status is OrderStatus.CANCELLED


# ---------------------------------------------------------------------------
# Interaction with the underlying state machine — order can't reuse local_id
# after fill, partial_close handles SHORT positions, etc.
# ---------------------------------------------------------------------------


async def test_partial_close_short_position_realizes_correctly() -> None:
    adapter = _adapter()
    short = _bear_mes_order(qty=Decimal("4"), limit=Decimal("5000"), sl=Decimal("5012"), tp=Decimal("4960"))
    await adapter.place_order(short)
    adapter.feed_bar(_candle(
        symbol="MES", m=0, o=Decimal("5002"), h=Decimal("5005"),
        low=Decimal("4998"), c=Decimal("4990"),  # mark drops → short profit
    ))
    closed = await adapter.partial_close("MES", Decimal("2"))
    assert closed == 2
    summary = adapter.get_portfolio_summary()
    # short @5000, close @4990, +10pt * $5 * 2 contracts = $100
    assert summary.total_realized_pnl == Decimal("100")
    pos = (await adapter.get_positions())[0]
    assert pos.qty == Decimal("2")
    assert pos.side is PositionSide.SHORT
