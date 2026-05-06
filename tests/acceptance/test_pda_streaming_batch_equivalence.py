# mypy: disable-error-code="attr-defined,import-untyped,index"
"""Streaming/batch equivalence acceptance for the 13 PDA detectors.

Per ``docs/m2/pda_vectorization_contract.md`` §6 + §8.4 (B1d DoD): each
detector's ``scan_closed_bars`` (streaming) and ``scan_closed_bars_batch``
(batch) outputs MUST agree at the contract-visible field level after
canonicalization. The canonicalization rules here mirror spec §6.3:

    * UUID ``id`` dropped (entity-level identity is not part of the
      contract surface).
    * ``Decimal`` price → ``float`` quantize 8 decimal places.
    * ``datetime`` → ``int64`` ns since epoch.
    * ``StateEnum`` → ``str`` value.
    * ``raw`` / vendor metadata dropped.

ε tolerance is **strict** (spec §6.4). Any divergence is treated as a real
fork — the test surfaces a ``DetectorEquivalenceError`` with detector +
fixture + row + field detail, and per spec §6.5 the upstream EXEC issue
owns the fix. **This file MUST NOT** alter ε, sort keys, or fixtures to
mask a divergence.

Fixture sources (per spec §6.2): three deterministic synthetic fixtures
(small bullish-dominant, medium bull→bear→range with session break, large
oscillating multi-swing), defined under ``tests/fixtures/numerical/``.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pandas as pd
import pytest

from ict_trader.numerical import candles_to_arrays
from ict_trader.pda_engine.bpr import BPRDetector
from ict_trader.pda_engine.breaker import BreakerDetector
from ict_trader.pda_engine.cisd import CISDDetector
from ict_trader.pda_engine.displacement import DisplacementDetector
from ict_trader.pda_engine.equal_levels import EqualLevelsDetector
from ict_trader.pda_engine.fvg import FVGDetector
from ict_trader.pda_engine.ifvg import IFVGDetector
from ict_trader.pda_engine.liquidity_pool import LiquidityPoolDetector
from ict_trader.pda_engine.liquidity_sweep import LiquiditySweepDetector
from ict_trader.pda_engine.models import FVGState
from ict_trader.pda_engine.opening_gap import OpeningGapDetector
from ict_trader.pda_engine.order_block import OrderBlockDetector
from ict_trader.pda_engine.ote_zone import OTEZoneDetector
from ict_trader.pda_engine.structure_event import StructureEventDetector
from tests.fixtures.numerical.equivalence_fixtures import get_fixture

_TICK = Decimal("0.25")
_QUANT = Decimal("0.00000001")  # 8 decimal places, spec §3.1


def _ts_to_ns(value: Any) -> int:
    """``datetime`` (UTC) → int64 ns since epoch (spec §3.1)."""

    if value is None:
        return -1
    if isinstance(value, int):
        return int(value)
    if hasattr(value, "timestamp"):
        return int(value.timestamp() * 1_000_000_000)
    raise TypeError(f"cannot convert {value!r} to ns")


def _maybe_ns(value: Any) -> int | None:
    """Nullable variant for ``swept_ts_ns`` / ``filled_ts_ns`` etc."""

    if value is None or pd.isna(value):
        return None
    return _ts_to_ns(value)


def _price(value: Any) -> float:
    """``Decimal`` → ``float`` quantized to 8 dp (spec §3.1)."""

    if value is None:
        return float("nan")
    if isinstance(value, Decimal):
        return float(value.quantize(_QUANT))
    if pd.isna(value):
        return float("nan")
    return float(Decimal(str(value)).quantize(_QUANT))


def _enum(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "value"):
        return str(value.value)
    return str(value)


def _bool_opt(value: Any) -> bool | None:
    """Pandas nullable bool / None → ``bool | None``."""

    if value is None or pd.isna(value):
        return None
    return bool(value)


# ---------------------------------------------------------------------------
# Equivalence error + helper
# ---------------------------------------------------------------------------


class DetectorEquivalenceError(AssertionError):
    """Raised when streaming and batch outputs disagree.

    Per ``docs/m2/pda_vectorization_contract.md`` §6.5, a divergence is
    NOT to be patched at the test layer. The owning detector EXEC issue
    must fix the implementation.
    """


def _format_record(record: dict[str, Any]) -> str:
    keys = sorted(record.keys())
    return "{" + ", ".join(f"{k}={record[k]!r}" for k in keys) + "}"


def _assert_canon_equal(
    *,
    detector: str,
    fixture: str,
    streaming: list[dict[str, Any]],
    batch: list[dict[str, Any]],
    sort_keys: tuple[str, ...],
) -> None:
    """Strict equivalence assertion per spec §6.3."""

    s_sorted = sorted(streaming, key=lambda r: tuple(r[k] for k in sort_keys))
    b_sorted = sorted(batch, key=lambda r: tuple(r[k] for k in sort_keys))

    if len(s_sorted) != len(b_sorted):
        raise DetectorEquivalenceError(
            f"{detector} on {fixture}: count mismatch streaming={len(s_sorted)} "
            f"batch={len(b_sorted)}\n"
            f"streaming keys={[tuple(r[k] for k in sort_keys) for r in s_sorted]}\n"
            f"batch keys=    {[tuple(r[k] for k in sort_keys) for r in b_sorted]}"
        )

    for i, (s, b) in enumerate(zip(s_sorted, b_sorted, strict=True)):
        if s == b:
            continue
        s_keys = set(s)
        b_keys = set(b)
        missing_in_b = s_keys - b_keys
        missing_in_s = b_keys - s_keys
        diff_fields = [k for k in s_keys & b_keys if s[k] != b[k]]
        raise DetectorEquivalenceError(
            f"{detector} on {fixture}: row[{i}] mismatch\n"
            f"  streaming = {_format_record(s)}\n"
            f"  batch     = {_format_record(b)}\n"
            f"  diff_fields = {diff_fields}\n"
            f"  missing_in_batch = {missing_in_b}\n"
            f"  missing_in_streaming = {missing_in_s}"
        )


# ---------------------------------------------------------------------------
# Per-detector canonicalize + run helpers
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _DetectorCase:
    name: str
    sort_keys: tuple[str, ...]
    canonicalize: Callable[[Sequence[Any], pd.DataFrame], tuple[list[dict[str, Any]], list[dict[str, Any]]]]


def _fvg_canon(streaming: Sequence[Any], batch: pd.DataFrame) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    s_records = [
        {
            "direction": _enum(e.direction),
            "left_ts_ns": _ts_to_ns(e.left_ts),
            "mid_ts_ns": _ts_to_ns(e.mid_ts),
            "right_ts_ns": _ts_to_ns(e.right_ts),
            "top": _price(e.top),
            "bottom": _price(e.bottom),
            "state": _enum(e.state),
            "strength": _enum(e.strength),
        }
        for e in streaming
    ]
    b_records = [
        {
            "direction": str(row["direction"]),
            "left_ts_ns": int(row["left_ts_ns"]),
            "mid_ts_ns": int(row["mid_ts_ns"]),
            "right_ts_ns": int(row["right_ts_ns"]),
            "top": _price(row["top"]),
            "bottom": _price(row["bottom"]),
            "state": str(row["state"]),
            "strength": str(row["strength"]),
        }
        for _, row in batch.iterrows()
    ]
    return s_records, b_records


def _ifvg_canon(streaming: Sequence[Any], batch: pd.DataFrame) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    s_records = [
        {
            "direction": _enum(e.direction),
            "formed_ts_ns": _ts_to_ns(e.formed_ts),
            "top": _price(e.top),
            "bottom": _price(e.bottom),
            "state": _enum(e.state),
        }
        for e in streaming
    ]
    b_records = [
        {
            "direction": str(row["direction"]),
            "formed_ts_ns": int(row["formed_ts_ns"]),
            "top": _price(row["top"]),
            "bottom": _price(row["bottom"]),
            "state": str(row["state"]),
        }
        for _, row in batch.iterrows()
    ]
    return s_records, b_records


def _bpr_canon(streaming: Sequence[Any], batch: pd.DataFrame) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    s_records = [
        {
            "formed_ts_ns": _ts_to_ns(e.formed_ts),
            "top": _price(e.top),
            "bottom": _price(e.bottom),
            "state": _enum(e.state),
        }
        for e in streaming
    ]
    b_records = [
        {
            "formed_ts_ns": int(row["formed_ts_ns"]),
            "top": _price(row["top"]),
            "bottom": _price(row["bottom"]),
            "state": str(row["state"]),
        }
        for _, row in batch.iterrows()
    ]
    return s_records, b_records


def _ob_canon(streaming: Sequence[Any], batch: pd.DataFrame) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    # Streaming OB carries ``high`` / ``low`` (per OB candle, body or full
    # range gated by ``use_body``); batch DataFrame columns rename these to
    # ``top`` / ``bottom`` per spec §4.4 schema. They match in semantics.
    s_records = [
        {
            "direction": _enum(e.direction),
            "anchor_ts_ns": _ts_to_ns(e.cluster_last_ts),
            "displacement_bar_ts_ns": _ts_to_ns(e.displacement_bar_ts),
            "top": _price(e.high),
            "bottom": _price(e.low),
            "state": _enum(e.state),
            "formation_type": _enum(e.formation_type),
        }
        for e in streaming
    ]
    b_records = [
        {
            "direction": str(row["direction"]),
            "anchor_ts_ns": int(row["anchor_ts_ns"]),
            "displacement_bar_ts_ns": int(row["displacement_bar_ts_ns"]),
            "top": _price(row["top"]),
            "bottom": _price(row["bottom"]),
            "state": str(row["state"]),
            "formation_type": str(row["formation_type"]),
        }
        for _, row in batch.iterrows()
    ]
    return s_records, b_records


def _breaker_canon(streaming: Sequence[Any], batch: pd.DataFrame) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    s_records = [
        {
            "direction": _enum(e.direction),
            "formed_ts_ns": _ts_to_ns(e.formed_ts),
            "top": _price(e.top),
            "bottom": _price(e.bottom),
            "state": _enum(e.state),
        }
        for e in streaming
    ]
    b_records = [
        {
            "direction": str(row["direction"]),
            "formed_ts_ns": int(row["formed_ts_ns"]),
            "top": _price(row["top"]),
            "bottom": _price(row["bottom"]),
            "state": str(row["state"]),
        }
        for _, row in batch.iterrows()
    ]
    return s_records, b_records


def _ote_canon(streaming: Sequence[Any], batch: pd.DataFrame) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    s_records = [
        {
            "direction": _enum(e.direction),
            "leg_start_ts_ns": _ts_to_ns(e.leg_start_ts),
            "leg_end_ts_ns": _ts_to_ns(e.leg_end_ts),
            "top": _price(e.top),
            "bottom": _price(e.bottom),
            "sweet_spot": _price(e.sweet_spot_price),
            "state": _enum(e.state),
        }
        for e in streaming
    ]
    b_records = [
        {
            "direction": str(row["direction"]),
            "leg_start_ts_ns": int(row["leg_start_ts_ns"]),
            "leg_end_ts_ns": int(row["leg_end_ts_ns"]),
            "top": _price(row["top"]),
            "bottom": _price(row["bottom"]),
            "sweet_spot": _price(row["sweet_spot_price"]),
            "state": str(row["state"]),
        }
        for _, row in batch.iterrows()
    ]
    return s_records, b_records


def _structure_event_canon(streaming: Sequence[Any], batch: pd.DataFrame) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    s_records = [
        {
            "event_type": _enum(e.event_type),
            "direction": _enum(e.direction),
            "swing_ts_ns": _ts_to_ns(e.swing_ts),
            "trigger_bar_ts_ns": _ts_to_ns(e.trigger_bar_ts),
            "trigger_close": _price(e.trigger_bar_close),
            "state": _enum(e.state),
        }
        for e in streaming
    ]
    b_records = [
        {
            "event_type": str(row["event_type"]),
            "direction": str(row["direction"]),
            "swing_ts_ns": int(row["swing_ts_ns"]),
            "trigger_bar_ts_ns": int(row["trigger_bar_ts_ns"]),
            "trigger_close": _price(row["trigger_bar_close"]),
            "state": str(row["state"]),
        }
        for _, row in batch.iterrows()
    ]
    return s_records, b_records


def _liquidity_pool_canon(streaming: Sequence[Any], batch: pd.DataFrame) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    s_records = [
        {
            "pool_type": _enum(e.pool_type),
            "swing_idx": int(e.swing_idx),
            "swing_ts_ns": _ts_to_ns(e.swing_ts),
            "price": _price(e.price),
            "state": _enum(e.state),
            "swept_ts_ns": _maybe_ns(e.swept_ts),
        }
        for e in streaming
    ]
    b_records = [
        {
            "pool_type": str(row["pool_type"]),
            "swing_idx": int(row["swing_idx"]),
            "swing_ts_ns": int(row["swing_ts_ns"]),
            "price": _price(row["price"]),
            "state": str(row["state"]),
            "swept_ts_ns": _maybe_ns(row["swept_ts_ns"]),
        }
        for _, row in batch.iterrows()
    ]
    return s_records, b_records


def _liquidity_sweep_canon(streaming: Sequence[Any], batch: pd.DataFrame) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    s_records = [
        {
            "direction": _enum(e.direction),
            "pool_price": _price(e.pool_price),
            "swept_ts_ns": _ts_to_ns(e.swept_ts),
            "state": _enum(e.state),
        }
        for e in streaming
    ]
    b_records = [
        {
            "direction": str(row["direction"]),
            "pool_price": _price(row["pool_price"]),
            "swept_ts_ns": int(row["swept_ts_ns"]),
            "state": str(row["state"]),
        }
        for _, row in batch.iterrows()
    ]
    return s_records, b_records


def _equal_levels_canon(streaming: Sequence[Any], batch: pd.DataFrame) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    s_records = [
        {
            "level_type": _enum(e.levels_type),
            "constituent_count": int(e.constituent_count),
            "price_avg": _price(e.price_avg),
            "formed_ts_ns": _ts_to_ns(e.formed_ts),
            "state": _enum(e.state),
        }
        for e in streaming
    ]
    b_records = [
        {
            "level_type": str(row["level_type"]),
            "constituent_count": int(row["constituent_count"]),
            "price_avg": _price(row["price_avg"]),
            "formed_ts_ns": int(row["formed_ts_ns"]),
            "state": str(row["state"]),
        }
        for _, row in batch.iterrows()
    ]
    return s_records, b_records


def _opening_gap_canon(streaming: Sequence[Any], batch: pd.DataFrame) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    s_records = [
        {
            "gap_type": _enum(e.gap_type),
            "direction": _enum(e.direction),
            "next_open_ts_ns": _ts_to_ns(e.next_open_ts),
            "top": _price(e.top),
            "bottom": _price(e.bottom),
            "state": _enum(e.state),
        }
        for e in streaming
    ]
    b_records = [
        {
            "gap_type": str(row["gap_type"]),
            "direction": str(row["direction"]),
            "next_open_ts_ns": int(row["next_open_ts_ns"]),
            "top": _price(row["top"]),
            "bottom": _price(row["bottom"]),
            "state": str(row["state"]),
        }
        for _, row in batch.iterrows()
    ]
    return s_records, b_records


def _cisd_canon(streaming: Sequence[Any], batch: pd.DataFrame) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    s_records = [
        {
            "direction": _enum(e.direction),
            "trigger_bar_ts_ns": _ts_to_ns(e.trigger_bar_ts),
            "sensitive_price": _price(e.sensitive_price),
            "state": _enum(e.state),
        }
        for e in streaming
    ]
    b_records = [
        {
            "direction": str(row["direction"]),
            "trigger_bar_ts_ns": int(row["trigger_bar_ts_ns"]),
            "sensitive_price": _price(row["sensitive_price"]),
            "state": str(row["state"]),
        }
        for _, row in batch.iterrows()
    ]
    return s_records, b_records


def _displacement_canon(streaming: Sequence[Any], batch: pd.DataFrame) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Compare the VALIDATED subset (streaming ``find_validated`` ↔ batch
    rows where ``state == 'validated'``).

    Streaming ``scan`` returns only ``DisplacementCandidate`` (no state
    machine), and ``find_validated`` is the closest counterpart of batch's
    state-aware default-anchor backend. We therefore restrict to validated
    rows on both sides per spec §4.10.
    """

    s_records = [
        {
            "direction": _enum(e.direction),
            "anchor_ts_ns": _ts_to_ns(e.anchor_ts),
            "displacement_bar_ts_ns": _ts_to_ns(e.displacement_bar_ts),
            "anchor_open": _price(e.anchor_open),
            "displacement_close": _price(e.displacement_bar_close),
            "state": _enum(e.state),
        }
        for e in streaming
    ]
    b_validated = batch[batch["state"] == "validated"]
    b_records = [
        {
            "direction": str(row["direction"]),
            "anchor_ts_ns": int(row["anchor_ts_ns"]),
            "displacement_bar_ts_ns": int(row["displacement_bar_ts_ns"]),
            "anchor_open": _price(row["anchor_open"]),
            "displacement_close": _price(row["displacement_bar_close"]),
            "state": str(row["state"]),
        }
        for _, row in b_validated.iterrows()
    ]
    return s_records, b_records


# ---------------------------------------------------------------------------
# Per-fixture detector run (build streaming + batch outputs once per fixture)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _RunBundle:
    streaming: dict[str, Sequence[Any]]
    batch: dict[str, pd.DataFrame]


def _run_full_chain(bars: list[Any]) -> _RunBundle:
    """Run all 13 detectors in both modes; return outputs keyed by detector.

    The chain follows ``docs/m2/pda_vectorization_contract.md`` §2.2: FVG
    feeds IFVG / BPR / CISD; LiquidityPool feeds Sweep + EqualLevels; OB
    feeds Breaker. Backfill helpers are intentionally NOT applied — the
    equivalence test compares each detector's raw output before any cross-
    detector enrichment (§4.4 OB.formation_type / §4.5 mss_confirmed remain
    at default values on both sides).
    """

    arr = candles_to_arrays(bars)
    arr["tick_size"] = 0.25
    arr["tick_size_dec"] = _TICK

    # FVG
    fvg_s = FVGDetector(tick_size=_TICK).scan_closed_bars(bars)
    fvg_b = FVGDetector(tick_size=_TICK).scan_closed_bars_batch(arr)

    # IFVG (depends on FVG)
    ifvg_det = IFVGDetector()
    ifvg_s: list[Any] = []
    for parent in fvg_s:
        if parent.state == FVGState.INVERTED:
            ifvg = ifvg_det.from_inverted_fvg(parent, bars)
            if ifvg is not None:
                ifvg_s.append(ifvg)
    ifvg_b = IFVGDetector().scan_closed_bars_batch(fvg_b, arr)

    # BPR (depends on FVG)
    bpr_s = BPRDetector().scan_closed_bars(fvg_s, bars)
    bpr_b = BPRDetector().scan_closed_bars_batch(fvg_b, arr)

    # OrderBlock
    ob_s = OrderBlockDetector().scan_closed_bars(bars)
    ob_b = OrderBlockDetector().scan_closed_bars_batch(arr)

    # Breaker (depends on OB)
    breaker_s = BreakerDetector().scan_closed_bars(bars)
    breaker_b = BreakerDetector().scan_closed_bars_batch(ob_b, arr)

    # OTE Zone
    ote_s = OTEZoneDetector().scan_closed_bars(bars)
    ote_b = OTEZoneDetector().scan_closed_bars_batch(arr)

    # Structure Event
    se_s = StructureEventDetector().scan_closed_bars(bars)
    se_b = StructureEventDetector().scan_closed_bars_batch(arr)

    # Liquidity Pool (independent)
    pool_s = LiquidityPoolDetector().scan_closed_bars(bars)
    pool_b = LiquidityPoolDetector().scan_closed_bars_batch(arr)

    # Liquidity Sweep (depends on Pool)
    sweep_s = LiquiditySweepDetector().scan_closed_bars(pool_s, bars)
    sweep_b = LiquiditySweepDetector().scan_closed_bars_batch(pool_b, arr)

    # Equal Levels (depends on Pool)
    eq_s = EqualLevelsDetector().scan_closed_bars(pool_s, bars)
    eq_b = EqualLevelsDetector().scan_closed_bars_batch(pool_b, arr)

    # CISD (depends on IFVG)
    cisd_s = CISDDetector().scan_closed_bars(ifvg_s)
    cisd_b = CISDDetector().scan_closed_bars_batch(ifvg_b)

    # Displacement — compare VALIDATED subset.
    disp_s = DisplacementDetector().find_validated(bars, window=timedelta(days=10_000))
    disp_b = DisplacementDetector().scan_closed_bars_batch(arr)

    # Opening Gap (independent)
    og_s = OpeningGapDetector().scan_closed_bars(bars)
    og_b = OpeningGapDetector().scan_closed_bars_batch(arr)

    return _RunBundle(
        streaming={
            "fvg": fvg_s,
            "ifvg": ifvg_s,
            "bpr": bpr_s,
            "order_block": ob_s,
            "breaker": breaker_s,
            "ote_zone": ote_s,
            "structure_event": se_s,
            "liquidity_pool": pool_s,
            "liquidity_sweep": sweep_s,
            "equal_levels": eq_s,
            "cisd": cisd_s,
            "displacement": disp_s,
            "opening_gap": og_s,
        },
        batch={
            "fvg": fvg_b,
            "ifvg": ifvg_b,
            "bpr": bpr_b,
            "order_block": ob_b,
            "breaker": breaker_b,
            "ote_zone": ote_b,
            "structure_event": se_b,
            "liquidity_pool": pool_b,
            "liquidity_sweep": sweep_b,
            "equal_levels": eq_b,
            "cisd": cisd_b,
            "displacement": disp_b,
            "opening_gap": og_b,
        },
    )


# ---------------------------------------------------------------------------
# Detector registry — sort key per spec §6.3
# ---------------------------------------------------------------------------


_DETECTOR_CASES: tuple[_DetectorCase, ...] = (
    _DetectorCase("fvg", ("mid_ts_ns", "direction", "top", "bottom"), _fvg_canon),
    _DetectorCase("ifvg", ("formed_ts_ns", "direction", "top", "bottom"), _ifvg_canon),
    _DetectorCase("bpr", ("formed_ts_ns", "top", "bottom"), _bpr_canon),
    _DetectorCase(
        "order_block",
        ("anchor_ts_ns", "direction", "top", "bottom", "displacement_bar_ts_ns"),
        _ob_canon,
    ),
    _DetectorCase("breaker", ("formed_ts_ns", "direction", "top", "bottom"), _breaker_canon),
    _DetectorCase("ote_zone", ("leg_end_ts_ns", "direction", "top", "bottom"), _ote_canon),
    _DetectorCase(
        "structure_event",
        ("trigger_bar_ts_ns", "event_type", "direction", "swing_ts_ns"),
        _structure_event_canon,
    ),
    _DetectorCase(
        "liquidity_pool",
        ("swing_idx", "pool_type", "price"),
        _liquidity_pool_canon,
    ),
    _DetectorCase(
        "liquidity_sweep",
        ("swept_ts_ns", "direction", "pool_price"),
        _liquidity_sweep_canon,
    ),
    _DetectorCase(
        "equal_levels",
        ("formed_ts_ns", "level_type", "price_avg"),
        _equal_levels_canon,
    ),
    _DetectorCase("cisd", ("trigger_bar_ts_ns", "direction", "sensitive_price"), _cisd_canon),
    _DetectorCase(
        "displacement",
        ("displacement_bar_ts_ns", "direction", "anchor_ts_ns"),
        _displacement_canon,
    ),
    _DetectorCase(
        "opening_gap",
        ("next_open_ts_ns", "gap_type", "direction", "top", "bottom"),
        _opening_gap_canon,
    ),
)


_FIXTURE_NAMES: tuple[str, ...] = ("small_bullish", "medium_mixed", "large_oscillating")


@pytest.fixture(scope="module")
def _fixture_runs() -> dict[str, _RunBundle]:
    return {name: _run_full_chain(get_fixture(name)) for name in _FIXTURE_NAMES}


@pytest.mark.parametrize("fixture_name", _FIXTURE_NAMES)
@pytest.mark.parametrize("case", _DETECTOR_CASES, ids=lambda c: c.name)
def test_streaming_batch_equivalence(
    case: _DetectorCase,
    fixture_name: str,
    _fixture_runs: dict[str, _RunBundle],
) -> None:
    """Per spec §6.3: streaming and batch outputs must agree field-by-field."""

    bundle = _fixture_runs[fixture_name]
    streaming = bundle.streaming[case.name]
    batch = bundle.batch[case.name]
    s_records, b_records = case.canonicalize(streaming, batch)
    _assert_canon_equal(
        detector=case.name,
        fixture=fixture_name,
        streaming=s_records,
        batch=b_records,
        sort_keys=case.sort_keys,
    )


def test_canon_helpers_smoke() -> None:
    """Canonicalize helpers self-check on tiny synthetic input.

    Ensures the test infrastructure is green on the simplest possible
    input — an empty fixture chain — independent of B1b detector logic.
    """

    bundle = _run_full_chain(get_fixture("small_bullish"))
    for case in _DETECTOR_CASES:
        streaming = bundle.streaming[case.name]
        batch = bundle.batch[case.name]
        s, b = case.canonicalize(streaming, batch)
        # Re-canonicalize must be deterministic.
        assert json.dumps(s, sort_keys=True, default=str) == json.dumps(
            case.canonicalize(streaming, batch)[0], sort_keys=True, default=str
        ), case.name
        assert json.dumps(b, sort_keys=True, default=str) == json.dumps(
            case.canonicalize(streaming, batch)[1], sort_keys=True, default=str
        ), case.name
