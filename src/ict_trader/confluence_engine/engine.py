"""ConfluenceEngine v0.2 — deciding-layer scorer.

Per `docs/m2/confluence_layer_contract.md` §3.2A.

Public API:
    ``ConfluenceEngine.evaluate(setup, snapshot, narrative, timing) -> ConfluenceScore``

Sync — pure computation, no I/O. Identical inputs ⇒ identical Decimal output
(replay invariant). Engine optionally backfills atom `htf_aligned` /
`at_htf_pda` quality flags on the snapshot's MarketStructureEvent envelopes
(per §6.5; CCR-0005 lock).

Caller transparency: caller only needs to construct the standard 4 entities;
weight tuning, calculator updates, threshold changes happen behind this surface.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID
from uuid import uuid4 as _uuid4

from ..bias_engine.daily import DailyBiasOutput
from ..entry_engine.models import Setup
from ..market_state.models import MarketStateSnapshot
from ..market_structure.models import EntityRef
from ..planning.models import MarketNarrative
from ..setup_engine.models import SetupDecision
from ..time_engine.models import TimingContext
from .backfill import backfill_atom_quality_flags
from .calculators import (
    CalculatorResult,
    TimingCalculatorResult,
    compute_bias_alignment,
    compute_event_confluence,
    compute_geometry,
    compute_htf_pda_overlap,
    compute_key_level_proximity,
    compute_pd_zone,
    compute_timing_context,
)
from .config import ConfluenceEngineConfig
from .models import (
    ConfluenceDimension,
    ConfluenceScore,
    ConfluenceScoreOutcome,
    TimingContextInnerDimension,
    derive_tier,
)

logger = logging.getLogger(__name__)


_LOCATION_GROUP_DIMS: tuple[ConfluenceDimension, ...] = (
    ConfluenceDimension.HTF_PDA_OVERLAP,
    ConfluenceDimension.KEY_LEVEL_PROXIMITY,
    ConfluenceDimension.PD_ZONE,
)


class ConfluenceEngine:
    """Sync scorer — produces `ConfluenceScore` from contract entities.

    Construct once per process / replay loop; reuse across `evaluate()` calls.
    Config is frozen on construction; for hot reload (per §5A.3) construct a
    new engine instance.
    """

    def __init__(self, config: ConfluenceEngineConfig | None = None) -> None:
        self._cfg = config or ConfluenceEngineConfig()

    @classmethod
    def from_yaml(cls, path: Path | str) -> ConfluenceEngine:
        """Load `config/confluence_weights.yaml`, validate, return engine."""
        return cls(ConfluenceEngineConfig.from_yaml(path))

    @property
    def config(self) -> ConfluenceEngineConfig:
        return self._cfg

    @property
    def engine_version(self) -> str:
        return self._cfg.engine_version

    def evaluate(
        self,
        setup: Setup,
        snapshot: MarketStateSnapshot,
        narrative: MarketNarrative | None,
        timing: TimingContext | None,
        *,
        decision: SetupDecision | None = None,
        daily_bias: DailyBiasOutput | None = None,
        plan_id: UUID | None = None,
        computed_at: datetime | None = None,
        ec_distance_hours: Decimal | None = None,
        backfill_quality_flags: bool = True,
    ) -> ConfluenceScore:
        """Compute a `ConfluenceScore` for one setup.

        Sync, fail-soft. Internal calculator exceptions are caught and
        surfaced as `fail_reasons` + `degraded_dimensions` rather than
        propagating; the caller is guaranteed a valid `ConfluenceScore`.

        ``decision`` / ``plan_id`` are optional ledger inputs. When omitted,
        the corresponding ConfluenceScore fields are None — see model definition.
        ``ec_distance_hours`` is the hours-to-next high-impact economic event;
        when None the EC inner sub-dim degrades None.
        """
        all_evidence: list[EntityRef] = []
        all_notes: list[str] = []
        fail_reasons: list[str] = []

        subscore_pairs: dict[ConfluenceDimension, Decimal | None] = {}
        timing_inner: dict[TimingContextInnerDimension, Decimal | None] = {}
        htf_authority_evidence: dict[ConfluenceDimension, list[EntityRef]] = {}

        # 1. htf_pda_overlap
        result = self._safe_run(
            "htf_pda_overlap",
            lambda: compute_htf_pda_overlap(
                setup=setup,
                snapshot=snapshot,
                narrative=narrative,
                cfg=self._cfg.htf_pda_overlap,
            ),
            fail_reasons,
        )
        subscore_pairs[ConfluenceDimension.HTF_PDA_OVERLAP] = result.subscore
        all_evidence.extend(result.evidence)
        all_notes.extend(result.notes)
        if result.evidence:
            htf_authority_evidence[ConfluenceDimension.HTF_PDA_OVERLAP] = list(result.evidence)

        # 2. key_level_proximity
        result = self._safe_run(
            "key_level_proximity",
            lambda: compute_key_level_proximity(
                setup=setup,
                snapshot=snapshot,
                daily_bias=daily_bias,
                cfg=self._cfg.key_level_proximity,
            ),
            fail_reasons,
        )
        subscore_pairs[ConfluenceDimension.KEY_LEVEL_PROXIMITY] = result.subscore
        all_evidence.extend(result.evidence)
        all_notes.extend(result.notes)
        if result.evidence:
            htf_authority_evidence[ConfluenceDimension.KEY_LEVEL_PROXIMITY] = list(result.evidence)

        # 3. pd_zone
        result = self._safe_run(
            "pd_zone",
            lambda: compute_pd_zone(
                setup=setup, snapshot=snapshot, cfg=self._cfg.pd_zone
            ),
            fail_reasons,
        )
        subscore_pairs[ConfluenceDimension.PD_ZONE] = result.subscore
        all_evidence.extend(result.evidence)
        all_notes.extend(result.notes)
        if result.evidence:
            htf_authority_evidence[ConfluenceDimension.PD_ZONE] = list(result.evidence)

        # 4. event_confluence
        result = self._safe_run(
            "event_confluence",
            lambda: compute_event_confluence(
                setup=setup, snapshot=snapshot, cfg=self._cfg.event_confluence
            ),
            fail_reasons,
        )
        subscore_pairs[ConfluenceDimension.EVENT_CONFLUENCE] = result.subscore
        all_evidence.extend(result.evidence)
        all_notes.extend(result.notes)

        # 5. bias_alignment
        result = self._safe_run(
            "bias_alignment",
            lambda: compute_bias_alignment(
                setup=setup, narrative=narrative, cfg=self._cfg.bias_alignment
            ),
            fail_reasons,
        )
        subscore_pairs[ConfluenceDimension.BIAS_ALIGNMENT] = result.subscore
        all_evidence.extend(result.evidence)
        all_notes.extend(result.notes)

        # 6. geometry
        result = self._safe_run(
            "geometry",
            lambda: compute_geometry(
                setup=setup, snapshot=snapshot, cfg=self._cfg.geometry
            ),
            fail_reasons,
        )
        subscore_pairs[ConfluenceDimension.GEOMETRY] = result.subscore
        all_evidence.extend(result.evidence)
        all_notes.extend(result.notes)

        # 7. timing_context (carries 3 inner)
        timing_result = self._safe_run_timing(
            lambda: compute_timing_context(
                setup=setup,
                narrative=narrative,
                timing=timing,
                cfg=self._cfg.timing_context,
                inner_weights=self._cfg.timing_inner_weights,
                ec_distance_hours=ec_distance_hours,
            ),
            fail_reasons,
        )
        subscore_pairs[ConfluenceDimension.TIMING_CONTEXT] = timing_result.subscore
        timing_inner = dict(timing_result.inner_subscores)
        all_evidence.extend(timing_result.evidence)
        all_notes.extend(timing_result.notes)

        # Aggregate into total_score
        total_score, degraded, outcome = self._aggregate(subscore_pairs)
        tier, multiplier = derive_tier(
            total_score,
            thresholds=self._cfg.tier_thresholds,
            multipliers=self._cfg.tier_size_multipliers,
        )

        decision_id: UUID | None = decision.id if decision is not None else None
        score_plan_id: UUID | None = plan_id
        if score_plan_id is None and decision is not None:
            score_plan_id = decision.plan_id

        score_computed_at = computed_at or snapshot.as_of

        # Snapshot-level evidence ref (always include) so ledger has lineage to
        # which snapshot the score was computed from.
        all_evidence.insert(
            0,
            EntityRef(kind="market_state_snapshot", id=snapshot.id, context="market_state"),
        )

        # Add setup's supporting atom refs to evidence so backfill can target
        # them (per §6.5.3 "iterate score.evidence for atom_ref where
        # context in {market_structure, pda}").
        index = snapshot.event_index()
        supporting_atom_events = []
        for atom_id in setup.supporting_atom_refs.values():
            for ref, ev in index.items():
                if ev.id == atom_id:
                    all_evidence.append(ref)
                    supporting_atom_events.append(ev)
                    break

        evidence_dedup = _dedupe_refs(all_evidence)
        for dim, refs in htf_authority_evidence.items():
            htf_authority_evidence[dim] = _dedupe_refs(refs)

        score = ConfluenceScore(
            id=_uuid4(),
            setup_decision_id=decision_id,
            snapshot_id=snapshot.id,
            plan_id=score_plan_id,
            engine_version=self._cfg.engine_version,
            total_score=total_score,
            subscores=subscore_pairs,
            weights_used=dict(self._cfg.weights),
            timing_inner_subscores=timing_inner,
            timing_inner_weights_used=dict(self._cfg.timing_inner_weights),
            tier=tier,
            tier_size_multiplier=multiplier,
            evidence=evidence_dedup,
            htf_authority_evidence=htf_authority_evidence,
            degraded_dimensions=degraded,
            fail_reasons=fail_reasons,
            notes=all_notes,
            outcome=outcome,
            computed_at=score_computed_at,
        )

        if backfill_quality_flags:
            try:
                touched = backfill_atom_quality_flags(
                    snapshot=snapshot,
                    score=score,
                    cfg=self._cfg.quality_flag_backfill,
                )
                if touched:
                    logger.debug(
                        "confluence backfill: setup=%s touched=%d events", setup.id, touched
                    )
            except Exception as exc:
                logger.warning("confluence backfill failed: %s", exc)

        logger.debug(
            "confluence.scored setup=%s symbol=%s total=%s tier=%s outcome=%s degraded=%s",
            setup.id,
            setup.symbol,
            total_score,
            tier.value,
            outcome.value,
            [d.value for d in degraded],
        )

        return score

    # -------------------------------------------------------------------
    # Internals
    # -------------------------------------------------------------------

    def _safe_run(
        self,
        dim_name: str,
        fn: Callable[[], CalculatorResult],
        fail_reasons: list[str],
    ) -> CalculatorResult:
        try:
            return fn()
        except Exception as exc:
            logger.warning("calculator %s raised %s; degrading", dim_name, exc, exc_info=True)
            fail_reasons.append(f"{dim_name}: {type(exc).__name__}: {exc}")
            return CalculatorResult(None, [], [f"{dim_name}: exception"])

    def _safe_run_timing(
        self,
        fn: Callable[[], TimingCalculatorResult],
        fail_reasons: list[str],
    ) -> TimingCalculatorResult:
        try:
            return fn()
        except Exception as exc:
            logger.warning("timing calculator raised %s; degrading", exc, exc_info=True)
            fail_reasons.append(f"timing_context: {type(exc).__name__}: {exc}")
            return TimingCalculatorResult(
                None,
                [],
                ["timing_context: exception"],
                {dim: None for dim in TimingContextInnerDimension},
            )

    def _aggregate(
        self,
        subscores: dict[ConfluenceDimension, Decimal | None],
    ) -> tuple[Decimal | None, list[ConfluenceDimension], ConfluenceScoreOutcome]:
        """7-dim weighted aggregation; renormalize across non-None dims."""
        degraded = [d for d, v in subscores.items() if v is None]
        n_valid = len(ConfluenceDimension) - len(degraded)
        if n_valid < self._cfg.min_dimensions_required:
            return None, degraded, ConfluenceScoreOutcome.FAILED
        valid_weight_sum = sum(
            (self._cfg.weights[d] for d in subscores if subscores[d] is not None),
            Decimal("0"),
        )
        if valid_weight_sum <= 0:
            return None, degraded, ConfluenceScoreOutcome.FAILED
        weighted = Decimal("0")
        for d, val in subscores.items():
            if val is not None:
                weighted += self._cfg.weights[d] * val
        total = (weighted / valid_weight_sum).quantize(Decimal("0.0001"))
        outcome = (
            ConfluenceScoreOutcome.SUCCESS if not degraded else ConfluenceScoreOutcome.DEGRADED
        )
        return total, degraded, outcome


def _dedupe_refs(refs: list[EntityRef]) -> list[EntityRef]:
    """Return refs in insertion order with duplicates removed."""
    seen: set[tuple[str, UUID, str]] = set()
    deduped: list[EntityRef] = []
    for ref in refs:
        key = (ref.kind, ref.id, ref.context)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(ref)
    return deduped


__all__ = ["ConfluenceEngine"]
