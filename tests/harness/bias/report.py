"""Report Pydantic models — JSON-serializable harness output.

Spec §4.6 + §5.2 + §6.1 lock the shape. The harness writes one JSON to
stdout (machine-readable) and a human summary table to stderr; CI parses
the JSON, humans skim the table.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .comparators import FieldMismatch


class FixtureOutcome(StrEnum):
    """Per-fixture pass / fail / blocker classification."""

    PASS = "pass"
    FAIL = "fail"
    BLOCKER = "blocker"


class FieldMismatchModel(BaseModel):
    """JSON-serializable view of :class:`tests.harness.bias.comparators.FieldMismatch`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    field_name: str
    expected: Any
    actual: Any
    comparator_kind: str
    detail: str = ""

    @classmethod
    def from_dataclass(cls, source: FieldMismatch) -> FieldMismatchModel:
        return cls(
            field_name=source.field_name,
            expected=_jsonable(source.expected),
            actual=_jsonable(source.actual),
            comparator_kind=source.comparator_kind,
            detail=source.detail,
        )


class BiasBacktestFailureCase(BaseModel):
    """One fixture-level failure detail row."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    fixture_id: str
    engine: str
    failure_kind: str
    mismatched_fields: list[FieldMismatchModel] = Field(default_factory=list)
    rationale_at_failure: str = ""
    engine_output_snapshot: dict[str, Any] = Field(default_factory=dict)
    ground_truth_snapshot: dict[str, Any] = Field(default_factory=dict)


class FieldBreakdown(BaseModel):
    """Per-critical-field summary used by the human-readable report."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    field_name: str
    match_count: int
    mismatch_count: int
    mismatch_examples: list[str] = Field(default_factory=list, max_length=3)


class EngineBacktestSummary(BaseModel):
    """Per-engine roll-up + 80% gate decision."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    engine_name: str
    fixture_count: int
    pass_count: int
    fail_count: int
    expected_failure_pass_count: int
    accuracy: Decimal
    accuracy_gate_threshold: Decimal
    accuracy_gate_passed: bool
    per_field_breakdown: dict[str, FieldBreakdown] = Field(default_factory=dict)
    failure_cases: list[BiasBacktestFailureCase] = Field(default_factory=list)
    elapsed_seconds: Decimal


class BiasBacktestReport(BaseModel):
    """Top-level harness report — JSON dumped to stdout / report file."""

    model_config = ConfigDict(extra="forbid", frozen=True, validate_assignment=True)

    harness_version: str
    fixture_set_root: str
    started_at: datetime
    finished_at: datetime
    engines: dict[str, EngineBacktestSummary] = Field(default_factory=dict)
    overall_pass: bool
    blocker_fixtures: list[str] = Field(default_factory=list)


def _jsonable(value: Any) -> Any:
    """Best-effort coerce a comparator value into something Pydantic can serialize."""
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    return str(value)


__all__ = [
    "BiasBacktestFailureCase",
    "BiasBacktestReport",
    "EngineBacktestSummary",
    "FieldBreakdown",
    "FieldMismatchModel",
    "FixtureOutcome",
]
