"""Engine registry — only ``daily`` is wired today; B1-B4 slots are reserved.

Per ``INN-167`` scope: "本 issue 不依赖 B1-B4 完成 — 只需要 BiasEngine
Protocol 接口锁定". The harness module + protocol are landed before the
weekly / session / intraday engines exist; when ``ict-trading-flow`` lands
B1-B4 the wiring follows the daily pattern below — see
``docs/m2/bias_layer_contract.md`` §3-§6 for the per-engine input/output
schemas.

CCR boundary: critical_field_names per engine are spec §4.2 locks. Any
change to that tuple requires harness_version bump + spec revision.
"""

from __future__ import annotations

from typing import cast

from pydantic import BaseModel

from ict_trader.adapters.llm import LLMClient
from ict_trader.bias_engine import DailyBiasEngine, DailyBiasInput, DailyBiasOutput

from .protocol import BiasEngineProtocol, BiasEngineSpec
from .recorded_provider import RecordedResponseLLMClient


class _DailyBiasEngineAdapter:
    """Wrap ``DailyBiasEngine`` so its ``run`` matches :class:`BiasEngineProtocol`.

    The Protocol's ``run`` is typed as ``(BaseModel) -> BaseModel`` (the
    harness only knows the abstract shape); ``DailyBiasEngine.run`` is
    typed as ``(DailyBiasInput) -> DailyBiasOutput``. Both are runtime-
    compatible (DailyBiasInput is a BaseModel; DailyBiasOutput is a
    BaseModel) but mypy treats Protocol method signatures invariantly.
    The adapter narrows at runtime + relaxes at the type level.
    """

    def __init__(self, *, inner: DailyBiasEngine) -> None:
        self._inner = inner

    async def run(self, input_data: BaseModel, /) -> BaseModel:
        if not isinstance(input_data, DailyBiasInput):
            raise TypeError(
                f"DailyBiasEngine expects DailyBiasInput; got {type(input_data).__name__}"
            )
        return await self._inner.run(input_data)


def _daily_factory(client: RecordedResponseLLMClient) -> BiasEngineProtocol:
    """Build a ``DailyBiasEngine`` slotted with the recorded LLM client.

    ``DailyBiasEngine.__init__`` type-hints ``llm_client: LLMClient``;
    :class:`RecordedResponseLLMClient` duck-types only ``complete()`` and
    intentionally does not subclass ``LLMClient`` (which would drag in a
    full provider chain). Spec §3.1 explicitly accepts this duck-typed
    injection — we cast at the boundary so type-checkers see what's
    actually safe.
    """
    inner = DailyBiasEngine(llm_client=cast(LLMClient, client))
    return _DailyBiasEngineAdapter(inner=inner)


_DAILY_SPEC = BiasEngineSpec(
    name="daily",
    input_type=DailyBiasInput,
    output_type=DailyBiasOutput,
    critical_field_names=("bias_direction", "expected_day_type"),
    engine_factory=_daily_factory,
)


ENGINE_REGISTRY: dict[str, BiasEngineSpec] = {
    "daily": _DAILY_SPEC,
}


__all__ = ["ENGINE_REGISTRY"]
