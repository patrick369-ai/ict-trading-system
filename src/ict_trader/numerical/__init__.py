"""Numerical helpers for PDA vectorization (M2 Stream B / INN-128).

Spec: ``docs/m2/pda_vectorization_contract.md`` §3.

This module is the boundary between Decimal-typed streaming primitives
(``data_pipeline.models.Candle``, ``pda_engine`` detector entities) and
numpy-typed batch detector backends. Public surface is intentionally
narrow:

- ``candles_to_arrays``: ``list[Candle]`` → numpy dict (dtype-locked).
- ``rolling_max`` / ``rolling_min`` / ``compute_atr``: rolling primitives.
- ``find_swing_points``: vectorized Pine ``swings(length)``.
- ``crosses_anchor``: vectorized close-through-anchor.
- ``displacement_flag``: vectorized ATR-based displacement test.
- ``quantize_to_ticks``: float drift defense.
- ``float_to_decimal`` / ``decimal_to_float``: emit-time bridge.

dtype lock: see each helper's docstring; ``arrays.PRICE_DTYPE`` /
``VOLUME_DTYPE`` / ``TS_NS_DTYPE`` / ``IS_CLOSED_DTYPE`` are exported for
consumer asserts.
"""

from __future__ import annotations

from .arrays import (
    IS_CLOSED_DTYPE,
    PRICE_DTYPE,
    TS_NS_DTYPE,
    VOLUME_DTYPE,
    NumericalInputError,
    candles_to_arrays,
)
from .bridge import decimal_to_float, float_to_decimal
from .geometry import crosses_anchor
from .quality import displacement_flag, quantize_to_ticks
from .rolling import compute_atr, rolling_max, rolling_min
from .swings import find_swing_points

__all__ = [
    "IS_CLOSED_DTYPE",
    "PRICE_DTYPE",
    "TS_NS_DTYPE",
    "VOLUME_DTYPE",
    "NumericalInputError",
    "candles_to_arrays",
    "compute_atr",
    "crosses_anchor",
    "decimal_to_float",
    "displacement_flag",
    "find_swing_points",
    "float_to_decimal",
    "quantize_to_ticks",
    "rolling_max",
    "rolling_min",
]
