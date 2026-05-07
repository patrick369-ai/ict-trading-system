"""Atom quality_flag backfill — `htf_aligned` / `at_htf_pda`.

Per `docs/m2/confluence_layer_contract.md` §6.5 (CCR-0005 lock): ConfluenceEngine
is the single owner of `htf_aligned` / `at_htf_pda` quality flags on
`MarketStructureEvent` instances surfaced via `MarketStateSnapshot`.

Implementation strategy (per §6.5.6 mutable-atom path, since `MarketStateSnapshot`
is frozen Pydantic and `MarketStructureEvent` is also frozen, but their
`quality_flags: dict[str, ...]` field is internally mutable):

    Mutate `event.quality_flags["htf_aligned"]` / `["at_htf_pda"]` dict keys
    in place. Pydantic v2 `frozen=True` only blocks field reassignment, not
    in-place dict mutation, so this works on the existing contract envelope.

Idempotency (§6.5.7): backfill of the same atom twice in the same snapshot
must yield the same value. We compute the value from `score` once and write;
re-running on the same `score` is a no-op (write-once equivalent).
"""

from __future__ import annotations

import logging
from decimal import Decimal
from uuid import UUID

from ..market_state.models import MarketStateSnapshot
from ..market_structure.models import EntityRef, MarketStructureEvent
from .config import QualityFlagBackfillConfig
from .models import ConfluenceDimension, ConfluenceScore

logger = logging.getLogger(__name__)


_HTF_LOCATION_DIM = ConfluenceDimension.HTF_PDA_OVERLAP


def backfill_atom_quality_flags(
    *,
    snapshot: MarketStateSnapshot,
    score: ConfluenceScore,
    cfg: QualityFlagBackfillConfig,
) -> int:
    """Write `htf_aligned` / `at_htf_pda` onto MarketStructureEvent.quality_flags.

    Returns the number of events that were touched (mutations counted, not
    reads). Returns 0 when ``cfg.enabled is False``.
    """
    if not cfg.enabled:
        return 0

    htf_aligned_value = _derive_htf_aligned_value(score, cfg.htf_aligned_threshold)
    at_htf_pda_value = _derive_at_htf_pda_value(score, cfg.at_htf_pda_when_overlap_count_ge)

    target_event_ids = _collect_target_event_ids(score)
    if not target_event_ids:
        return 0

    touched = 0
    snapshot_events = (*snapshot.active_events, *snapshot.recent_events)
    seen_ids: set[UUID] = set()
    for event in snapshot_events:
        if event.id in seen_ids:
            continue
        if event.id not in target_event_ids:
            continue
        seen_ids.add(event.id)
        if _apply_backfill(event, htf_aligned_value, at_htf_pda_value):
            touched += 1
    return touched


def _derive_htf_aligned_value(
    score: ConfluenceScore, threshold: Decimal
) -> bool | None:
    """Derive `htf_aligned` from `bias_alignment` subscore.

    None when bias_alignment subscore is None (degraded narrative) — keep the
    atom flag at its existing value (None means 'unknown / pending backfill').
    """
    bias_sub = score.subscores.get(ConfluenceDimension.BIAS_ALIGNMENT)
    if bias_sub is None:
        return None
    return bias_sub >= threshold


def _derive_at_htf_pda_value(
    score: ConfluenceScore, threshold_count: int
) -> bool | None:
    """Derive `at_htf_pda` from htf_pda_overlap subscore boundary.

    Mapping (per HtfPdaOverlapConfig defaults):
        subscore 1.0   → overlap_count = 3
        subscore 0.7   → overlap_count = 2
        subscore 0.4   → overlap_count = 1
        subscore 0.1   → overlap_count = 0

    Returns True when overlap_count >= threshold_count, else False; None when
    the subscore is None.
    """
    htf_sub = score.subscores.get(_HTF_LOCATION_DIM)
    if htf_sub is None:
        return None
    overlap_count = _overlap_count_from_score(htf_sub)
    return overlap_count >= threshold_count


def _overlap_count_from_score(htf_sub: Decimal) -> int:
    """Reverse-map htf_pda_overlap subscore boundary back to overlap_count.

    Boundaries are based on the default tier (1.0/0.7/0.4/0.1). yaml-tunable
    configs may shift boundaries; we use ``>=`` thresholds to remain robust.
    """
    if htf_sub >= Decimal("0.95"):
        return 3
    if htf_sub >= Decimal("0.55"):
        return 2
    if htf_sub >= Decimal("0.25"):
        return 1
    return 0


def _collect_target_event_ids(score: ConfluenceScore) -> set[UUID]:
    """Collect every market_structure UUID referenced by score.evidence and
    htf_authority_evidence.
    """
    ids: set[UUID] = set()
    for ref in score.evidence:
        if ref.context in {"market_structure", "pda"}:
            ids.add(ref.id)
    for refs in score.htf_authority_evidence.values():
        for ref in refs:
            if ref.context in {"market_structure", "pda"}:
                ids.add(ref.id)
    return ids


def _apply_backfill(
    event: MarketStructureEvent,
    htf_aligned_value: bool | None,
    at_htf_pda_value: bool | None,
) -> bool:
    """Write into `event.quality_flags`. Returns True if at least one key changed."""
    flags = event.quality_flags
    changed = False
    if htf_aligned_value is not None:
        existing = flags.get("htf_aligned")
        if existing is None:
            flags["htf_aligned"] = htf_aligned_value
            changed = True
        elif existing != htf_aligned_value:
            # Idempotency violation: same atom previously backfilled with a
            # different value within the same snapshot. Spec §6.5.7: warn +
            # first-write-wins (do NOT overwrite).
            logger.warning(
                "atom %s htf_aligned mismatch existing=%s new=%s; first-write-wins",
                event.id,
                existing,
                htf_aligned_value,
            )
    if at_htf_pda_value is not None:
        existing = flags.get("at_htf_pda")
        if existing is None:
            flags["at_htf_pda"] = at_htf_pda_value
            changed = True
        elif existing != at_htf_pda_value:
            logger.warning(
                "atom %s at_htf_pda mismatch existing=%s new=%s; first-write-wins",
                event.id,
                existing,
                at_htf_pda_value,
            )
    return changed


__all__ = ["backfill_atom_quality_flags"]


def collect_target_event_ids(score: ConfluenceScore) -> set[UUID]:
    """Public wrapper for tests."""
    return _collect_target_event_ids(score)


def derive_htf_aligned_value(score: ConfluenceScore, threshold: Decimal) -> bool | None:
    """Public wrapper for tests."""
    return _derive_htf_aligned_value(score, threshold)


def derive_at_htf_pda_value(score: ConfluenceScore, threshold_count: int) -> bool | None:
    """Public wrapper for tests."""
    return _derive_at_htf_pda_value(score, threshold_count)


_ENTITY_REF_FALLBACK = EntityRef  # keep import used
