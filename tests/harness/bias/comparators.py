"""Per-field comparator algorithms (spec §4.4).

The 80% gate is a fixture-count-pass-ratio (spec §4.5). For a fixture to
pass, **every** critical field declared in ``ground_truth.yaml`` must
match the engine output. ``compare_critical_field`` is the dispatch table.

Comparators are pure functions; same input → same output. They are
exercised individually in ``tests/unit/harness/bias/test_comparators.py``.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any


@dataclass(frozen=True)
class FieldMismatch:
    """One comparator's structured rejection reason.

    Carried into :class:`tests.harness.bias.report.BiasBacktestFailureCase`
    so the report can render exactly which field disagreed without
    having to re-run the comparator.
    """

    field_name: str
    expected: Any
    actual: Any
    comparator_kind: str
    detail: str = ""


# ---------------------------------------------------------------------------
# Atomic comparators
# ---------------------------------------------------------------------------


def compare_enum_strict(
    field_name: str,
    actual: Any,
    expected: Any,
) -> FieldMismatch | None:
    """Strict equality after normalizing both sides to their string value.

    Pydantic v2 hands enum-typed fields back as the StrEnum member, which
    compares equal to its underlying string. To stay robust against
    YAML-loaded ground-truth (always a plain string) and engine-loaded
    output (a StrEnum), we normalize both sides via ``_to_value``.
    """
    actual_v = _to_value(actual)
    expected_v = _to_value(expected)
    if actual_v == expected_v:
        return None
    return FieldMismatch(
        field_name=field_name,
        expected=expected_v,
        actual=actual_v,
        comparator_kind="enum_strict",
        detail=f"{actual_v!r} != {expected_v!r}",
    )


def compare_str_strict(
    field_name: str,
    actual: Any,
    expected: Any,
) -> FieldMismatch | None:
    """Strict string equality (case-sensitive)."""
    actual_v = _to_value(actual)
    expected_v = _to_value(expected)
    if not isinstance(actual_v, str) or not isinstance(expected_v, str):
        return FieldMismatch(
            field_name=field_name,
            expected=expected_v,
            actual=actual_v,
            comparator_kind="str_strict",
            detail="non-string operand",
        )
    if actual_v != expected_v:
        return FieldMismatch(
            field_name=field_name,
            expected=expected_v,
            actual=actual_v,
            comparator_kind="str_strict",
            detail=f"{actual_v!r} != {expected_v!r}",
        )
    return None


def compare_decimal_with_tolerance(
    field_name: str,
    actual: Any,
    expected: Any,
    *,
    tolerance_ticks: int,
    tick_size: Decimal,
) -> FieldMismatch | None:
    """``abs(actual - expected) <= tolerance_ticks * tick_size``.

    Uses :class:`Decimal` math (not float) so that NQ tick-by-tick
    comparisons don't accumulate floating-point drift. Both sides are
    coerced via :class:`Decimal` constructor; non-numeric values fall
    through to a structured mismatch rather than raising.
    """
    if tolerance_ticks < 0:
        raise ValueError("tolerance_ticks must be >= 0")
    if tick_size <= 0:
        raise ValueError("tick_size must be > 0")
    try:
        actual_d = Decimal(str(actual)) if actual is not None else None
        expected_d = Decimal(str(expected)) if expected is not None else None
    except (InvalidOperation, ValueError) as exc:
        return FieldMismatch(
            field_name=field_name,
            expected=expected,
            actual=actual,
            comparator_kind="decimal_tolerance",
            detail=f"non-decimal operand ({exc})",
        )
    if actual_d is None and expected_d is None:
        return None
    if actual_d is None or expected_d is None:
        return FieldMismatch(
            field_name=field_name,
            expected=expected,
            actual=actual,
            comparator_kind="decimal_tolerance",
            detail="one operand is None",
        )
    tolerance = tick_size * Decimal(tolerance_ticks)
    diff = abs(actual_d - expected_d)
    if diff <= tolerance:
        return None
    return FieldMismatch(
        field_name=field_name,
        expected=str(expected_d),
        actual=str(actual_d),
        comparator_kind="decimal_tolerance",
        detail=(
            f"diff={diff} > tolerance={tolerance} "
            f"({tolerance_ticks} ticks * {tick_size})"
        ),
    )


def compare_set_match(
    field_name: str,
    actual: Any,
    expected: Any,
) -> FieldMismatch | None:
    """Order-insensitive equality of two iterable-of-strings.

    Used for ``recommended_entry_models`` (intraday engine), ``caution_days``
    etc. where the engine may emit elements in any order. Element type is
    normalized via ``_to_value`` so a list of StrEnum members compares
    equal to a YAML list of plain strings.
    """
    actual_set = _to_str_set(actual)
    expected_set = _to_str_set(expected)
    if actual_set is None:
        return FieldMismatch(
            field_name=field_name,
            expected=list(expected_set) if expected_set is not None else expected,
            actual=actual,
            comparator_kind="set_match",
            detail="actual is not iterable / contains non-string",
        )
    if expected_set is None:
        return FieldMismatch(
            field_name=field_name,
            expected=expected,
            actual=list(actual_set),
            comparator_kind="set_match",
            detail="expected is not iterable / contains non-string",
        )
    if actual_set == expected_set:
        return None
    missing = sorted(expected_set - actual_set)
    extra = sorted(actual_set - expected_set)
    return FieldMismatch(
        field_name=field_name,
        expected=sorted(expected_set),
        actual=sorted(actual_set),
        comparator_kind="set_match",
        detail=f"missing={missing} extra={extra}",
    )


# ---------------------------------------------------------------------------
# Critical-field dispatch
# ---------------------------------------------------------------------------


def compare_critical_field(
    field_name: str,
    actual: Any,
    expected: Any,
    *,
    decimal_tolerance_ticks: int = 5,
    decimal_tick_size: Decimal = Decimal("0.25"),
) -> FieldMismatch | None:
    """Auto-dispatch by *expected* value type (ground-truth is the source of truth).

    Choosing the comparator based on the ground-truth value (rather than
    the field name) keeps the registry small — adding a new engine
    doesn't require updating a per-field-name table here. The decision
    matrix:

    * ``Enum`` instance → :func:`compare_enum_strict`
    * ``Decimal`` / ``"\\d+\\.\\d+"`` numeric string → :func:`compare_decimal_with_tolerance`
    * ``list`` / ``tuple`` / ``set`` of strings → :func:`compare_set_match`
    * ``bool`` → strict equality (booleans are ints in Python — explicit branch)
    * ``str`` → :func:`compare_str_strict`
    * everything else → strict equality with ``str()`` fallback

    Spec §4.4 column "rationale" references this dispatch table.
    """
    if isinstance(expected, Enum):
        return compare_enum_strict(field_name, actual, expected)
    if isinstance(expected, bool):
        # ``bool`` is a subclass of ``int``; check before the Decimal branch.
        if actual == expected:
            return None
        return FieldMismatch(
            field_name=field_name,
            expected=expected,
            actual=actual,
            comparator_kind="bool_strict",
            detail=f"{actual!r} != {expected!r}",
        )
    if isinstance(expected, (Decimal, int, float)) or _looks_like_decimal_string(expected):
        return compare_decimal_with_tolerance(
            field_name,
            actual,
            expected,
            tolerance_ticks=decimal_tolerance_ticks,
            tick_size=decimal_tick_size,
        )
    if isinstance(expected, (list, tuple, set, frozenset)):
        return compare_set_match(field_name, actual, expected)
    if isinstance(expected, str):
        return compare_str_strict(field_name, actual, expected)
    if expected is None:
        if actual is None:
            return None
        return FieldMismatch(
            field_name=field_name,
            expected=None,
            actual=actual,
            comparator_kind="none_strict",
            detail="expected None",
        )
    if actual == expected:
        return None
    return FieldMismatch(
        field_name=field_name,
        expected=expected,
        actual=actual,
        comparator_kind="strict_eq",
        detail=f"{actual!r} != {expected!r}",
    )


# ---------------------------------------------------------------------------
# Helpers (private)
# ---------------------------------------------------------------------------


def _to_value(maybe_enum: Any) -> Any:
    """Unwrap an :class:`Enum` to its underlying value; pass-through otherwise."""
    if isinstance(maybe_enum, Enum):
        return maybe_enum.value
    return maybe_enum


def _to_str_set(items: Any) -> set[str] | None:
    """Normalize an iterable of stringy elements into a ``set[str]``.

    Returns ``None`` if ``items`` is not iterable or any element is not
    string-coercible — caller renders that as a structured mismatch.
    """
    if items is None:
        return None
    if isinstance(items, (str, bytes)):
        return None
    if not isinstance(items, Iterable):
        return None
    out: set[str] = set()
    for elem in items:
        elem_v = _to_value(elem)
        if not isinstance(elem_v, str):
            return None
        out.add(elem_v)
    return out


def _looks_like_decimal_string(value: Any) -> bool:
    """Heuristic for "expected was authored as a quoted decimal" in YAML.

    YAML loaders surface ``"18250.00"`` (quoted) as :class:`str`. We treat
    a string that round-trips through :class:`Decimal` AND contains a
    digit AND a dot as a Decimal candidate so price fields don't fall
    through to ``compare_str_strict`` (which would fail "18250.00" vs
    Decimal("18250.00") rendered as "18250").
    """
    if not isinstance(value, str):
        return False
    if "." not in value:
        return False
    if not any(ch.isdigit() for ch in value):
        return False
    try:
        Decimal(value)
    except (InvalidOperation, ValueError):
        return False
    return True


__all__ = [
    "FieldMismatch",
    "compare_critical_field",
    "compare_decimal_with_tolerance",
    "compare_enum_strict",
    "compare_set_match",
    "compare_str_strict",
]
