"""PDA Engine — pattern detectors for ICT PD Arrays.

Phase 2 PILOT implements FVG + IFVG. Phase 3 batch adds OB, Breaker,
Propulsion, Unicorn, OTE using the same PDADetector Protocol, plus
Displacement detector pulled forward from Phase 4 (Decision #23).

⚠️ Decision #26 / ADR-005 (2026-04-28 战略 pivot):
    detector 实施切换到 Pine→Python 翻译路径(包括已实现的 FVG / IFVG /
    OrderBlock / Displacement)。当前 detector 内部判据是 from-scratch
    路径产物,Sprint 1.A 后将通过 Pine 翻译重做(v3)。
    schema (Pydantic models / state machine / quality flags / validator /
    None convention) 保留作 adapter wrap 模板;测试套作 black-box specs。
    详见 docs/PINE_TO_PYTHON_METHODOLOGY.md + docs/PINE_INDICATOR_INVENTORY.md。
"""

from .base import PDADetector, PDAError, PDAInputError
from .bpr import BPRConfig, BPRDetector
from .breaker import BreakerConfig, BreakerDetector
from .cisd import CISDConfig, CISDDetector
from .displacement import (
    Displacement,
    DisplacementCandidate,
    DisplacementConfig,
    DisplacementDetector,
    DisplacementState,
    IllegalDisplacementTransitionError,
)
from .equal_levels import EqualLevelsConfig, EqualLevelsDetector
from .fvg import FVGConfig, FVGDetector
from .htf_pda_overlap import (
    DetectorPool,
    HTFPDAOverlapConfig,
    HTFPDAOverlapDetector,
    backfill_htf_aligned,
    filter_active_pool,
)
from .ifvg import IFVGConfig, IFVGDetector
from .inducement import InducementConfig, InducementDetector
from .liquidity_pool import LiquidityPoolConfig, LiquidityPoolDetector
from .liquidity_sweep import LiquiditySweepConfig, LiquiditySweepDetector
from .models import (
    BPR,
    CISD,
    FVG,
    IFVG,
    BPRState,
    BreakerBlock,
    BreakerState,
    CISDState,
    EqualLevels,
    EqualLevelsState,
    EqualLevelsType,
    FVGDirection,
    FVGState,
    FVGStrength,
    HTFPDAOverlap,
    HTFPDAOverlapState,
    IFVGState,
    IllegalBPRTransitionError,
    IllegalBreakerTransitionError,
    IllegalCISDTransitionError,
    IllegalEqualLevelsTransitionError,
    IllegalFVGTransitionError,
    IllegalHTFPDAOverlapTransitionError,
    IllegalIFVGTransitionError,
    IllegalInducementTransitionError,
    IllegalLiquidityPoolTransitionError,
    IllegalLiquiditySweepTransitionError,
    IllegalOBTransitionError,
    IllegalOpeningGapTransitionError,
    IllegalOTEZoneTransitionError,
    IllegalStructureEventTransitionError,
    Inducement,
    InducementState,
    LiquidityPool,
    LiquidityPoolState,
    LiquidityPoolType,
    LiquiditySweep,
    LiquiditySweepState,
    OBFormationType,
    OBState,
    OpeningGap,
    OpeningGapState,
    OpeningGapType,
    OrderBlock,
    OTEZone,
    OTEZoneState,
    StructureEvent,
    StructureEventState,
    StructureEventType,
)
from .opening_gap import OpeningGapConfig, OpeningGapDetector
from .order_block import OrderBlockConfig, OrderBlockDetector
from .ote_zone import OTEZoneConfig, OTEZoneDetector
from .structure_event import (
    StructureEventConfig,
    StructureEventDetector,
    backfill_breaker_mss_confirmed,
    backfill_ob_formation_type,
)

__all__ = [
    "BPR",
    "CISD",
    "FVG",
    "IFVG",
    "BPRConfig",
    "BPRDetector",
    "BPRState",
    "BreakerBlock",
    "BreakerConfig",
    "BreakerDetector",
    "BreakerState",
    "CISDConfig",
    "CISDDetector",
    "CISDState",
    "DetectorPool",
    "Displacement",
    "DisplacementCandidate",
    "DisplacementConfig",
    "DisplacementDetector",
    "DisplacementState",
    "EqualLevels",
    "EqualLevelsConfig",
    "EqualLevelsDetector",
    "EqualLevelsState",
    "EqualLevelsType",
    "FVGConfig",
    "FVGDetector",
    "FVGDirection",
    "FVGState",
    "FVGStrength",
    "HTFPDAOverlap",
    "HTFPDAOverlapConfig",
    "HTFPDAOverlapDetector",
    "HTFPDAOverlapState",
    "IFVGConfig",
    "IFVGDetector",
    "IFVGState",
    "IllegalBPRTransitionError",
    "IllegalBreakerTransitionError",
    "IllegalCISDTransitionError",
    "IllegalDisplacementTransitionError",
    "IllegalEqualLevelsTransitionError",
    "IllegalFVGTransitionError",
    "IllegalHTFPDAOverlapTransitionError",
    "IllegalIFVGTransitionError",
    "IllegalInducementTransitionError",
    "IllegalLiquidityPoolTransitionError",
    "IllegalLiquiditySweepTransitionError",
    "IllegalOBTransitionError",
    "IllegalOTEZoneTransitionError",
    "IllegalOpeningGapTransitionError",
    "IllegalStructureEventTransitionError",
    "Inducement",
    "InducementConfig",
    "InducementDetector",
    "InducementState",
    "LiquidityPool",
    "LiquidityPoolConfig",
    "LiquidityPoolDetector",
    "LiquidityPoolState",
    "LiquidityPoolType",
    "LiquiditySweep",
    "LiquiditySweepConfig",
    "LiquiditySweepDetector",
    "LiquiditySweepState",
    "OBFormationType",
    "OBState",
    "OTEZone",
    "OTEZoneConfig",
    "OTEZoneDetector",
    "OTEZoneState",
    "OpeningGap",
    "OpeningGapConfig",
    "OpeningGapDetector",
    "OpeningGapState",
    "OpeningGapType",
    "OrderBlock",
    "OrderBlockConfig",
    "OrderBlockDetector",
    "PDADetector",
    "PDAError",
    "PDAInputError",
    "StructureEvent",
    "StructureEventConfig",
    "StructureEventDetector",
    "StructureEventState",
    "StructureEventType",
    "backfill_breaker_mss_confirmed",
    "backfill_htf_aligned",
    "backfill_ob_formation_type",
    "filter_active_pool",
]
