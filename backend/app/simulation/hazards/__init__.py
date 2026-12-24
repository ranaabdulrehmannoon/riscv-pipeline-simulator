"""Hazard detection unit and forwarding unit.

Both are pure functions of the values latched at the start of a cycle and
depend only on static instruction information, never on pipeline internals.
"""

from app.simulation.hazards.detection import (
    Dependency,
    DependencyKind,
    HazardAnalysis,
    HazardDetectionUnit,
    InFlight,
    Resolution,
    StallDecision,
    StallReason,
)
from app.simulation.hazards.forwarding import (
    ForwardingUnit,
    ForwardPath,
    OperandSource,
    ProducerValue,
)

__all__ = [
    "Dependency",
    "DependencyKind",
    "ForwardPath",
    "ForwardingUnit",
    "HazardAnalysis",
    "HazardDetectionUnit",
    "InFlight",
    "OperandSource",
    "ProducerValue",
    "Resolution",
    "StallDecision",
    "StallReason",
]
