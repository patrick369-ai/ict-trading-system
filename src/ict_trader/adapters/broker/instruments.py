"""Broker-side instrument metadata — tick size, tick value, contract size.

Loaded from ``config/instruments.yaml`` ``broker_specs`` block. Used by
``PaperSimBrokerAdapter`` for fill simulation + dollar P&L computation, and
will be reused by future production broker adapters (Tradovate, ProjectX) so
the per-symbol contract metadata lives in one place.

Stage A→B 路径 (ADR-001 v2): the same registry shape services paper-sim and
the production broker once it lands; only the matching engine differs.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator


class BrokerInstrumentSpec(BaseModel):
    """Per-symbol contract metadata used by the broker layer."""

    model_config = ConfigDict(frozen=True)

    symbol: str
    description: str = ""
    tick_size: Decimal = Field(gt=0)
    tick_value: Decimal = Field(gt=0)
    contract_size: Decimal = Field(default=Decimal("1"), gt=0)
    currency: str = "USD"

    @property
    def point_value(self) -> Decimal:
        """USD per 1.00 price-point per contract = tick_value / tick_size."""
        return self.tick_value / self.tick_size

    @model_validator(mode="after")
    def _check_consistency(self) -> BrokerInstrumentSpec:
        # tick_value / tick_size should be a clean point value; sanity floor only.
        if self.tick_value < self.tick_size:
            # Allowed in principle (e.g. some FX micro lots), but flag a sanity
            # warning by raising — paper-sim shouldn't accept malformed specs.
            raise ValueError(
                f"{self.symbol}: tick_value ({self.tick_value}) "
                f"< tick_size ({self.tick_size}) is suspicious for futures"
            )
        return self


class BrokerInstrumentRegistry:
    """Symbol → ``BrokerInstrumentSpec`` lookup with a default-symbol fallback.

    Built either explicitly (``BrokerInstrumentRegistry({...})``), from a YAML
    config (``from_yaml(path)``), or from the project's hard-coded micro-futures
    defaults (``default_micro_futures()``). Tests prefer the latter so they
    don't depend on filesystem state.
    """

    def __init__(
        self,
        specs: dict[str, BrokerInstrumentSpec],
        *,
        default_symbol: str | None = None,
    ) -> None:
        if not specs:
            raise ValueError("BrokerInstrumentRegistry requires at least one spec")
        self._specs: dict[str, BrokerInstrumentSpec] = dict(specs)
        if default_symbol is not None and default_symbol not in self._specs:
            raise ValueError(
                f"default_symbol {default_symbol!r} not in registry "
                f"(known: {sorted(self._specs)})"
            )
        self._default_symbol = default_symbol

    def has(self, symbol: str) -> bool:
        return symbol in self._specs

    def get(self, symbol: str) -> BrokerInstrumentSpec:
        spec = self._specs.get(symbol)
        if spec is None:
            raise KeyError(
                f"unknown symbol {symbol!r}; "
                f"known: {sorted(self._specs)}; "
                f"default: {self._default_symbol!r}"
            )
        return spec

    def symbols(self) -> list[str]:
        return sorted(self._specs)

    @property
    def default_symbol(self) -> str | None:
        return self._default_symbol

    @classmethod
    def from_yaml(cls, path: str | Path) -> BrokerInstrumentRegistry:
        with Path(path).open() as f:
            data: Any = yaml.safe_load(f)
        if not isinstance(data, dict) or "broker_specs" not in data:
            raise ValueError(
                f"{path}: missing top-level 'broker_specs' key — expected the "
                "format documented in config/instruments.yaml"
            )
        block = data["broker_specs"]
        symbols_block = block.get("symbols") or {}
        if not isinstance(symbols_block, dict):
            raise ValueError(f"{path}: broker_specs.symbols must be a mapping")

        specs: dict[str, BrokerInstrumentSpec] = {}
        for sym, raw in symbols_block.items():
            if not isinstance(raw, dict):
                raise ValueError(
                    f"{path}: broker_specs.symbols.{sym} must be a mapping"
                )
            specs[sym] = BrokerInstrumentSpec(
                symbol=sym,
                description=str(raw.get("description", "")),
                tick_size=Decimal(str(raw["tick_size"])),
                tick_value=Decimal(str(raw["tick_value"])),
                contract_size=Decimal(str(raw.get("contract_size", "1"))),
                currency=str(raw.get("currency", "USD")),
            )
        default = block.get("default_symbol")
        return cls(specs, default_symbol=default if default in specs else None)

    @classmethod
    def default_micro_futures(cls) -> BrokerInstrumentRegistry:
        """Project-wide micro-futures defaults (MNQ / MES / MGC / MCL).

        Used by tests + bootstrap. Mirrors ``config/instruments.yaml`` so the
        fallback path produces identical behavior to the YAML-loaded one.
        """
        specs = {
            "MNQ": BrokerInstrumentSpec(
                symbol="MNQ",
                description="Micro E-mini Nasdaq-100 futures",
                tick_size=Decimal("0.25"),
                tick_value=Decimal("0.50"),
                contract_size=Decimal("2"),
            ),
            "MES": BrokerInstrumentSpec(
                symbol="MES",
                description="Micro E-mini S&P 500 futures",
                tick_size=Decimal("0.25"),
                tick_value=Decimal("1.25"),
                contract_size=Decimal("5"),
            ),
            "MGC": BrokerInstrumentSpec(
                symbol="MGC",
                description="Micro Gold futures",
                tick_size=Decimal("0.10"),
                tick_value=Decimal("1.00"),
                contract_size=Decimal("10"),
            ),
            "MCL": BrokerInstrumentSpec(
                symbol="MCL",
                description="Micro WTI Crude Oil futures",
                tick_size=Decimal("0.01"),
                tick_value=Decimal("1.00"),
                contract_size=Decimal("100"),
            ),
        }
        return cls(specs, default_symbol="MNQ")


__all__ = ["BrokerInstrumentRegistry", "BrokerInstrumentSpec"]
