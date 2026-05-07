"""Exceptions raised by the Review Engine v1.

Per ``docs/m2/review_engine_spec.md`` §1.1.8:

- ``ReviewInputMissingError`` — chain entity (``PositionState`` /
  ``TradeReview`` / ``TradingPlan`` / ``MarketNarrative`` / ``SetupDecision``
  / ``TradeCandidate`` / ``RiskDecision`` / ``OrderIntent`` / entry+exit
  ``ExecutionReport`` list) cannot be located. Surfaces as fail-fast at the
  ``run_*`` boundary; nothing is persisted.
- ``ReviewInputStateError`` — chain entities resolved but the
  ``PositionState.status`` is not in ``{closed, cancelled, invalidated}``;
  caller invoked review on an unfinished trade.
- ``ReviewPersistError`` — the journal repo's INSERT / UPDATE failed for
  reasons other than duplicate-row idempotency (DB connectivity / schema
  drift). Wraps the underlying SQLAlchemy / asyncpg exception in ``__cause__``.

LLM call failures are intentionally **not** raised by the engine; they are
captured into ``PostTradeReviewReport.warnings`` / ``DailyReviewReport.warnings``
and the report is persisted with empty reflection fields (fail-soft per spec
§1.1.8 invariant 5).
"""

from __future__ import annotations


class ReviewEngineError(RuntimeError):
    """Base class for Review Engine v1 errors."""


class ReviewInputMissingError(ReviewEngineError):
    """A required chain entity was not resolvable."""


class ReviewInputStateError(ReviewEngineError):
    """Chain resolved but ``PositionState.status`` is not a terminal state."""


class ReviewPersistError(ReviewEngineError):
    """Journal repo write failed for non-idempotency reasons."""


__all__ = [
    "ReviewEngineError",
    "ReviewInputMissingError",
    "ReviewInputStateError",
    "ReviewPersistError",
]
