"""Locked engine protocol + spec record consumed by the harness.

The harness does **not** import any concrete bias engine — it only depends
on this protocol so it can run in parallel with B1-B4 implementation
(per ``INN-167`` scope: "本 issue 不依赖 B1-B4 完成 — 只需要 BiasEngine
Protocol 接口锁定").
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from pydantic import BaseModel

from .recorded_provider import RecordedResponseLLMClient


@runtime_checkable
class BiasEngineProtocol(Protocol):
    """Async LLM-backed bias engine call signature.

    All four B1-B4 engines (``DailyBiasEngine`` / ``WeeklyBiasEngine`` /
    ``SessionBiasEngine`` / ``IntradayBiasEngine``) implement this shape:
    one ``run`` coroutine that takes a Pydantic input and returns a
    Pydantic output. The harness only cares about this surface — the
    LLM transport is injected at construction (see
    :class:`BiasEngineSpec`).
    """

    async def run(self, input_data: BaseModel, /) -> BaseModel:  # pragma: no cover - protocol
        ...


EngineFactory = Callable[[RecordedResponseLLMClient], BiasEngineProtocol]


@dataclass(frozen=True)
class BiasEngineSpec:
    """Registry record describing one bias engine the harness can drive.

    Attributes:
        name: stable identifier used in fixtures + CLI (``daily`` / ``weekly``
            / ``session`` / ``intraday``).
        input_type: Pydantic model class for the engine's ``run`` input;
            harness uses ``model_validate_json`` to load ``input.json``.
        output_type: Pydantic model class for the engine's ``run`` output;
            harness uses this to typecheck critical-field names early so a
            typo in ``ground_truth.yaml`` becomes a fixture-load blocker
            rather than a silent miss.
        critical_field_names: tuple of field names locked per
            ``docs/m2/bias_backtest_harness_contract.md`` §4.2 — the only
            fields that gate the 80% threshold. ``ground_truth.yaml`` may
            include additional soft fields for reporting only.
        engine_factory: callable that, given a :class:`RecordedResponseLLMClient`
            (which duck-types ``LLMClient``), returns a fresh engine
            instance. Caller injects this so the harness package never
            imports the four engine implementations directly.
    """

    name: str
    input_type: type[BaseModel]
    output_type: type[BaseModel]
    critical_field_names: tuple[str, ...]
    engine_factory: EngineFactory

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("BiasEngineSpec.name must be non-empty")
        if not self.critical_field_names:
            raise ValueError(
                "BiasEngineSpec.critical_field_names must list at least one field — "
                "harness 80% gate would always pass with zero gated fields"
            )
        unknown = [
            field
            for field in self.critical_field_names
            if field not in self.output_type.model_fields
        ]
        if unknown:
            raise ValueError(
                f"critical_field_names {unknown!r} not declared on "
                f"{self.output_type.__name__}.model_fields — fix the registry "
                f"so a typo doesn't silently bypass the 80% gate"
            )


__all__ = [
    "BiasEngineProtocol",
    "BiasEngineSpec",
    "EngineFactory",
]
