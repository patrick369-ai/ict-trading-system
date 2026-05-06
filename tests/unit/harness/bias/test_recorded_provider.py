"""Unit tests for :class:`RecordedResponseLLMClient`."""

from __future__ import annotations

import pytest

from tests.harness.bias.recorded_provider import RecordedResponseLLMClient


async def test_complete_returns_recorded_text() -> None:
    client = RecordedResponseLLMClient(
        raw_text="hello world",
        model="deepseek-chat",
        provider="deepseek",
    )
    response = await client.complete(
        system="sys block",
        user="usr block",
        model_tier="daily_bias",
    )
    assert response.text == "hello world"
    assert response.model == "deepseek-chat"
    assert response.provider == "deepseek"


async def test_complete_records_invocation() -> None:
    client = RecordedResponseLLMClient(
        raw_text="x",
        model="m",
        provider="p",
    )
    await client.complete(system="s", user="u", model_tier="daily_bias", prompt_cache=False)
    await client.complete(system="s2", user="u2", model_tier="weekly_bias")
    assert len(client.calls) == 2
    assert client.calls[0]["model_tier"] == "daily_bias"
    assert client.calls[0]["prompt_cache"] is False
    assert client.calls[1]["prompt_cache"] is True


async def test_complete_passes_token_counts_through() -> None:
    client = RecordedResponseLLMClient(
        raw_text="x",
        model="m",
        provider="p",
        input_tokens=42,
        output_tokens=7,
    )
    response = await client.complete(system="s", user="u", model_tier="t")
    assert response.input_tokens == 42
    assert response.output_tokens == 7
    assert response.prompt_cache_hit is None


def test_empty_raw_text_rejected() -> None:
    with pytest.raises(ValueError, match="raw_text"):
        RecordedResponseLLMClient(raw_text="", model="m", provider="p")


def test_empty_model_rejected() -> None:
    with pytest.raises(ValueError, match="model"):
        RecordedResponseLLMClient(raw_text="x", model="", provider="p")


def test_empty_provider_rejected() -> None:
    with pytest.raises(ValueError, match="provider"):
        RecordedResponseLLMClient(raw_text="x", model="m", provider="")
