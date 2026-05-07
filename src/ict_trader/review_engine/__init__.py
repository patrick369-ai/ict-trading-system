"""Review Engine v1 — post-trade + daily LLM-backed review.

Public surface (per ``docs/m2/review_engine_spec.md`` §1):

- ``ReviewEngine`` — orchestrator with ``run_post_trade_review`` and
  ``run_daily_review`` async methods.
- ``ReviewChainProvider`` — Protocol the engine consumes to fetch the
  chain entities for a given trade / date (caller-supplied).
- ``TradeJournalRepo`` — async PG repo for the two engine output tables.
- ``PostTradeReviewReport`` / ``DailyReviewReport`` — frozen Pydantic v2
  output entities (CCR-0014 pending Architecture Lead Accept).
- ``LESSON_LABEL_TAXONOMY_V1`` — locked 32-value vocabulary enforced on
  every ``lesson_labels`` field.

Phase 11+ ``BiasFeedbackProvider`` is intentionally *not* included in
this engine module — INN-179 issue scope explicitly excludes the
feedback loop. Future R3 work will add a ``bias_feedback.py`` sibling
that consumes ``TradeJournalRepo.fetch_post_trade_reviews_by_date``.
"""

from __future__ import annotations

from .engine import REVIEW_ENGINE_TAXONOMY_VERSION, ReviewChainProvider, ReviewEngine
from .exceptions import (
    ReviewEngineError,
    ReviewInputMissingError,
    ReviewInputStateError,
    ReviewPersistError,
)
from .journal import DailyReviewORM, PostTradeReviewORM, TradeJournalRepo
from .models import (
    LESSON_LABEL_TAXONOMY_V1,
    LESSON_LABEL_TAXONOMY_VERSION,
    BiasAccuracy,
    BiasAlignmentExPost,
    ChecklistOutcome,
    DailyLLMObservations,
    DailyMetrics,
    DailyReviewChain,
    DailyReviewReport,
    PostTradeLLMReflection,
    PostTradeMetrics,
    PostTradeReviewChain,
    PostTradeReviewReport,
    TradeOutcome,
    WeeklyTrackingDelta,
)

__all__ = [
    "LESSON_LABEL_TAXONOMY_V1",
    "LESSON_LABEL_TAXONOMY_VERSION",
    "REVIEW_ENGINE_TAXONOMY_VERSION",
    "BiasAccuracy",
    "BiasAlignmentExPost",
    "ChecklistOutcome",
    "DailyLLMObservations",
    "DailyMetrics",
    "DailyReviewChain",
    "DailyReviewORM",
    "DailyReviewReport",
    "PostTradeLLMReflection",
    "PostTradeMetrics",
    "PostTradeReviewChain",
    "PostTradeReviewORM",
    "PostTradeReviewReport",
    "ReviewChainProvider",
    "ReviewEngine",
    "ReviewEngineError",
    "ReviewInputMissingError",
    "ReviewInputStateError",
    "ReviewPersistError",
    "TradeJournalRepo",
    "TradeOutcome",
    "WeeklyTrackingDelta",
]
