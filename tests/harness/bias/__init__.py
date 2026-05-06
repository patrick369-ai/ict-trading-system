"""Bias backtest harness — replay-driven 80% accuracy gate runner.

Owner: ``ict-qa-replay``.
Spec: ``docs/m2/bias_backtest_harness_contract.md`` (L5 lock).
Issue: ``INN-167`` ([Implement] M2 BiasHarness QaReplay B5HarnessRunner).

Public surface (re-exported from sub-modules):

* :class:`BiasEngineProtocol` — engine call signature locked across B1-B4
  (``async def run(input_data) -> output``); harness depends only on this.
* :class:`BiasEngineSpec` — registration shape: name + input/output Pydantic
  types + critical field tuple + factory taking ``RecordedResponseLLMClient``.
* :class:`BiasGroundTruth` — YAML-backed manual label envelope.
* :class:`BiasRecordedLLM` — sanitized recorded LLM response payload.
* :class:`BiasBacktestFixture` / :class:`BiasBacktestFixtureSet` — fixture
  loaders that fail-closed on malformed triples (``input.json`` /
  ``recorded_llm.json`` / ``ground_truth.yaml``).
* :class:`RecordedResponseLLMClient` — duck-types ``LLMClient.complete`` and
  always returns the fixture's recorded text (no real LLM, ever).
* :class:`BiasBacktestHarness` / :class:`BiasBacktestConfig` — async runner
  emitting :class:`BiasBacktestReport` with the per-engine 80% gate decision.
* :class:`registry.ENGINE_REGISTRY` — known engine specs (only ``daily`` is
  wired today; the other three slots are placeholders pending B1-B4 merge).

The harness is the QA-side equivalent of ``src/ict_trader/bias_backtest/``
(production module, owned by ``ict-trading-flow`` per spec §12.1). It lives
under ``tests/`` because its sole runtime is CI / nightly QA jobs.
"""

from .comparators import (
    FieldMismatch,
    compare_critical_field,
    compare_decimal_with_tolerance,
    compare_enum_strict,
    compare_set_match,
    compare_str_strict,
)
from .fixtures import (
    BiasBacktestFixture,
    BiasBacktestFixtureSet,
    FixtureLoadError,
)
from .ground_truth import (
    GROUND_TRUTH_SCHEMA_VERSION,
    BiasGroundTruth,
    GroundTruthLabelMethod,
)
from .protocol import BiasEngineProtocol, BiasEngineSpec
from .recorded_llm import (
    RECORDED_LLM_SCHEMA_VERSION,
    BiasRecordedLLM,
)
from .recorded_provider import RecordedResponseLLMClient
from .report import (
    BiasBacktestFailureCase,
    BiasBacktestReport,
    EngineBacktestSummary,
    FieldBreakdown,
    FixtureOutcome,
)
from .runner import BiasBacktestConfig, BiasBacktestHarness

__all__ = [
    "GROUND_TRUTH_SCHEMA_VERSION",
    "RECORDED_LLM_SCHEMA_VERSION",
    "BiasBacktestConfig",
    "BiasBacktestFailureCase",
    "BiasBacktestFixture",
    "BiasBacktestFixtureSet",
    "BiasBacktestHarness",
    "BiasBacktestReport",
    "BiasEngineProtocol",
    "BiasEngineSpec",
    "BiasGroundTruth",
    "BiasRecordedLLM",
    "EngineBacktestSummary",
    "FieldBreakdown",
    "FieldMismatch",
    "FixtureLoadError",
    "FixtureOutcome",
    "GroundTruthLabelMethod",
    "RecordedResponseLLMClient",
    "compare_critical_field",
    "compare_decimal_with_tolerance",
    "compare_enum_strict",
    "compare_set_match",
    "compare_str_strict",
]
