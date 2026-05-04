"""Adapters from data-facing closed-bar steps to replay runner input."""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from ..data_pipeline import ClosedBarSourceStep
from .runner import M1ClosedBarInput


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


__all__ = ["m1_closed_bar_inputs_from_source_steps"]
