"""Integration test for the bar-pipeline trade-flow chain → ``audit_log``.

Per INN-195 W4-06 audit P1 #1 — when a daemon replays a recorded-live capture
the ``audit_log`` table must accumulate at least one row per stage of the
7-stage trade lineage. This test wires the real :class:`MarketStructureDetectorPool`,
:class:`SetupStateEngine`, :class:`SizingEngine`, :class:`PaperSimBrokerAdapter`
plus a deterministic in-process bias engine and async-sqlite audit repo, then
drives 100 closed bars from the canonical NQ fixture through
:class:`BarPipelineStepHandler` to assert the lineage shape.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from decimal import Decimal
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from ict_trader.adapters.broker.instruments import BrokerInstrumentRegistry
from ict_trader.adapters.broker.paper_sim import PaperSimBrokerAdapter
from ict_trader.bias_engine.daily import (
    BiasDirection,
    DailyBiasInput,
    DailyBiasOutput,
)
from ict_trader.confluence_engine.engine import ConfluenceEngine
from ict_trader.data_pipeline.bar_pipeline_step_handler import (
    BarPipelineStepHandler,
    BarPipelineStepHandlerConfig,
    MarketStructureDetectorPool,
    make_static_account_state_provider,
)
from ict_trader.data_pipeline.jsonl_candle_fetcher import JsonlCandleRangeFetcher
from ict_trader.data_pipeline.recorded_live_source import (
    AsFastAsPossiblePacing,
    RecordedLiveCandleSource,
    RecordedLiveReplayConfig,
)
from ict_trader.entry_engine.ote import OTEEntryDetector
from ict_trader.entry_engine.unicorn import UnicornEntryDetector
from ict_trader.market_structure.detector_stack import M1DetectorStackConfig
from ict_trader.planning.models import DailyProfile
from ict_trader.risk_engine.r1_config import RiskV1Config
from ict_trader.risk_engine.r1_sizing import SizingEngine
from ict_trader.setup_engine.engine import SetupStateEngine
from ict_trader.storage.models.base import Base
from ict_trader.storage.repositories.audit_log import AuditLogRepo
from ict_trader.storage.types import AuditLogEntry

# The canonical replay fixture used by paper-run smoke tests.
_FIXTURE = (
    Path(__file__).resolve().parent.parent
    / "fixtures"
    / "recorded_live"
    / "nq_06_26_full_session.jsonl"
)


class _StubBiasEngine:
    """Deterministic stand-in for :class:`DailyBiasEngine`.

    The integration test does not exercise the LLM provider chain — that's
    covered by the bias engine's own unit tests; here we only need the
    ``audit_log[bias]`` row to fire the same way it would in production.
    """

    def __init__(self) -> None:
        self.calls = 0

    async def run(
        self,
        _input: DailyBiasInput,
        *,
        correlation_id: object | None = None,
    ) -> DailyBiasOutput:
        del correlation_id
        self.calls += 1
        return DailyBiasOutput(
            bias_direction=BiasDirection.BULLISH,
            confidence=0.7,
            narrative_reason="trigger: HTF aligned. quality: replay session.",
            draw_on_liquidity_target=Decimal("18100"),
            pdh_level=Decimal("18050"),
            pdl_level=Decimal("17950"),
            expected_day_type=DailyProfile.T1_TREND_BULLISH_OLHC,
        )


@pytest_asyncio.fixture
async def audit_session_factory() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, expire_on_commit=False, class_=AsyncSession)
    try:
        yield factory
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await engine.dispose()


@pytest.fixture(scope="module")
def fixture_path() -> Iterator[Path]:
    if not _FIXTURE.exists():
        pytest.skip(f"replay fixture not present: {_FIXTURE}")
    yield _FIXTURE


@pytest.mark.asyncio
async def test_replay_chain_writes_setup_confluence_bias_audit_rows(
    audit_session_factory: async_sessionmaker[AsyncSession],
    fixture_path: Path,
) -> None:
    """Drive 100 fixture bars through the full chain and assert lineage rows."""

    fetcher = JsonlCandleRangeFetcher(fixture_path)
    summary = fetcher.summary()

    replay_config = RecordedLiveReplayConfig(
        source_id=summary.source_id,
        symbol=summary.symbol,
        timeframe=summary.timeframe,
        start_ts=summary.longest_contiguous_start,
        end_ts=summary.longest_contiguous_end,
        pacing=AsFastAsPossiblePacing(),
    )
    source = RecordedLiveCandleSource(config=replay_config, candles_repo=fetcher)

    rows_collected: list[AuditLogEntry] = []

    async def audit_writer(entry: AuditLogEntry) -> None:
        rows_collected.append(entry)
        async with audit_session_factory() as session, session.begin():
            repo = AuditLogRepo(session)
            await repo.append(entry)

    broker = PaperSimBrokerAdapter(BrokerInstrumentRegistry.default_micro_futures())
    risk_config = RiskV1Config()
    detector_pool = MarketStructureDetectorPool(
        detector_config=M1DetectorStackConfig(require_contiguous_timestamps=False),
    )
    bias_engine = _StubBiasEngine()
    handler = BarPipelineStepHandler(
        symbol=summary.symbol,
        detector_pool=detector_pool,
        unicorn_detector=UnicornEntryDetector(),
        ote_detector=OTEEntryDetector(),
        confluence_engine=ConfluenceEngine(),
        bias_engine=bias_engine,  # type: ignore[arg-type]
        setup_state_engine=SetupStateEngine(),
        sizing_engine=SizingEngine(risk_config),
        broker=broker,
        time_engine=None,
        audit_writer=audit_writer,
        account_state_provider=make_static_account_state_provider(broker=broker),
        risk_config=risk_config,
        config=BarPipelineStepHandlerConfig(min_bars_for_detection=30),
    )

    bars_consumed = 0
    async for step in source.iter_closed_bar_steps():
        await handler(step)
        bars_consumed += 1
        if bars_consumed >= 100:
            break

    assert bars_consumed == 100

    # Every stage required by the issue acceptance must have at least one row.
    stage_counts = _stage_counts(rows_collected)
    assert stage_counts.get("detector", 0) >= 1, stage_counts
    assert stage_counts.get("setup", 0) >= 1, stage_counts
    assert stage_counts.get("confluence", 0) >= 1, stage_counts
    assert stage_counts.get("bias", 0) >= 1, stage_counts

    # Audit lineage must persist into PG-shape AuditLogORM via AsyncSession.
    async with audit_session_factory() as session:
        repo = AuditLogRepo(session)
        bias_rows = await repo.fetch_by_stage(
            "bias",
            since=rows_collected[0].recorded_at,
            limit=200,
        )
    assert bias_rows, "bias rows must round-trip via AuditLogRepo"
    assert bias_rows[0].outcome in {"success", "warning", "cache_hit"}

    # Bias engine called exactly once per NY date observed in the slice.
    # INN-197: ``recorded_at`` is wall-clock now (so PM's recency SQL works
    # during historical replay), so the NY date count comes from the bar's
    # ``trading_date`` we stamp into every bias-row's context.
    ny_dates = {
        bar.context["trading_date"]
        for bar in rows_collected
        if bar.stage == "bias" and bar.outcome != "cache_hit"
    }
    assert bias_engine.calls == len(ny_dates), (bias_engine.calls, ny_dates)


def _stage_counts(rows: list[AuditLogEntry]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.stage] = counts.get(row.stage, 0) + 1
    return counts
