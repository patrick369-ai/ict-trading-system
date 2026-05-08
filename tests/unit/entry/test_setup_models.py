"""Tests for entry_engine.models — Setup data structures.

Sprint 3.3.A scaffolding (Phase 6 entry models). Setup is the v0 emit product
of Unicorn / OTE detectors:每个 Setup 在 ARMED 状态时已携带完整 entry/SL/TP
arithmetic + supporting atom refs + explain。

Trade-arithmetic invariants(direction-respecting):
    BULLISH (LONG):  sl < entry < tp1 (< tp2)
    BEARISH (SHORT): tp2 (< tp1) < entry < sl
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from ict_trader.data_pipeline.models import Timeframe
from ict_trader.entry_engine.models import (
    Setup,
    SetupModel,
    SetupQualityFlags,
    SetupState,
)
from ict_trader.pda_engine.models import FVGDirection


def _ts() -> datetime:
    return datetime(2026, 4, 29, 14, 30, tzinfo=UTC)


def _quality(bias_aligned: bool = True) -> SetupQualityFlags:
    return SetupQualityFlags(bias_aligned=bias_aligned)


def _refs() -> dict[str, UUID]:
    return {"breaker": uuid4(), "fvg": uuid4()}


# ---------------------------------------------------------------------------
# Trade arithmetic — happy path
# ---------------------------------------------------------------------------


def test_bullish_setup_valid_arithmetic_ok() -> None:
    setup = Setup(
        model_name=SetupModel.UNICORN,
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=FVGDirection.BULLISH,
        formation_ts=_ts(),
        entry_price=Decimal("18000.00"),
        sl_price=Decimal("17985.00"),
        tp1_price=Decimal("18030.00"),
        tp2_price=Decimal("18060.00"),
        supporting_atom_refs=_refs(),
        quality_flags=_quality(),
        explain=["geometry ok", "bias aligned"],
    )
    assert setup.state == SetupState.ARMED
    assert setup.model_name == SetupModel.UNICORN


def test_bearish_setup_valid_arithmetic_ok() -> None:
    setup = Setup(
        model_name=SetupModel.OTE,
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=FVGDirection.BEARISH,
        formation_ts=_ts(),
        entry_price=Decimal("18000.00"),
        sl_price=Decimal("18015.00"),
        tp1_price=Decimal("17970.00"),
        tp2_price=Decimal("17940.00"),
        supporting_atom_refs=_refs(),
        quality_flags=_quality(),
        explain=["sweep + OTE"],
    )
    assert setup.direction == FVGDirection.BEARISH


def test_setup_state_defaults_armed() -> None:
    setup = Setup(
        model_name=SetupModel.UNICORN,
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=FVGDirection.BULLISH,
        formation_ts=_ts(),
        entry_price=Decimal("18000"),
        sl_price=Decimal("17985"),
        tp1_price=Decimal("18030"),
        supporting_atom_refs=_refs(),
        quality_flags=_quality(),
        explain=["x"],
    )
    assert setup.state == SetupState.ARMED


def test_setup_tp_optional() -> None:
    """TP1/TP2 may be None when no opposing pool/DOL is available."""
    setup = Setup(
        model_name=SetupModel.UNICORN,
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=FVGDirection.BULLISH,
        formation_ts=_ts(),
        entry_price=Decimal("18000"),
        sl_price=Decimal("17985"),
        tp1_price=None,
        tp2_price=None,
        supporting_atom_refs=_refs(),
        quality_flags=_quality(),
        explain=["x"],
    )
    assert setup.tp1_price is None
    assert setup.tp2_price is None


# ---------------------------------------------------------------------------
# Trade arithmetic — direction violation
# ---------------------------------------------------------------------------


def test_bullish_sl_at_or_above_entry_rejected() -> None:
    with pytest.raises(ValidationError, match="BULLISH"):
        Setup(
            model_name=SetupModel.UNICORN,
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            formation_ts=_ts(),
            entry_price=Decimal("18000"),
            sl_price=Decimal("18000"),  # same as entry — invalid
            tp1_price=Decimal("18030"),
            supporting_atom_refs=_refs(),
            quality_flags=_quality(),
            explain=["x"],
        )


def test_bearish_sl_at_or_below_entry_rejected() -> None:
    with pytest.raises(ValidationError, match="BEARISH"):
        Setup(
            model_name=SetupModel.OTE,
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BEARISH,
            formation_ts=_ts(),
            entry_price=Decimal("18000"),
            sl_price=Decimal("17999"),  # below entry — wrong side for short
            tp1_price=Decimal("17970"),
            supporting_atom_refs=_refs(),
            quality_flags=_quality(),
            explain=["x"],
        )


def test_bullish_tp_at_or_below_entry_rejected() -> None:
    with pytest.raises(ValidationError, match="BULLISH"):
        Setup(
            model_name=SetupModel.UNICORN,
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            formation_ts=_ts(),
            entry_price=Decimal("18000"),
            sl_price=Decimal("17985"),
            tp1_price=Decimal("17995"),  # below entry — wrong side for long
            supporting_atom_refs=_refs(),
            quality_flags=_quality(),
            explain=["x"],
        )


def test_bearish_tp_at_or_above_entry_rejected() -> None:
    with pytest.raises(ValidationError, match="BEARISH"):
        Setup(
            model_name=SetupModel.OTE,
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BEARISH,
            formation_ts=_ts(),
            entry_price=Decimal("18000"),
            sl_price=Decimal("18015"),
            tp2_price=Decimal("18005"),  # above entry — wrong side for short
            supporting_atom_refs=_refs(),
            quality_flags=_quality(),
            explain=["x"],
        )


# ---------------------------------------------------------------------------
# Computed properties
# ---------------------------------------------------------------------------


def test_risk_per_unit_absolute() -> None:
    bullish = Setup(
        model_name=SetupModel.UNICORN,
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=FVGDirection.BULLISH,
        formation_ts=_ts(),
        entry_price=Decimal("18000"),
        sl_price=Decimal("17985"),
        tp1_price=Decimal("18030"),
        supporting_atom_refs=_refs(),
        quality_flags=_quality(),
        explain=["x"],
    )
    assert bullish.risk_per_unit == Decimal("15")

    bearish = Setup(
        model_name=SetupModel.UNICORN,
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=FVGDirection.BEARISH,
        formation_ts=_ts(),
        entry_price=Decimal("18000"),
        sl_price=Decimal("18020"),
        tp1_price=Decimal("17960"),
        supporting_atom_refs=_refs(),
        quality_flags=_quality(),
        explain=["x"],
    )
    assert bearish.risk_per_unit == Decimal("20")


def test_rr_to_tp1_and_tp2() -> None:
    setup = Setup(
        model_name=SetupModel.UNICORN,
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=FVGDirection.BULLISH,
        formation_ts=_ts(),
        entry_price=Decimal("18000"),
        sl_price=Decimal("17985"),  # risk = 15
        tp1_price=Decimal("18030"),  # +30 → RR 2.0
        tp2_price=Decimal("18045"),  # +45 → RR 3.0
        supporting_atom_refs=_refs(),
        quality_flags=_quality(),
        explain=["x"],
    )
    assert setup.rr_to_tp1 == Decimal("2")
    assert setup.rr_to_tp2 == Decimal("3")


def test_rr_none_when_tp_missing() -> None:
    setup = Setup(
        model_name=SetupModel.UNICORN,
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=FVGDirection.BULLISH,
        formation_ts=_ts(),
        entry_price=Decimal("18000"),
        sl_price=Decimal("17985"),
        tp1_price=None,
        tp2_price=None,
        supporting_atom_refs=_refs(),
        quality_flags=_quality(),
        explain=["x"],
    )
    assert setup.rr_to_tp1 is None
    assert setup.rr_to_tp2 is None


# ---------------------------------------------------------------------------
# QualityFlags & supporting_atom_refs
# ---------------------------------------------------------------------------


def test_quality_flags_bias_aligned_required() -> None:
    """bias_aligned is the one mandatory quality field — others default None
    (Decision #21 / atom_minimalism: layer-缺失 = None,不 default False)."""
    flags = SetupQualityFlags(bias_aligned=True)
    assert flags.bias_aligned is True
    assert flags.killzone is None
    assert flags.news_blackout is None
    assert flags.htf_narrative_clear is None
    assert flags.dealing_range_clear is None
    assert flags.overlap_size_ticks is None
    assert flags.entered_at_sweet_spot is None
    assert flags.near_dol is None


def test_quality_flags_bias_aligned_must_be_provided() -> None:
    with pytest.raises(ValidationError):
        SetupQualityFlags()  # type: ignore[call-arg]


def test_quality_flags_bias_aligned_three_valued() -> None:
    """INN-199 lock (2026-05-08): bias_aligned is three-valued. None is the
    canonical value when daily bias is NEUTRAL (Decision #25 None ≠ False)."""
    matched = SetupQualityFlags(bias_aligned=True)
    opposed = SetupQualityFlags(bias_aligned=False)
    neutral = SetupQualityFlags(bias_aligned=None)
    assert matched.bias_aligned is True
    assert opposed.bias_aligned is False
    assert neutral.bias_aligned is None


def test_supporting_atom_refs_arbitrary_keys() -> None:
    refs: dict[str, UUID] = {
        "breaker": uuid4(),
        "fvg": uuid4(),
        "mss": uuid4(),
        "sweep": uuid4(),
    }
    setup = Setup(
        model_name=SetupModel.UNICORN,
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=FVGDirection.BULLISH,
        formation_ts=_ts(),
        entry_price=Decimal("18000"),
        sl_price=Decimal("17985"),
        tp1_price=Decimal("18030"),
        supporting_atom_refs=refs,
        quality_flags=_quality(),
        explain=["x"],
    )
    assert set(setup.supporting_atom_refs.keys()) == {"breaker", "fvg", "mss", "sweep"}


def test_explain_must_be_non_empty() -> None:
    """A Setup without any explain entries is meaningless — every emit MUST
    record at least one human-readable rationale."""
    with pytest.raises(ValidationError):
        Setup(
            model_name=SetupModel.UNICORN,
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            formation_ts=_ts(),
            entry_price=Decimal("18000"),
            sl_price=Decimal("17985"),
            tp1_price=Decimal("18030"),
            supporting_atom_refs=_refs(),
            quality_flags=_quality(),
            explain=[],
        )


def test_setup_is_frozen() -> None:
    """frozen — Setup is immutable post-emit (downstream Engine builds a new
    one for state transitions in v1)."""
    setup = Setup(
        model_name=SetupModel.UNICORN,
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=FVGDirection.BULLISH,
        formation_ts=_ts(),
        entry_price=Decimal("18000"),
        sl_price=Decimal("17985"),
        tp1_price=Decimal("18030"),
        supporting_atom_refs=_refs(),
        quality_flags=_quality(),
        explain=["x"],
    )
    with pytest.raises(ValidationError):
        setup.entry_price = Decimal("99999")
