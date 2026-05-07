"""``TradeJournalRepo`` — Review Engine v1 PG persistence.

Per ``docs/m2/review_engine_spec.md`` §6 — owns the two PG tables
``post_trade_reviews`` and ``daily_reviews`` and exposes the 6-method API
the engine + future Phase 11+ feedback provider consume:

- ``append_post_trade_review`` (INSERT ... ON CONFLICT DO NOTHING)
- ``fetch_post_trade_review`` (idempotency lookup)
- ``fetch_post_trade_reviews_by_date`` (daily review aggregation input)
- ``append_daily_review`` (INSERT ... ON CONFLICT DO NOTHING)
- ``fetch_daily_review`` (idempotency lookup)
- ``fetch_daily_reviews_in_range`` (weekly review aggregation input)

ORM declarations live alongside the repo because the schema is owned by
this engine (per spec §6.4 — the storage_layer_contract.md drift flag has
the storage spec owner mirror the schema in a follow-up alembic migration;
in the meantime callers use the raw SQL bootstrap at
``migrations/0006_create_trade_journal.sql`` for production PG and the
``Base.metadata.create_all`` test path for SQLite-in-memory unit tests).
"""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Mapping
from datetime import date as date_type
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, DateTime, Index, Integer, Numeric, String, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from ..bias_engine.daily import BiasDirection
from ..planning.models import DailyProfile
from ..storage.models._compat import GUID, JSONB_VARIANT
from ..storage.models.base import Base
from .exceptions import ReviewPersistError
from .models import (
    BiasAccuracy,
    BiasAlignmentExPost,
    ChecklistOutcome,
    DailyReviewReport,
    PostTradeReviewReport,
    TradeOutcome,
    WeeklyTrackingDelta,
)

# ---------------------------------------------------------------------------
# ORM
# ---------------------------------------------------------------------------


class PostTradeReviewORM(Base):
    """``post_trade_reviews`` table per spec §6.1."""

    __tablename__ = "post_trade_reviews"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True)
    trade_review_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    position_state_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    trade_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    plan_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    setup_decision_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    candidate_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    risk_decision_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    order_intent_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    symbol: Mapped[str] = mapped_column(String, nullable=False)
    review_date: Mapped[dt.date] = mapped_column(nullable=False)
    reviewed_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    correlation_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)

    outcome: Mapped[str] = mapped_column(String, nullable=False)
    realized_pnl: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    actual_rr: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    planned_rr: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    rr_delta: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    setup_quality_score: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4), nullable=True
    )
    bias_alignment_ex_post: Mapped[str] = mapped_column(String, nullable=False)
    checklist_outcome: Mapped[str] = mapped_column(String, nullable=False)
    checklist_passed_items: Mapped[int] = mapped_column(Integer, nullable=False)
    checklist_failed_items: Mapped[list[str]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
        server_default="[]",
    )
    entry_deviation_ticks: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sl_deviation_ticks: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tp_deviation_ticks: Mapped[int | None] = mapped_column(Integer, nullable=True)
    htf_narrative_match: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    reflection_highlights: Mapped[list[str]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
        server_default="[]",
    )
    reflection_errors: Mapped[list[str]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
        server_default="[]",
    )
    reflection_improvements: Mapped[list[str]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
        server_default="[]",
    )
    lesson_labels: Mapped[list[str]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
        server_default="[]",
    )
    harness_label: Mapped[str | None] = mapped_column(String, nullable=True)
    screenshot_path: Mapped[str | None] = mapped_column(String, nullable=True)
    engine_version: Mapped[str] = mapped_column(String, nullable=False)
    taxonomy_version: Mapped[str] = mapped_column(String, nullable=False)
    llm_provider: Mapped[str | None] = mapped_column(String, nullable=True)
    llm_model_tier: Mapped[str] = mapped_column(
        String, nullable=False, server_default="post_trade_review"
    )
    llm_response_cache_hit: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    warnings: Mapped[list[str]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
        server_default="[]",
    )
    inserted_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        Index(
            "ix_post_trade_reviews_trade_id",
            "trade_id",
            unique=True,
        ),
        Index(
            "ix_post_trade_reviews_trade_review_id",
            "trade_review_id",
            unique=True,
        ),
        Index("ix_post_trade_reviews_position_state_id", "position_state_id"),
        Index("ix_post_trade_reviews_plan_id", "plan_id"),
        Index("ix_post_trade_reviews_setup_decision_id", "setup_decision_id"),
        Index("ix_post_trade_reviews_candidate_id", "candidate_id"),
        Index("ix_post_trade_reviews_order_intent_id", "order_intent_id"),
        Index(
            "ix_post_trade_reviews_symbol_review_date",
            "symbol",
            "review_date",
        ),
        Index("ix_post_trade_reviews_correlation_id", "correlation_id"),
        Index(
            "ix_post_trade_reviews_outcome_review_date",
            "outcome",
            "review_date",
        ),
        Index("ix_post_trade_reviews_review_date", "review_date"),
    )


class DailyReviewORM(Base):
    """``daily_reviews`` table per spec §6.2."""

    __tablename__ = "daily_reviews"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True)
    target_date: Mapped[dt.date] = mapped_column(nullable=False)
    reviewed_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    correlation_id: Mapped[uuid.UUID] = mapped_column(GUID(), nullable=False)
    trade_count: Mapped[int] = mapped_column(Integer, nullable=False)
    win_count: Mapped[int] = mapped_column(Integer, nullable=False)
    loss_count: Mapped[int] = mapped_column(Integer, nullable=False)
    breakeven_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    invalidated_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    cancelled_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    win_rate: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    daily_pnl: Mapped[Decimal] = mapped_column(Numeric(20, 8), nullable=False)
    daily_bias_accuracy: Mapped[str] = mapped_column(String, nullable=False)
    bias_direction_planned: Mapped[str] = mapped_column(String, nullable=False)
    bias_direction_realized: Mapped[str] = mapped_column(String, nullable=False)
    primary_dol_hit: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    dol_targets_achievement: Mapped[dict[str, bool]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=dict,
        server_default="{}",
    )
    matched_daily_profile: Mapped[str | None] = mapped_column(String, nullable=True)
    matched_weekday_behavior: Mapped[str] = mapped_column(
        String, nullable=False, default="", server_default=""
    )
    session_pnl_breakdown: Mapped[dict[str, str]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=dict,
        server_default="{}",
    )
    entry_model_breakdown: Mapped[dict[str, dict[str, str]]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=dict,
        server_default="{}",
    )
    pnl_reconciliation_drift: Mapped[Decimal | None] = mapped_column(
        Numeric(20, 8), nullable=True
    )
    matched_expected_profile: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    repeated_error_scenarios: Mapped[list[str]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
        server_default="[]",
    )
    next_day_focus: Mapped[str] = mapped_column(
        String, nullable=False, default="", server_default=""
    )
    key_observations: Mapped[list[str]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
        server_default="[]",
    )
    aggregated_lesson_labels: Mapped[list[str]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
        server_default="[]",
    )
    weekly_tracking_delta: Mapped[dict[str, Any]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
    )
    engine_version: Mapped[str] = mapped_column(String, nullable=False)
    taxonomy_version: Mapped[str] = mapped_column(String, nullable=False)
    llm_provider: Mapped[str | None] = mapped_column(String, nullable=True)
    llm_model_tier: Mapped[str] = mapped_column(
        String, nullable=False, server_default="daily_review"
    )
    llm_response_cache_hit: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    warnings: Mapped[list[str]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=list,
        server_default="[]",
    )
    inserted_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        Index(
            "ix_daily_reviews_target_date",
            "target_date",
            unique=True,
        ),
        Index("ix_daily_reviews_reviewed_at", "reviewed_at"),
        Index(
            "ix_daily_reviews_bias_accuracy_target_date",
            "daily_bias_accuracy",
            "target_date",
        ),
        Index("ix_daily_reviews_correlation_id", "correlation_id"),
    )


# ---------------------------------------------------------------------------
# Helpers — Pydantic ↔ ORM mapping
# ---------------------------------------------------------------------------


def _ensure_utc_aware(value: datetime) -> datetime:
    """Pin a datetime to UTC-aware. SQLite strips tzinfo on round-trip."""
    if value.tzinfo is None:
        return value.replace(tzinfo=dt.UTC)
    return value


def _decimal_from_db(value: Decimal | float | int | str | None) -> Decimal | None:
    """SQLite stores ``NUMERIC`` as float; coerce to ``Decimal`` for parity."""
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _serialize_session_pnl(
    session_pnl: Mapping[str, Decimal],
) -> dict[str, str]:
    """Persist Decimals as strings to keep precision on JSON round-trip."""
    return {key: str(value) for key, value in session_pnl.items()}


def _deserialize_session_pnl(
    raw: Mapping[str, str | float | int] | None,
) -> dict[str, Decimal]:
    if not raw:
        return {}
    return {key: Decimal(str(value)) for key, value in raw.items()}


def _serialize_entry_breakdown(
    breakdown: Mapping[str, Mapping[str, Decimal]],
) -> dict[str, dict[str, str]]:
    return {
        outer: {inner_key: str(inner_val) for inner_key, inner_val in inner.items()}
        for outer, inner in breakdown.items()
    }


def _deserialize_entry_breakdown(
    raw: Mapping[str, Mapping[str, str | float | int]] | None,
) -> dict[str, dict[str, Decimal]]:
    if not raw:
        return {}
    return {
        outer: {inner_key: Decimal(str(inner_val)) for inner_key, inner_val in inner.items()}
        for outer, inner in raw.items()
    }


def _post_trade_report_to_row(report: PostTradeReviewReport) -> dict[str, Any]:
    return {
        "id": report.id,
        "trade_review_id": report.trade_review_id,
        "position_state_id": report.position_state_id,
        "trade_id": report.trade_id,
        "plan_id": report.plan_id,
        "setup_decision_id": report.setup_decision_id,
        "candidate_id": report.candidate_id,
        "risk_decision_id": report.risk_decision_id,
        "order_intent_id": report.order_intent_id,
        "symbol": report.symbol,
        "review_date": report.review_date,
        "reviewed_at": report.reviewed_at,
        "correlation_id": report.correlation_id,
        "outcome": report.outcome.value,
        "realized_pnl": report.realized_pnl,
        "actual_rr": report.actual_rr,
        "planned_rr": report.planned_rr,
        "rr_delta": report.rr_delta,
        "setup_quality_score": report.setup_quality_score,
        "bias_alignment_ex_post": report.bias_alignment_ex_post.value,
        "checklist_outcome": report.checklist_outcome.value,
        "checklist_passed_items": report.checklist_passed_items,
        "checklist_failed_items": list(report.checklist_failed_items),
        "entry_deviation_ticks": report.entry_deviation_ticks,
        "sl_deviation_ticks": report.sl_deviation_ticks,
        "tp_deviation_ticks": report.tp_deviation_ticks,
        "htf_narrative_match": report.htf_narrative_match,
        "reflection_highlights": list(report.reflection_highlights),
        "reflection_errors": list(report.reflection_errors),
        "reflection_improvements": list(report.reflection_improvements),
        "lesson_labels": list(report.lesson_labels),
        "harness_label": report.harness_label,
        "screenshot_path": report.screenshot_path,
        "engine_version": report.engine_version,
        "taxonomy_version": report.taxonomy_version,
        "llm_provider": report.llm_provider,
        "llm_model_tier": report.llm_model_tier,
        "llm_response_cache_hit": report.llm_response_cache_hit,
        "warnings": list(report.warnings),
    }


def _post_trade_row_to_report(row: PostTradeReviewORM) -> PostTradeReviewReport:
    return PostTradeReviewReport(
        id=row.id,
        trade_review_id=row.trade_review_id,
        position_state_id=row.position_state_id,
        trade_id=row.trade_id,
        plan_id=row.plan_id,
        setup_decision_id=row.setup_decision_id,
        candidate_id=row.candidate_id,
        risk_decision_id=row.risk_decision_id,
        order_intent_id=row.order_intent_id,
        symbol=row.symbol,
        review_date=row.review_date,
        reviewed_at=_ensure_utc_aware(row.reviewed_at),
        correlation_id=row.correlation_id,
        outcome=TradeOutcome(row.outcome),
        realized_pnl=Decimal(str(row.realized_pnl)),
        actual_rr=_decimal_from_db(row.actual_rr),
        planned_rr=_decimal_from_db(row.planned_rr),
        rr_delta=_decimal_from_db(row.rr_delta),
        setup_quality_score=_decimal_from_db(row.setup_quality_score),
        bias_alignment_ex_post=BiasAlignmentExPost(row.bias_alignment_ex_post),
        checklist_outcome=ChecklistOutcome(row.checklist_outcome),
        checklist_passed_items=row.checklist_passed_items,
        checklist_failed_items=list(row.checklist_failed_items or []),
        entry_deviation_ticks=row.entry_deviation_ticks,
        sl_deviation_ticks=row.sl_deviation_ticks,
        tp_deviation_ticks=row.tp_deviation_ticks,
        htf_narrative_match=row.htf_narrative_match,
        reflection_highlights=list(row.reflection_highlights or []),
        reflection_errors=list(row.reflection_errors or []),
        reflection_improvements=list(row.reflection_improvements or []),
        lesson_labels=list(row.lesson_labels or []),
        harness_label=row.harness_label,
        screenshot_path=row.screenshot_path,
        engine_version=row.engine_version,
        taxonomy_version=row.taxonomy_version,
        llm_provider=row.llm_provider,
        llm_model_tier=row.llm_model_tier,
        llm_response_cache_hit=bool(row.llm_response_cache_hit),
        warnings=list(row.warnings or []),
    )


def _weekly_delta_to_jsonable(delta: WeeklyTrackingDelta) -> dict[str, Any]:
    return {
        "date": delta.date.isoformat(),
        "weekday": delta.weekday,
        "daily_pnl": str(delta.daily_pnl),
        "trade_count": delta.trade_count,
        "win_count": delta.win_count,
        "bias_correct": delta.bias_correct,
        "primary_dol_hit": delta.primary_dol_hit,
        "matched_daily_profile": (
            delta.matched_daily_profile.value
            if delta.matched_daily_profile is not None
            else None
        ),
        "top_lesson_label": delta.top_lesson_label,
    }


def _weekly_delta_from_jsonable(payload: Mapping[str, Any]) -> WeeklyTrackingDelta:
    raw_profile = payload.get("matched_daily_profile")
    profile = DailyProfile(raw_profile) if raw_profile is not None else None
    return WeeklyTrackingDelta(
        date=date_type.fromisoformat(str(payload["date"])),
        weekday=int(payload["weekday"]),
        daily_pnl=Decimal(str(payload["daily_pnl"])),
        trade_count=int(payload["trade_count"]),
        win_count=int(payload["win_count"]),
        bias_correct=payload.get("bias_correct"),
        primary_dol_hit=payload.get("primary_dol_hit"),
        matched_daily_profile=profile,
        top_lesson_label=payload.get("top_lesson_label"),
    )


def _daily_report_to_row(report: DailyReviewReport) -> dict[str, Any]:
    return {
        "id": report.id,
        "target_date": report.target_date,
        "reviewed_at": report.reviewed_at,
        "correlation_id": report.correlation_id,
        "trade_count": report.trade_count,
        "win_count": report.win_count,
        "loss_count": report.loss_count,
        "breakeven_count": report.breakeven_count,
        "invalidated_count": report.invalidated_count,
        "cancelled_count": report.cancelled_count,
        "win_rate": report.win_rate,
        "daily_pnl": report.daily_pnl,
        "daily_bias_accuracy": report.daily_bias_accuracy.value,
        "bias_direction_planned": report.bias_direction_planned.value,
        "bias_direction_realized": report.bias_direction_realized.value,
        "primary_dol_hit": report.primary_dol_hit,
        "dol_targets_achievement": dict(report.dol_targets_achievement),
        "matched_daily_profile": (
            report.matched_daily_profile.value
            if report.matched_daily_profile is not None
            else None
        ),
        "matched_weekday_behavior": report.matched_weekday_behavior,
        "session_pnl_breakdown": _serialize_session_pnl(report.session_pnl_breakdown),
        "entry_model_breakdown": _serialize_entry_breakdown(report.entry_model_breakdown),
        "pnl_reconciliation_drift": report.pnl_reconciliation_drift,
        "matched_expected_profile": report.matched_expected_profile,
        "repeated_error_scenarios": list(report.repeated_error_scenarios),
        "next_day_focus": report.next_day_focus,
        "key_observations": list(report.key_observations),
        "aggregated_lesson_labels": list(report.aggregated_lesson_labels),
        "weekly_tracking_delta": _weekly_delta_to_jsonable(
            report.weekly_tracking_delta
        ),
        "engine_version": report.engine_version,
        "taxonomy_version": report.taxonomy_version,
        "llm_provider": report.llm_provider,
        "llm_model_tier": report.llm_model_tier,
        "llm_response_cache_hit": report.llm_response_cache_hit,
        "warnings": list(report.warnings),
    }


def _daily_row_to_report(row: DailyReviewORM) -> DailyReviewReport:
    matched_profile_raw = row.matched_daily_profile
    return DailyReviewReport(
        id=row.id,
        target_date=row.target_date,
        reviewed_at=_ensure_utc_aware(row.reviewed_at),
        correlation_id=row.correlation_id,
        trade_count=row.trade_count,
        win_count=row.win_count,
        loss_count=row.loss_count,
        breakeven_count=row.breakeven_count,
        invalidated_count=row.invalidated_count,
        cancelled_count=row.cancelled_count,
        win_rate=_decimal_from_db(row.win_rate),
        daily_pnl=Decimal(str(row.daily_pnl)),
        daily_bias_accuracy=BiasAccuracy(row.daily_bias_accuracy),
        bias_direction_planned=BiasDirection(row.bias_direction_planned),
        bias_direction_realized=BiasDirection(row.bias_direction_realized),
        primary_dol_hit=row.primary_dol_hit,
        dol_targets_achievement=dict(row.dol_targets_achievement or {}),
        matched_daily_profile=(
            DailyProfile(matched_profile_raw)
            if matched_profile_raw is not None
            else None
        ),
        matched_weekday_behavior=row.matched_weekday_behavior or "",
        session_pnl_breakdown=_deserialize_session_pnl(row.session_pnl_breakdown),
        entry_model_breakdown=_deserialize_entry_breakdown(row.entry_model_breakdown),
        pnl_reconciliation_drift=_decimal_from_db(row.pnl_reconciliation_drift),
        matched_expected_profile=row.matched_expected_profile,
        repeated_error_scenarios=list(row.repeated_error_scenarios or []),
        next_day_focus=row.next_day_focus or "",
        key_observations=list(row.key_observations or []),
        aggregated_lesson_labels=list(row.aggregated_lesson_labels or []),
        weekly_tracking_delta=_weekly_delta_from_jsonable(row.weekly_tracking_delta),
        engine_version=row.engine_version,
        taxonomy_version=row.taxonomy_version,
        llm_provider=row.llm_provider,
        llm_model_tier=row.llm_model_tier,
        llm_response_cache_hit=bool(row.llm_response_cache_hit),
        warnings=list(row.warnings or []),
    )


# ---------------------------------------------------------------------------
# Repo
# ---------------------------------------------------------------------------


class TradeJournalRepo:
    """Async PG repo for the Review Engine v1 outputs.

    Construction:
        ``TradeJournalRepo(session)`` — caller owns the session lifecycle
        and commit boundary (per ``PositionLifecycleRepo`` pattern).

    All append methods are idempotent at the DB layer via
    ``INSERT ... ON CONFLICT DO NOTHING`` so a re-run with the same
    ``trade_id`` / ``target_date`` is a silent no-op.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def append_post_trade_review(
        self, report: PostTradeReviewReport
    ) -> bool:
        """Insert one ``PostTradeReviewReport``.

        Returns ``True`` when the row was inserted, ``False`` when an
        existing row with the same ``trade_id`` already covered it
        (idempotent skip path per spec §1.1.7).
        """
        row = _post_trade_report_to_row(report)
        try:
            return await self._insert_idempotent(
                table=PostTradeReviewORM.__table__,
                row=row,
                conflict_columns=("trade_id",),
            )
        except SQLAlchemyError as exc:
            raise ReviewPersistError(
                f"failed to insert post_trade_reviews row trade_id={report.trade_id}"
            ) from exc

    async def fetch_post_trade_review(
        self, trade_id: UUID
    ) -> PostTradeReviewReport | None:
        stmt = select(PostTradeReviewORM).where(
            PostTradeReviewORM.trade_id == trade_id
        )
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()
        if row is None:
            return None
        return _post_trade_row_to_report(row)

    async def fetch_post_trade_reviews_by_date(
        self, review_date: date_type
    ) -> list[PostTradeReviewReport]:
        stmt = (
            select(PostTradeReviewORM)
            .where(PostTradeReviewORM.review_date == review_date)
            .order_by(PostTradeReviewORM.reviewed_at.asc())
        )
        result = await self._session.execute(stmt)
        return [_post_trade_row_to_report(row) for row in result.scalars().all()]

    async def append_daily_review(self, report: DailyReviewReport) -> bool:
        row = _daily_report_to_row(report)
        try:
            return await self._insert_idempotent(
                table=DailyReviewORM.__table__,
                row=row,
                conflict_columns=("target_date",),
            )
        except SQLAlchemyError as exc:
            raise ReviewPersistError(
                f"failed to insert daily_reviews row target_date={report.target_date}"
            ) from exc

    async def fetch_daily_review(
        self, target_date: date_type
    ) -> DailyReviewReport | None:
        stmt = select(DailyReviewORM).where(
            DailyReviewORM.target_date == target_date
        )
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()
        if row is None:
            return None
        return _daily_row_to_report(row)

    async def fetch_daily_reviews_in_range(
        self, start: date_type, end: date_type
    ) -> list[DailyReviewReport]:
        if start > end:
            raise ValueError(
                f"fetch_daily_reviews_in_range requires start <= end; "
                f"got start={start} end={end}"
            )
        stmt = (
            select(DailyReviewORM)
            .where(DailyReviewORM.target_date >= start)
            .where(DailyReviewORM.target_date <= end)
            .order_by(DailyReviewORM.target_date.asc())
        )
        result = await self._session.execute(stmt)
        return [_daily_row_to_report(row) for row in result.scalars().all()]

    async def _insert_idempotent(
        self,
        *,
        table: Any,
        row: Mapping[str, Any],
        conflict_columns: tuple[str, ...],
    ) -> bool:
        """Dialect-aware ``INSERT ... ON CONFLICT DO NOTHING``.

        Both PG and SQLite expose the same shape; importing both lets the
        same repo serve production PG and SQLite-in-memory unit tests
        without conditional schema bootstrap.
        """
        dialect_name = self._session.bind.dialect.name if self._session.bind else None
        stmt: Any
        if dialect_name == "postgresql":
            stmt = pg_insert(table).values(**row).on_conflict_do_nothing(
                index_elements=list(conflict_columns)
            )
        else:
            stmt = sqlite_insert(table).values(**row).on_conflict_do_nothing(
                index_elements=list(conflict_columns)
            )
        result: Any = await self._session.execute(stmt)
        await self._session.flush()
        # rowcount is 0 on conflict-skip, 1 on real insert across both backends.
        return bool(result.rowcount)


__all__ = [
    "DailyReviewORM",
    "PostTradeReviewORM",
    "TradeJournalRepo",
]
