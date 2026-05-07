"""Multi-instrument same-bar candidate ordering — per §8.7.

Cross-instrument deterministic sort: confluence_score DESC primary, with tier
ordinal secondary, computed_at ASC tertiary, symbol lex quaternary, and
setup_decision_id UUID lex final tie-breaker (replay determinism).

reject-tier candidates are NOT dropped at orchestrator level (per §8.7.4 / §2B.5);
they sort to the end and risk_engine v1 spec decides hard reject behavior.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from ..entry_engine.models import TradeCandidate
from .models import ConfluenceScore, SetupQualityTier

_TIER_ORDINAL: dict[SetupQualityTier, int] = {
    SetupQualityTier.S: 0,
    SetupQualityTier.A: 1,
    SetupQualityTier.B: 2,
    SetupQualityTier.C: 3,
    SetupQualityTier.REJECT: 4,
}

# Used as +infinity for None total_score in the primary sort key. Decimal larger
# than any valid score (which lies in [0, 1]).
_NONE_PRIMARY: Decimal = Decimal("999")


def order_candidates_for_risk(
    candidates: list[tuple[TradeCandidate, ConfluenceScore]],
) -> list[tuple[TradeCandidate, ConfluenceScore]]:
    """Sort candidates DESC by confluence_score; secondary tier ordinal, etc.

    The function is pure — same input ⇒ same output ⇒ deterministic across
    runs (replay invariant per §8.7.5).
    """

    def sort_key(
        item: tuple[TradeCandidate, ConfluenceScore],
    ) -> tuple[Decimal, int, datetime, str, str]:
        candidate, score = item
        primary = _NONE_PRIMARY if score.total_score is None else -score.total_score
        secondary = _TIER_ORDINAL.get(score.tier, 9)
        # Use computed_at when present; fall back to a fixed epoch to keep
        # the tuple total-ordered.
        tertiary = score.computed_at if isinstance(score.computed_at, datetime) else _EPOCH
        quaternary = candidate.symbol
        # Convert UUID to lex string for deterministic ordering across runs.
        quinary = str(candidate.setup_decision_id)
        return (primary, secondary, tertiary, quaternary, quinary)

    return sorted(candidates, key=sort_key)


_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


__all__ = ["order_candidates_for_risk"]
