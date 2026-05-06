"""Unit tests for ``BrokerInstrumentRegistry`` + ``BrokerInstrumentSpec``."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from ict_trader.adapters.broker import BrokerInstrumentRegistry, BrokerInstrumentSpec


def test_default_micro_futures_has_four_symbols() -> None:
    reg = BrokerInstrumentRegistry.default_micro_futures()
    assert reg.symbols() == ["MCL", "MES", "MGC", "MNQ"]
    assert reg.default_symbol == "MNQ"


def test_spec_point_value_derives_from_tick() -> None:
    reg = BrokerInstrumentRegistry.default_micro_futures()
    assert reg.get("MNQ").point_value == Decimal("2")
    assert reg.get("MES").point_value == Decimal("5")
    assert reg.get("MGC").point_value == Decimal("10")
    assert reg.get("MCL").point_value == Decimal("100")


def test_spec_validates_tick_value_not_below_tick_size() -> None:
    with pytest.raises(ValueError, match="suspicious for futures"):
        BrokerInstrumentSpec(
            symbol="BAD",
            tick_size=Decimal("1.0"),
            tick_value=Decimal("0.1"),
        )


def test_registry_get_unknown_raises() -> None:
    reg = BrokerInstrumentRegistry.default_micro_futures()
    with pytest.raises(KeyError, match="unknown symbol"):
        reg.get("ZZZZ")


def test_registry_has_returns_bool() -> None:
    reg = BrokerInstrumentRegistry.default_micro_futures()
    assert reg.has("MNQ") is True
    assert reg.has("XYZ") is False


def test_registry_from_yaml_round_trip() -> None:
    """The project's ``config/instruments.yaml`` loads cleanly and matches
    the hard-coded micro-futures defaults."""
    project_root = Path(__file__).resolve().parents[4]
    yaml_path = project_root / "config" / "instruments.yaml"
    reg_yaml = BrokerInstrumentRegistry.from_yaml(yaml_path)
    reg_default = BrokerInstrumentRegistry.default_micro_futures()
    assert reg_yaml.symbols() == reg_default.symbols()
    for sym in reg_yaml.symbols():
        assert reg_yaml.get(sym).tick_size == reg_default.get(sym).tick_size
        assert reg_yaml.get(sym).tick_value == reg_default.get(sym).tick_value
        assert reg_yaml.get(sym).contract_size == reg_default.get(sym).contract_size


def test_registry_rejects_default_symbol_not_in_specs() -> None:
    with pytest.raises(ValueError, match="default_symbol"):
        BrokerInstrumentRegistry(
            {"MNQ": BrokerInstrumentSpec(
                symbol="MNQ",
                tick_size=Decimal("0.25"),
                tick_value=Decimal("0.50"),
            )},
            default_symbol="MES",
        )


def test_registry_rejects_empty_specs() -> None:
    with pytest.raises(ValueError, match="at least one spec"):
        BrokerInstrumentRegistry({})
