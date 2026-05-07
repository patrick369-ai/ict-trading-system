"""INN-196 daemon-mode-equivalent integration smoke (sqlite-backed).

Wires the same components the daemon factory builds (BarPipelineStepHandler
with real DailyBiasEngine, real LLMClient with a stubbed DeepSeek response
returning the exact PM-observed payload, real audit_writer + llm_call_log
writer pointed at sqlite via async-engine) and drives 100 fixture bars
through the chain.  Asserts:

- ``llm_call_log`` accumulates ≥ 1 row (Bug 2 — PM SQL ① must pass)
- ``audit_log`` accumulates ≥ 2 trade-flow stage rows excluding scheduler
  (Bug 3 — PM SQL ② must show ``detection`` + ``bias`` etc.)
- The bias engine parses ``expected_day_type='UNKNOWN'`` payload without
  falling back to NEUTRAL (Bug 1)
- ``RuntimeConfig``-side helpers don't trip on the missing webhook env var
  (Bug 4) — covered by the unit tests; here we just guard against import
  regressions.

Runs offline — no real DeepSeek call, no PostgreSQL.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from ict_trader.adapters.broker.instruments import BrokerInstrumentRegistry
from ict_trader.adapters.broker.paper_sim import PaperSimBrokerAdapter
from ict_trader.adapters.llm import LLMClient, LLMResponse
from ict_trader.adapters.llm.client import _DEEPSEEK_MODEL_MAP, _ProviderEntry
from ict_trader.bias_engine.daily import BiasDirection, DailyBiasEngine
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
from ict_trader.storage.models import Base
from ict_trader.storage.repositories.audit_log import AuditLogRepo
from ict_trader.storage.repositories.llm_call_log import LLMCallLogRepo
from ict_trader.storage.types import AuditLogEntry, LLMCallLogEntry
from tests.unit.adapters.llm.test_client_m2 import _make_config


_FIXTURE = (
    Path(__file__).resolve().parent.parent
    / "fixtures"
    / "recorded_live"
    / "nq_06_26_full_session.jsonl"
)


# Exact payload that crashed the PM 60s smoke (see issue body) — the LLM
# replied with ``UNKNOWN`` rather than ``unknown`` and broke bias parsing.
_DEEPSEEK_PAYLOAD = json.dumps(
    {
        "bias_direction": "BULLISH",
        "confidence": 0.6,
        "narrative_reason": (
            "TRIGGER: NY-AM swept PDL, draw shifts to internal range. "
            "QUALITY: weekly bullish; capped at 0.6 due to no DXY confirmation."
        ),
        "draw_on_liquidity_target": "18100.00",
        "pdh_level": "18050.00",
        "pdl_level": "17950.00",
        "expected_day_type": "UNKNOWN",  # the regression payload
        "warnings": [],
    }
)


def _stub_deepseek_provider(captured_calls: list[dict[str, object]]) -> _ProviderEntry:
    async def _call(
        *,
        system: str,
        user: str,
        model: str,
        timeout_seconds: int,
        prompt_cache: bool,
    ) -> LLMResponse:
        captured_calls.append({"model": model, "user": user})
        return LLMResponse(
            text=_DEEPSEEK_PAYLOAD,
            model=model,
            provider="deepseek",
            input_tokens=1_000,
            output_tokens=2_000,
            message_id="chatcmpl-INN196-smoke",
        )

    return _ProviderEntry(
        name="deepseek",
        call=_call,
        api_key="present",
        default_model=_DEEPSEEK_MODEL_MAP["sonnet"],
        tier_model_map=dict(_DEEPSEEK_MODEL_MAP),
    )


@pytest_asyncio.fixture
async def session_factory() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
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
async def test_inn196_daemon_smoke_writes_llm_and_audit_rows(
    session_factory: async_sessionmaker[AsyncSession],
    fixture_path: Path,
) -> None:
    """Daemon-equivalent: 100-bar replay must populate llm_call_log + audit_log
    even when DeepSeek emits the legacy ``UNKNOWN`` day-type label.
    """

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

    audit_rows_in_memory: list[AuditLogEntry] = []
    llm_call_rows_in_memory: list[LLMCallLogEntry] = []

    async def audit_writer(entry: AuditLogEntry) -> None:
        audit_rows_in_memory.append(entry)
        async with session_factory() as session, session.begin():
            repo = AuditLogRepo(session)
            await repo.append(entry)

    async def llm_log_writer(entry: LLMCallLogEntry) -> None:
        llm_call_rows_in_memory.append(entry)
        async with session_factory() as session, session.begin():
            repo = LLMCallLogRepo(session)
            await repo.append(entry)

    captured_llm_calls: list[dict[str, object]] = []
    llm_client = LLMClient(
        config=_make_config(),
        providers=[_stub_deepseek_provider(captured_llm_calls)],
        call_log_writer=llm_log_writer,
    )
    bias_engine = DailyBiasEngine(llm_client=llm_client)

    broker = PaperSimBrokerAdapter(BrokerInstrumentRegistry.default_micro_futures())
    risk_config = RiskV1Config()
    handler = BarPipelineStepHandler(
        symbol=summary.symbol,
        detector_pool=MarketStructureDetectorPool(
            detector_config=M1DetectorStackConfig(require_contiguous_timestamps=False),
        ),
        unicorn_detector=UnicornEntryDetector(),
        ote_detector=OTEEntryDetector(),
        confluence_engine=ConfluenceEngine(),
        bias_engine=bias_engine,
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

    # PM verify ① — llm_call_log ≥ 1 (Bug 2)
    assert llm_call_rows_in_memory, "llm_call_log must receive at least one row"
    assert llm_call_rows_in_memory[0].provider == "deepseek"
    assert llm_call_rows_in_memory[0].message_id == "chatcmpl-INN196-smoke"
    assert llm_call_rows_in_memory[0].input_tokens == 1_000
    base_ts = datetime(2026, 1, 1, tzinfo=UTC)
    async with session_factory() as session:
        repo = LLMCallLogRepo(session)
        rows = await repo.fetch_by_provider("deepseek", since=base_ts)
    assert rows, "llm_call_log must round-trip via the repo"

    # PM verify ② — audit_log non-scheduler stages ≥ 2 (Bug 3)
    stages = {r.stage for r in audit_rows_in_memory if r.stage != "scheduler"}
    assert "detection" in stages, stages  # entry-point row, INN-196 Bug 3
    assert "bias" in stages, stages  # bias chain alive
    # Detection-entered rows fire on every bar.
    detection_entered = [
        r for r in audit_rows_in_memory
        if r.stage == "detection" and r.outcome == "entered"
    ]
    assert len(detection_entered) == bars_consumed

    # Bug 1 — DailyBiasEngine parsed UNKNOWN day-type without NEUTRAL fallback.
    bias_rows = [
        r for r in audit_rows_in_memory if r.stage == "bias" and r.outcome != "cache_hit"
    ]
    assert bias_rows, "bias engine must have produced at least one fresh-LLM row"
    first_bias = bias_rows[0]
    assert first_bias.outcome == "success"
    assert first_bias.context["bias_direction"] == BiasDirection.BULLISH.value
    assert first_bias.context["expected_day_type"] == DailyProfile.UNKNOWN.value

    # INN-197 deeper-fix — every llm_call_log row must carry the
    # ``correlation_id`` of the bar pipeline call that triggered it so PM's
    # ``llm_call_log JOIN audit_log USING (correlation_id)`` query returns
    # ≥ 1 row (proving the LLM call was bar-driven, not cron-driven).
    assert all(row.correlation_id is not None for row in llm_call_rows_in_memory), (
        "every bar-driven llm_call_log row must carry the correlation_id "
        "the BarPipelineStepHandler threaded through"
    )
    bar_correlation_ids = {
        r.correlation_id for r in audit_rows_in_memory if r.correlation_id is not None
    }
    llm_correlation_ids = {row.correlation_id for row in llm_call_rows_in_memory}
    assert llm_correlation_ids.issubset(bar_correlation_ids), (
        "every llm correlation_id must match a bar-pipeline audit row "
        "correlation_id (PM JOIN must return ≥ 1 row)"
    )
