"""Unit tests for ``PortfolioRiskAggregator`` (INN-174 R3).

Coverage:
    * from_position_lifecycle multi-symbol (MNQ + MES + MGC) — DoD
    * from_portfolio_summary (broker surface) — alignment with W1-06 paper-sim
    * compare(trade_flow, broker) — drift detection
    * snapshot invariants: total_pct == dollars / equity * 100
    * source field gating (refuses unknown source string)
    * snapshot_at must be timezone-aware
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from ict_trader.adapters.broker.models import (
    PerSymbolPortfolio,
    PortfolioSummary,
    PositionSide,
)
from ict_trader.order_engine.models import OrderSide
from ict_trader.risk_engine.portfolio_aggregator import (
    PortfolioRiskAggregator,
    PortfolioRiskSnapshot,
    PortfolioRiskSymbolRow,
)
from ict_trader.trade_manager.models import (
    PositionLifecycle,
    PositionLifecycleEntry,
)

_NOW = datetime(2026, 5, 7, 13, 30, tzinfo=UTC)


def _entry(
    *,
    symbol: str,
    entry_price: str,
    stop_price: str,
    qty: str,
    point_value: str,
) -> PositionLifecycleEntry:
    return PositionLifecycleEntry(
        position_state_id=uuid4(),
        order_intent_id=uuid4(),
        symbol=symbol,
        side=OrderSide.BUY,
        entry_price=Decimal(entry_price),
        stop_price=Decimal(stop_price),
        entry_filled_quantity=Decimal(qty),
        point_value=Decimal(point_value),
    )


def _multi_symbol_lifecycle() -> PositionLifecycle:
    return PositionLifecycle(entries=(
        _entry(symbol="MNQ", entry_price="20800", stop_price="20780", qty="5", point_value="2"),
        _entry(symbol="MES", entry_price="5500", stop_price="5485", qty="3", point_value="5"),
        _entry(symbol="MGC", entry_price="2400", stop_price="2390", qty="2", point_value="10"),
    ))


# ---------------------------------------------------------------------------
# from_position_lifecycle
# ---------------------------------------------------------------------------


def test_from_position_lifecycle_multi_symbol_breakdown() -> None:
    """DoD: multi-symbol (MNQ + MES + MGC) aggregation through R3 aggregator."""
    life = _multi_symbol_lifecycle()
    snap = PortfolioRiskAggregator.from_position_lifecycle(
        life, account_equity=Decimal("100000"), snapshot_at=_NOW
    )
    # MNQ 200 + MES 225 + MGC 200 = 625 → 0.625% of 100k
    assert snap.total_risk_dollars == Decimal("625")
    assert snap.total_concurrent_risk_pct == Decimal("0.625")
    assert snap.open_position_count == 3
    assert snap.open_leg_count == 3
    assert snap.source == "position_lifecycle"
    assert snap.account_equity == Decimal("100000")
    assert snap.snapshot_at == _NOW

    assert snap.per_symbol["MNQ"].risk_dollars == Decimal("200")
    assert snap.per_symbol["MNQ"].risk_pct == Decimal("0.2")
    assert snap.per_symbol["MES"].risk_dollars == Decimal("225")
    assert snap.per_symbol["MGC"].risk_dollars == Decimal("200")


def test_from_position_lifecycle_per_symbol_iteration_sorted() -> None:
    life = _multi_symbol_lifecycle()
    snap = PortfolioRiskAggregator.from_position_lifecycle(
        life, account_equity=Decimal("100000"), snapshot_at=_NOW
    )
    assert tuple(snap.per_symbol.keys()) == ("MES", "MGC", "MNQ")


def test_from_position_lifecycle_empty_returns_zero_totals() -> None:
    snap = PortfolioRiskAggregator.from_position_lifecycle(
        PositionLifecycle(), account_equity=Decimal("50000"), snapshot_at=_NOW
    )
    assert snap.total_risk_dollars == Decimal("0")
    assert snap.total_concurrent_risk_pct == Decimal("0")
    assert snap.per_symbol == {}
    assert snap.open_position_count == 0
    assert snap.open_leg_count == 0


def test_from_position_lifecycle_rejects_non_positive_equity() -> None:
    with pytest.raises(ValueError, match="account_equity > 0"):
        PortfolioRiskAggregator.from_position_lifecycle(
            PositionLifecycle(), account_equity=Decimal("0"), snapshot_at=_NOW
        )


# ---------------------------------------------------------------------------
# from_portfolio_summary
# ---------------------------------------------------------------------------


def _per_symbol(
    symbol: str,
    side: PositionSide,
    qty: str,
    risk_dollars: str,
    *,
    unrealized: str = "0",
    realized: str = "0",
    open_leg_count: int = 1,
) -> PerSymbolPortfolio:
    return PerSymbolPortfolio(
        symbol=symbol,
        side=side,
        qty=Decimal(qty),
        avg_price=Decimal("20800") if symbol == "MNQ" else None,
        last_price=None,
        unrealized_pnl=Decimal(unrealized),
        realized_pnl=Decimal(realized),
        open_leg_count=open_leg_count,
        risk_dollars=Decimal(risk_dollars),
    )


def test_from_portfolio_summary_basic_three_symbols() -> None:
    summary = PortfolioSummary(
        total_unrealized_pnl=Decimal("0"),
        total_realized_pnl=Decimal("0"),
        total_risk_dollars=Decimal("625"),
        total_concurrent_risk_pct=None,
        open_position_count=3,
        per_symbol={
            "MNQ": _per_symbol("MNQ", PositionSide.LONG, "5", "200"),
            "MES": _per_symbol("MES", PositionSide.LONG, "3", "225"),
            "MGC": _per_symbol("MGC", PositionSide.LONG, "2", "200"),
        },
        snapshot_at=_NOW,
    )
    snap = PortfolioRiskAggregator.from_portfolio_summary(
        summary, account_equity=Decimal("100000")
    )
    assert snap.total_risk_dollars == Decimal("625")
    assert snap.total_concurrent_risk_pct == Decimal("0.625")
    assert snap.open_position_count == 3
    assert snap.open_leg_count == 3
    assert snap.source == "broker_portfolio_summary"
    assert snap.snapshot_at == _NOW
    assert snap.per_symbol["MNQ"].risk_pct == Decimal("0.2")


def test_from_portfolio_summary_uses_caller_snapshot_at_when_provided() -> None:
    summary = PortfolioSummary(
        total_risk_dollars=Decimal("0"),
        per_symbol={},
        snapshot_at=_NOW,
    )
    later = datetime(2026, 5, 7, 14, 0, tzinfo=UTC)
    snap = PortfolioRiskAggregator.from_portfolio_summary(
        summary, account_equity=Decimal("100000"), snapshot_at=later
    )
    assert snap.snapshot_at == later


def test_from_portfolio_summary_flat_row_qty_zeroed_for_risk_view() -> None:
    summary = PortfolioSummary(
        total_risk_dollars=Decimal("0"),
        per_symbol={
            "MES": _per_symbol("MES", PositionSide.FLAT, "0", "0", open_leg_count=0),
        },
        snapshot_at=_NOW,
    )
    snap = PortfolioRiskAggregator.from_portfolio_summary(
        summary, account_equity=Decimal("100000")
    )
    assert snap.per_symbol["MES"].qty == Decimal("0")
    assert snap.per_symbol["MES"].risk_dollars == Decimal("0")


def test_from_portfolio_summary_rejects_non_positive_equity() -> None:
    summary = PortfolioSummary(per_symbol={}, snapshot_at=_NOW)
    with pytest.raises(ValueError, match="account_equity > 0"):
        PortfolioRiskAggregator.from_portfolio_summary(
            summary, account_equity=Decimal("0")
        )


# ---------------------------------------------------------------------------
# compare(trade_flow, broker)
# ---------------------------------------------------------------------------


def test_compare_matches_when_surfaces_agree() -> None:
    life = _multi_symbol_lifecycle()
    tf = PortfolioRiskAggregator.from_position_lifecycle(
        life, account_equity=Decimal("100000"), snapshot_at=_NOW
    )
    summary = PortfolioSummary(
        total_risk_dollars=Decimal("625"),
        per_symbol={
            "MNQ": _per_symbol("MNQ", PositionSide.LONG, "5", "200"),
            "MES": _per_symbol("MES", PositionSide.LONG, "3", "225"),
            "MGC": _per_symbol("MGC", PositionSide.LONG, "2", "200"),
        },
        open_position_count=3,
        snapshot_at=_NOW,
    )
    bk = PortfolioRiskAggregator.from_portfolio_summary(
        summary, account_equity=Decimal("100000")
    )
    cmp = PortfolioRiskAggregator.compare(tf, bk)
    assert cmp.matches
    assert cmp.risk_dollars_delta == Decimal("0")
    assert all(d == Decimal("0") for d in cmp.per_symbol_deltas.values())


def test_compare_detects_per_symbol_drift() -> None:
    life = _multi_symbol_lifecycle()
    tf = PortfolioRiskAggregator.from_position_lifecycle(
        life, account_equity=Decimal("100000"), snapshot_at=_NOW
    )
    # Broker reports MNQ at 250 instead of 200 (broker has more risk)
    summary = PortfolioSummary(
        total_risk_dollars=Decimal("675"),
        per_symbol={
            "MNQ": _per_symbol("MNQ", PositionSide.LONG, "5", "250"),
            "MES": _per_symbol("MES", PositionSide.LONG, "3", "225"),
            "MGC": _per_symbol("MGC", PositionSide.LONG, "2", "200"),
        },
        open_position_count=3,
        snapshot_at=_NOW,
    )
    bk = PortfolioRiskAggregator.from_portfolio_summary(
        summary, account_equity=Decimal("100000")
    )
    cmp = PortfolioRiskAggregator.compare(tf, bk)
    assert not cmp.matches
    assert cmp.risk_dollars_delta == Decimal("-50")
    assert cmp.per_symbol_deltas["MNQ"] == Decimal("-50")
    assert cmp.per_symbol_deltas["MES"] == Decimal("0")
    assert cmp.per_symbol_deltas["MGC"] == Decimal("0")


def test_compare_handles_symbol_only_on_one_side() -> None:
    # trade-flow has MNQ + MES, broker only has MNQ
    life = PositionLifecycle(entries=(
        _entry(symbol="MNQ", entry_price="20800", stop_price="20780", qty="5", point_value="2"),
        _entry(symbol="MES", entry_price="5500", stop_price="5485", qty="3", point_value="5"),
    ))
    tf = PortfolioRiskAggregator.from_position_lifecycle(
        life, account_equity=Decimal("100000"), snapshot_at=_NOW
    )
    summary = PortfolioSummary(
        total_risk_dollars=Decimal("200"),
        per_symbol={
            "MNQ": _per_symbol("MNQ", PositionSide.LONG, "5", "200"),
        },
        open_position_count=1,
        snapshot_at=_NOW,
    )
    bk = PortfolioRiskAggregator.from_portfolio_summary(
        summary, account_equity=Decimal("100000")
    )
    cmp = PortfolioRiskAggregator.compare(tf, bk)
    assert not cmp.matches
    assert cmp.per_symbol_deltas["MES"] == Decimal("225")
    assert cmp.per_symbol_deltas["MNQ"] == Decimal("0")


def test_compare_rejects_mismatched_account_equity() -> None:
    life = PositionLifecycle()
    tf = PortfolioRiskAggregator.from_position_lifecycle(
        life, account_equity=Decimal("100000"), snapshot_at=_NOW
    )
    summary = PortfolioSummary(per_symbol={}, snapshot_at=_NOW)
    bk = PortfolioRiskAggregator.from_portfolio_summary(
        summary, account_equity=Decimal("90000")
    )
    with pytest.raises(ValueError, match="equal account_equity"):
        PortfolioRiskAggregator.compare(tf, bk)


def test_compare_rejects_swapped_sources() -> None:
    life = PositionLifecycle()
    tf = PortfolioRiskAggregator.from_position_lifecycle(
        life, account_equity=Decimal("100000"), snapshot_at=_NOW
    )
    summary = PortfolioSummary(per_symbol={}, snapshot_at=_NOW)
    bk = PortfolioRiskAggregator.from_portfolio_summary(
        summary, account_equity=Decimal("100000")
    )
    # If the caller flips the args, compare detects it.
    with pytest.raises(ValueError, match=r"trade_flow\.source"):
        PortfolioRiskAggregator.compare(bk, tf)


# ---------------------------------------------------------------------------
# Snapshot invariants
# ---------------------------------------------------------------------------


def test_snapshot_total_pct_must_match_dollars_over_equity() -> None:
    with pytest.raises(ValueError, match="total_concurrent_risk_pct must equal"):
        PortfolioRiskSnapshot(
            account_equity=Decimal("100000"),
            total_risk_dollars=Decimal("500"),
            total_concurrent_risk_pct=Decimal("99"),  # bogus
            open_position_count=0,
            open_leg_count=0,
            per_symbol={},
            source="position_lifecycle",
            snapshot_at=_NOW,
        )


def test_snapshot_per_symbol_sum_must_match_total() -> None:
    row = PortfolioRiskSymbolRow(
        symbol="MNQ",
        qty=Decimal("1"),
        risk_dollars=Decimal("100"),
        risk_pct=Decimal("0.1"),
        open_leg_count=1,
    )
    with pytest.raises(ValueError, match="must equal sum of per_symbol"):
        PortfolioRiskSnapshot(
            account_equity=Decimal("100000"),
            total_risk_dollars=Decimal("200"),  # mismatch
            total_concurrent_risk_pct=Decimal("0.2"),
            open_position_count=1,
            open_leg_count=1,
            per_symbol={"MNQ": row},
            source="position_lifecycle",
            snapshot_at=_NOW,
        )


def test_snapshot_rejects_unknown_source() -> None:
    with pytest.raises(ValueError, match="source must be one of"):
        PortfolioRiskSnapshot(
            account_equity=Decimal("100000"),
            total_risk_dollars=Decimal("0"),
            total_concurrent_risk_pct=Decimal("0"),
            open_position_count=0,
            open_leg_count=0,
            per_symbol={},
            source="redis_cache",  # unknown
            snapshot_at=_NOW,
        )


def test_snapshot_requires_timezone_aware() -> None:
    naive = datetime(2026, 5, 7, 13, 30)  # no tzinfo
    with pytest.raises(ValueError, match="timezone-aware"):
        PortfolioRiskSnapshot(
            account_equity=Decimal("100000"),
            total_risk_dollars=Decimal("0"),
            total_concurrent_risk_pct=Decimal("0"),
            open_position_count=0,
            open_leg_count=0,
            per_symbol={},
            source="position_lifecycle",
            snapshot_at=naive,
        )


def test_snapshot_rejects_non_positive_equity() -> None:
    with pytest.raises(ValueError, match="account_equity must be > 0"):
        PortfolioRiskSnapshot(
            account_equity=Decimal("0"),
            total_risk_dollars=Decimal("0"),
            total_concurrent_risk_pct=Decimal("0"),
            open_position_count=0,
            open_leg_count=0,
            per_symbol={},
            source="position_lifecycle",
            snapshot_at=_NOW,
        )


def test_snapshot_symbol_row_helper() -> None:
    snap = PortfolioRiskAggregator.from_position_lifecycle(
        _multi_symbol_lifecycle(),
        account_equity=Decimal("100000"),
        snapshot_at=_NOW,
    )
    row = snap.symbol_row("MES")
    assert row is not None
    assert row.symbol == "MES"
    assert snap.symbol_row("XYZ") is None
