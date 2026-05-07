"""Unit tests for multi-instrument candidate ordering helper (§8.7)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from ict_trader.confluence_engine import order_candidates_for_risk
from ict_trader.confluence_engine.config import (
    _default_outer_weights,
    _default_timing_inner_weights,
)
from ict_trader.confluence_engine.models import (
    ConfluenceDimension,
    ConfluenceScore,
    ConfluenceScoreOutcome,
    SetupQualityTier,
    TimingContextInnerDimension,
)
from ict_trader.entry_engine.models import TradeCandidate
from ict_trader.market_structure.models import Direction

_TZ = UTC
_NOW = datetime(2026, 5, 7, 13, 30, tzinfo=_TZ)


def _make_score(
    *,
    total: Decimal | None,
    tier: SetupQualityTier,
    mult: Decimal,
    computed_at: datetime = _NOW,
) -> ConfluenceScore:
    subscores: dict[ConfluenceDimension, Decimal | None] = {
        dim: Decimal("0.5") for dim in ConfluenceDimension
    }
    if total is None:
        outcome = ConfluenceScoreOutcome.FAILED
        for dim in list(ConfluenceDimension)[:4]:
            subscores[dim] = None
    else:
        outcome = ConfluenceScoreOutcome.SUCCESS
    inner: dict[TimingContextInnerDimension, Decimal | None] = {
        dim: Decimal("0.5") for dim in TimingContextInnerDimension
    }
    return ConfluenceScore(
        snapshot_id=uuid4(),
        engine_version="v0.2",
        total_score=total,
        subscores=subscores,
        weights_used=_default_outer_weights(),
        timing_inner_subscores=inner,
        timing_inner_weights_used=_default_timing_inner_weights(),
        tier=tier,
        tier_size_multiplier=mult,
        outcome=outcome,
        computed_at=computed_at,
    )


def _make_candidate(symbol: str = "MNQ", entry: Decimal = Decimal("18000")) -> TradeCandidate:
    return TradeCandidate(
        setup_decision_id=uuid4(),
        plan_id=uuid4(),
        symbol=symbol,
        direction=Direction.BULLISH,
        entry_price=entry,
        stop_price=entry - Decimal("5"),
        target_prices=[entry + Decimal("10")],
        created_at=_NOW,
    )


def test_orders_higher_score_first() -> None:
    a = _make_candidate(symbol="A"), _make_score(total=Decimal("0.5"), tier=SetupQualityTier.B, mult=Decimal("0.4"))
    b = _make_candidate(symbol="B"), _make_score(total=Decimal("0.9"), tier=SetupQualityTier.S, mult=Decimal("1.0"))
    sorted_pairs = order_candidates_for_risk([a, b])
    assert sorted_pairs[0][1].total_score == Decimal("0.9")
    assert sorted_pairs[1][1].total_score == Decimal("0.5")


def test_orders_none_total_last() -> None:
    a = _make_candidate(), _make_score(total=Decimal("0.4"), tier=SetupQualityTier.C, mult=Decimal("0.2"))
    none_score = _make_score(total=None, tier=SetupQualityTier.REJECT, mult=Decimal("0"))
    b = _make_candidate(symbol="X"), none_score
    pairs = order_candidates_for_risk([b, a])
    assert pairs[0][0].symbol == "MNQ"
    assert pairs[1][0].symbol == "X"


def test_cross_instrument_sort_descending() -> None:
    """Multi-instrument: NQ + MNQ + ES same bar should sort by score across symbols."""
    nq = _make_candidate(symbol="NQ"), _make_score(
        total=Decimal("0.6"), tier=SetupQualityTier.A, mult=Decimal("0.7")
    )
    mnq = _make_candidate(symbol="MNQ"), _make_score(
        total=Decimal("0.85"), tier=SetupQualityTier.S, mult=Decimal("1.0")
    )
    es = _make_candidate(symbol="ES"), _make_score(
        total=Decimal("0.45"), tier=SetupQualityTier.B, mult=Decimal("0.4")
    )
    pairs = order_candidates_for_risk([nq, mnq, es])
    assert [p[0].symbol for p in pairs] == ["MNQ", "NQ", "ES"]


def test_tie_break_by_computed_at() -> None:
    """Same score: older computed_at sorts first (FIFO)."""
    older = _make_candidate(symbol="A"), _make_score(
        total=Decimal("0.5"), tier=SetupQualityTier.B, mult=Decimal("0.4"),
        computed_at=_NOW - timedelta(seconds=5),
    )
    newer = _make_candidate(symbol="B"), _make_score(
        total=Decimal("0.5"), tier=SetupQualityTier.B, mult=Decimal("0.4"),
        computed_at=_NOW,
    )
    pairs = order_candidates_for_risk([newer, older])
    assert pairs[0][0].symbol == "A"
    assert pairs[1][0].symbol == "B"


def test_tie_break_by_symbol() -> None:
    """Same score & timestamp: alphabetical by symbol."""
    es = _make_candidate(symbol="ES"), _make_score(
        total=Decimal("0.5"), tier=SetupQualityTier.B, mult=Decimal("0.4")
    )
    mnq = _make_candidate(symbol="MNQ"), _make_score(
        total=Decimal("0.5"), tier=SetupQualityTier.B, mult=Decimal("0.4")
    )
    pairs = order_candidates_for_risk([mnq, es])
    assert pairs[0][0].symbol == "ES"
    assert pairs[1][0].symbol == "MNQ"


def test_deterministic_repeated_calls() -> None:
    """Same input list (any order) → same output (UUID lex tie-break)."""
    items = [
        (_make_candidate(symbol=sym), _make_score(
            total=Decimal("0.5"), tier=SetupQualityTier.B, mult=Decimal("0.4")
        ))
        for sym in ("A", "B", "C", "D")
    ]
    result1 = order_candidates_for_risk(items)
    syms1 = [p[0].symbol for p in result1]
    # re-sorting same instances should produce identical output (deterministic key)
    result1_again = order_candidates_for_risk(items)
    syms1_again = [p[0].symbol for p in result1_again]
    assert syms1 == syms1_again
    # Reversing input + re-sorting still yields the same canonical ordering
    # because the sort key is total over (score, tier, ts, symbol, uuid).
    result_reversed = order_candidates_for_risk(list(reversed(items)))
    syms_reversed = [p[0].symbol for p in result_reversed]
    assert syms1 == syms_reversed


def test_reject_tier_sorts_to_end_alongside_better() -> None:
    rej = _make_candidate(symbol="X"), _make_score(
        total=Decimal("0.1"), tier=SetupQualityTier.REJECT, mult=Decimal("0")
    )
    s = _make_candidate(symbol="Y"), _make_score(
        total=Decimal("0.85"), tier=SetupQualityTier.S, mult=Decimal("1.0")
    )
    pairs = order_candidates_for_risk([rej, s])
    assert pairs[0][0].symbol == "Y"
    assert pairs[1][0].symbol == "X"
