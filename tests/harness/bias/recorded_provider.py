"""Transport-level recorded LLM client used by the harness.

The harness MUST NOT hit a real LLM (per ``docs/m2/bias_backtest_harness_contract.md``
§1.3.2 invariant). This client duck-types ``LLMClient.complete`` so a bias
engine constructed with it goes through the same prompt-assembly +
``_parse_response`` codepath as production, but the LLM response is read
verbatim from a fixture's ``recorded_llm.json`` instead of crossing the
network.

Spec §3.3 forbids reusing ``adapters/llm/recorded_response.py`` (that one
is a narrative-domain envelope, not a transport).
"""

from __future__ import annotations

from ict_trader.adapters.llm import LLMResponse


class RecordedResponseLLMClient:
    """Drop-in for ``LLMClient`` that always returns a fixture's recorded text.

    Intentionally **not** a subclass of :class:`LLMClient` — that class
    requires a fully wired provider chain and yaml-config object. We
    duck-type the ``complete`` shape because the bias engines only
    consume that one method.

    Each recorded client is bound to a single fixture; the harness
    constructs a new one per fixture (matching spec §3.1 "fallback_chain
    empty + caching disabled" intent at the harness-private layer).

    Attributes:
        calls: list of ``complete()`` invocation kwargs captured for
            assertions / debugging. Tests can read this to verify the
            engine actually dispatched the expected prompt blocks.
    """

    def __init__(
        self,
        *,
        raw_text: str,
        model: str,
        provider: str,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> None:
        if not raw_text:
            raise ValueError(
                "RecordedResponseLLMClient raw_text must be non-empty — "
                "an empty body is treated as transient by real providers"
            )
        if not model:
            raise ValueError("RecordedResponseLLMClient model must be non-empty")
        if not provider:
            raise ValueError("RecordedResponseLLMClient provider must be non-empty")
        self._raw_text = raw_text
        self._model = model
        self._provider = provider
        self._input_tokens = input_tokens
        self._output_tokens = output_tokens
        self.calls: list[dict[str, object]] = []

    async def complete(
        self,
        *,
        system: str,
        user: str,
        model_tier: str,
        prompt_cache: bool = True,
    ) -> LLMResponse:
        """Return the recorded payload, ignoring caching / prompt blocks."""
        self.calls.append(
            {
                "system": system,
                "user": user,
                "model_tier": model_tier,
                "prompt_cache": prompt_cache,
            }
        )
        return LLMResponse(
            text=self._raw_text,
            model=self._model,
            provider=self._provider,
            prompt_cache_hit=None,
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
        )


__all__ = ["RecordedResponseLLMClient"]
