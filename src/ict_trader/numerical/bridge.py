"""Decimal ↔ float64 bridge — emit-time price conversion.

Spec: ``docs/m2/pda_vectorization_contract.md`` §3.3.

Batch detector backends produce ``float64`` price columns; converting
back to ``Decimal`` for Pydantic-modeled entity emission goes through
``float_to_decimal``. The conversion quantizes to the instrument's
``tick_size`` with ``ROUND_HALF_EVEN`` (Pydantic v2 / Decimal default)
so equivalence with streaming is byte-for-byte at the contract boundary.
"""

from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal


def float_to_decimal(price_f64: float, tick_size_dec: Decimal) -> Decimal:
    """Convert a ``float64`` price to ``Decimal`` quantized to ``tick_size``.

    Uses ``ROUND_HALF_EVEN`` which matches:
      - Python ``round``
      - numpy ``np.round``
      - Pydantic v2 ``Decimal`` default

    The conversion goes via ``Decimal(str(price_f64))`` to avoid the
    spurious binary expansion (e.g. ``Decimal(0.1)`` →
    ``"0.1000000000000000055511151231257827021181583404541015625"``).
    Then we divide by ``tick_size``, round half-even to int, multiply
    back. This snaps to the tick grid and avoids ``"0.249999..."``
    visual loss when ``price_f64`` is the result of e.g. ``0.1 + 0.15``.

    Args:
        price_f64: ``float`` price (e.g. from a batch DataFrame column).
            Must be finite (NaN / inf raises).
        tick_size_dec: positive ``Decimal`` tick increment (e.g.
            ``Decimal("0.25")`` for NQ).

    Returns:
        ``Decimal`` quantized to ``tick_size_dec``.

    Raises:
        ValueError: NaN/inf price, non-positive ``tick_size``.

    Example:
        >>> from decimal import Decimal
        >>> float_to_decimal(15014.249, Decimal("0.25"))
        Decimal('15014.25')
        >>> float_to_decimal(15014.125, Decimal("0.25"))
        Decimal('15014.00')
    """
    if tick_size_dec <= Decimal(0):
        raise ValueError(
            f"float_to_decimal tick_size must be > 0, got {tick_size_dec!r}"
        )
    if price_f64 != price_f64:  # NaN check (NaN != NaN)
        raise ValueError("float_to_decimal price must be finite (got NaN)")
    if price_f64 in (float("inf"), float("-inf")):
        raise ValueError(f"float_to_decimal price must be finite, got {price_f64!r}")

    price_dec = Decimal(str(price_f64))
    units = (price_dec / tick_size_dec).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
    return units * tick_size_dec


def decimal_to_float(price_dec: Decimal) -> float:
    """Reverse direction — ``Decimal`` → ``float64`` via 8 dp quantize lock.

    Mirrors ``arrays._decimal_to_float64`` but exported for callers
    outside ``candles_to_arrays`` (e.g. detector batch backends that
    accept Decimal-typed config like ``min_size_ticks * tick_size``).

    Args:
        price_dec: ``Decimal`` price.

    Returns:
        ``float`` (``float64`` precision).

    Example:
        >>> from decimal import Decimal
        >>> decimal_to_float(Decimal("15014.25"))
        15014.25
    """
    return float(price_dec.quantize(Decimal("0.00000001")))
