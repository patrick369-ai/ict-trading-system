"""Unit tests for ``ReviewEngine`` — post-trade + daily LLM-backed review."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import cast
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ict_trader.adapters.llm import LLMClient, LLMClientError
from ict_trader.bias_engine.daily import BiasDirection
from ict_trader.market_structure.models import Direction
from ict_trader.review_engine import (
    DailyReviewChain,
    DailyReviewORM,
    PostTradeReviewChain,
    PostTradeReviewORM,
    PostTradeReviewReport,
    ReviewChainProvider,
    ReviewEngine,
    ReviewInputMissingError,
    ReviewInputStateError,
    TradeJournalRepo,
    TradeOutcome,
)
from ict_trader.review_engine.models import (
    BiasAlignmentExPost,
    ChecklistOutcome,
)
from ict_trader.storage.models import Base

from ._fixtures import FakeLLMClient, make_post_trade_chain


class _FakeChainProvider:
    def __init__(
        self,
        *,
        post_trade: dict[UUID, PostTradeReviewChain] | None = None,
        daily: dict[date, DailyReviewChain] | None = None,
    ) -> None:
        self._post_trade = dict(post_trade or {})
        self._daily = dict(daily or {})

    async def fetch_post_trade_chain(
        self, trade_id: UUID
    ) -> PostTradeReviewChain | None:
        return self._post_trade.get(trade_id)

    async def fetch_daily_review_chain(
        self, target_date: date
    ) -> DailyReviewChain | None:
        return self._daily.get(target_date)


@pytest_asyncio.fixture
async def session() -> AsyncIterator[AsyncSession]:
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


def _llm_post_trade_payload() -> str:
    return json.dumps(
        {
            "reflection_highlights": ["entry 严格按计划触发"],
            "reflection_errors": [],
            "reflection_improvements": ["TP1 部分平仓后可考虑略微收窄追停"],
            "lesson_labels": ["entry_clean_at_plan", "tp1_partial_clean"],
            "harness_label": "ote_62_into_ny_am_high_clean_partial_then_runner",
        }
    )


def _llm_daily_payload() -> str:
    return json.dumps(
        {
            "matched_expected_profile": True,
            "repeated_error_scenarios": [],
            "next_day_focus": "明日 NY AM open 关注 PDH 上方流动性扫荡",
            "key_observations": ["NY AM 内 PDL 被扫", "当日符合 T1 趋势日"],
            "aggregated_lesson_labels": ["entry_clean_at_plan"],
        }
    )


def _make_engine(
    *,
    session: AsyncSession,
    chain_provider: ReviewChainProvider,
    llm: FakeLLMClient,
) -> ReviewEngine:
    return ReviewEngine(
        llm_client=cast(LLMClient, llm),
        journal_repo=TradeJournalRepo(session),
        chain_provider=chain_provider,
    )


# ---------------------------------------------------------------------------
# Post-trade review tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_post_trade_review_win_happy_path(session: AsyncSession) -> None:
    chain = make_post_trade_chain(outcome="win")
    trade_id = chain.position_state.id
    provider = _FakeChainProvider(post_trade={trade_id: chain})
    llm = FakeLLMClient(text=_llm_post_trade_payload())
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    report = await engine.run_post_trade_review(trade_id)
    await session.commit()

    assert report.outcome == TradeOutcome.WIN
    assert report.realized_pnl == Decimal("80")
    assert report.actual_rr is not None and report.actual_rr > Decimal("0")
    assert report.lesson_labels == ["entry_clean_at_plan", "tp1_partial_clean"]
    assert report.harness_label is not None
    assert report.warnings == []
    assert report.llm_provider == "anthropic_primary"
    assert report.checklist_outcome == ChecklistOutcome.ALL_PASS

    fetched = await TradeJournalRepo(session).fetch_post_trade_review(trade_id)
    assert fetched == report


@pytest.mark.asyncio
async def test_run_post_trade_review_loss_path(session: AsyncSession) -> None:
    chain = make_post_trade_chain(
        outcome="loss",
        realized_pnl=Decimal("-40"),
    )
    trade_id = chain.position_state.id
    provider = _FakeChainProvider(post_trade={trade_id: chain})
    llm = FakeLLMClient(
        text=json.dumps(
            {
                "reflection_highlights": [],
                "reflection_errors": ["执行后 SL 区间噪声扫损"],
                "reflection_improvements": ["扩大 SL 至 sweet spot 之外"],
                "lesson_labels": ["sl_hit_clean"],
                "harness_label": "ote_62_into_ny_am_high_clean_full_stop",
            }
        )
    )
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    report = await engine.run_post_trade_review(trade_id)

    assert report.outcome == TradeOutcome.LOSS
    assert report.realized_pnl == Decimal("-40")
    assert report.actual_rr is not None and report.actual_rr < Decimal("0")
    assert report.sl_deviation_ticks is not None
    assert report.tp_deviation_ticks is None


@pytest.mark.asyncio
async def test_run_post_trade_review_cancelled_path(session: AsyncSession) -> None:
    chain = make_post_trade_chain(outcome="cancelled")
    trade_id = chain.position_state.id
    provider = _FakeChainProvider(post_trade={trade_id: chain})
    llm = FakeLLMClient()
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    report = await engine.run_post_trade_review(trade_id)

    assert report.outcome == TradeOutcome.CANCELLED
    assert report.realized_pnl == Decimal("0")
    assert report.actual_rr is None
    assert report.bias_alignment_ex_post == BiasAlignmentExPost.N_A
    assert report.checklist_outcome == ChecklistOutcome.NOT_APPLICABLE
    assert report.lesson_labels == []
    # Cancelled trade must not consume an LLM call (spec §1.1.8 fail-soft +
    # atom_minimalism).
    assert llm.calls == []


@pytest.mark.asyncio
async def test_run_post_trade_review_invalidated_path(
    session: AsyncSession,
) -> None:
    chain = make_post_trade_chain(outcome="invalidated")
    trade_id = chain.position_state.id
    provider = _FakeChainProvider(post_trade={trade_id: chain})
    llm = FakeLLMClient()
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    report = await engine.run_post_trade_review(trade_id)
    assert report.outcome == TradeOutcome.INVALIDATED
    assert report.bias_alignment_ex_post == BiasAlignmentExPost.N_A
    assert llm.calls == []


@pytest.mark.asyncio
async def test_run_post_trade_review_llm_chain_exhausted_fail_soft(
    session: AsyncSession,
) -> None:
    chain = make_post_trade_chain(outcome="win")
    trade_id = chain.position_state.id
    provider = _FakeChainProvider(post_trade={trade_id: chain})
    llm = FakeLLMClient(raise_exc=LLMClientError("all providers down"))
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    report = await engine.run_post_trade_review(trade_id)

    assert report.outcome == TradeOutcome.WIN
    assert report.reflection_highlights == []
    assert report.lesson_labels == []
    assert report.harness_label is None
    assert report.llm_provider is None
    assert any("llm_chain_exhausted" in w for w in report.warnings)


@pytest.mark.asyncio
async def test_run_post_trade_review_parse_error_fail_soft(
    session: AsyncSession,
) -> None:
    chain = make_post_trade_chain(outcome="win")
    trade_id = chain.position_state.id
    provider = _FakeChainProvider(post_trade={trade_id: chain})
    llm = FakeLLMClient(text="this is not JSON at all, no braces here")
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    report = await engine.run_post_trade_review(trade_id)
    assert report.outcome == TradeOutcome.WIN
    assert report.reflection_highlights == []
    # llm_provider is the same fake provider name; warnings carry the parse error
    assert any("parse_error" in w for w in report.warnings)


@pytest.mark.asyncio
async def test_run_post_trade_review_llm_with_invalid_lesson_label_fails_soft(
    session: AsyncSession,
) -> None:
    chain = make_post_trade_chain(outcome="win")
    trade_id = chain.position_state.id
    provider = _FakeChainProvider(post_trade={trade_id: chain})
    # Hallucinated label outside the taxonomy must trigger Pydantic
    # validation inside ``PostTradeLLMReflection`` and fall back to the
    # empty-reflection path.
    llm = FakeLLMClient(
        text=json.dumps(
            {
                "reflection_highlights": ["clean"],
                "reflection_errors": [],
                "reflection_improvements": [],
                "lesson_labels": ["this_label_is_not_in_taxonomy"],
                "harness_label": "x",
            }
        )
    )
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    report = await engine.run_post_trade_review(trade_id)
    assert report.lesson_labels == []
    assert any("parse_error" in w for w in report.warnings)


@pytest.mark.asyncio
async def test_run_post_trade_review_chain_missing_raises(
    session: AsyncSession,
) -> None:
    provider = _FakeChainProvider()
    llm = FakeLLMClient()
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)
    with pytest.raises(ReviewInputMissingError):
        await engine.run_post_trade_review(uuid4())


@pytest.mark.asyncio
async def test_run_post_trade_review_open_position_raises_state_error(
    session: AsyncSession,
) -> None:
    chain = make_post_trade_chain(outcome="win", set_invalidated=True)
    trade_id = chain.position_state.id
    provider = _FakeChainProvider(post_trade={trade_id: chain})
    llm = FakeLLMClient(text=_llm_post_trade_payload())
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)
    with pytest.raises(ReviewInputStateError):
        await engine.run_post_trade_review(trade_id)


@pytest.mark.asyncio
async def test_run_post_trade_review_idempotency_returns_existing(
    session: AsyncSession,
) -> None:
    chain = make_post_trade_chain(outcome="win")
    trade_id = chain.position_state.id
    provider = _FakeChainProvider(post_trade={trade_id: chain})
    llm = FakeLLMClient(
        responses=[
            type("R", (), {})()  # placeholder, see below
        ]
    )
    # Easier: use real responses for both turns; second turn must not be
    # consumed because of the fetch short-circuit.
    llm = FakeLLMClient(text=_llm_post_trade_payload())
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    first = await engine.run_post_trade_review(trade_id)
    await session.commit()
    second = await engine.run_post_trade_review(trade_id)

    assert first.id == second.id  # same row replayed
    assert len(llm.calls) == 1


@pytest.mark.asyncio
async def test_run_post_trade_review_dry_run_does_not_persist(
    session: AsyncSession,
) -> None:
    chain = make_post_trade_chain(outcome="win")
    trade_id = chain.position_state.id
    provider = _FakeChainProvider(post_trade={trade_id: chain})
    llm = FakeLLMClient(text=_llm_post_trade_payload())
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    await engine.run_post_trade_review(trade_id, dry_run=True)
    fetched = await TradeJournalRepo(session).fetch_post_trade_review(trade_id)
    assert fetched is None


@pytest.mark.asyncio
async def test_run_post_trade_review_short_trade_actual_rr_sign(
    session: AsyncSession,
) -> None:
    chain = make_post_trade_chain(
        outcome="win",
        direction=Direction.BEARISH,
        narrative_bias=Direction.BEARISH,
        realized_pnl=Decimal("80"),
    )
    trade_id = chain.position_state.id
    provider = _FakeChainProvider(post_trade={trade_id: chain})
    llm = FakeLLMClient(text=_llm_post_trade_payload())
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    report = await engine.run_post_trade_review(trade_id)
    assert report.outcome == TradeOutcome.WIN
    # Short win must still surface a positive actual_rr (sign-correctness).
    assert report.actual_rr is not None and report.actual_rr > Decimal("0")
    assert report.planned_rr is not None and report.planned_rr > Decimal("0")


@pytest.mark.asyncio
async def test_run_post_trade_review_correlation_id_passthrough(
    session: AsyncSession,
) -> None:
    chain = make_post_trade_chain(outcome="win")
    trade_id = chain.position_state.id
    provider = _FakeChainProvider(post_trade={trade_id: chain})
    llm = FakeLLMClient(text=_llm_post_trade_payload())
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    fixed_correlation = uuid4()
    report = await engine.run_post_trade_review(
        trade_id, correlation_id=fixed_correlation
    )
    assert report.correlation_id == fixed_correlation


@pytest.mark.asyncio
async def test_run_post_trade_review_llm_payload_uses_post_trade_tier(
    session: AsyncSession,
) -> None:
    chain = make_post_trade_chain(outcome="win")
    trade_id = chain.position_state.id
    provider = _FakeChainProvider(post_trade={trade_id: chain})
    llm = FakeLLMClient(text=_llm_post_trade_payload())
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    await engine.run_post_trade_review(trade_id)
    assert llm.calls[0]["model_tier"] == "post_trade_review"


# ---------------------------------------------------------------------------
# Daily review tests
# ---------------------------------------------------------------------------


def _build_daily_chain(
    *,
    target: date,
    reports: list[PostTradeReviewReport] | None = None,
    realized_state: Decimal | None = None,
    bias_realized: BiasDirection = BiasDirection.BULLISH,
    matched_profile: object = None,
) -> DailyReviewChain:
    return DailyReviewChain(
        target_date=target,
        daily_bias_direction=BiasDirection.BULLISH,
        daily_bias_narrative="bullish narrative",
        realized_bias_direction=bias_realized,
        primary_dol_hit=True,
        dol_targets_achievement={"primary": True},
        matched_daily_profile=matched_profile,  # type: ignore[arg-type]
        matched_weekday_behavior="wednesday_open_drive",
        session_pnl_breakdown={"ny_am": Decimal("60"), "ny_pm": Decimal("20")},
        daily_pnl_state_realized=realized_state,
        post_trade_reviews=list(reports or []),
    )


def _seeded_post_trade_report(
    *,
    outcome: TradeOutcome = TradeOutcome.WIN,
    realized_pnl: Decimal = Decimal("80"),
    lesson_labels: list[str] | None = None,
) -> PostTradeReviewReport:
    if outcome == TradeOutcome.WIN:
        actual_rr: Decimal | None = Decimal("2.0")
        planned_rr: Decimal | None = Decimal("2.0")
        rr_delta: Decimal | None = Decimal("0")
        quality: Decimal | None = Decimal("0.8")
        bias_alignment = BiasAlignmentExPost.ALIGNED
        checklist = ChecklistOutcome.ALL_PASS
        passed_items = 8
    elif outcome == TradeOutcome.LOSS:
        actual_rr = Decimal("-1.0")
        planned_rr = Decimal("2.0")
        rr_delta = Decimal("-3.0")
        quality = Decimal("0.4")
        bias_alignment = BiasAlignmentExPost.PARTIALLY_ALIGNED
        checklist = ChecklistOutcome.PARTIAL
        passed_items = 6
    elif outcome == TradeOutcome.BREAKEVEN:
        actual_rr = Decimal("0")
        planned_rr = Decimal("2.0")
        rr_delta = Decimal("-2.0")
        quality = Decimal("0.5")
        bias_alignment = BiasAlignmentExPost.PARTIALLY_ALIGNED
        checklist = ChecklistOutcome.PARTIAL
        passed_items = 5
    else:  # cancelled / invalidated
        actual_rr = None
        planned_rr = None
        rr_delta = None
        quality = None
        bias_alignment = BiasAlignmentExPost.N_A
        checklist = ChecklistOutcome.NOT_APPLICABLE
        passed_items = 0

    return PostTradeReviewReport(
        trade_review_id=uuid4(),
        position_state_id=uuid4(),
        trade_id=uuid4(),
        plan_id=uuid4(),
        setup_decision_id=uuid4(),
        candidate_id=uuid4(),
        risk_decision_id=uuid4(),
        order_intent_id=uuid4(),
        symbol="NQ",
        review_date=date(2026, 5, 6),
        reviewed_at=datetime(2026, 5, 6, 16, 30, tzinfo=UTC),
        correlation_id=uuid4(),
        outcome=outcome,
        realized_pnl=realized_pnl,
        actual_rr=actual_rr,
        planned_rr=planned_rr,
        rr_delta=rr_delta,
        setup_quality_score=quality,
        bias_alignment_ex_post=bias_alignment,
        checklist_outcome=checklist,
        checklist_passed_items=passed_items,
        lesson_labels=lesson_labels or [],
    )


@pytest.mark.asyncio
async def test_run_daily_review_zero_trades_no_llm_call(
    session: AsyncSession,
) -> None:
    target = date(2026, 5, 6)
    provider = _FakeChainProvider(daily={target: _build_daily_chain(target=target)})
    llm = FakeLLMClient()
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    report = await engine.run_daily_review(target)
    assert report.trade_count == 0
    assert report.daily_pnl == Decimal("0")
    assert llm.calls == []  # 0-trade day skips the LLM


@pytest.mark.asyncio
async def test_run_daily_review_mixed_trades_aggregates_correctly(
    session: AsyncSession,
) -> None:
    target = date(2026, 5, 6)
    reports = [
        _seeded_post_trade_report(
            outcome=TradeOutcome.WIN,
            realized_pnl=Decimal("80"),
            lesson_labels=["entry_clean_at_plan", "tp1_partial_clean"],
        ),
        _seeded_post_trade_report(
            outcome=TradeOutcome.LOSS,
            realized_pnl=Decimal("-40"),
            lesson_labels=["sl_hit_clean", "entry_clean_at_plan"],
        ),
        _seeded_post_trade_report(
            outcome=TradeOutcome.CANCELLED, realized_pnl=Decimal("0")
        ),
    ]
    chain = _build_daily_chain(
        target=target, reports=reports, realized_state=Decimal("40")
    )
    provider = _FakeChainProvider(daily={target: chain})
    llm = FakeLLMClient(text=_llm_daily_payload())
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    report = await engine.run_daily_review(target)
    assert report.trade_count == 3
    assert report.win_count == 1
    assert report.loss_count == 1
    assert report.cancelled_count == 1
    assert report.daily_pnl == Decimal("40")
    assert report.win_rate == Decimal("0.5")
    # Top frequency labels surfaced from per-trade lessons
    assert "entry_clean_at_plan" in report.aggregated_lesson_labels


@pytest.mark.asyncio
async def test_run_daily_review_pnl_drift_warning(session: AsyncSession) -> None:
    target = date(2026, 5, 6)
    reports = [
        _seeded_post_trade_report(
            outcome=TradeOutcome.WIN, realized_pnl=Decimal("80")
        )
    ]
    chain = _build_daily_chain(
        target=target,
        reports=reports,
        realized_state=Decimal("70"),  # mismatch
    )
    provider = _FakeChainProvider(daily={target: chain})
    llm = FakeLLMClient(text=_llm_daily_payload())
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    report = await engine.run_daily_review(target)
    assert report.pnl_reconciliation_drift == Decimal("10")
    assert any("pnl_drift" in w for w in report.warnings)


@pytest.mark.asyncio
async def test_run_daily_review_llm_chain_exhausted_fail_soft(
    session: AsyncSession,
) -> None:
    target = date(2026, 5, 6)
    reports = [
        _seeded_post_trade_report(
            outcome=TradeOutcome.WIN, realized_pnl=Decimal("80")
        )
    ]
    chain = _build_daily_chain(target=target, reports=reports)
    provider = _FakeChainProvider(daily={target: chain})
    llm = FakeLLMClient(raise_exc=LLMClientError("chain down"))
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    report = await engine.run_daily_review(target)
    assert report.next_day_focus == ""
    assert any("llm_chain_exhausted" in w for w in report.warnings)


@pytest.mark.asyncio
async def test_run_daily_review_idempotent_skip(session: AsyncSession) -> None:
    target = date(2026, 5, 6)
    chain = _build_daily_chain(target=target)
    provider = _FakeChainProvider(daily={target: chain})
    llm = FakeLLMClient(text=_llm_daily_payload())
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    first = await engine.run_daily_review(target)
    await session.commit()
    second = await engine.run_daily_review(target)
    assert first.id == second.id


@pytest.mark.asyncio
async def test_run_daily_review_chain_missing_raises(
    session: AsyncSession,
) -> None:
    provider = _FakeChainProvider()
    llm = FakeLLMClient()
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)
    with pytest.raises(ReviewInputMissingError):
        await engine.run_daily_review(date(2026, 5, 6))


@pytest.mark.asyncio
async def test_run_daily_review_dry_run_does_not_persist(
    session: AsyncSession,
) -> None:
    target = date(2026, 5, 6)
    chain = _build_daily_chain(target=target)
    provider = _FakeChainProvider(daily={target: chain})
    llm = FakeLLMClient(text=_llm_daily_payload())
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    await engine.run_daily_review(target, dry_run=True)
    assert await TradeJournalRepo(session).fetch_daily_review(target) is None


@pytest.mark.asyncio
async def test_run_daily_review_uses_daily_review_tier(
    session: AsyncSession,
) -> None:
    target = date(2026, 5, 6)
    reports = [
        _seeded_post_trade_report(
            outcome=TradeOutcome.WIN, realized_pnl=Decimal("80")
        )
    ]
    chain = _build_daily_chain(target=target, reports=reports)
    provider = _FakeChainProvider(daily={target: chain})
    llm = FakeLLMClient(text=_llm_daily_payload())
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    await engine.run_daily_review(target)
    assert llm.calls[0]["model_tier"] == "daily_review"


@pytest.mark.asyncio
async def test_run_daily_review_strips_json_fenced_response(
    session: AsyncSession,
) -> None:
    target = date(2026, 5, 6)
    reports = [
        _seeded_post_trade_report(
            outcome=TradeOutcome.WIN, realized_pnl=Decimal("80")
        )
    ]
    chain = _build_daily_chain(target=target, reports=reports)
    provider = _FakeChainProvider(daily={target: chain})
    fenced = (
        "Some prose first.\n\n```json\n"
        + _llm_daily_payload()
        + "\n```\nTrailing prose."
    )
    llm = FakeLLMClient(text=fenced)
    engine = _make_engine(session=session, chain_provider=provider, llm=llm)

    report = await engine.run_daily_review(target)
    assert report.next_day_focus.startswith("明日 NY AM")
