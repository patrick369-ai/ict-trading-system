"""Unit tests for per-field comparators (spec §4.4).

Each comparator gets dedicated boundary coverage: equal / strict-mismatch
/ tolerance edge / non-coercible operand. The dispatch table
``compare_critical_field`` is also exercised so a YAML-loaded ground-truth
goes down the right branch.
"""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum

import pytest

from tests.harness.bias.comparators import (
    compare_critical_field,
    compare_decimal_with_tolerance,
    compare_enum_strict,
    compare_set_match,
    compare_str_strict,
)


class _BiasDirection(StrEnum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


# ---------------------------------------------------------------------------
# Enum strict
# ---------------------------------------------------------------------------


def test_compare_enum_strict_pass_when_member_equals_string() -> None:
    result = compare_enum_strict(
        "bias_direction",
        _BiasDirection.BULLISH,
        "BULLISH",
    )
    assert result is None


def test_compare_enum_strict_pass_when_both_are_members() -> None:
    result = compare_enum_strict(
        "bias_direction",
        _BiasDirection.BULLISH,
        _BiasDirection.BULLISH,
    )
    assert result is None


def test_compare_enum_strict_fail_returns_mismatch() -> None:
    result = compare_enum_strict(
        "bias_direction",
        _BiasDirection.BULLISH,
        "BEARISH",
    )
    assert result is not None
    assert result.field_name == "bias_direction"
    assert result.comparator_kind == "enum_strict"
    assert result.expected == "BEARISH"
    assert result.actual == "BULLISH"


# ---------------------------------------------------------------------------
# Decimal tolerance
# ---------------------------------------------------------------------------


def test_compare_decimal_within_tolerance_passes() -> None:
    # NQ tick = 0.25, tolerance 5 ticks = 1.25; diff 1.0 < 1.25
    result = compare_decimal_with_tolerance(
        "draw_on_liquidity_target",
        Decimal("18250.00"),
        Decimal("18249.00"),
        tolerance_ticks=5,
        tick_size=Decimal("0.25"),
    )
    assert result is None


def test_compare_decimal_at_tolerance_boundary_passes() -> None:
    result = compare_decimal_with_tolerance(
        "draw_on_liquidity_target",
        Decimal("18251.25"),
        Decimal("18250.00"),
        tolerance_ticks=5,
        tick_size=Decimal("0.25"),
    )
    assert result is None


def test_compare_decimal_just_outside_tolerance_fails() -> None:
    result = compare_decimal_with_tolerance(
        "draw_on_liquidity_target",
        Decimal("18251.50"),
        Decimal("18250.00"),
        tolerance_ticks=5,
        tick_size=Decimal("0.25"),
    )
    assert result is not None
    assert result.comparator_kind == "decimal_tolerance"
    assert "diff=1.50" in result.detail


def test_compare_decimal_with_negative_tolerance_raises() -> None:
    with pytest.raises(ValueError, match="tolerance_ticks must be"):
        compare_decimal_with_tolerance(
            "x",
            Decimal("1"),
            Decimal("1"),
            tolerance_ticks=-1,
            tick_size=Decimal("0.25"),
        )


def test_compare_decimal_with_zero_tick_size_raises() -> None:
    with pytest.raises(ValueError, match="tick_size must be"):
        compare_decimal_with_tolerance(
            "x",
            Decimal("1"),
            Decimal("1"),
            tolerance_ticks=5,
            tick_size=Decimal("0"),
        )


def test_compare_decimal_both_none_passes() -> None:
    result = compare_decimal_with_tolerance(
        "x",
        None,
        None,
        tolerance_ticks=5,
        tick_size=Decimal("0.25"),
    )
    assert result is None


def test_compare_decimal_one_none_fails() -> None:
    result = compare_decimal_with_tolerance(
        "x",
        None,
        Decimal("1"),
        tolerance_ticks=5,
        tick_size=Decimal("0.25"),
    )
    assert result is not None
    assert "one operand is None" in result.detail


# ---------------------------------------------------------------------------
# Set match (recommended_entry_models)
# ---------------------------------------------------------------------------


def test_compare_set_match_order_independent_pass() -> None:
    result = compare_set_match(
        "recommended_entry_models",
        ["UNICORN", "OTE"],
        ["OTE", "UNICORN"],
    )
    assert result is None


def test_compare_set_match_with_strenum_normalizes() -> None:
    class _Model(StrEnum):
        UNICORN = "UNICORN"
        OTE = "OTE"

    result = compare_set_match(
        "recommended_entry_models",
        [_Model.UNICORN, _Model.OTE],
        ["OTE", "UNICORN"],
    )
    assert result is None


def test_compare_set_match_extra_actual_element_fails() -> None:
    result = compare_set_match(
        "recommended_entry_models",
        ["UNICORN", "OTE", "BPR"],
        ["UNICORN", "OTE"],
    )
    assert result is not None
    assert result.comparator_kind == "set_match"
    assert "extra=['BPR']" in result.detail


def test_compare_set_match_missing_expected_element_fails() -> None:
    result = compare_set_match(
        "recommended_entry_models",
        ["OTE"],
        ["UNICORN", "OTE"],
    )
    assert result is not None
    assert "missing=['UNICORN']" in result.detail


def test_compare_set_match_non_iterable_actual_fails() -> None:
    result = compare_set_match("x", "single_string", ["a", "b"])
    assert result is not None
    assert result.comparator_kind == "set_match"


# ---------------------------------------------------------------------------
# Str strict
# ---------------------------------------------------------------------------


def test_compare_str_strict_equal_passes() -> None:
    assert compare_str_strict("session", "NY_AM", "NY_AM") is None


def test_compare_str_strict_unequal_fails() -> None:
    result = compare_str_strict("session", "LONDON", "NY_AM")
    assert result is not None
    assert result.comparator_kind == "str_strict"


def test_compare_str_strict_case_sensitive() -> None:
    result = compare_str_strict("session", "ny_am", "NY_AM")
    assert result is not None


# ---------------------------------------------------------------------------
# Critical field dispatch (the 80% gate's actual entry point)
# ---------------------------------------------------------------------------


def test_critical_dispatch_picks_enum_branch_for_enum_expected() -> None:
    result = compare_critical_field(
        "bias_direction",
        "BULLISH",
        _BiasDirection.BULLISH,
    )
    assert result is None


def test_critical_dispatch_picks_decimal_branch_for_quoted_decimal_string() -> None:
    # YAML quoted "18250.00" must route to Decimal tolerance, not str_strict
    result = compare_critical_field(
        "draw_on_liquidity_target",
        Decimal("18250.10"),
        "18250.00",
    )
    assert result is None  # within 5 ticks * 0.25 = 1.25


def test_critical_dispatch_picks_decimal_branch_for_decimal_expected() -> None:
    result = compare_critical_field(
        "draw_on_liquidity_target",
        Decimal("18260.00"),
        Decimal("18250.00"),
    )
    assert result is not None
    assert result.comparator_kind == "decimal_tolerance"


def test_critical_dispatch_picks_set_branch_for_list_expected() -> None:
    result = compare_critical_field(
        "recommended_entry_models",
        ["UNICORN", "OTE"],
        ["OTE", "UNICORN"],
    )
    assert result is None


def test_critical_dispatch_picks_str_branch_for_str_expected() -> None:
    result = compare_critical_field("session", "NY_AM", "LONDON")
    assert result is not None
    assert result.comparator_kind == "str_strict"


def test_critical_dispatch_handles_bool() -> None:
    assert compare_critical_field("weekly_profile_alignment", True, True) is None
    assert compare_critical_field("weekly_profile_alignment", True, False) is not None


def test_critical_dispatch_handles_none() -> None:
    assert compare_critical_field("optional_thing", None, None) is None
    mismatch = compare_critical_field("optional_thing", "X", None)
    assert mismatch is not None
    assert mismatch.comparator_kind == "none_strict"
