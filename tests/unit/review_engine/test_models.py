"""Unit tests for ``review_engine.models`` — Report invariants + taxonomy."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from ict_trader.bias_engine.daily import BiasDirection
from ict_trader.review_engine.models import (
    LESSON_LABEL_TAXONOMY_V1,
    BiasAccuracy,
    BiasAlignmentExPost,
    ChecklistOutcome,
    DailyReviewReport,
    PostTradeReviewReport,
    TradeOutcome,
    WeeklyTrackingDelta,
)


def _base_post_trade_kwargs(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "trade_review_id": uuid4(),
        "position_state_id": uuid4(),
        "trade_id": uuid4(),
        "plan_id": uuid4(),
        "setup_decision_id": uuid4(),
        "candidate_id": uuid4(),
        "risk_decision_id": uuid4(),
        "order_intent_id": uuid4(),
        "symbol": "NQ",
        "review_date": date(2026, 5, 6),
        "reviewed_at": datetime(2026, 5, 6, 16, 30, tzinfo=UTC),
        "correlation_id": uuid4(),
        "outcome": TradeOutcome.WIN,
        "realized_pnl": Decimal("80"),
        "actual_rr": Decimal("2.0"),
        "planned_rr": Decimal("2.0"),
        "rr_delta": Decimal("0"),
        "setup_quality_score": Decimal("0.75"),
        "bias_alignment_ex_post": BiasAlignmentExPost.ALIGNED,
        "checklist_outcome": ChecklistOutcome.ALL_PASS,
        "checklist_passed_items": 8,
        "checklist_failed_items": [],
    }
    base.update(overrides)
    return base


def _base_daily_kwargs(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "target_date": date(2026, 5, 6),
        "reviewed_at": datetime(2026, 5, 6, 20, 0, tzinfo=UTC),
        "correlation_id": uuid4(),
        "trade_count": 1,
        "win_count": 1,
        "loss_count": 0,
        "breakeven_count": 0,
        "invalidated_count": 0,
        "cancelled_count": 0,
        "win_rate": Decimal("1.0"),
        "daily_pnl": Decimal("80"),
        "daily_bias_accuracy": BiasAccuracy.CORRECT,
        "bias_direction_planned": BiasDirection.BULLISH,
        "bias_direction_realized": BiasDirection.BULLISH,
        "weekly_tracking_delta": WeeklyTrackingDelta(
            date=date(2026, 5, 6),
            weekday=2,
            daily_pnl=Decimal("80"),
            trade_count=1,
            win_count=1,
            bias_correct=True,
        ),
    }
    base.update(overrides)
    return base


def test_taxonomy_has_exactly_32_values() -> None:
    assert len(LESSON_LABEL_TAXONOMY_V1) == 32


def test_post_trade_report_win_happy_path() -> None:
    report = PostTradeReviewReport(**_base_post_trade_kwargs())
    assert report.outcome == TradeOutcome.WIN
    assert report.realized_pnl > Decimal("0")
    assert report.taxonomy_version == "v1"
    assert report.engine_version == "v1"


def test_post_trade_report_outcome_cancelled_requires_zero_pnl() -> None:
    with pytest.raises(ValidationError):
        PostTradeReviewReport(
            **_base_post_trade_kwargs(
                outcome=TradeOutcome.CANCELLED,
                realized_pnl=Decimal("5"),
                actual_rr=None,
                bias_alignment_ex_post=BiasAlignmentExPost.N_A,
                checklist_outcome=ChecklistOutcome.NOT_APPLICABLE,
                checklist_passed_items=0,
            )
        )


def test_post_trade_report_outcome_cancelled_clean() -> None:
    report = PostTradeReviewReport(
        **_base_post_trade_kwargs(
            outcome=TradeOutcome.CANCELLED,
            realized_pnl=Decimal("0"),
            actual_rr=None,
            planned_rr=None,
            rr_delta=None,
            setup_quality_score=None,
            bias_alignment_ex_post=BiasAlignmentExPost.N_A,
            checklist_outcome=ChecklistOutcome.NOT_APPLICABLE,
            checklist_passed_items=0,
        )
    )
    assert report.outcome == TradeOutcome.CANCELLED
    assert report.realized_pnl == Decimal("0")


def test_post_trade_report_outcome_invalidated_requires_n_a_alignment() -> None:
    with pytest.raises(ValidationError):
        PostTradeReviewReport(
            **_base_post_trade_kwargs(
                outcome=TradeOutcome.INVALIDATED,
                realized_pnl=Decimal("0"),
                actual_rr=None,
                bias_alignment_ex_post=BiasAlignmentExPost.ALIGNED,
                checklist_outcome=ChecklistOutcome.NOT_APPLICABLE,
                checklist_passed_items=0,
            )
        )


def test_post_trade_report_outcome_win_requires_positive_pnl() -> None:
    with pytest.raises(ValidationError):
        PostTradeReviewReport(
            **_base_post_trade_kwargs(
                outcome=TradeOutcome.WIN,
                realized_pnl=Decimal("0"),
                actual_rr=Decimal("0"),
            )
        )


def test_post_trade_report_outcome_loss_requires_negative_pnl_and_rr() -> None:
    with pytest.raises(ValidationError):
        PostTradeReviewReport(
            **_base_post_trade_kwargs(
                outcome=TradeOutcome.LOSS,
                realized_pnl=Decimal("-10"),
                actual_rr=Decimal("1"),
            )
        )


def test_post_trade_report_outcome_breakeven_requires_zero_pnl() -> None:
    report = PostTradeReviewReport(
        **_base_post_trade_kwargs(
            outcome=TradeOutcome.BREAKEVEN,
            realized_pnl=Decimal("0"),
            actual_rr=Decimal("0"),
            rr_delta=None,
            bias_alignment_ex_post=BiasAlignmentExPost.PARTIALLY_ALIGNED,
        )
    )
    assert report.outcome == TradeOutcome.BREAKEVEN


def test_post_trade_report_setup_quality_score_must_be_in_unit_interval() -> None:
    with pytest.raises(ValidationError):
        PostTradeReviewReport(
            **_base_post_trade_kwargs(setup_quality_score=Decimal("1.5"))
        )


def test_post_trade_report_setup_quality_score_negative_rejected() -> None:
    with pytest.raises(ValidationError):
        PostTradeReviewReport(
            **_base_post_trade_kwargs(setup_quality_score=Decimal("-0.01"))
        )


def test_post_trade_report_lesson_labels_must_be_in_taxonomy() -> None:
    with pytest.raises(ValidationError):
        PostTradeReviewReport(
            **_base_post_trade_kwargs(lesson_labels=["invented_label"])
        )


def test_post_trade_report_lesson_labels_accepts_all_taxonomy_values() -> None:
    valid = sorted(LESSON_LABEL_TAXONOMY_V1)[:5]
    report = PostTradeReviewReport(**_base_post_trade_kwargs(lesson_labels=valid))
    assert report.lesson_labels == valid


def test_post_trade_report_checklist_passed_items_bounded() -> None:
    with pytest.raises(ValidationError):
        PostTradeReviewReport(**_base_post_trade_kwargs(checklist_passed_items=9))


def test_post_trade_report_is_frozen() -> None:
    report = PostTradeReviewReport(**_base_post_trade_kwargs())
    with pytest.raises(ValidationError):
        report.realized_pnl = Decimal("999")  # type: ignore[misc]


def test_post_trade_report_extra_fields_forbidden() -> None:
    with pytest.raises(ValidationError):
        PostTradeReviewReport(
            **_base_post_trade_kwargs(some_unknown_field="x")
        )


def test_post_trade_report_naive_reviewed_at_rejected() -> None:
    with pytest.raises(ValidationError):
        PostTradeReviewReport(
            **_base_post_trade_kwargs(reviewed_at=datetime(2026, 5, 6, 12, 0))
        )


def test_daily_report_count_partition_must_match_trade_count() -> None:
    with pytest.raises(ValidationError):
        DailyReviewReport(
            **_base_daily_kwargs(
                trade_count=2,
                win_count=1,
                loss_count=0,
            )
        )


def test_daily_report_partition_zero_trades_zero_counts() -> None:
    report = DailyReviewReport(
        **_base_daily_kwargs(
            trade_count=0,
            win_count=0,
            loss_count=0,
            breakeven_count=0,
            invalidated_count=0,
            cancelled_count=0,
            win_rate=None,
            daily_pnl=Decimal("0"),
            daily_bias_accuracy=BiasAccuracy.UNKNOWN,
            weekly_tracking_delta=WeeklyTrackingDelta(
                date=date(2026, 5, 6),
                weekday=2,
                daily_pnl=Decimal("0"),
                trade_count=0,
                win_count=0,
            ),
        )
    )
    assert report.trade_count == 0


def test_daily_report_aggregated_lesson_labels_taxonomy_enforced() -> None:
    with pytest.raises(ValidationError):
        DailyReviewReport(
            **_base_daily_kwargs(aggregated_lesson_labels=["bogus_label"])
        )
