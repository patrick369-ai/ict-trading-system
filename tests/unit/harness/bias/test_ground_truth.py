"""Unit tests for ``ground_truth.yaml`` schema + loader."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.harness.bias.ground_truth import (
    GROUND_TRUTH_SCHEMA_VERSION,
    GroundTruthLabelMethod,
    load_ground_truth,
)

_GOOD_YAML = """\
schema_version: m2.bias_harness.ground_truth.v1
engine: daily
scenario: happy_t1_trend_bullish
labeled_at: "2026-05-12T09:00:00+08:00"
labeled_by: Patrick
label_method: manual
critical_fields:
  bias_direction: BULLISH
  expected_day_type: T1_TREND_BULLISH
soft_fields:
  confidence_min: 0.6
  confidence_max: 0.85
rationale: |
  Mon Tue continuation; weekly profile VII midweek rally; daily trend bullish.
expected_failure_kind: null
"""


def _write(tmp_path: Path, name: str, body: str) -> Path:
    target = tmp_path / name
    target.write_text(body, encoding="utf-8")
    return target


def test_loads_well_formed_yaml(tmp_path: Path) -> None:
    path = _write(tmp_path, "ground_truth.yaml", _GOOD_YAML)
    gt = load_ground_truth(path)
    assert gt.schema_version == GROUND_TRUTH_SCHEMA_VERSION
    assert gt.engine == "daily"
    assert gt.label_method is GroundTruthLabelMethod.MANUAL
    assert gt.critical_fields == {
        "bias_direction": "BULLISH",
        "expected_day_type": "T1_TREND_BULLISH",
    }
    assert gt.is_failure_scenario() is False
    assert gt.has_gating_fields() is True


def test_failure_scenario_without_critical_fields_is_valid(tmp_path: Path) -> None:
    body = """\
schema_version: m2.bias_harness.ground_truth.v1
engine: daily
scenario: failure_llm_parse_error
labeled_at: "2026-05-12T09:00:00+00:00"
labeled_by: Patrick
critical_fields: {}
expected_failure_kind: parse_error
"""
    path = _write(tmp_path, "ground_truth.yaml", body)
    gt = load_ground_truth(path)
    assert gt.is_failure_scenario() is True
    assert gt.has_gating_fields() is True


def test_neither_critical_nor_failure_is_blocker(tmp_path: Path) -> None:
    body = """\
schema_version: m2.bias_harness.ground_truth.v1
engine: daily
scenario: bad_no_gating
labeled_at: "2026-05-12T09:00:00+00:00"
labeled_by: Patrick
critical_fields: {}
expected_failure_kind: null
"""
    path = _write(tmp_path, "ground_truth.yaml", body)
    with pytest.raises(ValueError, match="harness cannot evaluate"):
        load_ground_truth(path)


def test_naive_labeled_at_rejected(tmp_path: Path) -> None:
    body = _GOOD_YAML.replace("2026-05-12T09:00:00+08:00", "2026-05-12T09:00:00")
    path = _write(tmp_path, "ground_truth.yaml", body)
    with pytest.raises(ValueError, match="schema validation"):
        load_ground_truth(path)


def test_wrong_schema_version_rejected(tmp_path: Path) -> None:
    body = _GOOD_YAML.replace(
        "m2.bias_harness.ground_truth.v1",
        "m2.bias_harness.ground_truth.v999",
    )
    path = _write(tmp_path, "ground_truth.yaml", body)
    with pytest.raises(ValueError, match="schema validation"):
        load_ground_truth(path)


def test_extra_top_level_key_rejected(tmp_path: Path) -> None:
    body = _GOOD_YAML + "\nrandom_extra_key: oops\n"
    path = _write(tmp_path, "ground_truth.yaml", body)
    with pytest.raises(ValueError, match="schema validation"):
        load_ground_truth(path)


def test_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_ground_truth(tmp_path / "nope.yaml")


def test_empty_file_rejected(tmp_path: Path) -> None:
    path = _write(tmp_path, "ground_truth.yaml", "")
    with pytest.raises(ValueError, match="empty"):
        load_ground_truth(path)


def test_invalid_yaml_rejected(tmp_path: Path) -> None:
    path = _write(tmp_path, "ground_truth.yaml", "this: : invalid:")
    with pytest.raises(ValueError, match="not valid YAML"):
        load_ground_truth(path)


def test_unknown_label_method_rejected(tmp_path: Path) -> None:
    body = _GOOD_YAML.replace("label_method: manual", "label_method: dual_review")
    path = _write(tmp_path, "ground_truth.yaml", body)
    with pytest.raises(ValueError, match="schema validation"):
        load_ground_truth(path)
