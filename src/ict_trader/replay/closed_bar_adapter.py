"""Adapters from data-facing closed-bar steps to replay runner input."""

from __future__ import annotations

from collections.abc import AsyncIterable, AsyncIterator, Iterable, Iterator
from datetime import datetime, timedelta

from ..data_pipeline import ClosedBarFailurePolicy, ClosedBarSourceStep, ClosedBarSourceStream
from ..data_pipeline.models import Candle
from .runner import M1ClosedBarInput


def m1_closed_bar_as_of(candle: Candle) -> datetime:
    """Return the first valid runner ``as_of`` for a closed-bar candle."""

    return candle.ts_utc + timedelta(seconds=candle.timeframe.seconds())


def m1_closed_bar_input_from_candle(sequence: int, candle: Candle) -> M1ClosedBarInput:
    """Build one deterministic pseudo-live runner input from a candle."""

    return M1ClosedBarInput(
        sequence=sequence,
        candle=candle,
        data_watermark=candle.ts_utc,
        as_of=m1_closed_bar_as_of(candle),
    )


def m1_closed_bar_inputs_from_candles(candles: Iterable[Candle]) -> Iterator[M1ClosedBarInput]:
    """Map an ordered closed-candle stream into pseudo-live runner input."""

    for sequence, candle in enumerate(candles):
        yield m1_closed_bar_input_from_candle(sequence, candle)


def m1_closed_bar_inputs_from_source_steps(
    steps: Iterable[ClosedBarSourceStep],
) -> Iterator[M1ClosedBarInput]:
    """Map source-agnostic closed-bar steps into ``M1BarDrivenRunner`` input."""

    for step in steps:
        yield m1_closed_bar_input_from_source_step(step)


def m1_closed_bar_inputs_from_source_stream(
    stream: ClosedBarSourceStream,
    *,
    open_bar_policy: ClosedBarFailurePolicy = "fail",
    duplicate_policy: ClosedBarFailurePolicy = "fail",
) -> Iterator[M1ClosedBarInput]:
    """Map one strict source-agnostic stream into pseudo-live runner input."""

    yield from m1_closed_bar_inputs_from_source_steps(
        stream.iter_steps(
            open_bar_policy=open_bar_policy,
            duplicate_policy=duplicate_policy,
        )
    )


def m1_closed_bar_input_from_source_step(step: ClosedBarSourceStep) -> M1ClosedBarInput:
    """Build one runner input from a source-visible closed-bar step."""

    return M1ClosedBarInput(
        sequence=step.sequence,
        candle=step.candle,
        data_watermark=step.data_watermark,
        as_of=step.as_of,
    )


async def async_m1_closed_bar_inputs_from_source_steps(
    steps: AsyncIterable[ClosedBarSourceStep],
) -> AsyncIterator[M1ClosedBarInput]:
    """Async-map source-agnostic closed-bar steps into runner input."""

    async for step in steps:
        yield m1_closed_bar_input_from_source_step(step)


__all__ = [
    "async_m1_closed_bar_inputs_from_source_steps",
    "m1_closed_bar_as_of",
    "m1_closed_bar_input_from_candle",
    "m1_closed_bar_input_from_source_step",
    "m1_closed_bar_inputs_from_candles",
    "m1_closed_bar_inputs_from_source_steps",
    "m1_closed_bar_inputs_from_source_stream",
]
