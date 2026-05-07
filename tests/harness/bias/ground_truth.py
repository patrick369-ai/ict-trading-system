"""YAML-backed manual ground-truth label envelope.

Each fixture carries one ``ground_truth.yaml`` written by Patrick / a
senior QA reviewer. Per ``docs/m2/bias_backtest_harness_contract.md`` §1.3.3
the LLM may not author this file and the harness may not auto-update it —
that property is what makes the 80% gate meaningful.

Schema is the YAML version of spec §2.5; YAML is preferred over JSON for
ground-truth (vs. ``input.json`` / ``recorded_llm.json``) so the rationale
field can be authored as a literal block and reviewers can leave inline
``#`` comments in the file.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

GROUND_TRUTH_SCHEMA_VERSION = "m2.bias_harness.ground_truth.v1"


class GroundTruthLabelMethod(StrEnum):
    """v0 only allows ``manual``; per spec §2.5 the other two are deferred.

    ``derived_from_recorded_pass`` (v1) and ``dual_review`` (v0.1+) would
    let multiple reviewers / past LLM passes seed labels; v0 forbids them
    so harness can't be tricked into measuring "LLM agrees with itself".
    """

    MANUAL = "manual"


class BiasGroundTruth(BaseModel):
    """Manual reviewer label for one fixture (engine output expectation).

    ``critical_fields`` is the ONLY thing that gates the 80% threshold.
    ``soft_fields`` flow into the report's per-fixture detail and may
    drive substring containment / range checks but never fail the gate.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str
    engine: str
    scenario: str
    labeled_at: datetime
    labeled_by: str
    label_method: GroundTruthLabelMethod = GroundTruthLabelMethod.MANUAL
    critical_fields: dict[str, Any] = Field(default_factory=dict)
    soft_fields: dict[str, Any] = Field(default_factory=dict)
    rationale: str = ""
    expected_failure_kind: str | None = None

    @field_validator("schema_version")
    @classmethod
    def _check_schema_version(cls, value: str) -> str:
        if value != GROUND_TRUTH_SCHEMA_VERSION:
            raise ValueError(
                f"ground_truth.yaml schema_version {value!r} != "
                f"{GROUND_TRUTH_SCHEMA_VERSION!r}; refusing to load stale fixture"
            )
        return value

    @field_validator("labeled_at")
    @classmethod
    def _require_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("labeled_at must be timezone-aware (ISO-8601 with offset)")
        return value

    @field_validator("critical_fields")
    @classmethod
    def _critical_fields_non_empty_unless_failure(
        cls, value: dict[str, Any]
    ) -> dict[str, Any]:
        # Per spec §4.3 a failure-scenario fixture is allowed to have no
        # critical fields (engine_output is judged purely on NEUTRAL +
        # warning tag), but enforcement of "either critical_fields OR
        # expected_failure_kind" must look at both fields together. We do
        # the cross-field check in :meth:`_check_failure_consistency`.
        return value

    def is_failure_scenario(self) -> bool:
        """True iff ``expected_failure_kind`` is set; engine must NEUTRAL+warn."""
        return self.expected_failure_kind is not None

    def has_gating_fields(self) -> bool:
        """True iff this fixture supplies fields the 80% gate uses."""
        return bool(self.critical_fields) or self.is_failure_scenario()


def load_ground_truth(path: Path) -> BiasGroundTruth:
    """Read + validate a ``ground_truth.yaml`` fixture file.

    Raises:
        FileNotFoundError: when the file is missing — fixture-load blocker.
        ValueError: when the file is malformed YAML, fails schema, or
            both ``critical_fields`` and ``expected_failure_kind`` are
            empty/None (fixture would be unevaluable).
    """
    text = path.read_text(encoding="utf-8")
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValueError(f"ground_truth.yaml {path} is not valid YAML: {exc}") from exc
    if data is None:
        raise ValueError(f"ground_truth.yaml {path} is empty")
    if not isinstance(data, dict):
        raise ValueError(
            f"ground_truth.yaml {path} top-level must be a mapping; got {type(data).__name__}"
        )
    try:
        gt = BiasGroundTruth.model_validate(data)
    except ValidationError as exc:
        raise ValueError(
            f"ground_truth.yaml {path} failed schema validation: {exc.errors()[:3]}"
        ) from exc
    if not gt.has_gating_fields():
        raise ValueError(
            f"ground_truth.yaml {path} has neither critical_fields nor "
            f"expected_failure_kind; harness cannot evaluate this fixture"
        )
    return gt


__all__ = [
    "GROUND_TRUTH_SCHEMA_VERSION",
    "BiasGroundTruth",
    "GroundTruthLabelMethod",
    "load_ground_truth",
]
