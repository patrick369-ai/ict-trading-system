"""Adapters from data-facing closed-bar steps to replay runner input."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta

from ..data_pipeline import ClosedBarSourceStep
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
        yield M1ClosedBarInput(
            sequence=step.sequence,
            candle=step.candle,
            data_watermark=step.data_watermark,
            as_of=step.as_of,
        )


__all__ = [
    "m1_closed_bar_as_of",
    "m1_closed_bar_input_from_candle",
    "m1_closed_bar_inputs_from_candles",
    "m1_closed_bar_inputs_from_source_steps",
]
