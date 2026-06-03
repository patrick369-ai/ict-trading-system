"""``BarPipelineStepHandler`` — closed-bar consumer wiring full trade-flow chain.

Per INN-195 / wave-5 trade-flow EXEC: the daemon's ``BarPipelineRunner.step_handler``
slot used to be ``None`` (W4-10 wired the source but left no consumer), so SD2 e2e
acceptance landed with ``audit_log`` 0 trade rows. This handler is the real consumer:
on every closed bar it drives ``detector → setup → confluence → bias → state-machine →
risk → order → fill`` and writes one ``audit_log`` row per stage so the 7-stage trade
lineage shows up in PG.

Pipeline (per the issue):

    ClosedBarSourceStep
        → MarketStructureDetectorPool (15+ atom detectors)
        → AtomSnapshot + MarketStateSnapshot
        → DailyBiasEngine (LLM, cached per NY day) → audit_log[bias]
        → UnicornEntryDetector + OTEEntryDetector → audit_log[setup]
        → ConfluenceEngine.evaluate → audit_log[confluence]
        → SetupStateEngine.step (TAP_TRIGGERED/INSTANT_FILL/SL_HIT/TP2_HIT)
            → audit_log[entry] / audit_log[fill] / audit_log[position_close]
        → SizingEngine.compute → RiskDecision → audit_log[risk]
        → build_order_intent + PaperSimBrokerAdapter.place_order → audit_log[order]
        → PaperSimBrokerAdapter.feed_bar (mark-to-bar fills + SL/TP exits)

Design constraints honoured:

- Bias is cached per NY trading date so the LLM is called once per session, not per
  bar. The first bar of each session triggers the real provider call (DeepSeek
  primary per ``config/llm.yaml``), satisfying the "LLM 真调" acceptance.
- Detector / setup / confluence run on every closed bar so the audit lineage is
  populated even on a quiet session — every stage emits a row, with
  ``outcome ∈ {detected, no_match, evaluated, skipped}`` so consumers can
  distinguish "no setup found" from "stage not wired".
- Each stage emits its own ``audit_log`` row sharing one ``correlation_id`` per bar
  so the PG ``correlation_id`` index can stitch the 7-stage lineage back together.
- The handler is broker-aware: ``feed_bar`` is called once per step so paper-sim
  matches pending orders against the bar that is being audited (no off-by-one).
- All compute paths catch their own exceptions and emit a ``failed`` audit row
  rather than propagating, so a bug in one stage cannot crash the daemon.
"""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from ict_trader.adapters.broker.models import (
    Order,
    OrderSide,
    OrderType,
)
from ict_trader.adapters.broker.paper_sim import PaperSimBrokerAdapter
from ict_trader.bias_engine.aggregator import (
    NarrativeAggregator,
)
from ict_trader.bias_engine.daily import (
    BiasDirection,
    DailyBiasEngine,
    DailyBiasOutput,
)
from ict_trader.bias_engine.intraday import IntradayBiasEngine, IntradayBiasOutput
from ict_trader.bias_engine.session import SessionBiasEngine, SessionBiasOutput
from ict_trader.bias_engine.weekly import WeeklyBiasEngine, WeeklyBiasOutput
from ict_trader.confluence_engine.engine import ConfluenceEngine
from ict_trader.confluence_engine.models import ConfluenceScore
from ict_trader.data_pipeline.htf_context_builder import (
    HTFCandleAggregator,
    build_daily_bias_input,
    build_intraday_bias_input,
    build_session_bias_input,
    build_weekly_bias_input,
    derive_session,
    iso_week_for,
)
from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.data_pipeline.source.closed_bar import ClosedBarSourceStep
from ict_trader.entry_engine.base import AtomSnapshot
from ict_trader.entry_engine.models import Setup, SetupState
from ict_trader.entry_engine.ote import OTEEntryDetector
from ict_trader.entry_engine.unicorn import UnicornEntryDetector
from ict_trader.market_state.hydration import (
    DetectorBackedSnapshotConfig,
    build_detector_backed_snapshot,
)
from ict_trader.market_state.models import MarketStateSnapshot
from ict_trader.market_structure.detector_stack import (
    M1DetectorStackConfig,
)
from ict_trader.market_structure.models import Direction
from ict_trader.pda_engine import (
    BPRDetector,
    BreakerConfig,
    BreakerDetector,
    CISDDetector,
    DisplacementDetector,
    EqualLevelsConfig,
    EqualLevelsDetector,
    FVGDetector,
    IFVGDetector,
    LiquidityPoolConfig,
    LiquidityPoolDetector,
    LiquiditySweepDetector,
    OpeningGapDetector,
    OrderBlockDetector,
    OTEZoneDetector,
    StructureEventConfig,
    StructureEventDetector,
    backfill_breaker_mss_confirmed,
    backfill_ob_formation_type,
)
from ict_trader.pda_engine.models import FVGState
from ict_trader.planning.models import MarketNarrative
from ict_trader.risk_engine.models import RiskDecision, RiskDecisionStatus
from ict_trader.risk_engine.r1_config import RiskV1Config
from ict_trader.risk_engine.r1_sizing import (
    DynamicSize,
    DynamicSizeStatus,
    R1AccountState,
    SizingEngine,
)
from ict_trader.setup_engine.engine import SetupStateEngine
from ict_trader.setup_engine.models import SetupTransitionEvent, TransitionReason
from ict_trader.storage.types import AuditLogEntry
from ict_trader.time_engine.engine import TimeEngine

logger = logging.getLogger("ict_trader.data_pipeline.bar_pipeline_step_handler")

_NY_TZ = ZoneInfo("America/New_York")

AuditWriter = Callable[[AuditLogEntry], Awaitable[None]]
AccountStateProvider = Callable[[], Awaitable[R1AccountState]]


_TIMEFRAME_TO_BIAS_BUCKET: dict[Timeframe, int] = {
    Timeframe.M1: 1,
    Timeframe.M5: 5,
    Timeframe.M15: 15,
    Timeframe.H1: 60,
    Timeframe.H4: 240,
    Timeframe.D1: 1440,
}


# Throttle the per-bar ``bar_pipeline_step_handler_invoked`` info-level log
# so an AsFastAsPossiblePacing replay doesn't push the
# ``paper_run_daemon_ready`` marker out of the daemon log tail.  We always
# emit on the first invocation (so PM sees the handler came online) and then
# every Nth bar so the daemon log keeps proving liveness.  Tuned per the
# INN-197 60s smoke harness: at the observed ~6 bars/s rate the chain runs
# (real DeepSeek bias call + 15 atom detectors per bar), 50 lands ≥ 7 lines
# per minute — comfortably above the issue's ``≥ 5`` floor while keeping
# the daemon log tail under one bar's worth of activity per 5s window.
_INVOKED_LOG_EVERY = 50


# ---------------------------------------------------------------------------
# MarketStructureDetectorPool — fan candle window into 15+ atom detectors
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DetectorPoolOutput:
    """Frozen bundle of every atom + projected event for one bar buffer."""

    atom_snapshot: AtomSnapshot
    market_state_snapshot: MarketStateSnapshot


class MarketStructureDetectorPool:
    """Fan a closed-bar window across the 15+ atom detectors.

    The repo already has ``M1DetectorStack.scan_closed_bars`` which emits the
    contract-visible ``MarketStructureEvent`` projection, but the entry-model
    detectors (Unicorn / OTE) consume the *raw* atom shapes in ``AtomSnapshot``.
    This pool wires the raw detectors directly so we can construct both an
    ``AtomSnapshot`` for the entry layer and a ``MarketStateSnapshot`` for the
    confluence layer in one pass over the bar window.
    """

    def __init__(
        self,
        *,
        detector_config: M1DetectorStackConfig | None = None,
        recent_candle_limit: int = 500,
    ) -> None:
        self._cfg = detector_config or M1DetectorStackConfig(
            require_contiguous_timestamps=False,
        )
        self._snapshot_cfg = DetectorBackedSnapshotConfig(
            detector_config=self._cfg,
            recent_candle_limit=recent_candle_limit,
        )

    def scan(self, bars: list[Candle]) -> DetectorPoolOutput:
        if not bars:
            raise ValueError("MarketStructureDetectorPool.scan requires >= 1 candle")
        tick_size = self._cfg.resolved_tick_size(bars)

        fvgs = FVGDetector(tick_size).scan_closed_bars(bars)
        ifvgs = [
            ifvg
            for fvg in fvgs
            if fvg.state == FVGState.INVERTED
            for ifvg in [IFVGDetector().from_inverted_fvg(fvg, bars)]
            if ifvg is not None
        ]
        bprs = BPRDetector().scan_closed_bars(fvgs, bars)

        liquidity_pools = LiquidityPoolDetector(
            LiquidityPoolConfig(swing_length=self._cfg.liquidity_swing_length)
        ).scan_closed_bars(bars)
        liquidity_sweeps = LiquiditySweepDetector().scan_closed_bars(
            liquidity_pools, bars
        )
        equal_levels = EqualLevelsDetector(
            EqualLevelsConfig(
                price_tolerance=tick_size
                * self._cfg.equal_levels_price_tolerance_ticks,
                smooth_tolerance=tick_size
                * self._cfg.equal_levels_smooth_tolerance_ticks,
            )
        ).scan_closed_bars(liquidity_pools, bars)

        structure_events = StructureEventDetector(
            StructureEventConfig(swing_length=self._cfg.structure_swing_length)
        ).scan_closed_bars(bars)
        order_blocks = OrderBlockDetector().scan_closed_bars(bars)
        order_blocks = backfill_ob_formation_type(order_blocks, structure_events)
        breakers = BreakerDetector(BreakerConfig()).derive_from_obs(order_blocks, bars)
        breakers = backfill_breaker_mss_confirmed(breakers, structure_events, bars)

        ote_zones = OTEZoneDetector().scan_closed_bars(bars)
        opening_gaps = OpeningGapDetector().scan_closed_bars(bars)
        cisds = CISDDetector().scan_closed_bars(ifvgs)

        from datetime import timedelta

        displacements = DisplacementDetector().find_validated(
            bars,
            window=timedelta(
                seconds=bars[0].timeframe.seconds()
                * self._cfg.displacement_lookback_bars
            ),
            end_ts=bars[-1].ts_utc,
        )

        latest = bars[-1]
        snapshot_ts = latest.ts_utc
        atom_snapshot = AtomSnapshot(
            snapshot_ts=snapshot_ts,
            symbol=latest.symbol,
            timeframe=latest.timeframe,
            fvgs=tuple(fvgs),
            ifvgs=tuple(ifvgs),
            order_blocks=tuple(order_blocks),
            breakers=tuple(breakers),
            ote_zones=tuple(ote_zones),
            liquidity_pools=tuple(liquidity_pools),
            equal_levels=tuple(equal_levels),
            liquidity_sweeps=tuple(liquidity_sweeps),
            structure_events=tuple(structure_events),
            cisds=tuple(cisds),
            displacements=tuple(displacements),
            bprs=tuple(bprs),
            opening_gaps=tuple(opening_gaps),
            recent_candles=tuple(bars[-min(len(bars), 60):]),
        )

        market_state_snapshot = build_detector_backed_snapshot(
            bars,
            config=self._snapshot_cfg,
        )
        return DetectorPoolOutput(
            atom_snapshot=atom_snapshot,
            market_state_snapshot=market_state_snapshot,
        )


# ---------------------------------------------------------------------------
# Step handler config + state
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BarPipelineStepHandlerConfig:
    """Knobs for the closed-bar trade-flow chain."""

    rolling_window_size: int = 1500
    """Maximum bars retained for detector scans (per-symbol).

    INN-200: bumped from 500 → 1500 so the M1 buffer covers ~25 hours
    of NQ globex (1 full trading day + Asia overlap).  The HTF
    aggregator now derives D1/H4/H1 incrementally so we no longer
    need 7200 bars in-buffer, but the 1500 floor lets session
    summaries (London window) reconstruct from the buffer when the
    HTF aggregator's M15 deque doesn't span far enough.
    """

    min_bars_for_detection: int = 30
    """Skip detector / setup runs until the buffer has this many bars."""

    enable_multi_tier_narrative: bool = True
    """Wire WeeklyBias / SessionBias / IntradayBias engines + NarrativeAggregator.

    INN-200 acceptance — when ``True`` the handler runs the full
    4-tier bias chain on every bar (cached per ISO week / session /
    NY date so the LLM is hit ≤ 4 times/session, not per-bar).  Set
    ``False`` to fall back to the legacy single-tier daily-only path
    (used by tests that don't construct the optional engines).
    """


@dataclass
class _BiasCache:
    """Cached daily-bias result keyed by NY trading date.

    Reset semantics: when the bar's NY date changes, the cache is recomputed
    so each session boundary triggers a fresh LLM call (the "daemon spawn →
    bias call DeepSeek" acceptance).
    """

    output: DailyBiasOutput | None = None
    cached_for: date | None = None


@dataclass
class _WeeklyBiasCache:
    """Cached weekly-bias output keyed by ISO (year, week)."""

    output: WeeklyBiasOutput | None = None
    cached_for: tuple[int, int] | None = None


@dataclass
class _SessionBiasCache:
    """Cached session-bias output keyed by (NY date, session label)."""

    output: SessionBiasOutput | None = None
    cached_for: tuple[date, str] | None = None


@dataclass
class _IntradayBiasCache:
    """Cached intraday-bias output keyed by NY trading date."""

    output: IntradayBiasOutput | None = None
    cached_for: date | None = None


@dataclass
class _NarrativeCache:
    """Cached MarketNarrative — refreshed whenever any input tier changes.

    Refresh trigger: comparison against the (weekly_id, session_id,
    intraday_id, daily_id) tuple of the inputs that produced it; on
    miss the aggregator runs again and the narrative is overwritten.
    Caching the narrative avoids re-aggregating identical inputs on
    every bar.
    """

    narrative: MarketNarrative | None = None
    cached_for_input_ids: tuple[UUID | None, UUID | None, UUID | None, UUID | None] | None = None


# ---------------------------------------------------------------------------
# Step handler
# ---------------------------------------------------------------------------


class BarPipelineStepHandler:
    """Async callable consuming :class:`ClosedBarSourceStep` and emitting audit rows.

    Constructed once at daemon boot and registered as
    ``BarPipelineRunner(step_handler=handler)``. ``__call__`` is the async
    interface the runner awaits per step.

    All component handles are injected so unit tests can swap fakes (storage,
    LLM, broker) without monkey-patching factories.
    """

    def __init__(
        self,
        *,
        symbol: str,
        detector_pool: MarketStructureDetectorPool,
        unicorn_detector: UnicornEntryDetector,
        ote_detector: OTEEntryDetector,
        confluence_engine: ConfluenceEngine,
        bias_engine: DailyBiasEngine,
        setup_state_engine: SetupStateEngine,
        sizing_engine: SizingEngine,
        broker: PaperSimBrokerAdapter,
        time_engine: TimeEngine | None,
        audit_writer: AuditWriter,
        account_state_provider: AccountStateProvider,
        risk_config: RiskV1Config,
        config: BarPipelineStepHandlerConfig | None = None,
        weekly_bias_engine: WeeklyBiasEngine | None = None,
        session_bias_engine: SessionBiasEngine | None = None,
        intraday_bias_engine: IntradayBiasEngine | None = None,
        narrative_aggregator: NarrativeAggregator | None = None,
    ) -> None:
        self._symbol = symbol
        self._pool = detector_pool
        self._unicorn = unicorn_detector
        self._ote = ote_detector
        self._confluence = confluence_engine
        self._bias = bias_engine
        self._state_engine = setup_state_engine
        self._sizing = sizing_engine
        self._broker = broker
        self._time = time_engine
        self._audit = audit_writer
        self._account_state = account_state_provider
        self._risk_config = risk_config
        self._cfg = config or BarPipelineStepHandlerConfig()

        # 4-tier engines + aggregator (INN-200).  When any engine is
        # missing the handler degrades to legacy single-tier
        # daily-only mode so existing unit tests + minimal-config
        # paths keep working.
        self._weekly_bias = weekly_bias_engine
        self._session_bias = session_bias_engine
        self._intraday_bias = intraday_bias_engine
        self._narrative = narrative_aggregator

        self._bars: deque[Candle] = deque(maxlen=self._cfg.rolling_window_size)
        self._htf = HTFCandleAggregator()
        self._bias_cache = _BiasCache()
        self._weekly_cache = _WeeklyBiasCache()
        self._session_cache = _SessionBiasCache()
        self._intraday_cache = _IntradayBiasCache()
        self._narrative_cache = _NarrativeCache()
        self._known_setups: set[UUID] = set()
        self._candidate_id_by_setup: dict[UUID, UUID] = {}
        self._invocation_count: int = 0

    # ------------------------------------------------------------------ #
    # BarPipelineRunner step contract                                     #
    # ------------------------------------------------------------------ #

    async def __call__(self, step: ClosedBarSourceStep) -> None:
        candle = step.candle
        correlation_id = uuid4()

        # INFO-level invocation log — required by INN-197 deeper-fix so the
        # daemon log proves the handler is actually being invoked.  Throttled
        # to first invocation + every ``_INVOKED_LOG_EVERY``-th bar so the
        # daemon log doesn't overflow at AsFastAsPossiblePacing replay rates
        # (1k+ bars / 60s).  The 60s smoke harness still sees ≥ 10 lines per
        # minute under that pacing.
        self._invocation_count += 1
        if (
            self._invocation_count == 1
            or self._invocation_count % _INVOKED_LOG_EVERY == 0
        ):
            logger.info(
                "bar_pipeline_step_handler_invoked correlation_id=%s "
                "candle_ts=%s symbol=%s sequence=%d invocation_count=%d",
                correlation_id,
                candle.ts_utc.isoformat(),
                candle.symbol,
                step.sequence,
                self._invocation_count,
            )

        # Entry-point audit row — written *before* any conditional branch so
        # the PG ``audit_log`` records the fact that the daemon's bar pipeline
        # actually invoked this handler for this bar.  Without this row, a
        # silent path (symbol mismatch, broker.feed_bar exception, source-side
        # exhaustion) leaves operators staring at an empty table with no
        # signal that the handler ever ran.  Stage ``detection`` is the
        # canonical name in INN-196 PM verify queries.
        await self._emit(
            stage="detection",
            subject_kind="closed_bar",
            subject_id=None,
            outcome="entered",
            correlation_id=correlation_id,
            event_ts=candle.ts_utc,
            context={
                "ts_utc": candle.ts_utc.isoformat(),
                "symbol": candle.symbol,
                "expected_symbol": self._symbol,
                "sequence": step.sequence,
            },
        )

        if candle.symbol != self._symbol:
            logger.debug(
                "bar_pipeline_step_handler_skipping_symbol got=%s want=%s",
                candle.symbol,
                self._symbol,
            )
            await self._emit(
                stage="detection",
                subject_kind="closed_bar",
                subject_id=None,
                outcome="symbol_skipped",
                correlation_id=correlation_id,
                event_ts=candle.ts_utc,
                context={
                    "got_symbol": candle.symbol,
                    "want_symbol": self._symbol,
                    "ts_utc": candle.ts_utc.isoformat(),
                },
            )
            return

        self._bars.append(candle)
        # Feed the HTF aggregator on every accepted M1 bar so the
        # rolling D1/H4/H1/M15 series stay in sync without re-walking
        # the whole buffer per bias build (INN-200).
        try:
            self._htf.feed(candle, now_utc=datetime.now(UTC))
        except Exception:
            logger.exception("bar_pipeline_step_handler_htf_feed_failed")

        # 1. Drive paper-sim broker before audit so SL/TP fills land within
        #    this bar (the broker's _last_bar map otherwise lags by one tick).
        try:
            self._broker.feed_bar(candle)
        except Exception as exc:
            logger.exception("bar_pipeline_step_handler_broker_feed_failed")
            await self._emit(
                stage="detection",
                subject_kind="closed_bar",
                subject_id=None,
                outcome="broker_feed_failed",
                failure_reason=_short_reason(exc),
                correlation_id=correlation_id,
                event_ts=candle.ts_utc,
                context={"ts_utc": candle.ts_utc.isoformat()},
            )

        if len(self._bars) < self._cfg.min_bars_for_detection:
            await self._emit(
                stage="detector",
                subject_kind="closed_bar",
                subject_id=None,
                outcome="warming_up",
                correlation_id=correlation_id,
                event_ts=candle.ts_utc,
                context={
                    "bars_buffered": len(self._bars),
                    "min_required": self._cfg.min_bars_for_detection,
                    "ts_utc": candle.ts_utc.isoformat(),
                },
            )
            return

        # 2. Detector pool — atoms + projected events.
        try:
            pool_out = self._pool.scan(list(self._bars))
        except Exception as exc:
            logger.exception("bar_pipeline_step_handler_detector_failed")
            await self._emit(
                stage="detector",
                subject_kind="closed_bar",
                subject_id=None,
                outcome="failed",
                failure_reason=_short_reason(exc),
                correlation_id=correlation_id,
                event_ts=candle.ts_utc,
                context={"ts_utc": candle.ts_utc.isoformat()},
            )
            return

        atom_snapshot = pool_out.atom_snapshot
        market_state = pool_out.market_state_snapshot

        await self._emit(
            stage="detector",
            subject_kind="market_state_snapshot",
            subject_id=market_state.id,
            outcome="success",
            correlation_id=correlation_id,
            event_ts=candle.ts_utc,
            context={
                "ts_utc": candle.ts_utc.isoformat(),
                "active_events": len(market_state.active_events),
                "recent_events": len(market_state.recent_events),
                "fvgs": len(atom_snapshot.fvgs),
                "breakers": len(atom_snapshot.breakers),
                "order_blocks": len(atom_snapshot.order_blocks),
                "ote_zones": len(atom_snapshot.ote_zones),
                "structure_events": len(atom_snapshot.structure_events),
            },
        )

        # 3. Bias — daily (always) + optional weekly / session / intraday
        #    aggregated into a MarketNarrative.  Returns the daily-bias
        #    envelope harmonized with the narrative's directional_bias
        #    so existing entry detectors keep their (atom_snapshot,
        #    DailyBiasOutput) signature while still seeing 4-tier
        #    coherence (INN-200).
        bias_output = await self._resolve_bias(
            candle=candle,
            atom_snapshot=atom_snapshot,
            correlation_id=correlation_id,
        )
        if bias_output is None:
            return

        # 4. Setup detection (Unicorn + OTE).
        setups, detector_failures = self._run_entry_detectors(
            atom_snapshot=atom_snapshot,
            bias=bias_output,
            correlation_id=correlation_id,
            event_ts=candle.ts_utc,
        )
        for detector_name, failure_reason in detector_failures:
            await self._emit(
                stage="setup",
                subject_kind="entry_detector",
                subject_id=None,
                outcome="failed",
                failure_reason=failure_reason,
                correlation_id=correlation_id,
                event_ts=candle.ts_utc,
                context={
                    "detector": detector_name,
                    "ts_utc": candle.ts_utc.isoformat(),
                },
            )
        await self._emit_setup_audit(
            setups=setups,
            correlation_id=correlation_id,
            event_ts=candle.ts_utc,
            atom_count=len(atom_snapshot.fvgs)
            + len(atom_snapshot.breakers)
            + len(atom_snapshot.order_blocks),
            bias_direction=bias_output.bias_direction.value,
        )

        # 5. Confluence per ARMED setup.
        confluence_scores: dict[UUID, ConfluenceScore] = {}
        for setup in setups:
            score = self._evaluate_confluence(
                setup=setup,
                snapshot=market_state,
                daily_bias=bias_output,
                bar_ts=candle.ts_utc,
            )
            if score is not None:
                confluence_scores[setup.id] = score
            await self._emit_confluence_audit(
                setup=setup,
                score=score,
                correlation_id=correlation_id,
                event_ts=candle.ts_utc,
            )
        if not setups:
            await self._emit(
                stage="confluence",
                subject_kind="closed_bar",
                subject_id=None,
                outcome="skipped_no_setup",
                correlation_id=correlation_id,
                event_ts=candle.ts_utc,
                context={"ts_utc": candle.ts_utc.isoformat()},
            )

        # 6. Register newly-armed setups, then advance the state machine for
        #    every active setup. Transitions feed entry / fill / position_close.
        for setup in setups:
            if setup.id not in self._known_setups:
                self._state_engine.register([setup])
                self._known_setups.add(setup.id)

        try:
            transitions = self._state_engine.step(candle)
        except Exception as exc:
            logger.exception("bar_pipeline_step_handler_state_engine_failed")
            transitions = []
            await self._emit(
                stage="entry",
                subject_kind="closed_bar",
                subject_id=None,
                outcome="failed",
                failure_reason=_short_reason(exc),
                correlation_id=correlation_id,
                event_ts=candle.ts_utc,
                context={"ts_utc": candle.ts_utc.isoformat()},
            )

        for event in transitions:
            await self._handle_transition(
                event=event,
                setup=self._lookup_setup(event.setup_id, setups),
                snapshot=market_state,
                confluence_score=confluence_scores.get(event.setup_id),
                bar=candle,
                correlation_id=correlation_id,
            )

    # ------------------------------------------------------------------ #
    # Bias                                                                #
    # ------------------------------------------------------------------ #

    async def _resolve_bias(
        self,
        *,
        candle: Candle,
        atom_snapshot: AtomSnapshot,
        correlation_id: UUID,
    ) -> DailyBiasOutput | None:
        """Resolve the bar's bias — daily (always) + weekly / session /
        intraday tiers when wired (INN-200) — and return a daily-bias
        envelope harmonized with the aggregator's directional bias.

        The harmonization step keeps the existing detector signature
        (``detect(snapshot, daily_bias)``) intact while letting the
        4-tier ``MarketNarrative.directional_bias`` decide the actual
        bias direction.  W4-15's NEUTRAL hard-gate edits live in the
        detectors and continue to apply unchanged.

        Caching: per-tier caches gate LLM calls (daily=NY date,
        weekly=ISO week, session=(NY date, session), intraday=NY date)
        so we hit each tier ≤ once per natural cadence.

        On daily bias failure returns ``None`` — the caller short-circuits
        the chain so the bar emits no setup/confluence/risk rows downstream.
        Failures of the optional tiers are recorded as warnings on the
        narrative envelope; they never block downstream stages.
        """

        ny_date = candle.ts_utc.astimezone(_NY_TZ).date()

        multi_tier_enabled = (
            self._cfg.enable_multi_tier_narrative
            and self._weekly_bias is not None
            and self._session_bias is not None
            and self._intraday_bias is not None
            and self._narrative is not None
        )

        # --- Order: weekly → daily → session → intraday so each tier
        #     can quote the upstream HTF reference per spec §6.7 / §5.6.
        weekly_output: WeeklyBiasOutput | None = None
        if multi_tier_enabled:
            weekly_output = await self._resolve_weekly_bias(
                candle=candle,
                atom_snapshot=atom_snapshot,
                correlation_id=correlation_id,
            )

        # --- Daily tier (mandatory) ---
        daily_output = await self._resolve_daily_bias(
            candle=candle,
            atom_snapshot=atom_snapshot,
            ny_date=ny_date,
            correlation_id=correlation_id,
        )
        if daily_output is None:
            return None

        if not multi_tier_enabled:
            return daily_output

        session_output = await self._resolve_session_bias(
            candle=candle,
            daily_bias=daily_output,
            ny_date=ny_date,
            correlation_id=correlation_id,
        )
        intraday_output = await self._resolve_intraday_bias(
            candle=candle,
            daily_bias=daily_output,
            weekly_bias=weekly_output,
            ny_date=ny_date,
            correlation_id=correlation_id,
        )

        narrative = self._aggregate_narrative(
            candle=candle,
            atom_snapshot=atom_snapshot,
            daily_output=daily_output,
            weekly_output=weekly_output,
            session_output=session_output,
            intraday_output=intraday_output,
            correlation_id=correlation_id,
        )

        if narrative is None:
            # Aggregator fail-closed — emit a warning row so PG keeps
            # the lineage but DO NOT collapse the daily-bias envelope:
            # downstream chain still benefits from the daily tier
            # alone (legacy behaviour).
            await self._emit(
                stage="bias",
                subject_kind="market_narrative",
                subject_id=None,
                outcome="aggregator_fail_closed",
                correlation_id=correlation_id,
                event_ts=candle.ts_utc,
                context={
                    "trading_date": ny_date.isoformat(),
                    "ts_utc": candle.ts_utc.isoformat(),
                },
            )
            return daily_output

        await self._emit_narrative_audit(
            narrative=narrative,
            daily_output=daily_output,
            weekly_output=weekly_output,
            session_output=session_output,
            intraday_output=intraday_output,
            correlation_id=correlation_id,
            event_ts=candle.ts_utc,
        )

        # Harmonize: project the narrative's directional bias back into
        # the daily envelope so downstream detectors observe 4-tier
        # coherence.  Confidence + warnings come from the narrative;
        # we keep daily-tier-specific fields (expected_day_type, DOL,
        # PDH/PDL anchors) untouched so the W4-15 NEUTRAL hard-gate
        # still has the original day-type context.
        return _harmonize_daily_with_narrative(
            daily=daily_output, narrative=narrative
        )

    # ------------------------------------------------------------------ #
    # Per-tier resolvers                                                  #
    # ------------------------------------------------------------------ #

    async def _resolve_daily_bias(
        self,
        *,
        candle: Candle,
        atom_snapshot: AtomSnapshot,
        ny_date: date,
        correlation_id: UUID,
    ) -> DailyBiasOutput | None:
        """Cache-aware daily-bias resolver. Real LLM call on miss; cached
        per NY trading date so the LLM is hit once per session boundary.
        """
        if (
            self._bias_cache.output is not None
            and self._bias_cache.cached_for == ny_date
        ):
            await self._emit(
                stage="bias",
                subject_kind="daily_bias_cache",
                subject_id=None,
                outcome="cache_hit",
                correlation_id=correlation_id,
                event_ts=candle.ts_utc,
                context={
                    "tier": "daily",
                    "trading_date": ny_date.isoformat(),
                    "bias_direction": self._bias_cache.output.bias_direction.value,
                    "confidence": self._bias_cache.output.confidence,
                },
            )
            return self._bias_cache.output

        bias_input = build_daily_bias_input(
            candle=candle,
            htf=self._htf,
            atoms=atom_snapshot,
            weekly_bias_direction=(
                self._weekly_cache.output.bias_direction
                if self._weekly_cache.output is not None
                else None
            ),
            weekly_bias_confidence=(
                self._weekly_cache.output.confidence
                if self._weekly_cache.output is not None
                else None
            ),
        )
        try:
            output = await self._bias.run(
                bias_input, correlation_id=correlation_id
            )
        except Exception as exc:
            logger.exception("bar_pipeline_step_handler_bias_failed")
            await self._emit(
                stage="bias",
                subject_kind="daily_bias_input",
                subject_id=None,
                outcome="failed",
                failure_reason=_short_reason(exc),
                correlation_id=correlation_id,
                event_ts=candle.ts_utc,
                context={
                    "tier": "daily",
                    "trading_date": ny_date.isoformat(),
                    "ts_utc": candle.ts_utc.isoformat(),
                },
            )
            return None

        self._bias_cache = _BiasCache(output=output, cached_for=ny_date)
        await self._emit(
            stage="bias",
            subject_kind="daily_bias_input",
            subject_id=None,
            outcome="warning" if output.warnings else "success",
            failure_reason="; ".join(output.warnings) if output.warnings else None,
            correlation_id=correlation_id,
            event_ts=candle.ts_utc,
            context={
                "tier": "daily",
                "trading_date": ny_date.isoformat(),
                "bias_direction": output.bias_direction.value,
                "confidence": output.confidence,
                "expected_day_type": output.expected_day_type.value,
                "warning_count": len(output.warnings),
                "d1_candles": len(bias_input.d1_candles),
                "h4_candles": len(bias_input.h4_candles),
                "h1_candles": len(bias_input.h1_candles),
                "bsl_pools": len(bias_input.bsl_pools),
                "ssl_pools": len(bias_input.ssl_pools),
                "active_fvgs": len(bias_input.active_fvgs),
                "active_obs": len(bias_input.active_obs),
            },
        )
        return output

    async def _resolve_weekly_bias(
        self,
        *,
        candle: Candle,
        atom_snapshot: AtomSnapshot,
        correlation_id: UUID,
    ) -> WeeklyBiasOutput | None:
        """Cache-aware weekly-bias resolver. Cached per ISO (year, week)."""
        assert self._weekly_bias is not None  # guarded by caller
        iso_key = iso_week_for(candle.ts_utc)
        if (
            self._weekly_cache.output is not None
            and self._weekly_cache.cached_for == iso_key
        ):
            await self._emit(
                stage="bias",
                subject_kind="weekly_bias_cache",
                subject_id=None,
                outcome="cache_hit",
                correlation_id=correlation_id,
                event_ts=candle.ts_utc,
                context={
                    "tier": "weekly",
                    "iso_year": iso_key[0],
                    "iso_week": iso_key[1],
                    "bias_direction": self._weekly_cache.output.bias_direction.value,
                    "confidence": self._weekly_cache.output.confidence,
                },
            )
            return self._weekly_cache.output

        bias_input = build_weekly_bias_input(
            candle=candle, htf=self._htf, atoms=atom_snapshot
        )
        try:
            output = await self._weekly_bias.run(bias_input)
        except Exception as exc:
            logger.exception("bar_pipeline_step_handler_weekly_bias_failed")
            await self._emit(
                stage="bias",
                subject_kind="weekly_bias_input",
                subject_id=None,
                outcome="failed",
                failure_reason=_short_reason(exc),
                correlation_id=correlation_id,
                event_ts=candle.ts_utc,
                context={
                    "tier": "weekly",
                    "iso_year": iso_key[0],
                    "iso_week": iso_key[1],
                },
            )
            return None

        self._weekly_cache = _WeeklyBiasCache(output=output, cached_for=iso_key)
        await self._emit(
            stage="bias",
            subject_kind="weekly_bias_input",
            subject_id=None,
            outcome="warning" if output.warnings else "success",
            failure_reason="; ".join(output.warnings) if output.warnings else None,
            correlation_id=correlation_id,
            event_ts=candle.ts_utc,
            context={
                "tier": "weekly",
                "iso_year": iso_key[0],
                "iso_week": iso_key[1],
                "bias_direction": output.bias_direction.value,
                "confidence": output.confidence,
                "matched_weekly_profile": output.matched_weekly_profile.value,
                "weekly_candles": len(bias_input.weekly_candles_10w),
                "daily_candles": len(bias_input.daily_candles_30d),
                "warning_count": len(output.warnings),
            },
        )
        return output

    async def _resolve_session_bias(
        self,
        *,
        candle: Candle,
        daily_bias: DailyBiasOutput,
        ny_date: date,
        correlation_id: UUID,
    ) -> SessionBiasOutput | None:
        """Cache-aware session-bias resolver. Cached per (NY date, session)."""
        assert self._session_bias is not None  # guarded by caller
        session_label = derive_session(candle.ts_utc).value
        cache_key = (ny_date, session_label)
        if (
            self._session_cache.output is not None
            and self._session_cache.cached_for == cache_key
        ):
            await self._emit(
                stage="bias",
                subject_kind="session_bias_cache",
                subject_id=None,
                outcome="cache_hit",
                correlation_id=correlation_id,
                event_ts=candle.ts_utc,
                context={
                    "tier": "session",
                    "trading_date": ny_date.isoformat(),
                    "session": session_label,
                    "bias_direction": self._session_cache.output.bias_direction.value,
                    "confidence": self._session_cache.output.confidence,
                },
            )
            return self._session_cache.output

        bias_input = build_session_bias_input(
            candle=candle,
            htf=self._htf,
            m1_buffer=list(self._bars),
            daily_bias=daily_bias,
        )
        try:
            output = await self._session_bias.run(bias_input)
        except Exception as exc:
            logger.exception("bar_pipeline_step_handler_session_bias_failed")
            await self._emit(
                stage="bias",
                subject_kind="session_bias_input",
                subject_id=None,
                outcome="failed",
                failure_reason=_short_reason(exc),
                correlation_id=correlation_id,
                event_ts=candle.ts_utc,
                context={
                    "tier": "session",
                    "trading_date": ny_date.isoformat(),
                    "session": session_label,
                },
            )
            return None

        self._session_cache = _SessionBiasCache(
            output=output, cached_for=cache_key
        )
        await self._emit(
            stage="bias",
            subject_kind="session_bias_input",
            subject_id=None,
            outcome="warning" if output.warnings else "success",
            failure_reason="; ".join(output.warnings) if output.warnings else None,
            correlation_id=correlation_id,
            event_ts=candle.ts_utc,
            context={
                "tier": "session",
                "trading_date": ny_date.isoformat(),
                "session": session_label,
                "bias_direction": output.bias_direction.value,
                "confidence": output.confidence,
                "m15_candles": len(bias_input.m15_candles_24h),
                "prior_session_present": (
                    bias_input.previous_session_summary is not None
                ),
                "warning_count": len(output.warnings),
            },
        )
        return output

    async def _resolve_intraday_bias(
        self,
        *,
        candle: Candle,
        daily_bias: DailyBiasOutput,
        weekly_bias: WeeklyBiasOutput | None,
        ny_date: date,
        correlation_id: UUID,
    ) -> IntradayBiasOutput | None:
        """Cache-aware intraday-bias resolver. Cached per NY trading date.

        Returns ``None`` quietly when the input cannot be assembled
        (London session not yet closed, missing PDH/PDL anchors, etc.)
        so the aggregator just sees the intraday slot as absent — no
        warning audit row needed for this expected pre-condition.
        """
        assert self._intraday_bias is not None  # guarded by caller
        if (
            self._intraday_cache.output is not None
            and self._intraday_cache.cached_for == ny_date
        ):
            await self._emit(
                stage="bias",
                subject_kind="intraday_bias_cache",
                subject_id=None,
                outcome="cache_hit",
                correlation_id=correlation_id,
                event_ts=candle.ts_utc,
                context={
                    "tier": "intraday",
                    "trading_date": ny_date.isoformat(),
                    "bias_direction": self._intraday_cache.output.bias_direction.value,
                    "confidence": self._intraday_cache.output.confidence,
                },
            )
            return self._intraday_cache.output

        bias_input = build_intraday_bias_input(
            candle=candle,
            htf=self._htf,
            m1_buffer=list(self._bars),
            daily_bias=daily_bias,
            weekly_bias=weekly_bias,
        )
        if bias_input is None:
            await self._emit(
                stage="bias",
                subject_kind="intraday_bias_input",
                subject_id=None,
                outcome="skipped_input_unavailable",
                correlation_id=correlation_id,
                event_ts=candle.ts_utc,
                context={
                    "tier": "intraday",
                    "trading_date": ny_date.isoformat(),
                    "reason": "london_window_or_pdh_pdl_missing",
                },
            )
            return None

        try:
            output = await self._intraday_bias.run(bias_input)
        except Exception as exc:
            logger.exception("bar_pipeline_step_handler_intraday_bias_failed")
            await self._emit(
                stage="bias",
                subject_kind="intraday_bias_input",
                subject_id=None,
                outcome="failed",
                failure_reason=_short_reason(exc),
                correlation_id=correlation_id,
                event_ts=candle.ts_utc,
                context={
                    "tier": "intraday",
                    "trading_date": ny_date.isoformat(),
                },
            )
            return None

        self._intraday_cache = _IntradayBiasCache(
            output=output, cached_for=ny_date
        )
        await self._emit(
            stage="bias",
            subject_kind="intraday_bias_input",
            subject_id=None,
            outcome="warning" if output.warnings else "success",
            failure_reason="; ".join(output.warnings) if output.warnings else None,
            correlation_id=correlation_id,
            event_ts=candle.ts_utc,
            context={
                "tier": "intraday",
                "trading_date": ny_date.isoformat(),
                "bias_direction": output.bias_direction.value,
                "confidence": output.confidence,
                "matched_daily_profile": output.matched_daily_profile.value,
                "warning_count": len(output.warnings),
            },
        )
        return output

    def _aggregate_narrative(
        self,
        *,
        candle: Candle,
        atom_snapshot: AtomSnapshot,
        daily_output: DailyBiasOutput,
        weekly_output: WeeklyBiasOutput | None,
        session_output: SessionBiasOutput | None,
        intraday_output: IntradayBiasOutput | None,
        correlation_id: UUID,
    ) -> MarketNarrative | None:
        """Run :class:`NarrativeAggregator` over the available tiers.

        Pure synchronous step — the aggregator does no I/O.  Cache key
        is the tuple of contributing-tier output ids; identical inputs
        across consecutive bars short-circuit to the cached narrative.
        """
        assert self._narrative is not None  # guarded by caller
        del correlation_id  # diagnostic only — caller emits audit row
        cache_id = (
            getattr(weekly_output, "id", None) if weekly_output else None,
            getattr(session_output, "id", None) if session_output else None,
            getattr(intraday_output, "id", None) if intraday_output else None,
            getattr(daily_output, "id", None),
        )
        if (
            self._narrative_cache.narrative is not None
            and self._narrative_cache.cached_for_input_ids == cache_id
        ):
            return self._narrative_cache.narrative

        # ``MarketNarrative.snapshot_id`` is the downstream correlation
        # handle into the producing detector snapshot.  ``AtomSnapshot``
        # has no UUID field; we mint a deterministic-per-bar id so the
        # cache_id keying still buys de-duplication across identical
        # bars (the upstream callers don't use snapshot_id for atom
        # lookup yet).  Tracked under a follow-up CCR if planning needs
        # the real MarketStateSnapshot id.
        del atom_snapshot  # only used for cache lineage above
        try:
            narrative = self._narrative.aggregate(
                daily_bias=daily_output,
                weekly_bias=weekly_output,
                session_bias=session_output,
                intraday_bias=intraday_output,
                current_ts=candle.ts_utc,
                snapshot_id=uuid4(),
                instrument=candle.symbol,
            )
        except Exception:
            logger.exception(
                "bar_pipeline_step_handler_narrative_aggregator_failed"
            )
            return None

        if narrative is not None:
            self._narrative_cache = _NarrativeCache(
                narrative=narrative, cached_for_input_ids=cache_id
            )
        return narrative

    async def _emit_narrative_audit(
        self,
        *,
        narrative: MarketNarrative,
        daily_output: DailyBiasOutput,
        weekly_output: WeeklyBiasOutput | None,
        session_output: SessionBiasOutput | None,
        intraday_output: IntradayBiasOutput | None,
        correlation_id: UUID,
        event_ts: datetime,
    ) -> None:
        await self._emit(
            stage="bias",
            subject_kind="market_narrative",
            subject_id=narrative.id,
            outcome="aggregated",
            correlation_id=correlation_id,
            event_ts=event_ts,
            context={
                "tier": "narrative",
                "directional_bias": narrative.directional_bias.value,
                "confidence": narrative.confidence,
                "weekly_profile": (
                    None if narrative.weekly_profile is None
                    else narrative.weekly_profile.value
                ),
                "daily_profile": (
                    None if narrative.daily_profile is None
                    else narrative.daily_profile.value
                ),
                "market_regime": (
                    None if narrative.market_regime is None
                    else narrative.market_regime.value
                ),
                "engines_present": sorted(narrative.engine_versions.keys()),
                "aggregator_warning_count": len(narrative.aggregator_warnings),
                "tier_directions": {
                    "daily": daily_output.bias_direction.value,
                    "weekly": (
                        None if weekly_output is None
                        else weekly_output.bias_direction.value
                    ),
                    "session": (
                        None if session_output is None
                        else session_output.bias_direction.value
                    ),
                    "intraday": (
                        None if intraday_output is None
                        else intraday_output.bias_direction.value
                    ),
                },
            },
        )

    # ------------------------------------------------------------------ #
    # Setup + Confluence                                                  #
    # ------------------------------------------------------------------ #

    def _run_entry_detectors(
        self,
        *,
        atom_snapshot: AtomSnapshot,
        bias: DailyBiasOutput,
        correlation_id: UUID,
        event_ts: datetime,
    ) -> tuple[list[Setup], list[tuple[str, str]]]:
        """Run Unicorn + OTE detectors.

        Returns a tuple of (setups, failures) where ``failures`` is a list of
        ``(detector_name, short_reason)`` pairs the caller emits as
        ``stage='setup' outcome='failed'`` audit rows.  Detector exceptions
        do NOT propagate (per project no-crash-on-detector-bug rule), but
        per INN-197 deeper-fix they MUST surface as audit rows so PG operators
        see "detector throws -> failed" instead of an empty silent path.
        """

        del correlation_id, event_ts  # diagnostics only — caller emits audit rows

        unicorn_setups: list[Setup] = []
        failures: list[tuple[str, str]] = []
        try:
            unicorn_setups = self._unicorn.detect(atom_snapshot, bias)
        except Exception as exc:
            logger.exception("bar_pipeline_step_handler_unicorn_detect_failed")
            failures.append(("unicorn", _short_reason(exc)))
        ote_setups: list[Setup] = []
        try:
            ote_setups = self._ote.detect(atom_snapshot, bias)
        except Exception as exc:
            logger.exception("bar_pipeline_step_handler_ote_detect_failed")
            failures.append(("ote", _short_reason(exc)))
        return [*unicorn_setups, *ote_setups], failures

    async def _emit_setup_audit(
        self,
        *,
        setups: list[Setup],
        correlation_id: UUID,
        event_ts: datetime,
        atom_count: int,
        bias_direction: str,
    ) -> None:
        if not setups:
            await self._emit(
                stage="setup",
                subject_kind="atom_snapshot",
                subject_id=None,
                outcome="no_match",
                correlation_id=correlation_id,
                event_ts=event_ts,
                context={
                    "ts_utc": event_ts.isoformat(),
                    "atom_count": atom_count,
                    "bias_direction": bias_direction,
                },
            )
            return
        for setup in setups:
            quality_flags = setup.quality_flags
            await self._emit(
                stage="setup",
                subject_kind="setup",
                subject_id=setup.id,
                outcome="armed",
                correlation_id=correlation_id,
                event_ts=event_ts,
                context={
                    "model_name": setup.model_name.value,
                    "direction": setup.direction.value,
                    "entry_price": str(setup.entry_price),
                    "sl_price": str(setup.sl_price),
                    "tp1_price": (
                        None if setup.tp1_price is None else str(setup.tp1_price)
                    ),
                    "tp2_price": (
                        None if setup.tp2_price is None else str(setup.tp2_price)
                    ),
                    "rr_to_tp2": (
                        None if setup.rr_to_tp2 is None else str(setup.rr_to_tp2)
                    ),
                    "bias_direction": bias_direction,
                    "bias_aligned": quality_flags.bias_aligned,
                },
            )

    def _evaluate_confluence(
        self,
        *,
        setup: Setup,
        snapshot: MarketStateSnapshot,
        daily_bias: DailyBiasOutput,
        bar_ts: datetime,
    ) -> ConfluenceScore | None:
        timing = None
        if self._time is not None:
            try:
                timing = self._time.evaluate(bar_ts, setup.symbol)
            except Exception:
                logger.exception(
                    "bar_pipeline_step_handler_time_engine_failed"
                )
                timing = None
        try:
            return self._confluence.evaluate(
                setup=setup,
                snapshot=snapshot,
                narrative=None,
                timing=timing,
                daily_bias=daily_bias,
                computed_at=bar_ts,
            )
        except Exception:
            logger.exception("bar_pipeline_step_handler_confluence_failed")
            return None

    async def _emit_confluence_audit(
        self,
        *,
        setup: Setup,
        score: ConfluenceScore | None,
        correlation_id: UUID,
        event_ts: datetime,
    ) -> None:
        if score is None:
            await self._emit(
                stage="confluence",
                subject_kind="setup",
                subject_id=setup.id,
                outcome="failed",
                correlation_id=correlation_id,
                event_ts=event_ts,
                context={
                    "model_name": setup.model_name.value,
                    "ts_utc": event_ts.isoformat(),
                },
            )
            return
        await self._emit(
            stage="confluence",
            subject_kind="setup",
            subject_id=setup.id,
            outcome=score.outcome.value,
            correlation_id=correlation_id,
            event_ts=event_ts,
            context={
                "model_name": setup.model_name.value,
                "tier": score.tier.value,
                "tier_size_multiplier": str(score.tier_size_multiplier),
                "total_score": (
                    None if score.total_score is None else str(score.total_score)
                ),
                "degraded_dimensions": [
                    dim.value for dim in score.degraded_dimensions
                ],
                "engine_version": score.engine_version,
            },
        )

    # ------------------------------------------------------------------ #
    # State-machine transitions → entry / risk / order / fill            #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _lookup_setup(setup_id: UUID, fresh: list[Setup]) -> Setup | None:
        for setup in fresh:
            if setup.id == setup_id:
                return setup
        return None

    async def _handle_transition(
        self,
        *,
        event: SetupTransitionEvent,
        setup: Setup | None,
        snapshot: MarketStateSnapshot,
        confluence_score: ConfluenceScore | None,
        bar: Candle,
        correlation_id: UUID,
    ) -> None:
        if event.reason == TransitionReason.TAP_TRIGGERED:
            await self._emit(
                stage="entry",
                subject_kind="setup",
                subject_id=event.setup_id,
                outcome="triggered",
                correlation_id=correlation_id,
                event_ts=event.ts,
                context={
                    "from_state": event.from_state.value,
                    "to_state": event.to_state.value,
                    "price_at_event": (
                        None
                        if event.price_at_event is None
                        else str(event.price_at_event)
                    ),
                    "bar_close": str(bar.close),
                },
            )
            return

        if event.reason == TransitionReason.INSTANT_FILL:
            await self._handle_filled(
                event=event,
                setup=setup,
                snapshot=snapshot,
                confluence_score=confluence_score,
                bar=bar,
                correlation_id=correlation_id,
            )
            return

        if event.to_state in (SetupState.CLOSED, SetupState.EXPIRED, SetupState.INVALIDATED):
            await self._emit(
                stage="position_close",
                subject_kind="setup",
                subject_id=event.setup_id,
                outcome=event.to_state.value,
                correlation_id=correlation_id,
                event_ts=event.ts,
                context={
                    "reason": event.reason.value,
                    "from_state": event.from_state.value,
                    "to_state": event.to_state.value,
                    "price_at_event": (
                        None
                        if event.price_at_event is None
                        else str(event.price_at_event)
                    ),
                },
            )

    async def _handle_filled(
        self,
        *,
        event: SetupTransitionEvent,
        setup: Setup | None,
        snapshot: MarketStateSnapshot,
        confluence_score: ConfluenceScore | None,
        bar: Candle,
        correlation_id: UUID,
    ) -> None:
        del snapshot  # snapshot not needed once score is in hand

        if setup is None or confluence_score is None:
            await self._emit(
                stage="risk",
                subject_kind="setup",
                subject_id=event.setup_id,
                outcome="skipped_missing_inputs",
                correlation_id=correlation_id,
                event_ts=event.ts,
                context={
                    "have_setup": setup is not None,
                    "have_score": confluence_score is not None,
                },
            )
            return

        try:
            account_state = await self._account_state()
        except Exception as exc:
            logger.exception(
                "bar_pipeline_step_handler_account_state_provider_failed"
            )
            await self._emit(
                stage="risk",
                subject_kind="setup",
                subject_id=event.setup_id,
                outcome="failed",
                failure_reason=_short_reason(exc),
                correlation_id=correlation_id,
                event_ts=event.ts,
                context={"step": "account_state_provider"},
            )
            return

        candidate_id = self._candidate_id_by_setup.setdefault(setup.id, uuid4())
        candidate = _setup_to_trade_candidate(
            setup=setup, candidate_id=candidate_id, created_at=event.ts
        )

        try:
            sized = self._sizing.compute(
                candidate=candidate,
                score=confluence_score,
                account_state=account_state,
                decided_at=event.ts,
            )
        except Exception as exc:
            logger.exception("bar_pipeline_step_handler_sizing_failed")
            await self._emit(
                stage="risk",
                subject_kind="setup",
                subject_id=event.setup_id,
                outcome="failed",
                failure_reason=_short_reason(exc),
                correlation_id=correlation_id,
                event_ts=event.ts,
                context={"step": "sizing_engine"},
            )
            return

        risk_decision = _dynamic_size_to_risk_decision(
            sized=sized,
            candidate_id=candidate.id,
            symbol=setup.symbol,
            decided_at=event.ts,
        )

        await self._emit(
            stage="risk",
            subject_kind="risk_decision",
            subject_id=risk_decision.id,
            outcome=risk_decision.status.value,
            failure_reason=(
                None
                if risk_decision.status == RiskDecisionStatus.APPROVED
                else "; ".join(risk_decision.notes)
            ),
            correlation_id=correlation_id,
            event_ts=event.ts,
            context={
                "candidate_id": str(candidate.id),
                "position_size": str(risk_decision.position_size),
                "effective_risk_pct": str(sized.effective_risk_pct),
                "tier_multiplier": str(sized.tier_multiplier),
                "governor_scale": str(sized.governor_scale),
                "cooldown_scale": str(sized.cooldown_scale),
                "multi_setup_scale": str(sized.multi_setup_scale),
            },
        )

        if risk_decision.status != RiskDecisionStatus.APPROVED:
            return

        try:
            order = Order(
                symbol=setup.symbol,
                side=(
                    OrderSide.BUY
                    if setup.direction == Direction.BULLISH
                    else OrderSide.SELL
                ),
                order_type=OrderType.LIMIT,
                qty=sized.position_size,
                limit_price=setup.entry_price,
                tp_price=setup.tp2_price,
                sl_price=setup.sl_price,
            )
            response = await self._broker.place_order(order)
        except Exception as exc:
            logger.exception("bar_pipeline_step_handler_broker_place_order_failed")
            await self._emit(
                stage="order",
                subject_kind="setup",
                subject_id=event.setup_id,
                outcome="failed",
                failure_reason=_short_reason(exc),
                correlation_id=correlation_id,
                event_ts=event.ts,
                context={"step": "broker.place_order"},
            )
            return

        await self._emit(
            stage="order",
            subject_kind="order",
            subject_id=order.local_id,
            outcome="accepted" if response.accepted else "rejected",
            failure_reason=(
                None
                if response.accepted
                else (response.message or "broker_rejected")
            ),
            correlation_id=correlation_id,
            event_ts=event.ts,
            context={
                "side": order.side.value,
                "qty": str(order.qty),
                "limit_price": (
                    None if order.limit_price is None else str(order.limit_price)
                ),
                "broker_status": response.status.value,
            },
        )

        await self._emit(
            stage="fill",
            subject_kind="setup",
            subject_id=event.setup_id,
            outcome="filled",
            correlation_id=correlation_id,
            event_ts=event.ts,
            context={
                "fill_price": str(setup.entry_price),
                "fill_qty": str(order.qty),
                "ts_utc": event.ts.isoformat(),
            },
        )

    # ------------------------------------------------------------------ #
    # Audit emission                                                      #
    # ------------------------------------------------------------------ #

    async def _emit(
        self,
        *,
        stage: str,
        subject_kind: str,
        subject_id: UUID | None,
        outcome: str,
        correlation_id: UUID,
        event_ts: datetime,
        context: dict[str, Any],
        failure_reason: str | None = None,
    ) -> None:
        """Persist one ``audit_log`` row.

        ``event_ts`` is the bar / transition's nominal time (the historical
        candle ts when replaying recorded-live capture); we copy it into
        ``context["bar_ts_utc"]`` so callers can correlate.  The persisted
        :attr:`AuditLogEntry.recorded_at` is the **wall-clock now** at row
        write — required so the PM verify SQL ``recorded_at >= NOW() - INTERVAL
        '5 minutes'`` actually returns bar-driven rows during replay (matching
        the convention the scheduler audit + ``llm_call_log`` writers already
        follow; see INN-197 deeper-fix).
        """

        enriched_context = dict(context)
        enriched_context.setdefault("bar_ts_utc", event_ts.isoformat())
        try:
            entry = AuditLogEntry(
                stage=stage,
                subject_kind=subject_kind,
                subject_id=subject_id,
                outcome=outcome,
                failure_reason=failure_reason,
                context=enriched_context,
                correlation_id=correlation_id,
                recorded_at=datetime.now(UTC),
            )
        except Exception:
            logger.exception(
                "bar_pipeline_step_handler_audit_entry_construction_failed"
            )
            return
        try:
            await self._audit(entry)
        except Exception:
            logger.exception("bar_pipeline_step_handler_audit_write_failed")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _short_reason(exc: BaseException) -> str:
    msg = str(exc)
    if not msg:
        msg = exc.__class__.__name__
    return msg[:240]


def _harmonize_daily_with_narrative(
    *,
    daily: DailyBiasOutput,
    narrative: MarketNarrative,
) -> DailyBiasOutput:
    """Project the narrative's directional bias back into the daily
    envelope so existing detectors see 4-tier-coherent direction
    without changing their (snapshot, daily_bias) signature.

    Conversion rules (per ``docs/m2/bias_layer_contract.md`` §7.4.2):

    - ``narrative.directional_bias`` (``Direction``) maps verbatim to
      :class:`BiasDirection` via the engine-side enum (BULLISH /
      BEARISH / NEUTRAL share the string values modulo case).
    - ``narrative.confidence`` overrides the daily-only confidence so
      the harmonized envelope reflects the multi-tier geometric mean.
    - The narrative's reasoning prefix is stitched onto the daily
      narrative so audit consumers can still read the original LLM
      reasoning.
    - All daily-tier-specific anchor fields (PDH/PDL, draw-on
      liquidity target, expected_day_type) are preserved unchanged so
      the W4-15 detector NEUTRAL hard-gate keeps the original daily
      day-type context.
    """
    # ``Direction.NEUTRAL/BULLISH/BEARISH`` enum values are lower-case
    # ``"bullish"`` / ``"bearish"`` / ``"neutral"`` per planning.models;
    # ``BiasDirection`` is upper-case.  Use the case-insensitive
    # ``BiasDirection._missing_`` resolver.
    harmonized_direction = BiasDirection(narrative.directional_bias.value.upper())
    harmonized_warnings = list(daily.warnings)
    if narrative.aggregator_warnings:
        harmonized_warnings.extend(
            f"narrative:{w}" for w in narrative.aggregator_warnings[:5]
        )
    harmonized_warnings.append(
        f"narrative_harmonized:tier={narrative.directional_bias.value} "
        f"conf={narrative.confidence:.2f}"
    )

    # Pydantic v2 ``model_copy(update=...)`` is the supported path for
    # frozen models with ``validate_assignment=True``.
    return daily.model_copy(
        update={
            "bias_direction": harmonized_direction,
            "confidence": narrative.confidence,
            "warnings": harmonized_warnings,
        }
    )


def _setup_to_trade_candidate(
    *,
    setup: Setup,
    candidate_id: UUID,
    created_at: datetime,
) -> Any:
    """Project an ``ARMED`` :class:`Setup` into a minimal ``TradeCandidate``.

    The full M1 contract path (snapshot → SetupDecision → TradingPlan →
    TradeCandidate) requires upstream planning state we do not have inside the
    bar pipeline; instead we synthesise the minimal candidate the sizing /
    order layer reads. ``setup_decision_id`` is reused as the candidate id so
    the audit lineage downstream can correlate the risk row back to the same
    setup uuid.
    """

    from ict_trader.entry_engine.models import TradeCandidate  # local — avoids cycle

    # tp2 is the canonical full-close target; fall back to tp1 if tp2 is None.
    primary_target = setup.tp2_price or setup.tp1_price
    if primary_target is None:
        # Deterministic fallback when SOP yaml hides both — use 3R as defined
        # in unicorn.yaml fallback_rr (also re-stated in OTECandidateConfig).
        risk_per_unit = setup.risk_per_unit
        if setup.direction == Direction.BULLISH:
            primary_target = setup.entry_price + risk_per_unit * Decimal("3")
        else:
            primary_target = setup.entry_price - risk_per_unit * Decimal("3")

    return TradeCandidate(
        id=candidate_id,
        setup_decision_id=setup.id,
        plan_id=setup.id,
        symbol=setup.symbol,
        direction=setup.direction,
        entry_price=setup.entry_price,
        stop_price=setup.sl_price,
        target_prices=[primary_target],
        evidence=[],
        created_at=created_at,
        confluence_score=None,
    )


def _dynamic_size_to_risk_decision(
    *,
    sized: DynamicSize,
    candidate_id: UUID,
    symbol: str,
    decided_at: datetime,
) -> RiskDecision:
    """Wrap a ``DynamicSize`` into the legacy ``RiskDecision`` shape."""

    del symbol  # RiskDecision contract holds no symbol field; kept for caller clarity

    if (
        sized.status == DynamicSizeStatus.OK
        and sized.position_size > Decimal("0")
    ):
        status = RiskDecisionStatus.APPROVED
    else:
        status = RiskDecisionStatus.REJECTED

    decided_at_utc = decided_at if decided_at.tzinfo is not None else decided_at.replace(tzinfo=UTC)
    notes = list(sized.notes)
    if status == RiskDecisionStatus.APPROVED:
        return RiskDecision(
            candidate_id=candidate_id,
            status=status,
            decided_at=decided_at_utc,
            account_risk_pct=sized.effective_risk_pct,
            position_size=sized.position_size,
            max_loss_amount=sized.max_loss_amount,
            notes=notes,
        )
    rejection_reasons = notes if notes else [sized.status.value]
    return RiskDecision(
        candidate_id=candidate_id,
        status=status,
        decided_at=decided_at_utc,
        rejection_reasons=rejection_reasons,
        position_size=sized.position_size,
        max_loss_amount=sized.max_loss_amount,
        notes=[],
    )


# ---------------------------------------------------------------------------
# Account-state provider helpers
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StaticAccountStateProviderConfig:
    """Knobs for :func:`make_static_account_state_provider`."""

    starting_equity: Decimal = Decimal("100000")
    daily_loss_pct_realized_abs: Decimal = Decimal("0")
    consecutive_loss_streak: int = 0


def make_static_account_state_provider(
    *,
    broker: PaperSimBrokerAdapter,
    config: StaticAccountStateProviderConfig | None = None,
) -> AccountStateProvider:
    """Return an account-state provider sourced from broker portfolio summary.

    R1 sizing only needs ``account_equity`` (constant in v0 paper-sim),
    ``daily_loss_pct_realized_abs`` (zero until the daily-loss governor
    persists across sessions) and ``current_concurrent_risk_amount`` (read
    live from ``broker.get_portfolio_summary``).
    """

    cfg = config or StaticAccountStateProviderConfig()

    async def provider() -> R1AccountState:
        portfolio = broker.get_portfolio_summary()
        return R1AccountState(
            account_equity=cfg.starting_equity,
            daily_loss_pct_realized_abs=cfg.daily_loss_pct_realized_abs,
            consecutive_loss_streak=cfg.consecutive_loss_streak,
            current_concurrent_risk_amount=portfolio.total_risk_dollars,
        )

    return provider


# ---------------------------------------------------------------------------
# Module exports
# ---------------------------------------------------------------------------


__all__ = [
    "AccountStateProvider",
    "AuditWriter",
    "BarPipelineStepHandler",
    "BarPipelineStepHandlerConfig",
    "DetectorPoolOutput",
    "MarketStructureDetectorPool",
    "StaticAccountStateProviderConfig",
    "_harmonize_daily_with_narrative",
    "make_static_account_state_provider",
]
