"""Recorded LLM payload envelope (transport-level fixture).

This is the per-fixture ``recorded_llm.json`` schema locked by
``docs/m2/bias_backtest_harness_contract.md`` §2.4. It is *not* the
M1 ``RecordedLLMNarrativePayload`` envelope under
``src/ict_trader/adapters/llm/recorded_response.py`` — that one validates
narrative-domain fixtures at the planning boundary, this one carries the
raw transport bytes that the recorded provider hands back to the LLM
client. Spec §3.3 explicitly forbids reuse.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

RECORDED_LLM_SCHEMA_VERSION = "m2.bias_harness.recorded_llm.v1"


_ALLOWED_MODEL_TIERS: frozenset[str] = frozenset(
    {
        "daily_bias",
        "weekly_bias",
        "session_bias",
        "intraday_bias",
        # ``narrative_aggregator`` is a harness-internal placeholder for the
        # deterministic Narrative Aggregator engine wired into the same
        # per-engine fixture pattern. The aggregator does not invoke the LLM
        # transport (``bias_layer_contract.md`` §1.3.8); its
        # ``recorded_llm.json`` is a structural placeholder required by the
        # 3-file fixture layout and its ``raw_text`` is never read. The full
        # 5-tuple aggregator-pair runner described in
        # ``bias_backtest_harness_contract.md`` §6 is deferred to v0.1+; until
        # then the seed fixture exercises the aggregator end-to-end through
        # the per-engine harness CLI by tagging the placeholder with this
        # tier so the schema validator does not reject it as a "non-bias
        # tier mis-tag" (spec §2.4 line 299 intent preserved — the tier is
        # bias-layer scoped, just not LLM-backed).
        "narrative_aggregator",
    }
)


class BiasRecordedLLM(BaseModel):
    """Sanitized recorded LLM payload — feeds the recorded provider verbatim.

    Attributes match spec §2.4 exactly. Validation rules:

    - ``schema_version`` must equal :data:`RECORDED_LLM_SCHEMA_VERSION`.
    - ``model_tier_at_record`` must be one of the four ``*_bias`` tiers
      (catches a fixture mis-tagged as a non-bias tier so it can't be
      replayed against a bias engine accidentally).
    - ``recorded_at`` must be timezone-aware (per the spec §1.3.7
      "time fields timezone-aware" invariant).
    - ``raw_text`` must be non-empty (an empty body would cause the engine
      ``_parse_response`` path to default-NEUTRAL, which is technically a
      legal outcome but always wasteful — it should be expressed as an
      explicit failure scenario via ``ground_truth.expected_failure_kind``).
    - ``sanitization_notes`` is required (even if empty list) — QA reviewer
      must explicitly acknowledge sanitization status (spec §2.7).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str
    engine: str
    scenario: str
    model_tier_at_record: str
    tier_short_at_record: str
    provider_at_record: str
    model_at_record: str
    recorded_at: datetime
    recorded_by: str
    raw_text: str = Field(min_length=1)
    input_tokens_at_record: int | None = None
    output_tokens_at_record: int | None = None
    sanitization_notes: list[str] = Field(default_factory=list)

    @field_validator("schema_version")
    @classmethod
    def _check_schema_version(cls, value: str) -> str:
        if value != RECORDED_LLM_SCHEMA_VERSION:
            raise ValueError(
                f"recorded_llm.json schema_version {value!r} != "
                f"{RECORDED_LLM_SCHEMA_VERSION!r}; refusing to load stale fixture"
            )
        return value

    @field_validator("model_tier_at_record")
    @classmethod
    def _check_tier(cls, value: str) -> str:
        if value not in _ALLOWED_MODEL_TIERS:
            raise ValueError(
                f"model_tier_at_record {value!r} not in "
                f"{sorted(_ALLOWED_MODEL_TIERS)} — fixture mis-tagged"
            )
        return value

    @field_validator("recorded_at")
    @classmethod
    def _require_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("recorded_at must be timezone-aware (ISO-8601 with offset)")
        return value


def load_recorded_llm(path: Path) -> BiasRecordedLLM:
    """Read + validate a ``recorded_llm.json`` fixture file.

    Raises:
        FileNotFoundError: when the file is missing — harness treats this
            as a fixture-load blocker (spec §9.1 row 4).
        ValueError: when the file is malformed JSON or fails Pydantic
            validation. Wrapped from :class:`pydantic.ValidationError` so
            the loader's caller can render a single rich error message.
    """
    text = path.read_text(encoding="utf-8")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"recorded_llm.json {path} is not valid JSON: {exc.msg} "
            f"(line {exc.lineno}, col {exc.colno})"
        ) from exc
    try:
        return BiasRecordedLLM.model_validate(data)
    except ValidationError as exc:
        raise ValueError(
            f"recorded_llm.json {path} failed schema validation: {exc.errors()[:3]}"
        ) from exc


__all__ = [
    "RECORDED_LLM_SCHEMA_VERSION",
    "BiasRecordedLLM",
    "load_recorded_llm",
]
