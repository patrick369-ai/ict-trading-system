"""Engine registry — wires the 4 bias engines + Narrative Aggregator.

Per ``docs/m2/bias_backtest_harness_contract.md`` §4.2 + §6.4 each
:class:`BiasEngineSpec` declares the critical fields that gate the 80%
accuracy threshold. The four LLM-backed engines (daily / weekly /
session / intraday) follow the same template: an adapter narrows the
Protocol's ``BaseModel``-typed ``run`` into the engine's concrete input
type, and a factory wires the recorded LLM client into the engine's
``llm_client`` slot.

Narrative Aggregator wiring (INN-186):
    Aggregator is a deterministic pure function (``bias_layer_contract.md``
    §1.3.8) that takes 4 separate engine outputs rather than a single
    Pydantic input. To slot it into the per-engine harness CLI we wrap
    the four-arg ``aggregate(...)`` call behind a ``BiasEngineProtocol``
    adapter and bundle the four engine outputs (plus ``current_ts`` /
    ``snapshot_id`` / ``instrument``) into a single
    :class:`AggregatorBundleInput` model so ``input.json`` carries the
    full state. The recorded LLM client is accepted but never consumed
    (aggregator does not dispatch to any LLM); its placeholder lives in
    each fixture's ``recorded_llm.json`` for layout-uniformity reasons
    only — see ``recorded_llm.py`` ``narrative_aggregator`` tier comment.
    The full 5-tuple aggregator-pair runner described in
    ``bias_backtest_harness_contract.md`` §6.3 is deferred to v0.1+; this
    seed-corpus shim covers the §1.3 harness-wire DoD without locking in
    the v0.1+ design.

CCR boundary: critical_field_names per engine are spec §4.2 / §6.4
locks. Any change to that tuple requires harness_version bump + spec
revision.
"""

from __future__ import annotations

from datetime import datetime
from typing import cast
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from ict_trader.adapters.llm import LLMClient
from ict_trader.bias_engine import (
    AggregatorConfig,
    DailyBiasEngine,
    DailyBiasInput,
    DailyBiasOutput,
    IntradayBiasEngine,
    IntradayBiasInput,
    IntradayBiasOutput,
    NarrativeAggregator,
    SessionBiasEngine,
    SessionBiasInput,
    SessionBiasOutput,
    WeeklyBiasEngine,
    WeeklyBiasInput,
    WeeklyBiasOutput,
)
from ict_trader.planning.models import MarketNarrative

from .protocol import BiasEngineProtocol, BiasEngineSpec
from .recorded_provider import RecordedResponseLLMClient

# ---------------------------------------------------------------------------
# Daily — Sprint 1.B v0 wired
# ---------------------------------------------------------------------------


class _DailyBiasEngineAdapter:
    """Wrap ``DailyBiasEngine`` so its ``run`` matches :class:`BiasEngineProtocol`.

    The Protocol's ``run`` is typed as ``(BaseModel) -> BaseModel`` (the
    harness only knows the abstract shape); ``DailyBiasEngine.run`` is
    typed as ``(DailyBiasInput) -> DailyBiasOutput``. Both are runtime-
    compatible (DailyBiasInput is a BaseModel; DailyBiasOutput is a
    BaseModel) but mypy treats Protocol method signatures invariantly.
    The adapter narrows at runtime + relaxes at the type level.
    """

    def __init__(self, *, inner: DailyBiasEngine) -> None:
        self._inner = inner

    async def run(self, input_data: BaseModel, /) -> BaseModel:
        if not isinstance(input_data, DailyBiasInput):
            raise TypeError(
                f"DailyBiasEngine expects DailyBiasInput; got {type(input_data).__name__}"
            )
        return await self._inner.run(input_data)


def _daily_factory(client: RecordedResponseLLMClient) -> BiasEngineProtocol:
    """Build a ``DailyBiasEngine`` slotted with the recorded LLM client.

    ``DailyBiasEngine.__init__`` type-hints ``llm_client: LLMClient``;
    :class:`RecordedResponseLLMClient` duck-types only ``complete()`` and
    intentionally does not subclass ``LLMClient`` (which would drag in a
    full provider chain). Spec §3.1 explicitly accepts this duck-typed
    injection — we cast at the boundary so type-checkers see what's
    actually safe.
    """
    inner = DailyBiasEngine(llm_client=cast(LLMClient, client))
    return _DailyBiasEngineAdapter(inner=inner)


_DAILY_SPEC = BiasEngineSpec(
    name="daily",
    input_type=DailyBiasInput,
    output_type=DailyBiasOutput,
    critical_field_names=("bias_direction", "expected_day_type"),
    engine_factory=_daily_factory,
)


# ---------------------------------------------------------------------------
# Weekly — INN-186 §1.3 harness wire
# ---------------------------------------------------------------------------


class _WeeklyBiasEngineAdapter:
    """Wrap ``WeeklyBiasEngine`` to match :class:`BiasEngineProtocol`."""

    def __init__(self, *, inner: WeeklyBiasEngine) -> None:
        self._inner = inner

    async def run(self, input_data: BaseModel, /) -> BaseModel:
        if not isinstance(input_data, WeeklyBiasInput):
            raise TypeError(
                f"WeeklyBiasEngine expects WeeklyBiasInput; got {type(input_data).__name__}"
            )
        return await self._inner.run(input_data)


def _weekly_factory(client: RecordedResponseLLMClient) -> BiasEngineProtocol:
    inner = WeeklyBiasEngine(llm_client=cast(LLMClient, client))
    return _WeeklyBiasEngineAdapter(inner=inner)


_WEEKLY_SPEC = BiasEngineSpec(
    name="weekly",
    input_type=WeeklyBiasInput,
    output_type=WeeklyBiasOutput,
    # Spec §4.2 row 2 lock — direction + matched profile + price position.
    critical_field_names=(
        "bias_direction",
        "matched_weekly_profile",
        "current_price_position",
    ),
    engine_factory=_weekly_factory,
)


# ---------------------------------------------------------------------------
# Session — INN-186 §1.3 harness wire
# ---------------------------------------------------------------------------


class _SessionBiasEngineAdapter:
    """Wrap ``SessionBiasEngine`` to match :class:`BiasEngineProtocol`."""

    def __init__(self, *, inner: SessionBiasEngine) -> None:
        self._inner = inner

    async def run(self, input_data: BaseModel, /) -> BaseModel:
        if not isinstance(input_data, SessionBiasInput):
            raise TypeError(
                f"SessionBiasEngine expects SessionBiasInput; "
                f"got {type(input_data).__name__}"
            )
        return await self._inner.run(input_data)


def _session_factory(client: RecordedResponseLLMClient) -> BiasEngineProtocol:
    inner = SessionBiasEngine(llm_client=cast(LLMClient, client))
    return _SessionBiasEngineAdapter(inner=inner)


_SESSION_SPEC = BiasEngineSpec(
    name="session",
    input_type=SessionBiasInput,
    output_type=SessionBiasOutput,
    # Spec §4.2 row 3 lock — direction + session label (engine forces the
    # session label to ``input.session_to_analyze`` post-parse, so the
    # critical comparison gates against caller intent rather than LLM
    # invention).
    critical_field_names=("bias_direction", "session"),
    engine_factory=_session_factory,
)


# ---------------------------------------------------------------------------
# Intraday — INN-186 §1.3 harness wire
# ---------------------------------------------------------------------------


class _IntradayBiasEngineAdapter:
    """Wrap ``IntradayBiasEngine`` to match :class:`BiasEngineProtocol`."""

    def __init__(self, *, inner: IntradayBiasEngine) -> None:
        self._inner = inner

    async def run(self, input_data: BaseModel, /) -> BaseModel:
        if not isinstance(input_data, IntradayBiasInput):
            raise TypeError(
                f"IntradayBiasEngine expects IntradayBiasInput; "
                f"got {type(input_data).__name__}"
            )
        return await self._inner.run(input_data)


def _intraday_factory(client: RecordedResponseLLMClient) -> BiasEngineProtocol:
    inner = IntradayBiasEngine(llm_client=cast(LLMClient, client))
    return _IntradayBiasEngineAdapter(inner=inner)


_INTRADAY_SPEC = BiasEngineSpec(
    name="intraday",
    input_type=IntradayBiasInput,
    output_type=IntradayBiasOutput,
    # Spec §4.2 row 4 lock — direction + matched profile + entry models.
    critical_field_names=(
        "bias_direction",
        "matched_daily_profile",
        "recommended_entry_models",
    ),
    engine_factory=_intraday_factory,
)


# ---------------------------------------------------------------------------
# Aggregator — INN-186 §1.3 harness wire (deterministic, no LLM)
# ---------------------------------------------------------------------------


class AggregatorBundleInput(BaseModel):
    """Single-input bundle that pivots ``NarrativeAggregator.aggregate`` args.

    The aggregator's ``aggregate(...)`` takes four separate engine output
    arguments plus ``current_ts`` / ``snapshot_id`` / ``instrument``. The
    harness :class:`BiasEngineProtocol` expects one Pydantic input per
    ``run`` call — bundling the four engine outputs into this model lets
    the per-engine fixture pattern (``input.json`` carries the full state)
    cover aggregator without forking the runner. ``daily_bias`` etc. are
    optional so a fixture can exercise the missing-required fail-closed
    path (aggregator returns ``None``) once the v0.1+ pair-runner adds
    that scenario type — in v0 every aggregator fixture is expected to
    supply the engines its ``current_ts`` window requires (§7.5).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    current_ts: datetime
    snapshot_id: UUID
    instrument: str = "NQ"
    daily_bias: DailyBiasOutput | None = None
    weekly_bias: WeeklyBiasOutput | None = None
    session_bias: SessionBiasOutput | None = None
    intraday_bias: IntradayBiasOutput | None = None


class _NarrativeAggregatorAdapter:
    """Wrap ``NarrativeAggregator.aggregate`` behind :class:`BiasEngineProtocol`.

    The Protocol's ``run`` is async; ``aggregate(...)`` is sync (per
    ``bias_layer_contract.md`` §1.3.8 — deterministic pure function).
    The adapter awaits nothing; it just decomposes the bundle, calls
    ``aggregate`` synchronously, and returns the result. When the
    aggregator returns ``None`` (required-engine fail-closed per §7.5)
    the adapter raises so the harness's per-fixture ``_UnexpectedHarnessError``
    promotes the fixture to a blocker — current seed fixtures are
    happy-path so this branch is unused; v0.1+ pair-runner will introduce
    a dedicated ``expected_outcome=fail_closed`` ground-truth schema
    (spec §6.2) instead of treating None as a structural error.
    """

    def __init__(self, *, inner: NarrativeAggregator) -> None:
        self._inner = inner

    async def run(self, input_data: BaseModel, /) -> BaseModel:
        if not isinstance(input_data, AggregatorBundleInput):
            raise TypeError(
                f"NarrativeAggregator expects AggregatorBundleInput; "
                f"got {type(input_data).__name__}"
            )
        narrative = self._inner.aggregate(
            daily_bias=input_data.daily_bias,
            weekly_bias=input_data.weekly_bias,
            session_bias=input_data.session_bias,
            intraday_bias=input_data.intraday_bias,
            current_ts=input_data.current_ts,
            snapshot_id=input_data.snapshot_id,
            instrument=input_data.instrument,
        )
        if narrative is None:
            raise RuntimeError(
                "NarrativeAggregator returned None (required-engine "
                "fail-closed per bias_layer_contract.md §7.5). v0 seed "
                "fixtures must supply every engine the current_ts window "
                "requires; the dedicated fail-closed scenario is owned by "
                "the v0.1+ aggregator pair-runner (spec §6.2)."
            )
        return narrative


def _aggregator_factory(client: RecordedResponseLLMClient) -> BiasEngineProtocol:
    """Build a ``NarrativeAggregator``; the recorded LLM client is unused.

    Aggregator is deterministic and never dispatches to the LLM transport
    (``bias_layer_contract.md`` §1.3.8). The ``recorded_llm.json`` payload
    is a structural placeholder required by the per-engine 3-file fixture
    layout — see ``recorded_llm.py`` ``narrative_aggregator`` tier comment.
    The argument is accepted so the factory signature matches the
    :class:`EngineFactory` Protocol; it is intentionally discarded here.
    """
    del client
    inner = NarrativeAggregator(config=AggregatorConfig())
    return _NarrativeAggregatorAdapter(inner=inner)


_AGGREGATOR_SPEC = BiasEngineSpec(
    name="aggregator",
    input_type=AggregatorBundleInput,
    output_type=MarketNarrative,
    # Spec §6.4 critical fields — directional_bias and market_regime are
    # the two top-level enum locks the harness can compare without
    # reaching into ``session_state.session`` / ``session_state.permission``
    # (which the per-engine comparator dispatch table does not yet support
    # — those nested locks land with the v0.1+ aggregator pair-runner).
    # ``directional_bias`` errors are paper-trade-direction errors; spec
    # §6.4 row 1 calls these "硬闸 critical".
    critical_field_names=("directional_bias", "market_regime"),
    engine_factory=_aggregator_factory,
)


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


ENGINE_REGISTRY: dict[str, BiasEngineSpec] = {
    "daily": _DAILY_SPEC,
    "weekly": _WEEKLY_SPEC,
    "session": _SESSION_SPEC,
    "intraday": _INTRADAY_SPEC,
    "aggregator": _AGGREGATOR_SPEC,
}


__all__ = [
    "ENGINE_REGISTRY",
    "AggregatorBundleInput",
]
