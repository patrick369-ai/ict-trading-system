"""Entry detector Protocol + AtomSnapshot container.

Mirrors ``pda_engine.base.PDADetector`` (Phase 2 frozen Protocol) — every
entry-model detector is a pure function from (snapshot, bias) → list[Setup].
Detectors are stateless;state-machine evolution lives in the downstream
Engine layer (v1).

``AtomSnapshot`` is a Pydantic v2 frozen container of all active atom
outputs at one timestamp;detectors index into it by direction / time
without needing to know who produced each atom.
"""

from __future__ import annotations

from abc import abstractmethod
from datetime import datetime
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from ..bias_engine.daily import DailyBiasOutput
from ..data_pipeline.models import Candle, Timeframe
from ..pda_engine.displacement import Displacement
from ..pda_engine.models import (
    BPR,
    CISD,
    FVG,
    IFVG,
    BreakerBlock,
    EqualLevels,
    HTFPDAOverlap,
    Inducement,
    LiquidityPool,
    LiquiditySweep,
    OpeningGap,
    OrderBlock,
    OTEZone,
    SMTDivergence,
    StructureEvent,
)
from ..time_engine.models import TimingContext
from .models import Setup


class EntryDetectorError(ValueError):
    """Detector input violated an invariant (mismatched symbol / timeframe,
    missing required atom kind, snapshot timestamp inconsistency)."""


class AtomSnapshot(BaseModel):
    """Immutable view of all active atom outputs at ``snapshot_ts``.

    Detectors filter the relevant atoms by direction / state / proximity to
    ``snapshot_ts``. The snapshot does NOT pre-filter by direction or
    relevance — that's the detector's job (different entry models care about
    different combinations).

    ``recent_candles`` is the LTF candle window used for ATR / overlap-tap /
    LTF CISD checks. Empty by default (Unicorn / OTE v0 don't need it for
    ARMED emit, but v1 step-7 trigger judgment will).
    """

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    snapshot_ts: datetime
    symbol: str
    timeframe: Timeframe

    fvgs: tuple[FVG, ...] = Field(default_factory=tuple)
    ifvgs: tuple[IFVG, ...] = Field(default_factory=tuple)
    order_blocks: tuple[OrderBlock, ...] = Field(default_factory=tuple)
    breakers: tuple[BreakerBlock, ...] = Field(default_factory=tuple)
    ote_zones: tuple[OTEZone, ...] = Field(default_factory=tuple)
    liquidity_pools: tuple[LiquidityPool, ...] = Field(default_factory=tuple)
    equal_levels: tuple[EqualLevels, ...] = Field(default_factory=tuple)
    liquidity_sweeps: tuple[LiquiditySweep, ...] = Field(default_factory=tuple)
    structure_events: tuple[StructureEvent, ...] = Field(default_factory=tuple)
    cisds: tuple[CISD, ...] = Field(default_factory=tuple)
    displacements: tuple[Displacement, ...] = Field(default_factory=tuple)
    bprs: tuple[BPR, ...] = Field(default_factory=tuple)
    opening_gaps: tuple[OpeningGap, ...] = Field(default_factory=tuple)

    # v1 atoms (W1-04 / W1-05 / W2-06) — fed by detectors as soft confluence
    # quality flags only. Default empty so legacy v0 fixtures stay valid.
    inducements: tuple[Inducement, ...] = Field(default_factory=tuple)
    htf_pda_overlaps: tuple[HTFPDAOverlap, ...] = Field(default_factory=tuple)
    smt_divergences: tuple[SMTDivergence, ...] = Field(default_factory=tuple)

    # v1 timing snapshot (W2-01 TimeEngine). None when caller has no time
    # engine wired up (e.g. legacy fixtures, replay scaffolding) — detectors
    # treat None as "killzone tier unknown" per Decision #21 None convention.
    timing_context: TimingContext | None = None

    recent_candles: tuple[Candle, ...] = Field(default_factory=tuple)


@runtime_checkable
class EntryDetectorProtocol(Protocol):
    """Every entry-model detector honors this signature."""

    @abstractmethod
    def detect(
        self,
        snapshot: AtomSnapshot,
        bias: DailyBiasOutput,
    ) -> list[Setup]:
        """Scan one snapshot for setups matching this entry model.

        Returns zero or more ``Setup`` instances in ``state=ARMED``. Empty
        list means "no setup right now" — never raise on absence.

        Detector raises ``EntryDetectorError`` only on truly broken inputs
        (e.g. snapshot symbol/timeframe mismatch with atom contents).
        """
        ...
