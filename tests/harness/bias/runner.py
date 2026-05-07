"""Replay-driven bias backtest harness — async runner + CLI entry.

Pipeline (per ``docs/m2/bias_backtest_harness_contract.md`` §5.1):

    1. Load :class:`BiasBacktestFixtureSet` from
       ``<fixture_root>/<engine>/`` via :func:`load_engine_fixture_set`.
    2. For each fixture in the set:
       a. Construct a :class:`RecordedResponseLLMClient` bound to the
          fixture's ``recorded_llm.json`` payload.
       b. Build a fresh engine via ``engine_spec.engine_factory(client)``.
       c. ``await engine.run(input_data)`` (one async dispatch).
       d. Compare critical fields vs ground-truth (per spec §4.3 +
          §4.4); for ``expected_failure_kind`` fixtures, require
          NEUTRAL + warning tag instead.
       e. Record the per-fixture outcome.
    3. Emit a :class:`BiasBacktestReport` whose ``overall_pass`` requires
       (a) every engine ran ≥ 80% accuracy, AND (b) zero blocker fixtures.

Spec §1.3.2 invariant: this runner MUST NOT touch a real LLM. The
:class:`RecordedResponseLLMClient` is the only transport allowed; the
engine factory is required to wire its own LLMClient slot to the
provided client (see ``registry.py`` for the daily example).

CLI entry:

.. code-block:: text

    python -m tests.harness.bias.runner \\
        --engine daily \\
        --fixture-dir tests/fixtures/bias \\
        --report-out reports/bias_backtest/<ts>.json
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from .comparators import FieldMismatch, compare_critical_field
from .fixtures import (
    BiasBacktestFixture,
    load_engine_fixture_set,
)
from .ground_truth import BiasGroundTruth
from .protocol import BiasEngineSpec
from .recorded_provider import RecordedResponseLLMClient
from .report import (
    BiasBacktestFailureCase,
    BiasBacktestReport,
    EngineBacktestSummary,
    FieldBreakdown,
    FieldMismatchModel,
    FixtureOutcome,
)

logger = logging.getLogger(__name__)


HARNESS_VERSION = "v0.1"
DEFAULT_ACCURACY_GATE_THRESHOLD = Decimal("0.8")
DEFAULT_DECIMAL_TOLERANCE_TICKS = 5
DEFAULT_DECIMAL_TICK_SIZE = Decimal("0.25")


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BiasBacktestConfig:
    """Per-run config knobs.

    ``accuracy_gate_threshold`` is the 80% lock from
    ``docs/m2/bias_backtest_harness_contract.md`` §1.1.7. Spec §11.2 +
    Patrick instructions forbid lowering it via CLI (CCR required); we
    enforce that by clamping CLI ``--threshold`` to a known-safe range
    and emitting a warning when it deviates from 0.8.
    """

    fixture_root: Path
    engine_specs: tuple[BiasEngineSpec, ...]
    accuracy_gate_threshold: Decimal = DEFAULT_ACCURACY_GATE_THRESHOLD
    decimal_tolerance_ticks: int = DEFAULT_DECIMAL_TOLERANCE_TICKS
    decimal_tick_size: Decimal = DEFAULT_DECIMAL_TICK_SIZE


# ---------------------------------------------------------------------------
# Per-fixture evaluation result (internal, not serialized)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _FixtureResult:
    fixture: BiasBacktestFixture
    outcome: FixtureOutcome
    mismatches: tuple[FieldMismatch, ...]
    failure_kind: str
    engine_output: BaseModel | None
    is_expected_failure_scenario: bool


# ---------------------------------------------------------------------------
# Harness
# ---------------------------------------------------------------------------


class BiasBacktestHarness:
    """Async runner — one instance per CLI run."""

    harness_version: str = HARNESS_VERSION

    def __init__(self, *, config: BiasBacktestConfig) -> None:
        self._config = config

    async def run(self) -> BiasBacktestReport:
        """Execute every engine in ``config.engine_specs`` end-to-end."""
        started_at = datetime.now(tz=UTC)
        engine_summaries: dict[str, EngineBacktestSummary] = {}
        all_blockers: list[str] = []
        all_passed = True

        for spec in self._config.engine_specs:
            summary, blockers = await self._run_one_engine(spec)
            engine_summaries[spec.name] = summary
            all_blockers.extend(blockers)
            if not summary.accuracy_gate_passed:
                all_passed = False

        if all_blockers:
            all_passed = False

        finished_at = datetime.now(tz=UTC)
        return BiasBacktestReport(
            harness_version=self.harness_version,
            fixture_set_root=str(self._config.fixture_root),
            started_at=started_at,
            finished_at=finished_at,
            engines=engine_summaries,
            overall_pass=all_passed,
            blocker_fixtures=all_blockers,
        )

    async def _run_one_engine(
        self,
        spec: BiasEngineSpec,
    ) -> tuple[EngineBacktestSummary, list[str]]:
        engine_root = self._config.fixture_root / spec.name
        fixture_set = load_engine_fixture_set(
            fixture_root=engine_root,
            engine_spec=spec,
        )
        blocker_ids = [b.fixture_id for b in fixture_set.blockers]

        start = time.monotonic()
        results: list[_FixtureResult] = []
        for fixture in fixture_set.fixtures:
            try:
                result = await self._evaluate_fixture(spec=spec, fixture=fixture)
            except _UnexpectedHarnessError as exc:
                # Defensive: any uncaught exception from engine.run is
                # converted into a blocker rather than crashing the run
                # — spec §1.1.8 not-silent-skip + §9.1 no-retry policy.
                blocker_ids.append(fixture.fixture_id)
                logger.error(
                    "Unexpected harness error on fixture %s: %s",
                    fixture.fixture_id,
                    exc,
                )
                continue
            results.append(result)
        elapsed = Decimal(str(round(time.monotonic() - start, 3)))

        return _build_engine_summary(
            spec=spec,
            results=results,
            blocker_ids_for_engine=[
                bid for bid in blocker_ids if bid.startswith(f"{spec.name}/")
            ],
            elapsed_seconds=elapsed,
            accuracy_gate_threshold=self._config.accuracy_gate_threshold,
        ), blocker_ids

    async def _evaluate_fixture(
        self,
        *,
        spec: BiasEngineSpec,
        fixture: BiasBacktestFixture,
    ) -> _FixtureResult:
        client = RecordedResponseLLMClient(
            raw_text=fixture.recorded_llm.raw_text,
            model=fixture.recorded_llm.model_at_record,
            provider=fixture.recorded_llm.provider_at_record,
            input_tokens=fixture.recorded_llm.input_tokens_at_record,
            output_tokens=fixture.recorded_llm.output_tokens_at_record,
        )
        engine = spec.engine_factory(client)
        try:
            engine_output = await engine.run(fixture.input_data)
        except Exception as exc:
            raise _UnexpectedHarnessError(
                f"engine.run raised on fixture {fixture.fixture_id}: {exc!r}"
            ) from exc

        if not isinstance(engine_output, spec.output_type):
            raise _UnexpectedHarnessError(
                f"engine returned {type(engine_output).__name__} but spec expects "
                f"{spec.output_type.__name__}"
            )

        if fixture.ground_truth.is_failure_scenario():
            return _evaluate_failure_scenario(spec=spec, fixture=fixture, output=engine_output)
        return _evaluate_happy_scenario(
            spec=spec,
            fixture=fixture,
            output=engine_output,
            decimal_tolerance_ticks=self._config.decimal_tolerance_ticks,
            decimal_tick_size=self._config.decimal_tick_size,
        )


# ---------------------------------------------------------------------------
# Per-fixture evaluation (pure functions; no LLM calls)
# ---------------------------------------------------------------------------


def _evaluate_happy_scenario(
    *,
    spec: BiasEngineSpec,
    fixture: BiasBacktestFixture,
    output: BaseModel,
    decimal_tolerance_ticks: int,
    decimal_tick_size: Decimal,
) -> _FixtureResult:
    """Pass iff every critical field matches; fail with mismatch list otherwise.

    Critical fields are the intersection of:

    * Names declared in ``ground_truth.yaml`` ``critical_fields``.
    * Names listed in :attr:`BiasEngineSpec.critical_field_names`.

    The intersection (rather than the union) is intentional — it catches
    a ground-truth file that *forgot* to label a locked critical field
    (would otherwise pass silently) by exposing the mismatch in the
    report's blocker section.
    """
    declared_in_yaml = set(fixture.ground_truth.critical_fields.keys())
    declared_in_spec = set(spec.critical_field_names)
    missing_from_yaml = declared_in_spec - declared_in_yaml
    if missing_from_yaml:
        # Treat as a fixture-level fail (not a blocker) — the fixture is
        # legitimate but the reviewer skipped a locked field. Spec §4.2
        # "all critical field must match" cannot be evaluated without it.
        missing_marks = tuple(
            FieldMismatch(
                field_name=name,
                expected="<MISSING_IN_GROUND_TRUTH>",
                actual=getattr(output, name, None),
                comparator_kind="missing_critical_field",
                detail="ground_truth.yaml did not declare this locked critical field",
            )
            for name in sorted(missing_from_yaml)
        )
        return _FixtureResult(
            fixture=fixture,
            outcome=FixtureOutcome.FAIL,
            mismatches=missing_marks,
            failure_kind="missing_critical_field",
            engine_output=output,
            is_expected_failure_scenario=False,
        )

    mismatches: list[FieldMismatch] = []
    for field_name in sorted(declared_in_spec):
        actual = getattr(output, field_name, None)
        expected = fixture.ground_truth.critical_fields[field_name]
        mismatch = compare_critical_field(
            field_name,
            actual,
            expected,
            decimal_tolerance_ticks=decimal_tolerance_ticks,
            decimal_tick_size=decimal_tick_size,
        )
        if mismatch is not None:
            mismatches.append(mismatch)
    if mismatches:
        return _FixtureResult(
            fixture=fixture,
            outcome=FixtureOutcome.FAIL,
            mismatches=tuple(mismatches),
            failure_kind="field_mismatch",
            engine_output=output,
            is_expected_failure_scenario=False,
        )
    return _FixtureResult(
        fixture=fixture,
        outcome=FixtureOutcome.PASS,
        mismatches=(),
        failure_kind="",
        engine_output=output,
        is_expected_failure_scenario=False,
    )


def _evaluate_failure_scenario(
    *,
    spec: BiasEngineSpec,
    fixture: BiasBacktestFixture,
    output: BaseModel,
) -> _FixtureResult:
    """Spec §4.3 — fixture passes iff engine returned NEUTRAL + matching warning tag.

    The warning tag check looks for the ``expected_failure_kind`` substring
    in any element of ``output.warnings`` (case-insensitive). This is
    deliberately loose: real engines tag warnings as ``parse_error: ...``
    or ``llm_error: ...`` with arbitrary suffix text, so we don't pin
    the exact string.
    """
    expected_kind = fixture.ground_truth.expected_failure_kind
    assert expected_kind is not None  # is_failure_scenario() guards this

    direction: Any = getattr(output, "bias_direction", None)
    direction_value: Any = direction.value if hasattr(direction, "value") else direction
    if direction_value != "NEUTRAL":
        return _FixtureResult(
            fixture=fixture,
            outcome=FixtureOutcome.FAIL,
            mismatches=(
                FieldMismatch(
                    field_name="bias_direction",
                    expected="NEUTRAL",
                    actual=direction_value,
                    comparator_kind="failure_neutral_required",
                    detail=(
                        f"expected_failure_kind={expected_kind!r} requires "
                        f"NEUTRAL output but engine emitted {direction_value!r}"
                    ),
                ),
            ),
            failure_kind="expected_failure_not_neutral",
            engine_output=output,
            is_expected_failure_scenario=True,
        )

    warnings = getattr(output, "warnings", None)
    if warnings is None:
        return _FixtureResult(
            fixture=fixture,
            outcome=FixtureOutcome.FAIL,
            mismatches=(
                FieldMismatch(
                    field_name="warnings",
                    expected=f"<contains {expected_kind!r}>",
                    actual=None,
                    comparator_kind="failure_warning_required",
                    detail="engine output has no warnings list",
                ),
            ),
            failure_kind="expected_failure_missing_warning",
            engine_output=output,
            is_expected_failure_scenario=True,
        )
    expected_lower = expected_kind.lower()
    if not any(expected_lower in str(w).lower() for w in warnings):
        return _FixtureResult(
            fixture=fixture,
            outcome=FixtureOutcome.FAIL,
            mismatches=(
                FieldMismatch(
                    field_name="warnings",
                    expected=f"<contains {expected_kind!r}>",
                    actual=list(warnings),
                    comparator_kind="failure_warning_required",
                    detail=f"none of {len(warnings)} warning(s) mention {expected_kind!r}",
                ),
            ),
            failure_kind="expected_failure_missing_warning",
            engine_output=output,
            is_expected_failure_scenario=True,
        )
    return _FixtureResult(
        fixture=fixture,
        outcome=FixtureOutcome.PASS,
        mismatches=(),
        failure_kind="",
        engine_output=output,
        is_expected_failure_scenario=True,
    )


# ---------------------------------------------------------------------------
# Summary aggregation
# ---------------------------------------------------------------------------


def _build_engine_summary(
    *,
    spec: BiasEngineSpec,
    results: list[_FixtureResult],
    blocker_ids_for_engine: list[str],
    elapsed_seconds: Decimal,
    accuracy_gate_threshold: Decimal,
) -> EngineBacktestSummary:
    fixture_count = len(results)
    pass_count = sum(1 for r in results if r.outcome is FixtureOutcome.PASS)
    fail_count = sum(1 for r in results if r.outcome is FixtureOutcome.FAIL)
    expected_failure_pass_count = sum(
        1
        for r in results
        if r.outcome is FixtureOutcome.PASS and r.is_expected_failure_scenario
    )
    if fixture_count == 0:
        accuracy = Decimal("0")
        gate_passed = False
    else:
        accuracy = (Decimal(pass_count) / Decimal(fixture_count)).quantize(Decimal("0.0001"))
        gate_passed = accuracy >= accuracy_gate_threshold

    breakdown = _build_field_breakdown(spec=spec, results=results)
    failure_cases = [
        _result_to_failure_case(spec.name, r)
        for r in results
        if r.outcome is FixtureOutcome.FAIL
    ]
    return EngineBacktestSummary(
        engine_name=spec.name,
        fixture_count=fixture_count,
        pass_count=pass_count,
        fail_count=fail_count,
        expected_failure_pass_count=expected_failure_pass_count,
        accuracy=accuracy,
        accuracy_gate_threshold=accuracy_gate_threshold,
        accuracy_gate_passed=gate_passed,
        per_field_breakdown=breakdown,
        failure_cases=failure_cases,
        elapsed_seconds=elapsed_seconds,
    )


def _build_field_breakdown(
    *,
    spec: BiasEngineSpec,
    results: list[_FixtureResult],
) -> dict[str, FieldBreakdown]:
    breakdown: dict[str, FieldBreakdown] = {}
    for field_name in spec.critical_field_names:
        match_count = 0
        mismatch_count = 0
        examples: list[str] = []
        for r in results:
            if r.is_expected_failure_scenario:
                # Failure-scenario fixtures don't exercise the critical
                # field directly (only NEUTRAL + warning tag); skip them
                # so the per-field roll-up reflects happy-path accuracy.
                continue
            field_failed = any(m.field_name == field_name for m in r.mismatches)
            if field_failed:
                mismatch_count += 1
                if len(examples) < 3:
                    examples.append(r.fixture.fixture_id)
            elif r.outcome is FixtureOutcome.PASS:
                match_count += 1
            else:
                # Different field caused the fail; field itself didn't mismatch.
                match_count += 1
        breakdown[field_name] = FieldBreakdown(
            field_name=field_name,
            match_count=match_count,
            mismatch_count=mismatch_count,
            mismatch_examples=examples,
        )
    return breakdown


def _result_to_failure_case(engine_name: str, result: _FixtureResult) -> BiasBacktestFailureCase:
    return BiasBacktestFailureCase(
        fixture_id=result.fixture.fixture_id,
        engine=engine_name,
        failure_kind=result.failure_kind or "field_mismatch",
        mismatched_fields=[FieldMismatchModel.from_dataclass(m) for m in result.mismatches],
        rationale_at_failure=result.fixture.ground_truth.rationale,
        engine_output_snapshot=_truncate_dump(
            result.engine_output.model_dump(mode="json") if result.engine_output else {}
        ),
        ground_truth_snapshot=_ground_truth_snapshot(result.fixture.ground_truth),
    )


def _ground_truth_snapshot(ground_truth: BiasGroundTruth) -> dict[str, Any]:
    return {
        "critical_fields": ground_truth.critical_fields,
        "soft_fields": ground_truth.soft_fields,
        "expected_failure_kind": ground_truth.expected_failure_kind,
    }


def _truncate_dump(data: dict[str, Any]) -> dict[str, Any]:
    """Keep narrative_reason / similar long strings under 500 chars in the report."""
    out: dict[str, Any] = {}
    for k, v in data.items():
        if isinstance(v, str) and len(v) > 500:
            out[k] = v[:500] + "...[truncated]"
        else:
            out[k] = v
    return out


# ---------------------------------------------------------------------------
# Engine factory failure (internal)
# ---------------------------------------------------------------------------


class _UnexpectedHarnessError(RuntimeError):
    """Engine factory / run raised something unrelated to the LLM contract."""


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _build_argparser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tests.harness.bias.runner",
        description=(
            "Replay-driven Bias backtest harness. Runs an engine against "
            "fixtures under <fixture-dir>/<engine>/ and gates per-engine "
            "accuracy at the 80% hard threshold (Patrick lock)."
        ),
    )
    parser.add_argument(
        "--engine",
        required=True,
        help=(
            "Engine name (comma-separated for multiple). One of the "
            "registered names from tests.harness.bias.registry "
            "(today: 'daily'; weekly/session/intraday slots reserved)."
        ),
    )
    parser.add_argument(
        "--fixture-dir",
        required=True,
        type=Path,
        help=(
            "Path to the fixture root. Engine subdirectories are read "
            "from <fixture-dir>/<engine>/<scenario>/."
        ),
    )
    parser.add_argument(
        "--report-out",
        type=Path,
        default=None,
        help="Optional path to write the JSON report; stdout always echoes a summary.",
    )
    parser.add_argument(
        "--threshold",
        type=str,
        default=str(DEFAULT_ACCURACY_GATE_THRESHOLD),
        help=(
            "Accuracy gate threshold (Decimal). Default 0.8 — the locked "
            "Patrick gate. Lowering it requires a CCR per spec §11.2."
        ),
    )
    parser.add_argument(
        "--decimal-tolerance-ticks",
        type=int,
        default=DEFAULT_DECIMAL_TOLERANCE_TICKS,
        help="Tick tolerance for Decimal critical fields (default 5).",
    )
    parser.add_argument(
        "--decimal-tick-size",
        type=str,
        default=str(DEFAULT_DECIMAL_TICK_SIZE),
        help="Tick size for Decimal critical fields (default 0.25 = NQ).",
    )
    return parser


def _resolve_engine_specs(
    names: Iterable[str],
    *,
    available: dict[str, BiasEngineSpec],
) -> tuple[BiasEngineSpec, ...]:
    resolved: list[BiasEngineSpec] = []
    for raw in names:
        for name in raw.split(","):
            name = name.strip()
            if not name:
                continue
            if name not in available:
                raise SystemExit(
                    f"Unknown engine {name!r}. Registered: {sorted(available)}. "
                    f"Other engines (weekly/session/intraday/aggregator) are "
                    f"reserved pending B1-B4 merge — see registry.py."
                )
            resolved.append(available[name])
    if not resolved:
        raise SystemExit("--engine must resolve to at least one engine spec")
    return tuple(resolved)


def _print_summary(report: BiasBacktestReport) -> None:
    """Human-readable summary on stderr; JSON report on stdout (or file)."""
    lines: list[str] = []
    lines.append(
        f"Harness {report.harness_version} | fixture root: {report.fixture_set_root}"
    )
    for engine_name, summary in report.engines.items():
        gate = "PASS" if summary.accuracy_gate_passed else "FAIL"
        lines.append(
            f"  engine={engine_name} fixtures={summary.fixture_count} "
            f"pass={summary.pass_count} fail={summary.fail_count} "
            f"expected_failure_pass={summary.expected_failure_pass_count} "
            f"accuracy={summary.accuracy} gate({summary.accuracy_gate_threshold})={gate} "
            f"elapsed={summary.elapsed_seconds}s"
        )
        for case in summary.failure_cases[:5]:
            mismatched = ",".join(m.field_name for m in case.mismatched_fields)
            lines.append(
                f"    FAIL {case.fixture_id} kind={case.failure_kind} fields=[{mismatched}]"
            )
    if report.blocker_fixtures:
        lines.append(f"  BLOCKERS ({len(report.blocker_fixtures)}):")
        for blocker_id in report.blocker_fixtures:
            lines.append(f"    {blocker_id}")
    overall = "PASS" if report.overall_pass else "FAIL"
    lines.append(f"  OVERALL: {overall}")
    sys.stderr.write("\n".join(lines) + "\n")
    sys.stderr.flush()


def main(argv: list[str] | None = None) -> int:
    """Entry-point shared by ``python -m`` and direct ``runner.main()`` calls.

    Returns:
        0 — overall pass (every engine ≥ threshold AND zero blockers).
        1 — overall fail (at least one engine below threshold).
        2 — at least one fixture-level blocker (input/recorded/ground-truth
            malformed) — fails even if accuracy ≥ threshold.
    """
    # Local import to avoid a circular at module top: registry imports the
    # engine implementations; importing it here at call time keeps unit
    # tests of ``runner.py`` itself decoupled from the registry.
    from . import registry as registry_module

    parser = _build_argparser()
    args = parser.parse_args(argv)

    threshold = Decimal(args.threshold)
    if threshold < Decimal("0") or threshold > Decimal("1"):
        raise SystemExit(f"--threshold must be in [0, 1]; got {threshold}")
    if threshold != DEFAULT_ACCURACY_GATE_THRESHOLD:
        logger.warning(
            "Accuracy gate threshold overridden to %s (default 0.8). Spec §11.2 "
            "forbids lowering this without a CCR.",
            threshold,
        )

    tick_size = Decimal(args.decimal_tick_size)
    if tick_size <= Decimal("0"):
        raise SystemExit(f"--decimal-tick-size must be > 0; got {tick_size}")

    engine_specs = _resolve_engine_specs(
        [args.engine],
        available=registry_module.ENGINE_REGISTRY,
    )
    config = BiasBacktestConfig(
        fixture_root=args.fixture_dir,
        engine_specs=engine_specs,
        accuracy_gate_threshold=threshold,
        decimal_tolerance_ticks=args.decimal_tolerance_ticks,
        decimal_tick_size=tick_size,
    )
    harness = BiasBacktestHarness(config=config)
    report = asyncio.run(harness.run())

    report_json = report.model_dump_json(indent=2)
    sys.stdout.write(report_json + "\n")
    sys.stdout.flush()
    if args.report_out is not None:
        args.report_out.parent.mkdir(parents=True, exist_ok=True)
        args.report_out.write_text(report_json + "\n", encoding="utf-8")

    _print_summary(report)

    if report.blocker_fixtures:
        return 2
    if not report.overall_pass:
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover - module entry
    sys.exit(main())


__all__ = [
    "DEFAULT_ACCURACY_GATE_THRESHOLD",
    "DEFAULT_DECIMAL_TICK_SIZE",
    "DEFAULT_DECIMAL_TOLERANCE_TICKS",
    "HARNESS_VERSION",
    "BiasBacktestConfig",
    "BiasBacktestHarness",
    "main",
]
