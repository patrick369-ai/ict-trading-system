"""Unit tests for ``recorded_llm.json`` schema + loader."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.harness.bias.recorded_llm import (
    RECORDED_LLM_SCHEMA_VERSION,
    BiasRecordedLLM,
    load_recorded_llm,
)

_GOOD_PAYLOAD = {
    "schema_version": RECORDED_LLM_SCHEMA_VERSION,
    "engine": "daily",
    "scenario": "happy_t1_trend_bullish",
    "model_tier_at_record": "daily_bias",
    "tier_short_at_record": "sonnet",
    "provider_at_record": "deepseek",
    "model_at_record": "deepseek-chat",
    "recorded_at": "2026-05-10T12:34:00+00:00",
    "recorded_by": "QA-Patrick",
    "raw_text": '{"bias_direction": "BULLISH", "confidence": 0.78}',
    "input_tokens_at_record": 1820,
    "output_tokens_at_record": 410,
    "sanitization_notes": [],
}


def _write_json(tmp_path: Path, body: dict[str, object]) -> Path:
    target = tmp_path / "recorded_llm.json"
    target.write_text(json.dumps(body), encoding="utf-8")
    return target


def test_loads_well_formed_payload(tmp_path: Path) -> None:
    path = _write_json(tmp_path, _GOOD_PAYLOAD)
    payload = load_recorded_llm(path)
    assert payload.engine == "daily"
    assert payload.raw_text.startswith('{"bias_direction"')
    assert payload.input_tokens_at_record == 1820


def test_unknown_tier_rejected(tmp_path: Path) -> None:
    bad = {**_GOOD_PAYLOAD, "model_tier_at_record": "narrative"}
    path = _write_json(tmp_path, bad)
    with pytest.raises(ValueError, match="schema validation"):
        load_recorded_llm(path)


def test_empty_raw_text_rejected(tmp_path: Path) -> None:
    bad = {**_GOOD_PAYLOAD, "raw_text": ""}
    path = _write_json(tmp_path, bad)
    with pytest.raises(ValueError, match="schema validation"):
        load_recorded_llm(path)


def test_naive_recorded_at_rejected(tmp_path: Path) -> None:
    bad = {**_GOOD_PAYLOAD, "recorded_at": "2026-05-10T12:34:00"}
    path = _write_json(tmp_path, bad)
    with pytest.raises(ValueError, match="schema validation"):
        load_recorded_llm(path)


def test_wrong_schema_version_rejected(tmp_path: Path) -> None:
    bad = {**_GOOD_PAYLOAD, "schema_version": "m2.bias_harness.recorded_llm.v999"}
    path = _write_json(tmp_path, bad)
    with pytest.raises(ValueError, match="schema validation"):
        load_recorded_llm(path)


def test_extra_field_rejected(tmp_path: Path) -> None:
    bad = {**_GOOD_PAYLOAD, "secret_extra": "oops"}
    path = _write_json(tmp_path, bad)
    with pytest.raises(ValueError, match="schema validation"):
        load_recorded_llm(path)


def test_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_recorded_llm(tmp_path / "nope.json")


def test_invalid_json_rejected(tmp_path: Path) -> None:
    target = tmp_path / "recorded_llm.json"
    target.write_text("{ this is not json }", encoding="utf-8")
    with pytest.raises(ValueError, match="not valid JSON"):
        load_recorded_llm(target)


def test_omitted_optional_token_counts(tmp_path: Path) -> None:
    body = {k: v for k, v in _GOOD_PAYLOAD.items() if not k.endswith("_at_record")}
    body.update(
        {
            "model_tier_at_record": "daily_bias",
            "tier_short_at_record": "sonnet",
            "provider_at_record": "deepseek",
            "model_at_record": "deepseek-chat",
            "recorded_at": "2026-05-10T12:34:00+00:00",
        }
    )
    path = _write_json(tmp_path, body)
    payload = load_recorded_llm(path)
    assert payload.input_tokens_at_record is None
    assert payload.output_tokens_at_record is None


def test_pydantic_round_trip(tmp_path: Path) -> None:
    path = _write_json(tmp_path, _GOOD_PAYLOAD)
    payload = load_recorded_llm(path)
    dumped = payload.model_dump_json()
    again = BiasRecordedLLM.model_validate_json(dumped)
    assert again == payload
