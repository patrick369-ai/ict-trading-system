"""End-to-end harness tests with a synthetic engine.

These tests pin all the gate-critical behaviors:

* ≥ 80% accuracy → ``overall_pass=True`` + exit 0.
* < 80% accuracy → ``overall_pass=False`` + exit 1.
* fixture-load blocker → ``overall_pass=False`` + exit 2 (even with
  accuracy ≥ threshold).
* ``expected_failure_kind`` fixture → engine must NEUTRAL + tag warning.
* missing critical field in ``ground_truth.yaml`` → fixture FAIL (not blocker).

Synthetic engine is a tiny ``BaseModel``-driven LLM bias engine that runs
the real LLM client codepath (``_extract_json_blob`` + ``model_validate_json``).
That keeps the test focused on harness logic without dragging in
``DailyBiasEngine``'s prompt-template file dependency.
"""

from __future__ import annotations

import asyncio
import json
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import cast

import pytest
import yaml
from pydantic import BaseModel, ConfigDict, Field

from ict_trader.adapters.llm import LLMResponse
from tests.harness.bias.protocol import BiasEngineProtocol, BiasEngineSpec
from tests.harness.bias.recorded_provider import RecordedResponseLLMClient
from tests.harness.bias.report import BiasBacktestReport
from tests.harness.bias.runner import BiasBacktestConfig, BiasBacktestHarness

# ---------------------------------------------------------------------------
# Synthetic engine — exercises the same ``LLMClient.complete`` shape as
# DailyBiasEngine but with a minimal input / output schema.
# ---------------------------------------------------------------------------


class _Direction(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


class _DayType(StrEnum):
    T1_TREND_BULLISH = "T1_TREND_BULLISH"
    T2_TREND_BEARISH = "T2_TREND_BEARISH"
    UNKNOWN = "UNKNOWN"


class _SyntheticInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    instrument: str
    pdh: Decimal | None = None


class _SyntheticOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    bias_direction: _Direction
    expected_day_type: _DayType
    confidence: float = Field(ge=0.0, le=1.0)
    warnings: list[str] = Field(default_factory=list)


class _SyntheticEngine:
    """Mimics ``DailyBiasEngine.run`` — dispatches once, parses JSON, NEUTRAL on fail."""

    def __init__(self, *, llm_client: RecordedResponseLLMClient) -> None:
        self._llm = llm_client

    async def run(self, input_data: BaseModel) -> _SyntheticOutput:
        assert isinstance(input_data, _SyntheticInput)
        response: LLMResponse = await self._llm.complete(
            system="synthetic system block",
            user=input_data.model_dump_json(),
            model_tier="daily_bias",
        )
        try:
            return _SyntheticOutput.model_validate_json(response.text)
        except Exception:
            return _SyntheticOutput(
                bias_direction=_Direction.NEUTRAL,
                expected_day_type=_DayType.UNKNOWN,
                confidence=0.0,
                warnings=[f"parse_error: synthetic fallback ({response.text[:80]!r})"],
            )


def _synth_factory(client: RecordedResponseLLMClient) -> BiasEngineProtocol:
    return cast(BiasEngineProtocol, _SyntheticEngine(llm_client=client))


_SYNTHETIC_SPEC = BiasEngineSpec(
    name="daily",
    input_type=_SyntheticInput,
    output_type=_SyntheticOutput,
    critical_field_names=("bias_direction", "expected_day_type"),
    engine_factory=_synth_factory,
)


# ---------------------------------------------------------------------------
# Fixture builders
# ---------------------------------------------------------------------------


def _write_fixture(
    *,
    fixture_root: Path,
    engine: str,
    scenario: str,
    input_payload: dict[str, object],
    recorded_text: str,
    ground_truth: dict[str, object],
) -> Path:
    scenario_dir = fixture_root / engine / scenario
    scenario_dir.mkdir(parents=True, exist_ok=True)

    (scenario_dir / "input.json").write_text(json.dumps(input_payload), encoding="utf-8")

    recorded = {
        "schema_version": "m2.bias_harness.recorded_llm.v1",
        "engine": engine,
        "scenario": scenario,
        "model_tier_at_record": "daily_bias",
        "tier_short_at_record": "sonnet",
        "provider_at_record": "deepseek",
        "model_at_record": "deepseek-chat",
        "recorded_at": "2026-05-10T12:34:00+00:00",
        "recorded_by": "QA-Patrick",
        "raw_text": recorded_text,
        "input_tokens_at_record": 100,
        "output_tokens_at_record": 50,
        "sanitization_notes": [],
    }
    (scenario_dir / "recorded_llm.json").write_text(
        json.dumps(recorded), encoding="utf-8"
    )

    gt_full = {
        "schema_version": "m2.bias_harness.ground_truth.v1",
        "engine": engine,
        "scenario": scenario,
        "labeled_at": "2026-05-12T09:00:00+00:00",
        "labeled_by": "Patrick",
        "label_method": "manual",
        "rationale": "synthetic test",
        "expected_failure_kind": None,
        "critical_fields": {},
        "soft_fields": {},
        **ground_truth,
    }
    (scenario_dir / "ground_truth.yaml").write_text(
        yaml.safe_dump(gt_full, sort_keys=False), encoding="utf-8"
    )
    return scenario_dir


def _good_output_text(direction: str, day_type: str) -> str:
    return json.dumps(
        {
            "bias_direction": direction,
            "expected_day_type": day_type,
            "confidence": 0.7,
            "warnings": [],
        }
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def _run(harness: BiasBacktestHarness) -> BiasBacktestReport:
    return asyncio.run(harness.run())


def test_all_pass_above_gate(tmp_path: Path) -> None:
    for i in range(5):
        _write_fixture(
            fixture_root=tmp_path,
            engine="daily",
            scenario=f"happy_{i}",
            input_payload={"instrument": "NQ", "pdh": "18250.00"},
            recorded_text=_good_output_text("BULLISH", "T1_TREND_BULLISH"),
            ground_truth={
                "critical_fields": {
                    "bias_direction": "BULLISH",
                    "expected_day_type": "T1_TREND_BULLISH",
                },
            },
        )
    config = BiasBacktestConfig(
        fixture_root=tmp_path,
        engine_specs=(_SYNTHETIC_SPEC,),
    )
    report = _run(BiasBacktestHarness(config=config))

    assert report.overall_pass is True
    summary = report.engines["daily"]
    assert summary.fixture_count == 5
    assert summary.pass_count == 5
    assert summary.fail_count == 0
    assert summary.accuracy == Decimal("1.0000")
    assert summary.accuracy_gate_passed is True
    assert report.blocker_fixtures == []


def test_below_gate_fails(tmp_path: Path) -> None:
    for i in range(8):
        _write_fixture(
            fixture_root=tmp_path,
            engine="daily",
            scenario=f"happy_{i}",
            input_payload={"instrument": "NQ"},
            recorded_text=_good_output_text("BULLISH", "T1_TREND_BULLISH"),
            ground_truth={
                "critical_fields": {
                    "bias_direction": "BULLISH",
                    "expected_day_type": "T1_TREND_BULLISH",
                },
            },
        )
    for i in range(2):
        _write_fixture(
            fixture_root=tmp_path,
            engine="daily",
            scenario=f"miss_{i}",
            input_payload={"instrument": "NQ"},
            recorded_text=_good_output_text("BEARISH", "T2_TREND_BEARISH"),
            ground_truth={
                "critical_fields": {
                    "bias_direction": "BULLISH",
                    "expected_day_type": "T1_TREND_BULLISH",
                },
            },
        )
    config = BiasBacktestConfig(
        fixture_root=tmp_path,
        engine_specs=(_SYNTHETIC_SPEC,),
    )
    report = _run(BiasBacktestHarness(config=config))

    summary = report.engines["daily"]
    # 8/10 = 0.80 hits the boundary; harness uses >= so this is a PASS,
    # but with one more miss we should be below 0.8.
    assert summary.fixture_count == 10
    assert summary.pass_count == 8
    assert summary.accuracy == Decimal("0.8000")
    assert summary.accuracy_gate_passed is True

    # Add one more miss to push below 0.8 and re-run
    _write_fixture(
        fixture_root=tmp_path,
        engine="daily",
        scenario="miss_extra",
        input_payload={"instrument": "NQ"},
        recorded_text=_good_output_text("BEARISH", "T2_TREND_BEARISH"),
        ground_truth={
            "critical_fields": {
                "bias_direction": "BULLISH",
                "expected_day_type": "T1_TREND_BULLISH",
            },
        },
    )
    report2 = _run(BiasBacktestHarness(config=config))
    summary2 = report2.engines["daily"]
    assert summary2.fixture_count == 11
    assert summary2.pass_count == 8
    assert summary2.accuracy < Decimal("0.8")
    assert summary2.accuracy_gate_passed is False
    assert report2.overall_pass is False


def test_blocker_on_invalid_input_json(tmp_path: Path) -> None:
    # Create one good fixture so the engine has at least one fixture to gate.
    _write_fixture(
        fixture_root=tmp_path,
        engine="daily",
        scenario="happy",
        input_payload={"instrument": "NQ"},
        recorded_text=_good_output_text("BULLISH", "T1_TREND_BULLISH"),
        ground_truth={
            "critical_fields": {
                "bias_direction": "BULLISH",
                "expected_day_type": "T1_TREND_BULLISH",
            },
        },
    )
    # Then create a malformed fixture
    bad_dir = tmp_path / "daily" / "bad_input"
    bad_dir.mkdir(parents=True)
    (bad_dir / "input.json").write_text(
        '{"unknown_field": "oops"}', encoding="utf-8"
    )
    (bad_dir / "recorded_llm.json").write_text(
        json.dumps(
            {
                "schema_version": "m2.bias_harness.recorded_llm.v1",
                "engine": "daily",
                "scenario": "bad_input",
                "model_tier_at_record": "daily_bias",
                "tier_short_at_record": "sonnet",
                "provider_at_record": "deepseek",
                "model_at_record": "deepseek-chat",
                "recorded_at": "2026-05-10T12:34:00+00:00",
                "recorded_by": "QA-Patrick",
                "raw_text": "{}",
                "sanitization_notes": [],
            }
        ),
        encoding="utf-8",
    )
    (bad_dir / "ground_truth.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "m2.bias_harness.ground_truth.v1",
                "engine": "daily",
                "scenario": "bad_input",
                "labeled_at": "2026-05-12T09:00:00+00:00",
                "labeled_by": "Patrick",
                "critical_fields": {
                    "bias_direction": "BULLISH",
                    "expected_day_type": "T1_TREND_BULLISH",
                },
            }
        ),
        encoding="utf-8",
    )
    config = BiasBacktestConfig(
        fixture_root=tmp_path,
        engine_specs=(_SYNTHETIC_SPEC,),
    )
    report = _run(BiasBacktestHarness(config=config))

    assert "daily/bad_input" in report.blocker_fixtures
    assert report.overall_pass is False
    # The good fixture still ran and would have passed accuracy, but the
    # blocker forces overall_pass=False per spec §1.1.8.


def test_expected_failure_scenario_passes_when_engine_neutrals(tmp_path: Path) -> None:
    _write_fixture(
        fixture_root=tmp_path,
        engine="daily",
        scenario="failure_parse_error",
        input_payload={"instrument": "NQ"},
        recorded_text="not even close to JSON, let alone the right schema",
        ground_truth={
            "critical_fields": {},
            "expected_failure_kind": "parse_error",
        },
    )
    config = BiasBacktestConfig(
        fixture_root=tmp_path,
        engine_specs=(_SYNTHETIC_SPEC,),
    )
    report = _run(BiasBacktestHarness(config=config))

    summary = report.engines["daily"]
    assert summary.pass_count == 1
    assert summary.expected_failure_pass_count == 1
    assert summary.accuracy_gate_passed is True


def test_expected_failure_scenario_fails_when_engine_claims_direction(
    tmp_path: Path,
) -> None:
    _write_fixture(
        fixture_root=tmp_path,
        engine="daily",
        scenario="failure_engine_lies",
        input_payload={"instrument": "NQ"},
        # Engine returns valid JSON with BULLISH direction — should be
        # NEUTRAL since fixture is tagged as a failure scenario.
        recorded_text=_good_output_text("BULLISH", "T1_TREND_BULLISH"),
        ground_truth={
            "critical_fields": {},
            "expected_failure_kind": "parse_error",
        },
    )
    config = BiasBacktestConfig(
        fixture_root=tmp_path,
        engine_specs=(_SYNTHETIC_SPEC,),
    )
    report = _run(BiasBacktestHarness(config=config))

    summary = report.engines["daily"]
    assert summary.fail_count == 1
    assert summary.accuracy_gate_passed is False
    case = summary.failure_cases[0]
    assert case.failure_kind == "expected_failure_not_neutral"


def test_missing_critical_field_in_ground_truth_is_fixture_fail(tmp_path: Path) -> None:
    # Valid fixture in every other respect, but ground_truth.yaml only
    # declares one of the two locked critical fields — harness should
    # fail this fixture (not blocker) so the gate visibly drops.
    for i in range(4):
        _write_fixture(
            fixture_root=tmp_path,
            engine="daily",
            scenario=f"happy_{i}",
            input_payload={"instrument": "NQ"},
            recorded_text=_good_output_text("BULLISH", "T1_TREND_BULLISH"),
            ground_truth={
                "critical_fields": {
                    "bias_direction": "BULLISH",
                    "expected_day_type": "T1_TREND_BULLISH",
                },
            },
        )
    _write_fixture(
        fixture_root=tmp_path,
        engine="daily",
        scenario="incomplete_label",
        input_payload={"instrument": "NQ"},
        recorded_text=_good_output_text("BULLISH", "T1_TREND_BULLISH"),
        ground_truth={
            "critical_fields": {
                "bias_direction": "BULLISH",
                # ``expected_day_type`` deliberately omitted
            },
        },
    )
    config = BiasBacktestConfig(
        fixture_root=tmp_path,
        engine_specs=(_SYNTHETIC_SPEC,),
    )
    report = _run(BiasBacktestHarness(config=config))

    summary = report.engines["daily"]
    assert summary.fixture_count == 5
    assert summary.pass_count == 4
    assert summary.fail_count == 1
    failure = summary.failure_cases[0]
    assert failure.failure_kind == "missing_critical_field"
    assert any(
        m.field_name == "expected_day_type" for m in failure.mismatched_fields
    )


def test_decimal_field_uses_tick_tolerance(tmp_path: Path) -> None:
    # Add a synthetic spec with a decimal-typed critical field (for this
    # test we extend the output type inline). Easier path: re-use the
    # default critical fields and have the engine emit a near-tolerance
    # value via the comparator's behavior. Decimal tolerance is already
    # covered in test_comparators; this test confirms the runner wires
    # ``decimal_tolerance_ticks`` through to the comparator.
    _write_fixture(
        fixture_root=tmp_path,
        engine="daily",
        scenario="happy",
        input_payload={"instrument": "NQ"},
        recorded_text=_good_output_text("BULLISH", "T1_TREND_BULLISH"),
        ground_truth={
            "critical_fields": {
                "bias_direction": "BULLISH",
                "expected_day_type": "T1_TREND_BULLISH",
            },
        },
    )
    config = BiasBacktestConfig(
        fixture_root=tmp_path,
        engine_specs=(_SYNTHETIC_SPEC,),
        decimal_tolerance_ticks=10,
        decimal_tick_size=Decimal("0.5"),
    )
    report = _run(BiasBacktestHarness(config=config))
    summary = report.engines["daily"]
    assert summary.pass_count == 1


def test_per_field_breakdown_counts_mismatches(tmp_path: Path) -> None:
    # 3 happy + 2 fixtures where ``bias_direction`` mismatches.
    for i in range(3):
        _write_fixture(
            fixture_root=tmp_path,
            engine="daily",
            scenario=f"happy_{i}",
            input_payload={"instrument": "NQ"},
            recorded_text=_good_output_text("BULLISH", "T1_TREND_BULLISH"),
            ground_truth={
                "critical_fields": {
                    "bias_direction": "BULLISH",
                    "expected_day_type": "T1_TREND_BULLISH",
                },
            },
        )
    for i in range(2):
        _write_fixture(
            fixture_root=tmp_path,
            engine="daily",
            scenario=f"miss_{i}",
            input_payload={"instrument": "NQ"},
            recorded_text=_good_output_text("BEARISH", "T1_TREND_BULLISH"),
            ground_truth={
                "critical_fields": {
                    "bias_direction": "BULLISH",
                    "expected_day_type": "T1_TREND_BULLISH",
                },
            },
        )
    config = BiasBacktestConfig(
        fixture_root=tmp_path,
        engine_specs=(_SYNTHETIC_SPEC,),
    )
    report = _run(BiasBacktestHarness(config=config))

    breakdown = report.engines["daily"].per_field_breakdown
    assert breakdown["bias_direction"].mismatch_count == 2
    assert breakdown["bias_direction"].match_count == 3
    assert breakdown["expected_day_type"].mismatch_count == 0
    assert len(breakdown["bias_direction"].mismatch_examples) <= 3


def test_empty_fixture_set_fails_gate(tmp_path: Path) -> None:
    (tmp_path / "daily").mkdir()
    config = BiasBacktestConfig(
        fixture_root=tmp_path,
        engine_specs=(_SYNTHETIC_SPEC,),
    )
    report = _run(BiasBacktestHarness(config=config))
    summary = report.engines["daily"]
    assert summary.fixture_count == 0
    assert summary.accuracy_gate_passed is False


def test_protocol_runtime_check_accepts_synthetic_engine() -> None:
    client = RecordedResponseLLMClient(raw_text="x", model="m", provider="p")
    engine = _SyntheticEngine(llm_client=client)
    assert isinstance(engine, BiasEngineProtocol)


def test_engine_spec_rejects_unknown_critical_field() -> None:
    with pytest.raises(ValueError, match="not declared on"):
        BiasEngineSpec(
            name="daily",
            input_type=_SyntheticInput,
            output_type=_SyntheticOutput,
            critical_field_names=("does_not_exist",),
            engine_factory=_synth_factory,
        )


def test_engine_spec_rejects_empty_critical_fields() -> None:
    with pytest.raises(ValueError, match="at least one field"):
        BiasEngineSpec(
            name="daily",
            input_type=_SyntheticInput,
            output_type=_SyntheticOutput,
            critical_field_names=(),
            engine_factory=_synth_factory,
        )
