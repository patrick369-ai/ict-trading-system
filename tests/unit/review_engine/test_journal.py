"""Unit tests for ``review_engine.journal.TradeJournalRepo`` (SQLite-in-memory).

The repo is exercised against the same ORM declarations production runs
on PG, but with the cross-dialect ``GUID`` / ``JSONB_VARIANT`` shim from
``storage.models._compat`` so the test suite never needs a live PG.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ict_trader.bias_engine.daily import BiasDirection
from ict_trader.review_engine import (
    BiasAccuracy,
    BiasAlignmentExPost,
    ChecklistOutcome,
    DailyReviewORM,
    DailyReviewReport,
    PostTradeReviewORM,
    PostTradeReviewReport,
    TradeJournalRepo,
    TradeOutcome,
    WeeklyTrackingDelta,
)
from ict_trader.storage.models import Base


@pytest_asyncio.fixture
async def session() -> AsyncIterator[AsyncSession]:
    # Touching the ORM names ensures Base.metadata picks them up
    # before create_all even if the test module didn't import them.
    _ = (PostTradeReviewORM, DailyReviewORM)
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    try:
        async with factory() as sess:
            yield sess
    finally:
        await engine.dispose()


def _make_post_trade_report(
    *,
    trade_id_value: object | None = None,
    review_date: date | None = None,
    outcome: TradeOutcome = TradeOutcome.WIN,
    realized_pnl: Decimal = Decimal("80"),
    reviewed_at: datetime | None = None,
) -> PostTradeReviewReport:
    return PostTradeReviewReport(
        trade_review_id=uuid4(),
        position_state_id=uuid4(),
        trade_id=trade_id_value if trade_id_value is not None else uuid4(),  # type: ignore[arg-type]
        plan_id=uuid4(),
        setup_decision_id=uuid4(),
        candidate_id=uuid4(),
        risk_decision_id=uuid4(),
        order_intent_id=uuid4(),
        symbol="NQ",
        review_date=review_date or date(2026, 5, 6),
        reviewed_at=reviewed_at or datetime(2026, 5, 6, 16, 30, tzinfo=UTC),
        correlation_id=uuid4(),
        outcome=outcome,
        realized_pnl=realized_pnl,
        actual_rr=Decimal("2.0") if outcome == TradeOutcome.WIN else None,
        planned_rr=Decimal("2.0") if outcome == TradeOutcome.WIN else None,
        rr_delta=Decimal("0") if outcome == TradeOutcome.WIN else None,
        setup_quality_score=Decimal("0.75") if outcome == TradeOutcome.WIN else None,
        bias_alignment_ex_post=(
            BiasAlignmentExPost.ALIGNED
            if outcome == TradeOutcome.WIN
            else BiasAlignmentExPost.N_A
        ),
        checklist_outcome=(
            ChecklistOutcome.ALL_PASS
            if outcome == TradeOutcome.WIN
            else ChecklistOutcome.NOT_APPLICABLE
        ),
        checklist_passed_items=8 if outcome == TradeOutcome.WIN else 0,
        lesson_labels=["entry_clean_at_plan"] if outcome == TradeOutcome.WIN else [],
        harness_label="ote_62_clean_partial" if outcome == TradeOutcome.WIN else None,
    )


def _make_daily_report(
    *,
    target_date: date,
    daily_pnl: Decimal = Decimal("80"),
    trade_count: int = 1,
    win_count: int = 1,
    loss_count: int = 0,
) -> DailyReviewReport:
    return DailyReviewReport(
        target_date=target_date,
        reviewed_at=datetime(2026, 5, 6, 20, 0, tzinfo=UTC),
        correlation_id=uuid4(),
        trade_count=trade_count,
        win_count=win_count,
        loss_count=loss_count,
        daily_pnl=daily_pnl,
        win_rate=Decimal("1.0") if win_count > 0 and loss_count == 0 else None,
        daily_bias_accuracy=BiasAccuracy.CORRECT,
        bias_direction_planned=BiasDirection.BULLISH,
        bias_direction_realized=BiasDirection.BULLISH,
        primary_dol_hit=True,
        dol_targets_achievement={"primary": True},
        matched_weekday_behavior="wednesday_open_drive",
        session_pnl_breakdown={"ny_am": Decimal("80")},
        entry_model_breakdown={"all_pass": {"count": Decimal("1"), "pnl": Decimal("80")}},
        next_day_focus="明日观察 PDH 上方流动性扫荡",
        key_observations=["NY AM 内 PDL 被扫"],
        aggregated_lesson_labels=["entry_clean_at_plan"],
        weekly_tracking_delta=WeeklyTrackingDelta(
            date=target_date,
            weekday=target_date.weekday(),
            daily_pnl=daily_pnl,
            trade_count=trade_count,
            win_count=win_count,
            bias_correct=True,
            primary_dol_hit=True,
            top_lesson_label="entry_clean_at_plan",
        ),
    )


@pytest.mark.asyncio
async def test_post_trade_round_trip_preserves_all_fields(
    session: AsyncSession,
) -> None:
    repo = TradeJournalRepo(session)
    report = _make_post_trade_report()
    inserted = await repo.append_post_trade_review(report)
    await session.commit()
    assert inserted is True

    fetched = await repo.fetch_post_trade_review(report.trade_id)
    assert fetched is not None
    assert fetched == report


@pytest.mark.asyncio
async def test_post_trade_idempotent_same_trade_id_skips_insert(
    session: AsyncSession,
) -> None:
    repo = TradeJournalRepo(session)
    trade_id = uuid4()
    first = _make_post_trade_report(trade_id_value=trade_id)
    second = _make_post_trade_report(
        trade_id_value=trade_id, realized_pnl=Decimal("999")
    )

    inserted_first = await repo.append_post_trade_review(first)
    await session.commit()
    inserted_second = await repo.append_post_trade_review(second)
    await session.commit()

    assert inserted_first is True
    assert inserted_second is False

    fetched = await repo.fetch_post_trade_review(trade_id)
    assert fetched is not None
    assert fetched.realized_pnl == Decimal("80")  # original payload kept


@pytest.mark.asyncio
async def test_fetch_post_trade_reviews_by_date_orders_chronologically(
    session: AsyncSession,
) -> None:
    repo = TradeJournalRepo(session)
    base = datetime(2026, 5, 6, 13, 0, tzinfo=UTC)
    timestamps = [base, base + timedelta(minutes=15), base + timedelta(minutes=30)]
    # Insert in reverse to confirm DB-side sort.
    for offset_idx in (2, 0, 1):
        await repo.append_post_trade_review(
            _make_post_trade_report(
                review_date=date(2026, 5, 6),
                reviewed_at=timestamps[offset_idx],
            )
        )
    await session.commit()

    fetched = await repo.fetch_post_trade_reviews_by_date(date(2026, 5, 6))
    assert [r.reviewed_at for r in fetched] == timestamps


@pytest.mark.asyncio
async def test_fetch_post_trade_review_missing_returns_none(
    session: AsyncSession,
) -> None:
    repo = TradeJournalRepo(session)
    assert await repo.fetch_post_trade_review(uuid4()) is None


@pytest.mark.asyncio
async def test_daily_review_round_trip_preserves_all_fields(
    session: AsyncSession,
) -> None:
    repo = TradeJournalRepo(session)
    report = _make_daily_report(target_date=date(2026, 5, 6))
    inserted = await repo.append_daily_review(report)
    await session.commit()
    assert inserted is True

    fetched = await repo.fetch_daily_review(date(2026, 5, 6))
    assert fetched is not None
    assert fetched == report


@pytest.mark.asyncio
async def test_daily_review_idempotent_same_date_skips_insert(
    session: AsyncSession,
) -> None:
    repo = TradeJournalRepo(session)
    target = date(2026, 5, 6)
    first = _make_daily_report(target_date=target)
    second = _make_daily_report(target_date=target, daily_pnl=Decimal("-50"))

    assert await repo.append_daily_review(first) is True
    await session.commit()
    assert await repo.append_daily_review(second) is False
    await session.commit()

    fetched = await repo.fetch_daily_review(target)
    assert fetched is not None
    assert fetched.daily_pnl == Decimal("80")  # original kept


@pytest.mark.asyncio
async def test_fetch_daily_reviews_in_range_inclusive(
    session: AsyncSession,
) -> None:
    repo = TradeJournalRepo(session)
    week = [date(2026, 5, 4), date(2026, 5, 5), date(2026, 5, 6)]
    for d in week:
        await repo.append_daily_review(_make_daily_report(target_date=d))
    await session.commit()

    fetched = await repo.fetch_daily_reviews_in_range(week[0], week[-1])
    assert [r.target_date for r in fetched] == week

    middle_only = await repo.fetch_daily_reviews_in_range(week[1], week[1])
    assert [r.target_date for r in middle_only] == [week[1]]


@pytest.mark.asyncio
async def test_fetch_daily_reviews_in_range_rejects_inverted_range(
    session: AsyncSession,
) -> None:
    repo = TradeJournalRepo(session)
    with pytest.raises(ValueError):
        await repo.fetch_daily_reviews_in_range(
            date(2026, 5, 7), date(2026, 5, 6)
        )
