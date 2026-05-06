"""Unit tests for :func:`load_engine_fixture_set`."""

from __future__ import annotations

import json
from enum import StrEnum
from pathlib import Path

import pytest
import yaml
from pydantic import BaseModel, ConfigDict, Field

from tests.harness.bias.fixtures import load_engine_fixture_set
from tests.harness.bias.protocol import BiasEngineProtocol, BiasEngineSpec
from tests.harness.bias.recorded_provider import RecordedResponseLLMClient


class _Direction(StrEnum):
    BULLISH = "BULLISH"


class _MiniInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    instrument: str


class _MiniOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    bias_direction: _Direction
    confidence: float = Field(ge=0.0, le=1.0)


def _factory(_client: RecordedResponseLLMClient) -> BiasEngineProtocol:
    raise AssertionError("loader tests do not instantiate the engine")


_SPEC = BiasEngineSpec(
    name="daily",
    input_type=_MiniInput,
    output_type=_MiniOutput,
    critical_field_names=("bias_direction",),
    engine_factory=_factory,
)


def _make_good_fixture(root: Path, scenario: str) -> Path:
    sdir = root / "daily" / scenario
    sdir.mkdir(parents=True, exist_ok=True)
    (sdir / "input.json").write_text(
        json.dumps({"instrument": "NQ"}), encoding="utf-8"
    )
    (sdir / "recorded_llm.json").write_text(
        json.dumps(
            {
                "schema_version": "m2.bias_harness.recorded_llm.v1",
                "engine": "daily",
                "scenario": scenario,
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
    (sdir / "ground_truth.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "m2.bias_harness.ground_truth.v1",
                "engine": "daily",
                "scenario": scenario,
                "labeled_at": "2026-05-12T09:00:00+00:00",
                "labeled_by": "Patrick",
                "label_method": "manual",
                "critical_fields": {"bias_direction": "BULLISH"},
                "soft_fields": {},
                "rationale": "x",
                "expected_failure_kind": None,
            }
        ),
        encoding="utf-8",
    )
    return sdir


def test_load_good_fixture(tmp_path: Path) -> None:
    _make_good_fixture(tmp_path, "happy_one")
    fset = load_engine_fixture_set(
        fixture_root=tmp_path / "daily", engine_spec=_SPEC
    )
    assert len(fset.fixtures) == 1
    assert fset.fixtures[0].fixture_id == "daily/happy_one"
    loaded = fset.fixtures[0].input_data
    assert isinstance(loaded, _MiniInput)
    assert loaded.instrument == "NQ"
    assert fset.blockers == ()


def test_missing_input_blocks(tmp_path: Path) -> None:
    sdir = _make_good_fixture(tmp_path, "happy")
    (sdir / "input.json").unlink()
    fset = load_engine_fixture_set(
        fixture_root=tmp_path / "daily", engine_spec=_SPEC
    )
    assert fset.fixtures == ()
    assert len(fset.blockers) == 1
    assert "missing input.json" in fset.blockers[0].reason


def test_missing_recorded_blocks(tmp_path: Path) -> None:
    sdir = _make_good_fixture(tmp_path, "happy")
    (sdir / "recorded_llm.json").unlink()
    fset = load_engine_fixture_set(
        fixture_root=tmp_path / "daily", engine_spec=_SPEC
    )
    assert len(fset.blockers) == 1
    assert "missing recorded_llm.json" in fset.blockers[0].reason


def test_missing_ground_truth_blocks(tmp_path: Path) -> None:
    sdir = _make_good_fixture(tmp_path, "happy")
    (sdir / "ground_truth.yaml").unlink()
    fset = load_engine_fixture_set(
        fixture_root=tmp_path / "daily", engine_spec=_SPEC
    )
    assert len(fset.blockers) == 1
    assert "missing ground_truth.yaml" in fset.blockers[0].reason


def test_input_pydantic_failure_blocks(tmp_path: Path) -> None:
    sdir = _make_good_fixture(tmp_path, "bad_input")
    (sdir / "input.json").write_text(
        json.dumps({"instrument": "NQ", "extra_unknown": True}),
        encoding="utf-8",
    )
    fset = load_engine_fixture_set(
        fixture_root=tmp_path / "daily", engine_spec=_SPEC
    )
    assert len(fset.blockers) == 1
    assert "validation" in fset.blockers[0].reason


def test_engine_mismatch_in_recorded_blocks(tmp_path: Path) -> None:
    sdir = _make_good_fixture(tmp_path, "happy")
    payload = json.loads((sdir / "recorded_llm.json").read_text(encoding="utf-8"))
    payload["engine"] = "weekly"  # mis-filed
    (sdir / "recorded_llm.json").write_text(json.dumps(payload), encoding="utf-8")
    fset = load_engine_fixture_set(
        fixture_root=tmp_path / "daily", engine_spec=_SPEC
    )
    assert len(fset.blockers) == 1
    assert "mis-filed" in fset.blockers[0].reason


def test_unknown_critical_field_blocks(tmp_path: Path) -> None:
    sdir = _make_good_fixture(tmp_path, "happy")
    gt = yaml.safe_load((sdir / "ground_truth.yaml").read_text(encoding="utf-8"))
    gt["critical_fields"] = {
        "bias_direction": "BULLISH",
        "totally_made_up_field": "X",
    }
    (sdir / "ground_truth.yaml").write_text(yaml.safe_dump(gt), encoding="utf-8")
    fset = load_engine_fixture_set(
        fixture_root=tmp_path / "daily", engine_spec=_SPEC
    )
    assert len(fset.blockers) == 1
    assert "totally_made_up_field" in fset.blockers[0].reason


def test_dotted_dirs_skipped(tmp_path: Path) -> None:
    _make_good_fixture(tmp_path, "happy")
    (tmp_path / "daily" / ".hidden").mkdir()
    (tmp_path / "daily" / ".hidden" / "input.json").write_text("{}", encoding="utf-8")
    fset = load_engine_fixture_set(
        fixture_root=tmp_path / "daily", engine_spec=_SPEC
    )
    assert len(fset.fixtures) == 1
    assert all(".hidden" not in f.fixture_id for f in fset.fixtures)
    assert all(".hidden" not in b.fixture_id for b in fset.blockers)


def test_missing_root_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_engine_fixture_set(
            fixture_root=tmp_path / "no_such_dir", engine_spec=_SPEC
        )


def test_root_is_file_raises(tmp_path: Path) -> None:
    f = tmp_path / "as_file"
    f.write_text("x", encoding="utf-8")
    with pytest.raises(NotADirectoryError):
        load_engine_fixture_set(fixture_root=f, engine_spec=_SPEC)


def test_multiple_fixtures_load_in_sorted_order(tmp_path: Path) -> None:
    _make_good_fixture(tmp_path, "zebra")
    _make_good_fixture(tmp_path, "alpha")
    _make_good_fixture(tmp_path, "mango")
    fset = load_engine_fixture_set(
        fixture_root=tmp_path / "daily", engine_spec=_SPEC
    )
    ids = [f.fixture_id for f in fset.fixtures]
    assert ids == ["daily/alpha", "daily/mango", "daily/zebra"]
