"""Unit tests for ``PositionLifecycle.get_portfolio_concurrent_risk`` (INN-174 R3).

Coverage:
    * single-symbol single-leg risk math
    * single-symbol multi-leg risk math (sum across legs)
    * multi-symbol aggregation (MNQ + MES + MGC simultaneous holding — DoD)
    * remaining_quantity / risk_dollars correctness for partial fills
    * deterministic per-symbol ordering
    * empty lifecycle returns zero totals + empty per_symbol
    * duplicate order_intent_id / position_state_id rejected
    * invariants: entry_filled_quantity > 0, exit < entry, point_value > 0,
      entry_price != stop_price.
"""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from ict_trader.order_engine.models import OrderSide
from ict_trader.trade_manager.models import (
    PositionLifecycle,
    PositionLifecycleEntry,
    PositionPortfolioConcurrentRisk,
)


def _entry(
    *,
    symbol: str = "MNQ",
    side: OrderSide = OrderSide.BUY,
    entry_price: str = "20800",
    stop_price: str = "20780",
    qty: str = "5",
    exit_qty: str = "0",
    point_value: str = "2",
) -> PositionLifecycleEntry:
    return PositionLifecycleEntry(
        position_state_id=uuid4(),
        order_intent_id=uuid4(),
        symbol=symbol,
        side=side,
        entry_price=Decimal(entry_price),
        stop_price=Decimal(stop_price),
        entry_filled_quantity=Decimal(qty),
        exit_filled_quantity=Decimal(exit_qty),
        point_value=Decimal(point_value),
    )


# ---------------------------------------------------------------------------
# Single-leg / single-symbol math
# ---------------------------------------------------------------------------


def test_single_leg_risk_dollars_long_buy() -> None:
    e = _entry(entry_price="20800", stop_price="20780", qty="5", point_value="2")
    # |20800 - 20780| * 5 * 2 = 200
    assert e.risk_dollars == Decimal("200")
    assert e.remaining_quantity == Decimal("5")


def test_single_leg_risk_dollars_short_sell_uses_abs() -> None:
    e = _entry(
        side=OrderSide.SELL,
        entry_price="20780",
        stop_price="20800",
        qty="3",
        point_value="2",
    )
    assert e.risk_dollars == Decimal("120")  # 20 * 3 * 2


def test_partial_fill_remaining_quantity_drives_risk() -> None:
    e = _entry(qty="10", exit_qty="4", point_value="2")
    # Entry 10, exit 4 → remaining 6; sl distance 20 * 6 * 2 = 240
    assert e.remaining_quantity == Decimal("6")
    assert e.risk_dollars == Decimal("240")


def test_lifecycle_with_one_entry_aggregates_to_that_entry() -> None:
    e = _entry()
    life = PositionLifecycle(entries=(e,))
    risk = life.get_portfolio_concurrent_risk()
    assert risk.total_risk_dollars == e.risk_dollars
    assert risk.open_leg_count == 1
    assert risk.open_position_count == 1
    assert set(risk.per_symbol) == {"MNQ"}
    assert risk.per_symbol["MNQ"].risk_dollars == e.risk_dollars
    assert risk.per_symbol["MNQ"].remaining_quantity == Decimal("5")
    assert risk.per_symbol["MNQ"].open_leg_count == 1


def test_two_legs_same_symbol_sum_risk_dollars() -> None:
    e1 = _entry(entry_price="20800", stop_price="20780", qty="5", point_value="2")
    e2 = _entry(entry_price="20810", stop_price="20790", qty="3", point_value="2")
    life = PositionLifecycle(entries=(e1, e2))
    risk = life.get_portfolio_concurrent_risk()
    # 200 + 20*3*2 = 200 + 120 = 320
    assert risk.total_risk_dollars == Decimal("320")
    assert risk.per_symbol["MNQ"].open_leg_count == 2
    assert risk.per_symbol["MNQ"].remaining_quantity == Decimal("8")
    assert risk.open_position_count == 1
    assert risk.open_leg_count == 2


# ---------------------------------------------------------------------------
# Multi-symbol aggregation — DoD: MNQ + MES + MGC simultaneously
# ---------------------------------------------------------------------------


def test_multi_symbol_mnq_mes_mgc_simultaneous_aggregation() -> None:
    """DoD: PortfolioRiskAggregator multi-symbol unit test (MNQ + MES + MGC)."""
    mnq = _entry(symbol="MNQ", entry_price="20800", stop_price="20780", qty="5", point_value="2")
    mes = _entry(symbol="MES", entry_price="5500", stop_price="5485", qty="3", point_value="5")
    mgc = _entry(symbol="MGC", entry_price="2400", stop_price="2390", qty="2", point_value="10")
    life = PositionLifecycle(entries=(mnq, mes, mgc))
    risk = life.get_portfolio_concurrent_risk()
    # MNQ: 20*5*2 = 200; MES: 15*3*5 = 225; MGC: 10*2*10 = 200; total = 625
    assert risk.per_symbol["MNQ"].risk_dollars == Decimal("200")
    assert risk.per_symbol["MES"].risk_dollars == Decimal("225")
    assert risk.per_symbol["MGC"].risk_dollars == Decimal("200")
    assert risk.total_risk_dollars == Decimal("625")
    assert risk.open_position_count == 3
    assert risk.open_leg_count == 3


def test_per_symbol_iteration_is_sorted_by_symbol() -> None:
    mgc = _entry(symbol="MGC")
    mnq = _entry(symbol="MNQ")
    mes = _entry(symbol="MES")
    life = PositionLifecycle(entries=(mgc, mnq, mes))
    risk = life.get_portfolio_concurrent_risk()
    assert tuple(risk.per_symbol.keys()) == ("MES", "MGC", "MNQ")


def test_lifecycle_symbols_returns_sorted_unique() -> None:
    life = PositionLifecycle(entries=(
        _entry(symbol="MNQ"),
        _entry(symbol="MES"),
        _entry(symbol="MNQ"),
    ))
    assert life.symbols() == ("MES", "MNQ")


def test_lifecycle_entries_for_returns_only_symbol_match() -> None:
    a = _entry(symbol="MNQ")
    b = _entry(symbol="MES")
    c = _entry(symbol="MNQ")
    life = PositionLifecycle(entries=(a, b, c))
    mnq_only = life.entries_for("MNQ")
    assert len(mnq_only) == 2
    assert all(e.symbol == "MNQ" for e in mnq_only)
    assert life.entries_for("XYZ") == ()


# ---------------------------------------------------------------------------
# Empty lifecycle
# ---------------------------------------------------------------------------


def test_empty_lifecycle_zero_totals() -> None:
    life = PositionLifecycle()
    assert life.is_empty
    risk = life.get_portfolio_concurrent_risk()
    assert risk.total_risk_dollars == Decimal("0")
    assert risk.open_position_count == 0
    assert risk.open_leg_count == 0
    assert risk.per_symbol == {}


def test_lifecycle_from_entries_mapping_sorts_by_uuid() -> None:
    entries = {
        UUID("00000000-0000-0000-0000-000000000003"): _entry(symbol="MGC"),
        UUID("00000000-0000-0000-0000-000000000001"): _entry(symbol="MNQ"),
        UUID("00000000-0000-0000-0000-000000000002"): _entry(symbol="MES"),
    }
    life = PositionLifecycle.from_entries(entries)
    # When sorted by mapping key, MNQ first
    assert life.entries[0].symbol == "MNQ"
    assert life.entries[1].symbol == "MES"
    assert life.entries[2].symbol == "MGC"


def test_lifecycle_from_entries_sequence_preserves_order() -> None:
    e1 = _entry(symbol="MNQ")
    e2 = _entry(symbol="MES")
    life = PositionLifecycle.from_entries([e2, e1])
    assert life.entries[0].symbol == "MES"
    assert life.entries[1].symbol == "MNQ"


# ---------------------------------------------------------------------------
# Validation / invariants
# ---------------------------------------------------------------------------


def test_entry_filled_quantity_must_be_positive() -> None:
    with pytest.raises(ValueError, match="entry_filled_quantity"):
        _entry(qty="0")


def test_exit_filled_quantity_cannot_be_negative() -> None:
    with pytest.raises(ValueError, match="exit_filled_quantity"):
        PositionLifecycleEntry(
            position_state_id=uuid4(),
            order_intent_id=uuid4(),
            symbol="MNQ",
            side=OrderSide.BUY,
            entry_price=Decimal("20800"),
            stop_price=Decimal("20780"),
            entry_filled_quantity=Decimal("5"),
            exit_filled_quantity=Decimal("-1"),
            point_value=Decimal("2"),
        )


def test_exit_filled_cannot_exceed_entry_filled() -> None:
    with pytest.raises(ValueError, match="exit_filled_quantity cannot exceed"):
        _entry(qty="5", exit_qty="6")


def test_exit_equal_to_entry_rejected_as_closed_position() -> None:
    with pytest.raises(ValueError, match="remaining_quantity must be > 0"):
        _entry(qty="5", exit_qty="5")


def test_point_value_must_be_positive() -> None:
    with pytest.raises(ValueError, match="point_value must be > 0"):
        _entry(point_value="0")


def test_entry_equal_to_stop_rejected_zero_risk() -> None:
    with pytest.raises(ValueError, match="entry_price cannot equal stop_price"):
        _entry(entry_price="20800", stop_price="20800")


def test_symbol_cannot_be_blank() -> None:
    with pytest.raises(ValueError, match="symbol must be non-empty"):
        _entry(symbol="")


def test_lifecycle_rejects_duplicate_order_intent_id() -> None:
    e1 = _entry()
    e2 = PositionLifecycleEntry(
        position_state_id=uuid4(),
        order_intent_id=e1.order_intent_id,
        symbol="MES",
        side=OrderSide.BUY,
        entry_price=Decimal("5500"),
        stop_price=Decimal("5485"),
        entry_filled_quantity=Decimal("1"),
        point_value=Decimal("5"),
    )
    with pytest.raises(ValueError, match="duplicate order_intent_id"):
        PositionLifecycle(entries=(e1, e2))


def test_lifecycle_rejects_duplicate_position_state_id() -> None:
    e1 = _entry()
    e2 = PositionLifecycleEntry(
        position_state_id=e1.position_state_id,
        order_intent_id=uuid4(),
        symbol="MES",
        side=OrderSide.BUY,
        entry_price=Decimal("5500"),
        stop_price=Decimal("5485"),
        entry_filled_quantity=Decimal("1"),
        point_value=Decimal("5"),
    )
    with pytest.raises(ValueError, match="duplicate position_state_id"):
        PositionLifecycle(entries=(e1, e2))


def test_portfolio_concurrent_risk_pct_helper() -> None:
    risk = PositionPortfolioConcurrentRisk(
        total_risk_dollars=Decimal("500"),
        open_leg_count=2,
        open_position_count=2,
    )
    assert risk.risk_pct_of(Decimal("100000")) == Decimal("0.5")


def test_portfolio_concurrent_risk_pct_rejects_non_positive_equity() -> None:
    risk = PositionPortfolioConcurrentRisk(
        total_risk_dollars=Decimal("0"),
        open_leg_count=0,
        open_position_count=0,
    )
    with pytest.raises(ValueError, match="account_equity must be > 0"):
        risk.risk_pct_of(Decimal("0"))


def test_portfolio_concurrent_risk_per_symbol_key_must_match_symbol() -> None:
    from ict_trader.trade_manager.models import PositionSymbolConcurrentRisk

    row = PositionSymbolConcurrentRisk(
        symbol="MNQ",
        risk_dollars=Decimal("100"),
        remaining_quantity=Decimal("1"),
        open_leg_count=1,
    )
    with pytest.raises(ValueError, match=r"does not match row\.symbol"):
        PositionPortfolioConcurrentRisk(
            total_risk_dollars=Decimal("100"),
            open_leg_count=1,
            open_position_count=1,
            per_symbol={"MES": row},  # mismatch
        )


def test_open_position_count_cannot_exceed_open_leg_count() -> None:
    with pytest.raises(ValueError, match="open_position_count cannot exceed"):
        PositionPortfolioConcurrentRisk(
            total_risk_dollars=Decimal("0"),
            open_leg_count=1,
            open_position_count=2,
        )


def test_aggregation_is_pure_repeated_calls_same_result() -> None:
    life = PositionLifecycle(entries=(
        _entry(symbol="MNQ"),
        _entry(symbol="MES", entry_price="5500", stop_price="5485", qty="3", point_value="5"),
    ))
    a = life.get_portfolio_concurrent_risk()
    b = life.get_portfolio_concurrent_risk()
    assert a == b
