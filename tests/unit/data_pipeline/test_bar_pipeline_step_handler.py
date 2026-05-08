"""Unit tests for :mod:`ict_trader.data_pipeline.bar_pipeline_step_handler`.

Per INN-195 / wave-5 trade-flow EXEC: the bar-pipeline step handler is the
real consumer that drives detector → setup → confluence → bias →
state-machine → risk → order → fill and writes one ``audit_log`` row per
stage. These tests exercise the handler with fakes for every external
dependency (LLM, broker, storage) so the chain wiring + audit lineage
contract are pinned independently of upstream component bugs.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from ict_trader.adapters.broker.instruments import BrokerInstrumentRegistry
from ict_trader.adapters.broker.paper_sim import PaperSimBrokerAdapter
from ict_trader.bias_engine.daily import (
    BiasDirection,
    DailyBiasInput,
    DailyBiasOutput,
)
from ict_trader.core import SetupModel
from ict_trader.data_pipeline.bar_pipeline_step_handler import (
    BarPipelineStepHandler,
    BarPipelineStepHandlerConfig,
    MarketStructureDetectorPool,
    _dynamic_size_to_risk_decision,
    _setup_to_trade_candidate,
    make_static_account_state_provider,
)
from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.data_pipeline.source.closed_bar import ClosedBarSourceStep
from ict_trader.entry_engine.models import (
    Setup,
    SetupQualityFlags,
)
from ict_trader.market_structure.models import Direction
from ict_trader.planning.models import DailyProfile
from ict_trader.risk_engine.r1_config import RiskV1Config
from ict_trader.risk_engine.r1_sizing import (
    DynamicSize,
    DynamicSizeStatus,
    SizingEngine,
)
from ict_trader.setup_engine.engine import SetupStateEngine
from ict_trader.storage.types import AuditLogEntry

# ---------------------------------------------------------------------------
# Fixtures + helpers
# ---------------------------------------------------------------------------


SYMBOL = "MNQ"


def _candle(
    *,
    minute: int,
    high: Decimal | None = None,
    low: Decimal | None = None,
    close: Decimal | None = None,
    open_: Decimal | None = None,
) -> Candle:
    base = Decimal("18000")
    return Candle(
        symbol=SYMBOL,
        timeframe=Timeframe.M1,
        ts_utc=datetime(2026, 5, 7, 14, 0, tzinfo=UTC) + timedelta(minutes=minute),
        open=open_ or base,
        high=high or (base + Decimal("0.5")),
        low=low or (base - Decimal("0.5")),
        close=close or base,
        volume=Decimal("100"),
        is_closed=True,
    )


def _step(candle: Candle, *, sequence: int = 0) -> ClosedBarSourceStep:
    return ClosedBarSourceStep(
        sequence=sequence,
        candle=candle,
        source_id="recorded:test",
        source_path=Path("/tmp/test.jsonl"),
        dataset_id="test",
        series_id=uuid4(),
        series_source_id="recorded:test:m1",
        data_watermark=candle.ts_utc,
        as_of=candle.ts_utc + timedelta(seconds=60),
    )


def _setup(
    *,
    direction: Direction = Direction.BULLISH,
    entry: Decimal = Decimal("18000"),
    sl: Decimal = Decimal("17990"),
    tp1: Decimal = Decimal("18010"),
    tp2: Decimal = Decimal("18030"),
    formation_minute: int = 0,
) -> Setup:
    return Setup(
        model_name=SetupModel.UNICORN,
        symbol=SYMBOL,
        timeframe=Timeframe.M1,
        direction=direction,
        formation_ts=datetime(2026, 5, 7, 14, 0, tzinfo=UTC)
        + timedelta(minutes=formation_minute),
        entry_price=entry,
        sl_price=sl,
        tp1_price=tp1,
        tp2_price=tp2,
        supporting_atom_refs={"breaker": uuid4(), "fvg": uuid4()},
        quality_flags=SetupQualityFlags(bias_aligned=True),
        explain=["unicorn breaker∩fvg overlap @18000"],
    )


def _bias_output(
    direction: BiasDirection = BiasDirection.BULLISH,
    *,
    confidence: float = 0.75,
) -> DailyBiasOutput:
    return DailyBiasOutput(
        bias_direction=direction,
        confidence=confidence,
        narrative_reason="trigger: HTF aligned. quality: killzone clear.",
        draw_on_liquidity_target=Decimal("18100"),
        pdh_level=Decimal("18050"),
        pdl_level=Decimal("17950"),
        expected_day_type=DailyProfile.T1_TREND_BULLISH_OLHC,
    )


@dataclass
class _FakeAuditWriter:
    rows: list[AuditLogEntry]

    async def __call__(self, entry: AuditLogEntry) -> None:
        self.rows.append(entry)


class _FakeBiasEngine:
    """Deterministic stand-in for :class:`DailyBiasEngine`.

    Records each ``run()`` call so tests can assert the cache fires once per
    NY trading date.  Captures the ``correlation_id`` kwarg the handler now
    threads through (INN-197 deeper-fix) so tests can assert the LLM-side
    correlation lineage.
    """

    def __init__(
        self, *, output_factory: Callable[[], DailyBiasOutput] | None = None
    ) -> None:
        self.calls = 0
        self.correlation_ids: list[UUID | None] = []
        self._output_factory = output_factory or (lambda: _bias_output())

    async def run(
        self,
        _input: DailyBiasInput,
        *,
        correlation_id: UUID | None = None,
    ) -> DailyBiasOutput:
        self.calls += 1
        self.correlation_ids.append(correlation_id)
        return self._output_factory()


class _FakeRaisingBiasEngine:
    """Bias engine that raises so we can assert audit row records the failure."""

    async def run(
        self,
        _input: DailyBiasInput,
        *,
        correlation_id: UUID | None = None,
    ) -> DailyBiasOutput:
        del correlation_id
        raise RuntimeError("llm_chain_exhausted")


class _FakeDetectorPool:
    """Returns a pre-built ``DetectorPoolOutput`` regardless of input.

    Used by tests that want to control which setups + snapshots feed the
    chain without running the full PDA detector tree.
    """

    def __init__(self, output: Any) -> None:
        self._output = output

    def scan(self, bars: list[Candle]) -> Any:
        return self._output


class _FakeUnicornDetector:
    def __init__(self, setups: list[Setup]) -> None:
        self._setups = setups

    def detect(self, _snapshot: Any, _bias: DailyBiasOutput) -> list[Setup]:
        return list(self._setups)


class _FakeOTEDetector:
    def detect(self, _snapshot: Any, _bias: DailyBiasOutput) -> list[Setup]:
        return []


class _FakeConfluenceEngine:
    def __init__(self) -> None:
        self.calls = 0

    def evaluate(
        self,
        *,
        setup: Setup,
        snapshot: Any,
        narrative: Any,
        timing: Any,
        daily_bias: Any,
        computed_at: Any,
    ) -> Any:
        self.calls += 1
        from ict_trader.confluence_engine.config import ConfluenceEngineConfig
        from ict_trader.confluence_engine.models import (
            ConfluenceDimension,
            ConfluenceScore,
            ConfluenceScoreOutcome,
            SetupQualityTier,
        )

        cfg = ConfluenceEngineConfig()
        return ConfluenceScore(
            snapshot_id=uuid4(),
            engine_version=cfg.engine_version,
            total_score=Decimal("0.85"),
            subscores={dim: Decimal("0.85") for dim in ConfluenceDimension},
            weights_used=dict(cfg.weights),
            tier=SetupQualityTier.S,
            tier_size_multiplier=Decimal("1.0"),
            outcome=ConfluenceScoreOutcome.SUCCESS,
            computed_at=datetime.now(UTC),
        )


def _make_handler(
    *,
    audit_rows: list[AuditLogEntry] | None = None,
    setups: list[Setup] | None = None,
    bias_engine: Any | None = None,
    confluence_engine: Any | None = None,
    detector_pool: Any | None = None,
    setup_state_engine: SetupStateEngine | None = None,
    sizing_engine: SizingEngine | None = None,
    broker: PaperSimBrokerAdapter | None = None,
    config: BarPipelineStepHandlerConfig | None = None,
) -> tuple[BarPipelineStepHandler, list[AuditLogEntry]]:
    rows: list[AuditLogEntry] = audit_rows if audit_rows is not None else []
    audit_writer = _FakeAuditWriter(rows=rows)

    pool = detector_pool if detector_pool is not None else _FakeDetectorPool(
        output=_minimal_detector_output(),
    )
    setups_list = setups or []
    real_broker = broker or PaperSimBrokerAdapter(
        BrokerInstrumentRegistry.default_micro_futures(),
    )

    risk_config = RiskV1Config()
    sizing = sizing_engine or SizingEngine(risk_config)
    state_engine = setup_state_engine or SetupStateEngine()

    handler = BarPipelineStepHandler(
        symbol=SYMBOL,
        detector_pool=pool,
        unicorn_detector=_FakeUnicornDetector(setups_list),
        ote_detector=_FakeOTEDetector(),
        confluence_engine=confluence_engine or _FakeConfluenceEngine(),
        bias_engine=bias_engine or _FakeBiasEngine(),
        setup_state_engine=state_engine,
        sizing_engine=sizing,
        broker=real_broker,
        time_engine=None,
        audit_writer=audit_writer,
        account_state_provider=make_static_account_state_provider(broker=real_broker),
        risk_config=risk_config,
        config=config or BarPipelineStepHandlerConfig(min_bars_for_detection=2),
    )
    return handler, rows


def _minimal_detector_output() -> Any:
    """Return a ``DetectorPoolOutput`` that satisfies the chain.

    Crafted so the fake confluence engine ignores the contents — tests that
    drive the chain do not depend on real detector runs.
    """

    from ict_trader.data_pipeline.bar_pipeline_step_handler import DetectorPoolOutput
    from ict_trader.entry_engine.base import AtomSnapshot
    from ict_trader.market_state.models import (
        LiquidityMap,
        MarketStateSnapshot,
        StructureMap,
        TimeframeState,
    )

    snap_ts = datetime(2026, 5, 7, 14, 0, tzinfo=UTC)
    return DetectorPoolOutput(
        atom_snapshot=AtomSnapshot(
            snapshot_ts=snap_ts,
            symbol=SYMBOL,
            timeframe=Timeframe.M1,
        ),
        market_state_snapshot=MarketStateSnapshot(
            symbol=SYMBOL,
            as_of=snap_ts,
            base_timeframe=Timeframe.M1,
            data_watermark=snap_ts,
            structure_map=StructureMap(primary_timeframe=Timeframe.M1),
            liquidity_map=LiquidityMap(),
            timeframe_states={
                Timeframe.M1: TimeframeState(
                    timeframe=Timeframe.M1,
                    last_closed_candle_at=snap_ts,
                ),
            },
        ),
    )


def _stage_counts(rows: list[AuditLogEntry]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.stage] = counts.get(row.stage, 0) + 1
    return counts


# ---------------------------------------------------------------------------
# Tests — start of ≥ 8 unit cases
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_warmup_skips_detection_and_emits_warmup_audit() -> None:
    """Below the warmup threshold the handler emits the entry-point row + a warmup row.

    INN-196 Bug 3: every bar drives one ``stage='detection'`` ``outcome='entered'``
    row before any branching so PG operators have direct evidence the daemon
    invoked the handler.  The warmup row is still emitted so the existing
    lineage survives.
    """

    handler, rows = _make_handler(
        config=BarPipelineStepHandlerConfig(min_bars_for_detection=5),
    )
    await handler(_step(_candle(minute=0)))

    detection_entered = [
        r for r in rows if r.stage == "detection" and r.outcome == "entered"
    ]
    warmup_rows = [
        r for r in rows if r.stage == "detector" and r.outcome == "warming_up"
    ]
    assert len(detection_entered) == 1
    assert len(warmup_rows) == 1
    assert warmup_rows[0].context["bars_buffered"] == 1


@pytest.mark.asyncio
async def test_chain_emits_setup_confluence_bias_when_setup_found() -> None:
    """Single-bar dry-run with one fake setup hits all three required stages."""

    setup = _setup()
    handler, rows = _make_handler(setups=[setup])

    # Two bars to clear the warmup default in `_make_handler`.
    await handler(_step(_candle(minute=0)))
    await handler(_step(_candle(minute=1)))

    counts = _stage_counts(rows)
    assert counts.get("setup", 0) >= 1
    assert counts.get("confluence", 0) >= 1
    assert counts.get("bias", 0) >= 1


@pytest.mark.asyncio
async def test_no_setup_still_emits_setup_and_confluence_skipped_rows() -> None:
    """Quiet bars must still emit the lineage so PG never has zero rows."""

    handler, rows = _make_handler(setups=[])
    await handler(_step(_candle(minute=0)))
    await handler(_step(_candle(minute=1)))

    setup_rows = [r for r in rows if r.stage == "setup"]
    confluence_rows = [r for r in rows if r.stage == "confluence"]
    assert all(row.outcome == "no_match" for row in setup_rows)
    assert all(row.outcome == "skipped_no_setup" for row in confluence_rows)
    assert setup_rows
    assert confluence_rows


@pytest.mark.asyncio
async def test_bias_cache_calls_llm_once_per_ny_date() -> None:
    """Bias engine must run once per NY date even across many bars."""

    bias_engine = _FakeBiasEngine()
    handler, rows = _make_handler(bias_engine=bias_engine)

    for minute in range(5):
        await handler(_step(_candle(minute=minute), sequence=minute))

    assert bias_engine.calls == 1
    bias_rows = [row for row in rows if row.stage == "bias"]
    assert any(row.outcome in {"success", "warning"} for row in bias_rows)
    assert any(row.outcome == "cache_hit" for row in bias_rows)


@pytest.mark.asyncio
async def test_bias_failure_emits_failed_audit_and_short_circuits() -> None:
    """A bias-engine crash must emit a ``failed`` audit and stop the chain."""

    handler, rows = _make_handler(
        bias_engine=_FakeRaisingBiasEngine(),
        setups=[_setup()],
    )

    await handler(_step(_candle(minute=0)))
    await handler(_step(_candle(minute=1)))

    bias_failures = [
        r for r in rows if r.stage == "bias" and r.outcome == "failed"
    ]
    setup_rows = [r for r in rows if r.stage == "setup"]
    assert bias_failures, "bias failure must be audited"
    # When bias fails we never reach setup detection — ensures the chain
    # gates on bias as designed.
    assert setup_rows == []


@pytest.mark.asyncio
async def test_correlation_id_is_per_bar_and_threads_through_stages() -> None:
    """Every audit row from one bar must share one correlation_id.

    INN-197: ``recorded_at`` is now wall-clock now per emission (so PM's
    recency SQL works during replay), so we group by ``context["bar_ts_utc"]``
    — the bar's nominal timestamp the handler injects into every row's
    context — to detect cross-bar correlation drift.
    """

    setup = _setup()
    handler, rows = _make_handler(setups=[setup])
    await handler(_step(_candle(minute=0)))
    await handler(_step(_candle(minute=1)))

    by_bar: dict[str, set[UUID | None]] = {}
    for row in rows:
        bar_ts = row.context.get("bar_ts_utc")
        assert bar_ts is not None, "every audit row must carry bar_ts_utc"
        by_bar.setdefault(bar_ts, set()).add(row.correlation_id)
    assert len(by_bar) == 2, f"expected 2 distinct bars, got {list(by_bar)}"
    for bar_ts, ids in by_bar.items():
        assert len(ids) == 1, f"correlation drift at {bar_ts}: {ids}"


@pytest.mark.asyncio
async def test_handler_skips_bars_for_other_symbols() -> None:
    """Bars belonging to a different instrument must be ignored cleanly.

    INN-196 Bug 3: even on a symbol-mismatch we still emit the
    ``stage='detection'`` envelope (one ``entered`` row, one
    ``symbol_skipped`` row) so PG records that the handler ran for the
    bar — but no detector / setup / bias / confluence rows fire.
    """

    handler, rows = _make_handler()
    other_candle = Candle(
        symbol="ES",
        timeframe=Timeframe.M1,
        ts_utc=datetime(2026, 5, 7, 14, 0, tzinfo=UTC),
        open=Decimal("4500"),
        high=Decimal("4501"),
        low=Decimal("4499"),
        close=Decimal("4500.5"),
        volume=Decimal("100"),
        is_closed=True,
    )
    await handler(_step(other_candle))
    stages = {row.stage for row in rows}
    assert stages == {"detection"}
    outcomes = {(row.stage, row.outcome) for row in rows}
    assert ("detection", "entered") in outcomes
    assert ("detection", "symbol_skipped") in outcomes


@pytest.mark.asyncio
async def test_state_machine_transitions_emit_entry_fill_audit() -> None:
    """When a setup taps + fills inside the bar, entry + fill rows fire."""

    state_engine = SetupStateEngine()
    setup = _setup(entry=Decimal("18000"), sl=Decimal("17990"), tp2=Decimal("18030"))
    bias_engine = _FakeBiasEngine(output_factory=lambda: _bias_output())
    handler, rows = _make_handler(
        setups=[setup],
        setup_state_engine=state_engine,
        bias_engine=bias_engine,
    )

    # Bar 0: warmup primer (also registers setup with state engine).
    await handler(_step(_candle(minute=0)))
    # Bar 1: candle range overlaps entry → TAP_TRIGGERED + INSTANT_FILL.
    tap_candle = _candle(
        minute=1,
        high=Decimal("18001"),
        low=Decimal("17999"),
        close=Decimal("18000"),
    )
    await handler(_step(tap_candle, sequence=1))

    assert any(row.stage == "entry" and row.outcome == "triggered" for row in rows)
    assert any(row.stage == "fill" and row.outcome == "filled" for row in rows)
    assert any(row.stage == "risk" for row in rows)


@pytest.mark.asyncio
async def test_inn196_first_call_emits_detection_entered_row() -> None:
    """INN-196 Bug 3: every bar drives a stage='detection' outcome='entered'
    row before any branching so PG operators can confirm the daemon
    actually invoked the handler.  Required by PM verify SQL.
    """

    handler, rows = _make_handler()
    await handler(_step(_candle(minute=0)))

    detection_entered = [
        r for r in rows if r.stage == "detection" and r.outcome == "entered"
    ]
    assert len(detection_entered) == 1
    ctx = detection_entered[0].context
    assert ctx["symbol"] == SYMBOL
    assert ctx["expected_symbol"] == SYMBOL
    assert ctx["sequence"] == 0


@pytest.mark.asyncio
async def test_inn196_detection_entered_emitted_even_when_broker_feed_fails() -> None:
    """A broker.feed_bar exception must NOT swallow the entry-point row,
    and must itself produce a stage='detection' outcome='broker_feed_failed'
    audit row so the PG trace is observable.
    """

    class _BrokenBroker(PaperSimBrokerAdapter):
        def feed_bar(self, _candle: Candle) -> None:  # type: ignore[override]
            raise RuntimeError("broker simulation failed")

    handler, rows = _make_handler(
        broker=_BrokenBroker(BrokerInstrumentRegistry.default_micro_futures()),
    )
    await handler(_step(_candle(minute=0)))
    await handler(_step(_candle(minute=1)))

    entered = [r for r in rows if r.stage == "detection" and r.outcome == "entered"]
    feed_failed = [
        r for r in rows
        if r.stage == "detection" and r.outcome == "broker_feed_failed"
    ]
    assert len(entered) == 2
    assert len(feed_failed) == 2
    assert all(r.failure_reason for r in feed_failed)


@pytest.mark.asyncio
async def test_detector_pool_failure_emits_failed_audit_and_does_not_crash() -> None:
    """A detector exception must surface as a ``detector`` failure row only."""

    class _RaisingPool:
        def scan(self, _bars: list[Candle]) -> Any:
            raise RuntimeError("boom")

    handler, rows = _make_handler(detector_pool=_RaisingPool())
    await handler(_step(_candle(minute=0)))
    await handler(_step(_candle(minute=1)))

    failed = [r for r in rows if r.stage == "detector" and r.outcome == "failed"]
    assert failed
    assert failed[-1].failure_reason is not None
    # No downstream stages must have run after the detector blew up.
    assert not any(
        r.stage in {"bias", "setup", "confluence"} for r in rows
    )


# ---------------------------------------------------------------------------
# INN-197 deeper-fix coverage — wall-clock recorded_at, info-level invoke
# log, entry-detector exception → setup/failed row.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_inn197_recorded_at_is_wall_clock_now_not_bar_ts() -> None:
    """INN-197: ``recorded_at`` MUST be wall-clock now per emission so PM's
    ``recorded_at >= NOW() - INTERVAL '5 minutes'`` SQL captures bar-driven
    rows during historical replay (the original bug: ``recorded_at`` was the
    candle's historical ts, e.g. 2024-06-26, so 60s smoke verify came back
    empty even though the chain ran).
    """

    handler, rows = _make_handler()
    bar_ts = datetime(2024, 6, 26, 14, 0, tzinfo=UTC)  # historical fixture ts

    candle = Candle(
        symbol=SYMBOL,
        timeframe=Timeframe.M1,
        ts_utc=bar_ts,
        open=Decimal("18000"),
        high=Decimal("18001"),
        low=Decimal("17999"),
        close=Decimal("18000"),
        volume=Decimal("100"),
        is_closed=True,
    )
    before = datetime.now(UTC)
    await handler(_step(candle))
    after = datetime.now(UTC)

    assert rows, "handler must emit at least one row"
    for row in rows:
        # recorded_at is when we wrote the row, NOT the bar ts.
        assert before <= row.recorded_at <= after, (
            f"recorded_at {row.recorded_at} must lie between {before} and "
            f"{after}, NOT track the historical bar ts {bar_ts}"
        )
        assert row.recorded_at != bar_ts
        # Bar's nominal ts must survive in context for replay debugging.
        assert row.context["bar_ts_utc"] == bar_ts.isoformat()


@pytest.mark.asyncio
async def test_inn197_handler_emits_invoked_info_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """INN-197: the handler must emit an info-level
    ``bar_pipeline_step_handler_invoked`` log line on first invocation so the
    daemon log proves the source is being consumed (PM 60s smoke greps for
    this string).  Subsequent invocations are throttled to keep the daemon
    log tail clean.
    """

    import logging as _logging

    handler, _rows = _make_handler()
    with caplog.at_level(
        _logging.INFO, logger="ict_trader.data_pipeline.bar_pipeline_step_handler"
    ):
        await handler(_step(_candle(minute=0), sequence=42))

    invoked = [
        r for r in caplog.records
        if "bar_pipeline_step_handler_invoked" in r.getMessage()
    ]
    assert invoked, "handler must emit info-level invocation log on first bar"
    msg = invoked[0].getMessage()
    assert "sequence=42" in msg
    assert SYMBOL in msg
    assert "invocation_count=1" in msg


@pytest.mark.asyncio
async def test_inn197_handler_invocation_log_is_throttled(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """INN-197: ``bar_pipeline_step_handler_invoked`` is throttled (first +
    every ``_INVOKED_LOG_EVERY``-th call) so AsFastAsPossiblePacing replay
    doesn't push ``paper_run_daemon_ready`` out of the daemon log tail.
    """

    import logging as _logging

    from ict_trader.data_pipeline.bar_pipeline_step_handler import _INVOKED_LOG_EVERY

    handler, _rows = _make_handler()
    total_calls = _INVOKED_LOG_EVERY + 5
    with caplog.at_level(
        _logging.INFO, logger="ict_trader.data_pipeline.bar_pipeline_step_handler"
    ):
        for n in range(total_calls):
            await handler(_step(_candle(minute=n % 60), sequence=n))

    invoked = [
        r for r in caplog.records
        if "bar_pipeline_step_handler_invoked" in r.getMessage()
    ]
    # First call (count=1) plus every Nth call (count=N): so for N=100
    # calls=105, we see invocation_count=1 and invocation_count=100 (2 lines).
    assert len(invoked) == 2, [r.getMessage() for r in invoked]
    counts = sorted(int(r.getMessage().split("invocation_count=")[1]) for r in invoked)
    assert counts == [1, _INVOKED_LOG_EVERY]


@pytest.mark.asyncio
async def test_inn197_entry_detector_exception_emits_setup_failed_row() -> None:
    """INN-197: any stage exception must surface as ``outcome='failed'``
    audit row — silent-swallow is the bug PM reproduced in 60s smoke.
    """

    class _BoomUnicorn:
        def detect(self, _snapshot: Any, _bias: Any) -> list[Setup]:
            raise RuntimeError("unicorn_atom_overlap_failed")

    handler, rows = _make_handler(setups=[])
    handler._unicorn = _BoomUnicorn()  # type: ignore[assignment]

    await handler(_step(_candle(minute=0)))
    await handler(_step(_candle(minute=1)))

    setup_failed = [
        r for r in rows
        if r.stage == "setup"
        and r.outcome == "failed"
        and r.context.get("detector") == "unicorn"
    ]
    assert setup_failed, (
        "unicorn detect() exception must produce a setup/failed audit row "
        "with detector=unicorn"
    )
    assert setup_failed[0].failure_reason
    assert "unicorn_atom_overlap_failed" in setup_failed[0].failure_reason


# ---------------------------------------------------------------------------
# Helpers below — direct unit tests of the small pure helpers
# ---------------------------------------------------------------------------


def test_setup_to_trade_candidate_falls_back_when_tp_missing() -> None:
    setup = _setup(tp1=None, tp2=None)
    candidate = _setup_to_trade_candidate(
        setup=setup,
        candidate_id=uuid4(),
        created_at=datetime.now(UTC),
    )
    # 3R fallback: target = entry + 3 * (entry - sl) = 18000 + 3 * 10 = 18030
    assert candidate.target_prices == [Decimal("18030")]


def test_dynamic_size_to_risk_decision_approves_when_size_positive() -> None:
    sized = DynamicSize(
        candidate_id=uuid4(),
        status=DynamicSizeStatus.OK,
        base_risk_pct=Decimal("1.5"),
        confluence_score_factor=Decimal("0.85"),
        tier_multiplier=Decimal("1.0"),
        governor_scale=Decimal("1.0"),
        cooldown_scale=Decimal("1.0"),
        multi_setup_scale=Decimal("1.0"),
        pre_cap_effective_risk_pct=Decimal("1.275"),
        effective_risk_pct=Decimal("1.275"),
        hard_cap_clipped=False,
        max_loss_amount=Decimal("1275"),
        sl_dollar_per_contract=Decimal("100"),
        raw_size=Decimal("12.75"),
        position_size=Decimal("12"),
        point_value=Decimal("2"),
        governor_decision=_dummy_governor_decision(),
        cooldown_decision=_dummy_cooldown_decision(),
        multi_setup_decision=_dummy_multi_decision(),
        config_version="r1.v1",
        computed_at=datetime.now(UTC),
        notes=(),
    )
    decision = _dynamic_size_to_risk_decision(
        sized=sized,
        candidate_id=sized.candidate_id,
        symbol=SYMBOL,
        decided_at=datetime.now(UTC),
    )
    assert decision.position_size == Decimal("12")
    assert decision.account_risk_pct == Decimal("1.275")


def _dummy_governor_decision() -> Any:
    from ict_trader.risk_engine.daily_loss_governor import (
        GovernorScaleDecision,
        GovernorState,
    )

    return GovernorScaleDecision(
        state=GovernorState.OK,
        scale=Decimal("1.0"),
        threshold_pct=Decimal("3.0"),
        loss_pct_abs=Decimal("0"),
    )


def _dummy_cooldown_decision() -> Any:
    from ict_trader.risk_engine.cooldown import (
        CooldownScaleDecision,
        CooldownState,
    )

    return CooldownScaleDecision(
        state=CooldownState.OK,
        scale=Decimal("1.0"),
        streak=0,
        streak_threshold=3,
    )


def _dummy_multi_decision() -> Any:
    from ict_trader.risk_engine.multi_setup_budget import (
        MultiSetupBudgetDecision,
        MultiSetupBudgetState,
    )

    return MultiSetupBudgetDecision(
        state=MultiSetupBudgetState.OK,
        scale=Decimal("1.0"),
        projected_concurrent_risk_pct=Decimal("1.275"),
        max_concurrent_risk_pct=Decimal("3.0"),
    )


def test_static_account_state_provider_pulls_concurrent_risk_from_broker() -> None:
    broker = PaperSimBrokerAdapter(BrokerInstrumentRegistry.default_micro_futures())
    provider = make_static_account_state_provider(broker=broker)
    state = asyncio.run(provider())
    assert state.account_equity == Decimal("100000")
    # Empty broker → zero current concurrent risk.
    assert state.current_concurrent_risk_amount == Decimal("0")


# ---------------------------------------------------------------------------
# MarketStructureDetectorPool integration test — exercises the real PDA
# detector tree on a hand-crafted candle window so we don't drift away from
# the contract M1DetectorStack honors.
# ---------------------------------------------------------------------------


def test_detector_pool_returns_atom_snapshot_and_market_state_snapshot() -> None:
    pool = MarketStructureDetectorPool()
    bars = _ascending_bar_series(60)
    output = pool.scan(bars)
    assert output.atom_snapshot.symbol == SYMBOL
    assert output.atom_snapshot.timeframe == Timeframe.M1
    assert output.market_state_snapshot.symbol == SYMBOL
    assert output.market_state_snapshot.base_timeframe == Timeframe.M1


def _ascending_bar_series(count: int) -> list[Candle]:
    base = Decimal("18000")
    bars: list[Candle] = []
    start = datetime(2026, 5, 7, 14, 0, tzinfo=UTC)
    for idx in _series_iter(count):
        delta = Decimal(idx) * Decimal("0.25")
        ts = start + timedelta(minutes=idx)
        bars.append(
            Candle(
                symbol=SYMBOL,
                timeframe=Timeframe.M1,
                ts_utc=ts,
                open=base + delta,
                high=base + delta + Decimal("0.5"),
                low=base + delta - Decimal("0.25"),
                close=base + delta + Decimal("0.25"),
                volume=Decimal("100"),
                is_closed=True,
            )
        )
    return bars


def _series_iter(count: int) -> Iterator[int]:
    yield from range(count)


# ---------------------------------------------------------------------------
# INN-200 — 4-tier narrative wiring tests
# ---------------------------------------------------------------------------


from ict_trader.bias_engine.aggregator import NarrativeAggregator  # noqa: E402
from ict_trader.bias_engine.intraday import (  # noqa: E402
    IntradayBiasOutput,
    MatchedDailyProfile,
    WeekdayProfile,
)
from ict_trader.bias_engine.session import (  # noqa: E402
    PriorSessionCharacter,
    SessionBiasOutput,
    SwingSide,
)
from ict_trader.bias_engine.weekly import (  # noqa: E402
    WeeklyBiasOutput,
    WeeklyPricePosition,
    WeeklyProfileID,
)
from ict_trader.market_structure.models import Direction as _Direction  # noqa: E402
from ict_trader.planning.models import MarketNarrative  # noqa: E402


class _FakeWeeklyEngine:
    def __init__(self, output: WeeklyBiasOutput | None = None) -> None:
        self.calls = 0
        self._output = output

    async def run(self, _input):  # type: ignore[no-untyped-def]
        self.calls += 1
        if self._output is not None:
            return self._output
        return WeeklyBiasOutput(
            generated_at=_input.current_ts,
            bias_direction=BiasDirection.BULLISH,
            confidence=0.7,
            narrative_reason="weekly trigger: HTF bullish.",
            ipda_20d_range_high=Decimal("18100"),
            ipda_20d_range_low=Decimal("17900"),
            current_price_position=WeeklyPricePosition.PREMIUM,
            primary_dol=Decimal("18100"),
            matched_weekly_profile=WeeklyProfileID.IV_WEDNESDAY_HIGH,
        )


class _FakeSessionEngine:
    def __init__(self, output: SessionBiasOutput | None = None) -> None:
        self.calls = 0
        self._output = output

    async def run(self, _input):  # type: ignore[no-untyped-def]
        self.calls += 1
        if self._output is not None:
            return self._output
        return SessionBiasOutput(
            generated_at=_input.current_ts,
            bias_direction=BiasDirection.BULLISH,
            confidence=0.65,
            narrative_reason="session trigger: London expansion.",
            session=_input.session_to_analyze,
            session_dol=Decimal("18100"),
            prior_session_character=PriorSessionCharacter.ACCUMULATION,
            swing_quality_smooth_side=SwingSide.LOW,
            swing_quality_jagged_side=SwingSide.HIGH,
            expansion_expectation="Higher highs expected.",
        )


class _FakeIntradayEngine:
    def __init__(self, output: IntradayBiasOutput | None = None) -> None:
        self.calls = 0
        self._output = output

    async def run(self, _input):  # type: ignore[no-untyped-def]
        self.calls += 1
        if self._output is not None:
            return self._output
        return IntradayBiasOutput(
            generated_at=_input.current_ts,
            bias_direction=BiasDirection.BULLISH,
            confidence=0.6,
            narrative_reason="intraday trigger: NY continuation.",
            matched_daily_profile=MatchedDailyProfile.LONDON_REV_NY_CONT,
            profile_confidence=0.7,
            weekday_profile=WeekdayProfile.MON_RESET,
            weekly_profile_alignment=True,
            expected_ny_am_behavior="Trend up.",
            expected_ny_pm_behavior="Continue trend.",
            recommended_entry_models=["UNICORN", "OTE"],
            unified_invalidation="Above premium violates trend.",
        )


def _make_handler_with_4_tiers(
    *,
    audit_rows: list[AuditLogEntry] | None = None,
    setups: list[Setup] | None = None,
    daily_engine: Any | None = None,
    weekly_engine: _FakeWeeklyEngine | None = None,
    session_engine: _FakeSessionEngine | None = None,
    intraday_engine: _FakeIntradayEngine | None = None,
    aggregator: NarrativeAggregator | None = None,
    config: BarPipelineStepHandlerConfig | None = None,
    detector_pool: Any | None = None,
) -> tuple[BarPipelineStepHandler, list[AuditLogEntry], dict[str, Any]]:
    rows: list[AuditLogEntry] = audit_rows if audit_rows is not None else []
    audit_writer = _FakeAuditWriter(rows=rows)
    pool = detector_pool if detector_pool is not None else _FakeDetectorPool(
        output=_minimal_detector_output(),
    )
    setups_list = setups or []
    real_broker = PaperSimBrokerAdapter(
        BrokerInstrumentRegistry.default_micro_futures(),
    )
    risk_config = RiskV1Config()
    sizing = SizingEngine(risk_config)
    state_engine = SetupStateEngine()

    daily = daily_engine or _FakeBiasEngine()
    weekly = weekly_engine or _FakeWeeklyEngine()
    session = session_engine or _FakeSessionEngine()
    intraday = intraday_engine or _FakeIntradayEngine()
    agg = aggregator or NarrativeAggregator()

    handler = BarPipelineStepHandler(
        symbol=SYMBOL,
        detector_pool=pool,
        unicorn_detector=_FakeUnicornDetector(setups_list),
        ote_detector=_FakeOTEDetector(),
        confluence_engine=_FakeConfluenceEngine(),
        bias_engine=daily,
        setup_state_engine=state_engine,
        sizing_engine=sizing,
        broker=real_broker,
        time_engine=None,
        audit_writer=audit_writer,
        account_state_provider=make_static_account_state_provider(broker=real_broker),
        risk_config=risk_config,
        config=config or BarPipelineStepHandlerConfig(min_bars_for_detection=2),
        weekly_bias_engine=weekly,  # type: ignore[arg-type]
        session_bias_engine=session,  # type: ignore[arg-type]
        intraday_bias_engine=intraday,  # type: ignore[arg-type]
        narrative_aggregator=agg,
    )
    return handler, rows, {
        "daily": daily,
        "weekly": weekly,
        "session": session,
        "intraday": intraday,
    }


class _AlwaysAcceptingAggregator:
    """Test stub for :class:`NarrativeAggregator` that always returns a
    BULLISH narrative regardless of which engines are present.

    The real aggregator's required-engine fail-closed table would
    reject default test bars (Thu 10:00 ET → intraday required,
    intraday short-circuits → aggregator returns None).  Tests that
    care about the wiring + cache + audit-row contract use this stub;
    tests that care about the aggregator's own logic live in
    ``tests/unit/bias/test_narrative_aggregator.py``.
    """

    def aggregate(
        self,
        *,
        daily_bias,  # type: ignore[no-untyped-def]
        weekly_bias,
        session_bias,
        intraday_bias,
        current_ts,
        snapshot_id,
        instrument="NQ",
    ):
        return MarketNarrative(
            snapshot_id=snapshot_id,
            generated_at=current_ts,
            directional_bias=_Direction.BULLISH,
            confidence=0.7,
            reasoning="test stub aggregator",
            aggregator_warnings=[],
            engine_versions={"daily": "v0"},
            aggregator_version="v0.test",
        )


@pytest.mark.asyncio
async def test_four_tier_chain_invokes_all_engines_and_emits_narrative_audit() -> None:
    """4-tier chain wired → daily + weekly + session + narrative audit rows fire.

    Asserts the INN-200 acceptance: with all 4 engines + aggregator
    wired, the handler invokes each tier (subject to its own input
    pre-conditions), emits per-tier ``stage='bias'`` audit rows, and
    closes with one ``subject_kind='market_narrative'`` row carrying
    the aggregated directional bias.

    Uses :class:`_AlwaysAcceptingAggregator` so the test isolates the
    handler-side wiring from the real aggregator's required-engine
    table (covered separately in ``test_narrative_aggregator.py``).
    """
    handler, rows, engines = _make_handler_with_4_tiers(
        aggregator=_AlwaysAcceptingAggregator(),  # type: ignore[arg-type]
    )
    await handler(_step(_candle(minute=0)))
    await handler(_step(_candle(minute=1)))

    bias_rows = [r for r in rows if r.stage == "bias"]
    tiers_seen = {r.context.get("tier") for r in bias_rows}
    assert "daily" in tiers_seen
    assert "weekly" in tiers_seen
    assert "session" in tiers_seen
    # narrative audit row uses subject_kind='market_narrative'
    narrative_rows = [
        r for r in rows
        if r.subject_kind == "market_narrative"
        and r.outcome == "aggregated"
    ]
    assert narrative_rows, "expected at least 1 aggregated narrative row"
    # Each tier engine ran at least once across the 2 bars (cache hits
    # short-circuit subsequent invocations within the same key).
    assert engines["daily"].calls >= 1
    assert engines["weekly"].calls >= 1
    assert engines["session"].calls >= 1


@pytest.mark.asyncio
async def test_narrative_harmonizes_direction_into_daily_envelope() -> None:
    """Detector receives a daily-bias envelope whose ``bias_direction``
    matches the narrative's ``directional_bias``."""
    bullish_daily = DailyBiasOutput(
        bias_direction=BiasDirection.NEUTRAL,  # daily NEUTRAL …
        confidence=0.3,
        narrative_reason="daily fail-safe.",
    )
    handler, _rows, _ = _make_handler_with_4_tiers(
        daily_engine=_FakeBiasEngine(output_factory=lambda: bullish_daily),
        # … but weekly + session + intraday all BULLISH so the
        # aggregator's intraday>session>daily>weekly priority lands BULLISH.
        aggregator=_AlwaysAcceptingAggregator(),  # type: ignore[arg-type]
    )

    setups_received: list[BiasDirection] = []

    class _CapturingDetector:
        def detect(self, _snapshot, bias):  # type: ignore[no-untyped-def]
            setups_received.append(bias.bias_direction)
            return []

    handler._unicorn = _CapturingDetector()  # type: ignore[assignment]

    await handler(_step(_candle(minute=0)))
    await handler(_step(_candle(minute=1)))

    # At least one detector invocation saw the harmonized direction
    assert setups_received, "detector must have been invoked"
    assert BiasDirection.BULLISH in setups_received, (
        f"expected harmonized BULLISH, saw {setups_received}"
    )


@pytest.mark.asyncio
async def test_4_tier_caches_short_circuit_within_window() -> None:
    """Within one (NY date / ISO week / session) window each tier
    engine is hit at most once; subsequent bars get cache_hit rows."""
    handler, rows, engines = _make_handler_with_4_tiers(
        aggregator=_AlwaysAcceptingAggregator(),  # type: ignore[arg-type]
    )
    for minute in range(4):
        await handler(_step(_candle(minute=minute), sequence=minute))

    # Daily / weekly / session engines all called once total (NY date,
    # ISO week, and session cache windows are all stable across the 4
    # adjacent M1 bars).
    assert engines["daily"].calls == 1
    assert engines["weekly"].calls == 1
    assert engines["session"].calls == 1

    cache_hit_rows = [r for r in rows if r.outcome == "cache_hit"]
    assert any(
        r.subject_kind == "daily_bias_cache" for r in cache_hit_rows
    ), "expected daily cache_hit"
    assert any(
        r.subject_kind == "weekly_bias_cache" for r in cache_hit_rows
    ), "expected weekly cache_hit"
    assert any(
        r.subject_kind == "session_bias_cache" for r in cache_hit_rows
    ), "expected session cache_hit"


@pytest.mark.asyncio
async def test_legacy_daily_only_path_when_4_tier_not_wired() -> None:
    """When weekly/session/intraday engines are missing, the chain
    falls back to single-tier daily-only mode (existing test surface)."""
    daily = _FakeBiasEngine()
    handler, rows = _make_handler(bias_engine=daily)
    # Note: _make_handler doesn't pass any of the 4-tier engines.
    await handler(_step(_candle(minute=0)))
    await handler(_step(_candle(minute=1)))

    # Daily fired; no weekly / session / narrative rows in legacy mode.
    bias_rows = [r for r in rows if r.stage == "bias"]
    weekly_rows = [
        r for r in bias_rows if r.context.get("tier") == "weekly"
    ]
    narrative_rows = [
        r for r in rows if r.subject_kind == "market_narrative"
    ]
    # Daily entry is unchanged (no "tier" key on legacy daily row in older
    # baseline, but new code adds tier="daily" to the success row); the
    # weekly + narrative rows must remain absent in legacy mode.
    assert daily.calls == 1
    assert weekly_rows == []
    assert narrative_rows == []


def test_harmonize_daily_with_narrative_overwrites_direction_only() -> None:
    """Unit test the harmonizer keeps daily-tier-specific anchors intact."""
    daily = DailyBiasOutput(
        bias_direction=BiasDirection.NEUTRAL,
        confidence=0.2,
        narrative_reason="daily fail-safe to NEUTRAL.",
        draw_on_liquidity_target=Decimal("18100"),
        pdh_level=Decimal("18050"),
        pdl_level=Decimal("17950"),
        expected_day_type=DailyProfile.T1_TREND_BULLISH_OLHC,
        warnings=["llm_chain_short_circuit"],
    )
    narrative = MarketNarrative(
        snapshot_id=uuid4(),
        generated_at=datetime(2026, 5, 7, 14, 0, tzinfo=UTC),
        directional_bias=_Direction.BULLISH,
        confidence=0.72,
        reasoning="weekly+session+intraday all BULLISH",
        aggregator_warnings=["weekly_disagrees:bearish"],
        engine_versions={"daily": "v0", "weekly": "v0.1"},
    )
    from ict_trader.data_pipeline.bar_pipeline_step_handler import (
        _harmonize_daily_with_narrative,
    )
    out = _harmonize_daily_with_narrative(daily=daily, narrative=narrative)
    assert out.bias_direction == BiasDirection.BULLISH
    assert out.confidence == 0.72
    # Anchor fields preserved
    assert out.draw_on_liquidity_target == Decimal("18100")
    assert out.pdh_level == Decimal("18050")
    assert out.pdl_level == Decimal("17950")
    assert out.expected_day_type == DailyProfile.T1_TREND_BULLISH_OLHC
    # Warning carries narrative annotation
    assert any("narrative_harmonized" in w for w in out.warnings)


@pytest.mark.asyncio
async def test_intraday_skip_input_unavailable_emits_audit_row() -> None:
    """Intraday tier short-circuits gracefully when London window is not
    yet in the buffer — emits ``skipped_input_unavailable`` row."""
    handler, rows, _ = _make_handler_with_4_tiers(
        aggregator=_AlwaysAcceptingAggregator(),  # type: ignore[arg-type]
    )
    # Default _candle starts at 2026-05-07 14:00 UTC (10:00 ET = NY_AM).
    # No bars from London window, so intraday must skip.
    await handler(_step(_candle(minute=0)))
    await handler(_step(_candle(minute=1)))

    skip_rows = [
        r for r in rows
        if r.subject_kind == "intraday_bias_input"
        and r.outcome == "skipped_input_unavailable"
    ]
    assert skip_rows, "expected intraday skip audit when London not in buffer"
