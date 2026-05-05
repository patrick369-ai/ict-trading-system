"""``candles_to_arrays`` — Decimal/datetime → numpy boundary for batch detectors.

Per ``docs/m2/pda_vectorization_contract.md`` §3.1 (INN-128 / B1a). The
function is the single entry point for converting the streaming
``list[Candle]`` representation into the numpy dict that batch detector
backends consume. dtype is locked here and verified by every consumer's
docstring; any drift below is an equivalence-test failure.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Any

import numpy as np

from ..data_pipeline.models import Candle, Timeframe

#: 8 decimal places — well below the smallest CME tick (6E = 0.00005), so
#: ``Decimal.quantize(_PRICE_QUANTIZE)`` then ``float()`` round-trips with
#: zero precision loss for all instruments in scope.
_PRICE_QUANTIZE: Decimal = Decimal("0.00000001")

#: Numpy nanosecond resolution helper (``int64``) — datetime → int64 ns.
_NS_PER_SECOND: int = 1_000_000_000

#: dtype lock surface — consumers MUST assert these dtypes on the dict.
PRICE_DTYPE: np.dtype[Any] = np.dtype(np.float64)
VOLUME_DTYPE: np.dtype[Any] = np.dtype(np.float64)
TS_NS_DTYPE: np.dtype[Any] = np.dtype(np.int64)
IS_CLOSED_DTYPE: np.dtype[Any] = np.dtype(np.bool_)


class NumericalInputError(ValueError):
    """Raised by ``candles_to_arrays`` when boundary invariants fail.

    Distinct from ``PDAInputError`` so the boundary error surface is
    explicit at the streaming → batch transition (spec §3.1 #5/#6).
    """


def _decimal_to_float64(price: Decimal) -> float:
    """Decimal → float64 via 8 dp quantize (precision lock per spec §3.1)."""
    return float(price.quantize(_PRICE_QUANTIZE))


def candles_to_arrays(bars: list[Candle]) -> dict[str, Any]:
    """Convert a homogeneous ``list[Candle]`` to a numpy-array dict.

    Spec: ``docs/m2/pda_vectorization_contract.md`` §3.1.

    Args:
        bars: Closed-bar list. tz-aware UTC ``ts_utc``; mono increasing;
            single ``(symbol, timeframe)``; ``is_closed=True`` for every
            bar; no NaN / None price / volume.

    Returns:
        dict with keys (lock per spec §3.1):

        - ``"open"``, ``"high"``, ``"low"``, ``"close"``: ``float64`` arrays,
          shape ``(N,)``, produced via ``Decimal.quantize(8 dp)`` then
          ``float()``.
        - ``"volume"``: ``float64`` array, shape ``(N,)``.
        - ``"ts_utc_ns"``: ``int64`` array, shape ``(N,)``,
          ``ts_utc.timestamp() * 1e9`` truncated to ns.
        - ``"is_closed"``: ``bool`` array, shape ``(N,)``.
        - ``"symbol"``: ``str`` (scalar).
        - ``"timeframe"``: ``str`` (``Timeframe.value`` scalar).
        - ``"tick_size"``: ``float`` (scalar; absent in ``Candle`` so
          callers MUST inject via ``tick_size=...`` config; see note).
        - ``"tick_size_dec"``: ``Decimal`` (scalar mirror).

    Note:
        ``Candle`` does not carry ``tick_size``; it lives in instrument
        config / detector config. To keep the boundary pure this helper
        does NOT default a tick_size — callers (batch detector backends)
        merge ``tick_size`` / ``tick_size_dec`` into the dict explicitly.
        The spec §3.1 schema reserves the keys so consumers always look
        them up via the same name regardless of provenance.

    Raises:
        NumericalInputError: empty input, mixed symbol/timeframe,
            tz-naive / non-UTC ``ts_utc``, NaN price / volume, duplicate
            or non-mono ts, or any ``is_closed=False`` bar.
    """
    if not bars:
        raise NumericalInputError("candles_to_arrays requires at least 1 bar")

    head = bars[0]
    symbol = head.symbol
    timeframe = head.timeframe

    n = len(bars)
    open_arr = np.empty(n, dtype=PRICE_DTYPE)
    high_arr = np.empty(n, dtype=PRICE_DTYPE)
    low_arr = np.empty(n, dtype=PRICE_DTYPE)
    close_arr = np.empty(n, dtype=PRICE_DTYPE)
    volume_arr = np.empty(n, dtype=VOLUME_DTYPE)
    ts_arr = np.empty(n, dtype=TS_NS_DTYPE)
    is_closed_arr = np.empty(n, dtype=IS_CLOSED_DTYPE)

    prev_ts_ns: int | None = None
    for i, bar in enumerate(bars):
        if bar.symbol != symbol:
            raise NumericalInputError(
                f"bars[{i}] symbol={bar.symbol!r} mismatches head {symbol!r}"
            )
        if bar.timeframe != timeframe:
            raise NumericalInputError(
                f"bars[{i}] timeframe={bar.timeframe.value!r} mismatches head "
                f"{timeframe.value!r}"
            )
        if bar.ts_utc.tzinfo is None or bar.ts_utc.utcoffset() != timedelta(0):
            raise NumericalInputError(
                f"bars[{i}] ts_utc={bar.ts_utc!r} must be tz-aware UTC"
            )
        if not bar.is_closed:
            raise NumericalInputError(
                f"bars[{i}] is_closed=False; batch path requires closed bars"
            )

        ts_ns = int(bar.ts_utc.timestamp() * _NS_PER_SECOND)
        if prev_ts_ns is not None:
            if ts_ns == prev_ts_ns:
                raise NumericalInputError(
                    f"bars[{i}] duplicate ts_utc={bar.ts_utc!r}"
                )
            if ts_ns < prev_ts_ns:
                raise NumericalInputError(
                    f"bars[{i}] ts_utc={bar.ts_utc!r} < previous bar ts_utc"
                )
        prev_ts_ns = ts_ns

        o = _decimal_to_float64(bar.open)
        h = _decimal_to_float64(bar.high)
        low_v = _decimal_to_float64(bar.low)
        c = _decimal_to_float64(bar.close)
        v = float(bar.volume)
        if not (
            np.isfinite(o) and np.isfinite(h) and np.isfinite(low_v) and np.isfinite(c)
        ):
            raise NumericalInputError(
                f"bars[{i}] NaN / non-finite OHLC after Decimal→float quantize"
            )
        if not np.isfinite(v):
            raise NumericalInputError(
                f"bars[{i}] NaN / non-finite volume {bar.volume!r}"
            )

        open_arr[i] = o
        high_arr[i] = h
        low_arr[i] = low_v
        close_arr[i] = c
        volume_arr[i] = v
        ts_arr[i] = ts_ns
        is_closed_arr[i] = True

    return {
        "open": open_arr,
        "high": high_arr,
        "low": low_arr,
        "close": close_arr,
        "volume": volume_arr,
        "ts_utc_ns": ts_arr,
        "is_closed": is_closed_arr,
        "symbol": symbol,
        "timeframe": Timeframe(timeframe).value,
        "tick_size": None,
        "tick_size_dec": None,
    }
