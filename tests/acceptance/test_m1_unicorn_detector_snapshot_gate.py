"""Focused M1 Unicorn replay gate for detector output and snapshot projection.

Run with:
    pytest tests/acceptance/test_m1_unicorn_detector_snapshot_gate.py
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from decimal import Decimal

import pytest

from ict_trader.data_pipeline.models import Timeframe
from ict_trader.market_state import MarketStateSnapshot
from ict_trader.market_structure import EntityRef, EventStatus, MarketStructureEvent
from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture

_REQUIRED_EVENT_TYPES = frozenset(
    {
        "fvg",
        "displacement",
        "liquidity_sweep",
        "bsl",
        "ssl",
    }
)
_ALLOWED_REPLAY_STATUSES = frozenset({EventStatus.CONFIRMED, EventStatus.CONSUMED})


def test_projection_gate_exposes_unicorn_m1_detector_evidence() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    events = fixture.detector_events

    if not events:
        _fail("projection", "fixture produced no detector events")
    if not all(isinstance(event, MarketStructureEvent) for event in events):
        _fail("projection", "detector fixture must expose only MarketStructureEvent objects")

    by_type = _events_by_type(events)
    missing = sorted(_REQUIRED_EVENT_TYPES - by_type.keys())
    if missing:
        _fail("projection", f"missing Unicorn M1 detector evidence: {missing}")
    if "mss" not in by_type and "bos" not in by_type:
        _fail("projection", "missing Unicorn M1 structure shift evidence: mss or bos")
    if "breaker_block" not in by_type and "order_block" not in by_type:
        _fail("projection", "missing Unicorn M1 reaction evidence: breaker_block or order_block")

    unresolved_source_refs = _unresolved_event_source_refs(events)
    if unresolved_source_refs:
        _fail(
            "projection",
            f"detector source_refs are not replay-resolvable: {unresolved_source_refs}",
        )

    for event in events:
        if event.status not in _ALLOWED_REPLAY_STATUSES:
            _fail(
                "projection",
                f"{event.event_type} has unsupported replay status: {event.status.value}",
            )

    _assert_liquidity_sweep_consumes_recent_pool(events)


def test_snapshot_gate_builds_replay_ready_snapshot_with_resolvable_refs() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    snapshot = fixture.build_snapshot()

    if not isinstance(snapshot, MarketStateSnapshot):
        _fail("snapshot", "builder did not return MarketStateSnapshot")
    if snapshot.build_warnings:
        _fail("snapshot", f"snapshot build_warnings must be empty: {snapshot.build_warnings}")

    unresolved = _unresolved_snapshot_visible_refs(snapshot)
    if unresolved:
        _fail("snapshot", f"snapshot-visible refs do not resolve: {unresolved}")

    m1_state = snapshot.timeframe_states.get(Timeframe.M1)
    if m1_state is None:
        _fail("snapshot", "missing M1 timeframe state")
    if m1_state.last_mss is None and m1_state.last_bos is None:
        _fail("snapshot", "M1 state missing last_mss or last_bos")
    if m1_state.active_displacement is None:
        _fail("snapshot", "M1 state missing active_displacement")

    if not snapshot.structure_map.active_fvgs:
        _fail("snapshot", "structure_map missing active_fvgs")
    if (
        not snapshot.structure_map.active_breakers
        and not snapshot.structure_map.active_order_blocks
    ):
        _fail("snapshot", "structure_map missing active_breakers or active_order_blocks")
    if snapshot.liquidity_map.nearest_bsl is None:
        _fail("snapshot", "liquidity_map missing nearest_bsl")
    if snapshot.liquidity_map.nearest_ssl is None:
        _fail("snapshot", "liquidity_map missing nearest_ssl")
    if not snapshot.liquidity_map.recently_swept:
        _fail("snapshot", "liquidity_map missing recently_swept")

    nearest_ssl = snapshot.resolve_ref(snapshot.liquidity_map.nearest_ssl)
    if nearest_ssl is None or nearest_ssl.status != EventStatus.CONFIRMED:
        _fail("snapshot", "nearest_ssl must resolve to independent active liquidity")

    swept_liquidity = [
        snapshot.resolve_ref(ref)
        for ref in snapshot.liquidity_map.recently_swept
        if ref.kind in {"bsl", "ssl"}
    ]
    has_consumed_swept_pool = any(
        event is not None and event.status == EventStatus.CONSUMED
        for event in swept_liquidity
    )
    if not has_consumed_swept_pool:
        _fail("snapshot", "recently_swept must include consumed swept liquidity pool evidence")

    assert snapshot.latest_price == Decimal("18418.25")


def _events_by_type(
    events: Iterable[MarketStructureEvent],
) -> dict[str, list[MarketStructureEvent]]:
    by_type: dict[str, list[MarketStructureEvent]] = {}
    for event in events:
        by_type.setdefault(event.event_type, []).append(event)
    return by_type


def _unresolved_event_source_refs(events: Iterable[MarketStructureEvent]) -> list[str]:
    event_index = {event.ref: event for event in events}
    unresolved: list[str] = []
    for event in events:
        for idx, ref in enumerate(event.source_refs):
            if ref not in event_index:
                unresolved.append(f"{event.event_type}.source_refs[{idx}] -> {ref.kind}:{ref.id}")
    return unresolved


def _assert_liquidity_sweep_consumes_recent_pool(events: Iterable[MarketStructureEvent]) -> None:
    event_index = {event.ref: event for event in events}
    sweep_events = [event for event in events if event.event_type == "liquidity_sweep"]
    if not sweep_events:
        _fail("projection", "missing liquidity_sweep event")

    for sweep in sweep_events:
        if sweep.status != EventStatus.CONFIRMED:
            _fail("projection", "liquidity_sweep itself must remain confirmed")
        consumed_source_pools = [
            event_index.get(ref)
            for ref in sweep.source_refs
            if ref.kind in {"bsl", "ssl"}
        ]
        if not consumed_source_pools:
            _fail("projection", "liquidity_sweep must reference swept bsl/ssl source pool")
        if not all(
            pool is not None and pool.status == EventStatus.CONSUMED
            for pool in consumed_source_pools
        ):
            _fail("projection", "liquidity_sweep source pool must be consumed recent evidence")


def _unresolved_snapshot_visible_refs(snapshot: MarketStateSnapshot) -> list[str]:
    return [
        f"{path} -> {ref.context}:{ref.kind}:{ref.id}"
        for path, ref in _iter_snapshot_visible_refs(snapshot)
        if snapshot.resolve_ref(ref) is None
    ]


def _iter_snapshot_visible_refs(snapshot: MarketStateSnapshot) -> Iterator[tuple[str, EntityRef]]:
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


def _optional_ref(path: str, ref: EntityRef | None) -> Iterator[tuple[str, EntityRef]]:
    if ref is not None:
        yield path, ref


def _fail(stage: str, message: str) -> None:
    pytest.fail(f"[{stage}] {message}", pytrace=False)
