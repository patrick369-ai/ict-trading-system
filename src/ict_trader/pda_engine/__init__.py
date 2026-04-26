"""PDA Engine — pattern detectors for ICT PD Arrays.

Phase 2 PILOT implements FVG + IFVG. Phase 3 batch adds OB, Breaker,
Propulsion, Unicorn, OTE using the same PDADetector Protocol, plus
Displacement detector pulled forward from Phase 4 (Decision #23).
"""

from .base import PDADetector, PDAError, PDAInputError
from .displacement import (
    Displacement,
    DisplacementCandidate,
    DisplacementConfig,
    DisplacementDetector,
    DisplacementState,
    IllegalDisplacementTransitionError,
)
from .fvg import FVGConfig, FVGDetector
from .ifvg import IFVGConfig, IFVGDetector
from .models import (
    FVG,
    IFVG,
    FVGDirection,
    FVGState,
    FVGStrength,
    IFVGState,
    IllegalFVGTransitionError,
    IllegalIFVGTransitionError,
    IllegalOBTransitionError,
    OBFormationType,
    OBState,
    OrderBlock,
)
from .order_block import OrderBlockConfig, OrderBlockDetector

__all__ = [
    "FVG",
    "IFVG",
    "Displacement",
    "DisplacementCandidate",
    "DisplacementConfig",
    "DisplacementDetector",
    "DisplacementState",
    "FVGConfig",
    "FVGDetector",
    "FVGDirection",
    "FVGState",
    "FVGStrength",
    "IFVGConfig",
    "IFVGDetector",
    "IFVGState",
    "IllegalDisplacementTransitionError",
    "IllegalFVGTransitionError",
    "IllegalIFVGTransitionError",
    "IllegalOBTransitionError",
    "OBFormationType",
    "OBState",
    "OrderBlock",
    "OrderBlockConfig",
    "OrderBlockDetector",
    "PDADetector",
    "PDAError",
    "PDAInputError",
]
