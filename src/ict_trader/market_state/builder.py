"""Deterministic ``MarketStateSnapshot`` builder for M1 detector output."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import datetime
from decimal import Decimal

from ..data_pipeline.models import Candle, Timeframe
from ..market_structure.models import EntityRef, EventFamily, EventStatus, MarketStructureEvent
from .models import LiquidityMap, MarketStateSnapshot, StructureMap, TimeframeState

_ACTIVE_STATUSES = frozenset({EventStatus.CANDIDATE, EventStatus.CONFIRMED})
_RECENT_STATUSES = frozenset({EventStatus.CONSUMED, EventStatus.INVALIDATED})


class SnapshotRefResolutionError(ValueError):
    """Raised when snapshot-visible refs do not resolve to visible events."""


def build_market_state_snapshot(
    *,
    symbol: str,
    as_of: datetime,
    base_timeframe: Timeframe,
    data_watermark: datetime,
    events: Iterable[MarketStructureEvent],
    latest_price: Decimal | None = None,
    recent_candles: dict[Timeframe, list[Candle]] | None = None,
    fail_on_unresolved_refs: bool = True,
) -> MarketStateSnapshot:
    """Build a snapshot from projected detector events only."""

    event_list = sorted(list(events), key=_event_time)
    _validate_symbol(symbol, event_list)
    candles = recent_candles or {}
    latest = (
        latest_price
        if latest_price is not None
        else _latest_price_from_candles(candles, base_timeframe)
    )
    active_events = [event for event in event_list if event.status in _ACTIVE_STATUSES]
    recent_events = [event for event in event_list if event.status in _RECENT_STATUSES]
    visible_events = [*active_events, *recent_events]

    snapshot = MarketStateSnapshot(
        symbol=symbol,
        as_of=as_of,
        base_timeframe=base_timeframe,
        data_watermark=data_watermark,
        latest_price=latest,
        timeframe_states=_build_timeframe_states(
            visible_events=visible_events,
            active_events=active_events,
            base_timeframe=base_timeframe,
            data_watermark=data_watermark,
            recent_candles=candles,
        ),
        active_events=active_events,
        recent_events=recent_events,
        liquidity_map=_build_liquidity_map(active_events, recent_events, latest),
        structure_map=_build_structure_map(active_events, visible_events, base_timeframe),
        recent_candles=candles,
    )

    unresolved = find_unresolved_snapshot_refs(snapshot)
    if unresolved and fail_on_unresolved_refs:
        raise SnapshotRefResolutionError("; ".join(unresolved))
    if unresolved:
        return snapshot.model_copy(update={"build_warnings": unresolved})
    return snapshot


def assert_snapshot_refs_resolve(snapshot: MarketStateSnapshot) -> None:
    unresolved = find_unresolved_snapshot_refs(snapshot)
    if unresolved:
        raise SnapshotRefResolutionError("; ".join(unresolved))


def find_unresolved_snapshot_refs(snapshot: MarketStateSnapshot) -> list[str]:
    event_index = snapshot.event_index()
    unresolved: list[str] = []
    for path, ref in iter_snapshot_visible_refs(snapshot):
        if ref not in event_index:
            unresolved.append(f"{path} unresolved {ref.context}:{ref.kind}:{ref.id}")
    return unresolved


def find_unresolved_event_source_refs(events: Iterable[MarketStructureEvent]) -> list[str]:
    event_list = list(events)
    event_index = {event.ref for event in event_list}
    unresolved: list[str] = []
    for event_idx, event in enumerate(event_list):
        for source_idx, ref in enumerate(event.source_refs):
            if ref not in event_index:
                unresolved.append(
                    f"events[{event_idx}].{event.event_type}.source_refs[{source_idx}] "
                    f"unresolved {ref.context}:{ref.kind}:{ref.id}"
                )
    return unresolved


def iter_snapshot_visible_refs(snapshot: MarketStateSnapshot) -> Iterator[tuple[str, EntityRef]]:
    for timeframe, state in snapshot.timeframe_states.items():
        prefix = f"timeframe_states[{timeframe.value}]"
        yield from _optional_ref(f"{prefix}.last_mss", state.last_mss)
        yield from _optional_ref(f"{prefix}.last_bos", state.last_bos)
        yield from _optional_ref(f"{prefix}.active_displacement", state.active_displacement)
        for idx, ref in enumerate(state.active_pda_refs):
            yield f"{prefix}.active_pda_refs[{idx}]", ref
        for idx, ref in enumerate(state.active_liquidity_refs):
            yield f"{prefix}.active_liquidity_refs[{idx}]", ref

    yield from _optional_ref("liquidity_map.nearest_bsl", snapshot.liquidity_map.nearest_bsl)
    yield from _optional_ref("liquidity_map.nearest_ssl", snapshot.liquidity_map.nearest_ssl)
    for idx, ref in enumerate(snapshot.liquidity_map.draw_candidates):
        yield f"liquidity_map.draw_candidates[{idx}]", ref
    for idx, ref in enumerate(snapshot.liquidity_map.recently_swept):
        yield f"liquidity_map.recently_swept[{idx}]", ref

    yield from _optional_ref("structure_map.last_shift", snapshot.structure_map.last_shift)
    yield from _optional_ref(
        "structure_map.last_continuation", snapshot.structure_map.last_continuation
    )
    for idx, ref in enumerate(snapshot.structure_map.active_breakers):
        yield f"structure_map.active_breakers[{idx}]", ref
    for idx, ref in enumerate(snapshot.structure_map.active_fvgs):
        yield f"structure_map.active_fvgs[{idx}]", ref
    for idx, ref in enumerate(snapshot.structure_map.active_order_blocks):
        yield f"structure_map.active_order_blocks[{idx}]", ref


def _build_timeframe_states(
    *,
    visible_events: list[MarketStructureEvent],
    active_events: list[MarketStructureEvent],
    base_timeframe: Timeframe,
    data_watermark: datetime,
    recent_candles: dict[Timeframe, list[Candle]],
) -> dict[Timeframe, TimeframeState]:
    timeframes = {base_timeframe}
    timeframes.update(event.timeframe for event in visible_events)
    timeframes.update(recent_candles.keys())

    out: dict[Timeframe, TimeframeState] = {}
    for timeframe in sorted(timeframes, key=lambda tf: tf.seconds()):
        timeframe_visible = [event for event in visible_events if event.timeframe == timeframe]
        timeframe_active = [event for event in active_events if event.timeframe == timeframe]
        latest_structure = _latest_event(
            [
                event
                for event in timeframe_visible
                if event.family == EventFamily.STRUCTURE
                and event.event_type in {"mss", "bos"}
                and event.status != EventStatus.INVALIDATED
            ]
        )
        out[timeframe] = TimeframeState(
            timeframe=timeframe,
            last_closed_candle_at=_last_closed_candle_at(
                timeframe=timeframe,
                visible_events=timeframe_visible,
                recent_candles=recent_candles,
                fallback=data_watermark,
            ),
            orderflow_direction=latest_structure.direction if latest_structure else None,
            last_mss=_latest_event_ref(timeframe_visible, event_type="mss"),
            last_bos=_latest_event_ref(timeframe_visible, event_type="bos"),
            active_displacement=_latest_event_ref(timeframe_active, event_type="displacement"),
            active_pda_refs=[
                event.ref for event in timeframe_active if event.family == EventFamily.PDA
            ],
            active_liquidity_refs=[
                event.ref for event in timeframe_active if event.family == EventFamily.LIQUIDITY
            ],
        )
    return out


def _build_liquidity_map(
    active_events: list[MarketStructureEvent],
    recent_events: list[MarketStructureEvent],
    latest_price: Decimal | None,
) -> LiquidityMap:
    active_bsl = [event for event in active_events if event.event_type == "bsl"]
    active_ssl = [event for event in active_events if event.event_type == "ssl"]
    recently_swept = [
        event.ref
        for event in [*active_events, *recent_events]
        if event.event_type == "liquidity_sweep"
        or (event.family == EventFamily.LIQUIDITY and event.status == EventStatus.CONSUMED)
    ]
    return LiquidityMap(
        nearest_bsl=_nearest_ref(active_bsl, latest_price),
        nearest_ssl=_nearest_ref(active_ssl, latest_price),
        draw_candidates=[
            event.ref for event in active_events if event.event_type in {"bsl", "ssl", "eqh", "eql"}
        ],
        recently_swept=recently_swept,
    )


def _build_structure_map(
    active_events: list[MarketStructureEvent],
    visible_events: list[MarketStructureEvent],
    base_timeframe: Timeframe,
) -> StructureMap:
    latest_directional = _latest_event(
        [
            event
            for event in visible_events
            if event.family == EventFamily.STRUCTURE
            and event.event_type in {"mss", "bos"}
            and event.status != EventStatus.INVALIDATED
        ]
    )
    return StructureMap(
        primary_timeframe=base_timeframe,
        current_direction=latest_directional.direction if latest_directional else None,
        last_shift=_latest_event_ref(visible_events, event_type="mss"),
        last_continuation=_latest_event_ref(visible_events, event_type="bos"),
        active_breakers=[
            event.ref for event in active_events if event.event_type == "breaker_block"
        ],
        active_fvgs=[event.ref for event in active_events if event.event_type == "fvg"],
        active_order_blocks=[
            event.ref for event in active_events if event.event_type == "order_block"
        ],
    )


def _validate_symbol(symbol: str, events: list[MarketStructureEvent]) -> None:
    mismatched = sorted({event.symbol for event in events if event.symbol != symbol})
    if mismatched:
        raise ValueError(f"events include symbols outside {symbol}: {mismatched}")


def _latest_price_from_candles(
    candles: dict[Timeframe, list[Candle]], base_timeframe: Timeframe
) -> Decimal | None:
    base_candles = candles.get(base_timeframe)
    if not base_candles:
        return None
    return max(base_candles, key=lambda candle: candle.ts_utc).close


def _last_closed_candle_at(
    *,
    timeframe: Timeframe,
    visible_events: list[MarketStructureEvent],
    recent_candles: dict[Timeframe, list[Candle]],
    fallback: datetime,
) -> datetime:
    candles = recent_candles.get(timeframe)
    if candles:
        return max(candles, key=lambda candle: candle.ts_utc).ts_utc
    if visible_events:
        return max(_event_time(event) for event in visible_events)
    return fallback


def _latest_event_ref(events: list[MarketStructureEvent], *, event_type: str) -> EntityRef | None:
    event = _latest_event(
        [
            candidate
            for candidate in events
            if candidate.event_type == event_type and candidate.status != EventStatus.INVALIDATED
        ]
    )
    return event.ref if event else None


def _latest_event(events: list[MarketStructureEvent]) -> MarketStructureEvent | None:
    if not events:
        return None
    return max(events, key=_event_time)


def _nearest_ref(
    events: list[MarketStructureEvent], latest_price: Decimal | None
) -> EntityRef | None:
    if not events:
        return None
    if latest_price is None:
        latest_event = _latest_event(events)
        return latest_event.ref if latest_event else None
    priced = [(event, event.price_level) for event in events if event.price_level is not None]
    if not priced:
        latest_event = _latest_event(events)
        return latest_event.ref if latest_event else None
    return min(priced, key=lambda item: abs(item[1] - latest_price))[0].ref


def _event_time(event: MarketStructureEvent) -> datetime:
    return event.confirmed_at or event.formed_at


def _optional_ref(path: str, ref: EntityRef | None) -> Iterator[tuple[str, EntityRef]]:
    if ref is not None:
        yield path, ref


__all__ = [
    "SnapshotRefResolutionError",
    "assert_snapshot_refs_resolve",
    "build_market_state_snapshot",
    "find_unresolved_event_source_refs",
    "find_unresolved_snapshot_refs",
    "iter_snapshot_visible_refs",
]
