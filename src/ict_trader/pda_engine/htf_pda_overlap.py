"""HTF PDA Multi-Timeframe Overlap Detector — Confluence v0.2 LocationScore input.

Detects price regions where ≥2 distinct timeframes (M5 / M15 / H1 / H4)
simultaneously hold an active PDA atom (FVG / IFVG / OrderBlock /
BreakerBlock). One maximal common-intersection cluster → one
``HTFPDAOverlap`` entity (atom_minimalism §1).

Per Decision #21 lock: identification is pure geometric intersection;
strength (# distinct TFs) is a quality flag, NEVER an emit gate. Decision
#26 (Pine→Python pivot): this detector has NO Pine candidate — it composes
over upstream atom output, not bar series. License: project default
(no LuxAlgo derivative).

Issue ref: M2 INN-157 — Confluence v0.2 LocationScore (max weight 0.30)
consumes this detector output. v4 drop-Redis directive: pool is in-memory,
co-life with detector pool, no Redis persistence.

Pipeline:
    1. Receive a ``DetectorPool`` snapshot — caller-filtered active atoms
       grouped by timeframe (FVG / IFVG / OB / Breaker)
    2. Flatten to a uniform ``_Member`` list (timeframe, top, bottom,
       formation_ts, EntityRef)
    3. Sweep the price axis to enumerate maximal active subsets; each
       subset is a candidate maximal clique on the interval graph
    4. Filter clusters: span ≥2 distinct timeframes AND positive common
       intersection (top > bottom)
    5. Dedupe subsets that are strictly contained in another emitted
       cluster (keep only maximal ones)
    6. Emit one ``HTFPDAOverlap`` per surviving cluster

Backfill:
    ``backfill_htf_aligned(atoms, overlaps)`` — for any atom whose ``id``
    appears in an overlap's ``member_atom_refs``, return a copy with
    ``htf_aligned=True``. Non-participating atoms are returned unchanged
    (keeping their pending ``None`` state — Confluence Engine may discover
    later overlaps).

Not in this module:
    - ConfluenceEngine integration (trading-flow agent owns wave 3)
    - Redis emission (v4 drop-Redis)
    - Premium / Discount overlay (separate detector, out-of-scope)
    - LLM bias narrative (bias engine owns)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import TypeVar
from uuid import UUID

from ..data_pipeline.models import Timeframe
from ..market_structure.models import EntityRef, PriceZone
from .models import (
    FVG,
    IFVG,
    BreakerBlock,
    BreakerState,
    FVGState,
    HTFPDAOverlap,
    HTFPDAOverlapState,
    IFVGState,
    OBState,
    OrderBlock,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Active-state membership (filter helpers)
# ---------------------------------------------------------------------------


_ACTIVE_FVG_STATES: frozenset[FVGState] = frozenset({FVGState.ACTIVE, FVGState.TESTED})
_ACTIVE_IFVG_STATES: frozenset[IFVGState] = frozenset(
    {IFVGState.FORMED, IFVGState.ACTIVE, IFVGState.TESTED}
)
_ACTIVE_OB_STATES: frozenset[OBState] = frozenset({OBState.ACTIVE, OBState.TESTED})
_ACTIVE_BREAKER_STATES: frozenset[BreakerState] = frozenset(
    {BreakerState.FORMED, BreakerState.TESTED}
)


# ---------------------------------------------------------------------------
# Config + Pool
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class HTFPDAOverlapConfig:
    """Detector parameters.

    No tunable thresholds — overlap formation is pure geometric intersection
    (Decision #21). The set of supported timeframes is locked by issue spec
    to {M5, M15, H1, H4}; other timeframes (M1 / D1) are dropped silently
    when present in the pool.
    """


_SUPPORTED_TIMEFRAMES: frozenset[Timeframe] = frozenset(
    {Timeframe.M5, Timeframe.M15, Timeframe.H1, Timeframe.H4}
)


@dataclass(frozen=True)
class DetectorPool:
    """Active-PDA-atom snapshot grouped by timeframe.

    Each list contains atoms in their currently-active state. Caller is
    responsible for filtering — use ``filter_active_pool`` if starting from
    raw detector output. Lists may be empty; missing timeframes are treated
    as empty.
    """

    fvgs_by_tf: dict[Timeframe, list[FVG]] = field(default_factory=dict)
    ifvgs_by_tf: dict[Timeframe, list[IFVG]] = field(default_factory=dict)
    obs_by_tf: dict[Timeframe, list[OrderBlock]] = field(default_factory=dict)
    breakers_by_tf: dict[Timeframe, list[BreakerBlock]] = field(default_factory=dict)


def filter_active_pool(
    *,
    fvgs_by_tf: dict[Timeframe, list[FVG]] | None = None,
    ifvgs_by_tf: dict[Timeframe, list[IFVG]] | None = None,
    obs_by_tf: dict[Timeframe, list[OrderBlock]] | None = None,
    breakers_by_tf: dict[Timeframe, list[BreakerBlock]] | None = None,
) -> DetectorPool:
    """Filter raw detector output to only the active-state subset.

    Active = state still in the pre-terminal window per atom semantics:
        FVG:     ACTIVE | TESTED
        IFVG:    FORMED | ACTIVE | TESTED
        OB:      ACTIVE | TESTED
        Breaker: FORMED | TESTED

    Terminal states (FVG.MITIGATED/INVERTED, IFVG.VALIDATED/FAILED,
    OB.VALIDATED/BROKEN, Breaker.VALIDATED/INVALIDATED) are dropped.
    """
    return DetectorPool(
        fvgs_by_tf={
            tf: [a for a in lst if a.state in _ACTIVE_FVG_STATES]
            for tf, lst in (fvgs_by_tf or {}).items()
        },
        ifvgs_by_tf={
            tf: [a for a in lst if a.state in _ACTIVE_IFVG_STATES]
            for tf, lst in (ifvgs_by_tf or {}).items()
        },
        obs_by_tf={
            tf: [a for a in lst if a.state in _ACTIVE_OB_STATES]
            for tf, lst in (obs_by_tf or {}).items()
        },
        breakers_by_tf={
            tf: [a for a in lst if a.state in _ACTIVE_BREAKER_STATES]
            for tf, lst in (breakers_by_tf or {}).items()
        },
    )


# ---------------------------------------------------------------------------
# Internal uniform member representation
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Member:
    """Uniform handle over heterogeneous PDA atoms.

    The detector only needs (timeframe, top, bottom, formation_ts, ref) to
    compute geometric intersections — the original atom type is preserved
    via ``ref.kind``.
    """

    timeframe: Timeframe
    top: Decimal
    bottom: Decimal
    formation_ts: datetime
    ref: EntityRef
    symbol: str


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class HTFPDAOverlapDetector:
    """Detect maximal multi-timeframe PDA overlap clusters.

    Identification is pure geometric intersection over already-emitted PDA
    atoms — this detector NEVER re-detects geometry. atom_minimalism (§1)
    guarantees one maximal common-intersection cluster → one entity.
    """

    def __init__(self, config: HTFPDAOverlapConfig | None = None) -> None:
        self._config = config or HTFPDAOverlapConfig()

    # ---- public --------------------------------------------------------

    def scan(self, pool: DetectorPool) -> list[HTFPDAOverlap]:
        """Emit HTFPDAOverlap entities from a pool snapshot.

        Caller-filtered: every atom in ``pool`` is assumed to be in its
        active state (use ``filter_active_pool`` if not). Out-of-scope
        timeframes (M1 / D1) are dropped silently.
        """
        members = list(_flatten(pool))
        if len(members) < 2:
            return []
        symbol = _single_symbol(members)
        if symbol is None:
            return []

        clusters = _maximal_clusters(members)

        overlaps: list[HTFPDAOverlap] = []
        for cluster in clusters:
            tfs = sorted({m.timeframe for m in cluster}, key=lambda t: t.seconds())
            if len(tfs) < 2:
                continue
            top = min(m.top for m in cluster)
            bottom = max(m.bottom for m in cluster)
            if top <= bottom:
                continue  # degenerate touch — not a positive overlap
            formed_ts = max(m.formation_ts for m in cluster)
            overlap = HTFPDAOverlap(
                symbol=symbol,
                timeframes_overlapping=tfs,
                price_zone=PriceZone(top=top, bottom=bottom),
                member_atom_refs=[m.ref for m in cluster],
                member_count=len(cluster),
                formed_ts=formed_ts,
                overlap_strength=Decimal(len(tfs)),
                state=HTFPDAOverlapState.ACTIVE,
                state_history=[(HTFPDAOverlapState.ACTIVE, formed_ts)],
            )
            overlaps.append(overlap)

        # Deterministic ordering: by formed_ts, then by # TFs descending,
        # then by (top, bottom) — gives stable test fixtures.
        overlaps.sort(
            key=lambda o: (
                o.formed_ts,
                -len(o.timeframes_overlapping),
                o.price_zone.top,
                o.price_zone.bottom,
            )
        )
        return overlaps

    @staticmethod
    def advance_state(
        overlaps: list[HTFPDAOverlap],
        current_active_atom_ids: set[UUID],
        consumption_ts: datetime,
    ) -> list[HTFPDAOverlap]:
        """Advance ACTIVE overlaps to CONSUMED when any member exits the active set.

        For each ACTIVE overlap, scan its ``member_atom_refs``; if any
        member's ``id`` is missing from ``current_active_atom_ids``, mark
        the overlap CONSUMED with the FIRST missing member id (deterministic
        per ``member_atom_refs`` order).

        ``consumption_ts`` should be the timestamp at which the consumption
        was observed (typically the bar that mitigated/broke the member).
        Overlaps already in CONSUMED state are passed through unchanged.
        """
        out: list[HTFPDAOverlap] = []
        for ov in overlaps:
            if ov.state != HTFPDAOverlapState.ACTIVE:
                out.append(ov)
                continue
            missing_id: UUID | None = None
            for ref in ov.member_atom_refs:
                if ref.id not in current_active_atom_ids:
                    missing_id = ref.id
                    break
            if missing_id is None:
                out.append(ov)
                continue
            out.append(
                ov.transition(
                    HTFPDAOverlapState.CONSUMED,
                    consumption_ts,
                    consumed_member_id=missing_id,
                )
            )
        return out


# ---------------------------------------------------------------------------
# Backfill — atom.htf_aligned (deterministic per Decision #21)
# ---------------------------------------------------------------------------


_AtomT = TypeVar("_AtomT", FVG, IFVG, OrderBlock, BreakerBlock)


def backfill_htf_aligned(
    atoms: list[_AtomT],
    overlaps: list[HTFPDAOverlap],
) -> list[_AtomT]:
    """Set ``atom.htf_aligned=True`` for atoms participating in any overlap.

    Deterministic formula (Decision #21 — quality flag, not emit gate):

        atom.htf_aligned = True iff atom.id is in any overlap.member_atom_refs

    Non-participating atoms are returned unchanged (keep their existing
    ``htf_aligned`` value — typically ``None`` pending later phase backfill).
    Mutation-free: returns a new list of atom copies; inputs are not mutated.
    """
    if not overlaps:
        return list(atoms)
    overlapping_ids: set[UUID] = set()
    for ov in overlaps:
        for ref in ov.member_atom_refs:
            overlapping_ids.add(ref.id)
    out: list[_AtomT] = []
    for atom in atoms:
        if atom.id in overlapping_ids and atom.htf_aligned is not True:
            out.append(atom.model_copy(update={"htf_aligned": True}))
        else:
            out.append(atom)
    return out


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _flatten(pool: DetectorPool) -> list[_Member]:
    out: list[_Member] = []
    for tf, fvgs in pool.fvgs_by_tf.items():
        if tf not in _SUPPORTED_TIMEFRAMES:
            continue
        for f in fvgs:
            out.append(
                _Member(
                    timeframe=tf,
                    top=f.top,
                    bottom=f.bottom,
                    formation_ts=f.right_ts,
                    ref=EntityRef(kind="fvg", id=f.id, context="pda_engine"),
                    symbol=f.symbol,
                )
            )
    for tf, ifvgs in pool.ifvgs_by_tf.items():
        if tf not in _SUPPORTED_TIMEFRAMES:
            continue
        for ifvg in ifvgs:
            out.append(
                _Member(
                    timeframe=tf,
                    top=ifvg.top,
                    bottom=ifvg.bottom,
                    formation_ts=ifvg.formed_ts,
                    ref=EntityRef(kind="ifvg", id=ifvg.id, context="pda_engine"),
                    symbol=ifvg.symbol,
                )
            )
    for tf, obs in pool.obs_by_tf.items():
        if tf not in _SUPPORTED_TIMEFRAMES:
            continue
        for ob in obs:
            out.append(
                _Member(
                    timeframe=tf,
                    top=ob.high,
                    bottom=ob.low,
                    formation_ts=ob.cluster_last_ts,
                    ref=EntityRef(kind="order_block", id=ob.id, context="pda_engine"),
                    symbol=ob.symbol,
                )
            )
    for tf, breakers in pool.breakers_by_tf.items():
        if tf not in _SUPPORTED_TIMEFRAMES:
            continue
        for br in breakers:
            out.append(
                _Member(
                    timeframe=tf,
                    top=br.top,
                    bottom=br.bottom,
                    formation_ts=br.formed_ts,
                    ref=EntityRef(kind="breaker_block", id=br.id, context="pda_engine"),
                    symbol=br.symbol,
                )
            )
    return out


def _single_symbol(members: list[_Member]) -> str | None:
    """Return the shared symbol or None when members disagree.

    A multi-symbol pool indicates a caller bug — we silently drop those
    members rather than emitting cross-symbol overlaps (which would be
    nonsensical). Logged at WARN to aid debugging.
    """
    symbols = {m.symbol for m in members}
    if len(symbols) == 1:
        return next(iter(symbols))
    logger.warning(
        "HTFPDAOverlapDetector: pool contains mixed symbols %s; skipping",
        sorted(symbols),
    )
    return None


def _maximal_clusters(members: list[_Member]) -> list[list[_Member]]:
    """Enumerate maximal common-intersection clusters via price-axis sweep.

    For an interval graph, every maximal clique corresponds to a price
    point where all members share coverage. We sweep the endpoints, track
    the active set, and snapshot it just before each closing event (the
    point at which the active set is locally maximal). Duplicate snapshots
    and snapshots strictly contained in another are dropped.

    Result: list of clusters, each a list of ``_Member`` whose zones share
    a common intersection. Order within a cluster is arbitrary; outer order
    is the order in which the clusters were first discovered (the caller
    re-sorts deterministically by formed_ts).
    """
    if not members:
        return []

    # Each interval is [bottom, top]. Open at bottom, close at top.
    # Tie-breaks: at equal price, opens before closes so that touching
    # intervals are counted as overlapping at the boundary point.
    events: list[tuple[Decimal, int, int]] = []
    for idx, m in enumerate(members):
        events.append((m.bottom, 0, idx))  # 0 = open
        events.append((m.top, 1, idx))  # 1 = close
    events.sort(key=lambda e: (e[0], e[1], e[2]))

    active: set[int] = set()
    snapshots: list[frozenset[int]] = []
    for _price, kind, idx in events:
        if kind == 0:
            active.add(idx)
        else:
            # Snapshot just before this close — active still contains idx.
            if len(active) >= 2:
                snapshots.append(frozenset(active))
            active.discard(idx)

    # Dedupe and drop strictly-contained snapshots.
    unique: list[frozenset[int]] = []
    for snap in snapshots:
        if any(snap < other for other in unique):
            continue
        unique = [s for s in unique if not (s < snap)]
        if snap not in unique:
            unique.append(snap)

    return [[members[i] for i in sorted(snap)] for snap in unique]
