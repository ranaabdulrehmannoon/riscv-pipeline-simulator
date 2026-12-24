"""Five-stage in-order pipeline engine."""

from app.simulation.pipeline.config import DEFAULT_MAX_CYCLES, MAX_MAX_CYCLES, PipelineConfig
from app.simulation.pipeline.diagram import (
    DiagramRow,
    format_cycle,
    format_pipeline_diagram,
    pipeline_diagram,
)
from app.simulation.pipeline.latches import (
    Bubble,
    BubbleReason,
    ExMemLatch,
    IdExLatch,
    IfIdLatch,
    MemWbLatch,
    PipelineLatches,
)
from app.simulation.pipeline.processor import PipelineProcessor, run_pipeline
from app.simulation.pipeline.result import PipelineResult, PipelineStats
from app.simulation.pipeline.snapshot import (
    CycleSnapshot,
    Fate,
    InstructionTimeline,
    PipelineStatus,
    SlotKind,
    SlotStatus,
    StageView,
    StageVisit,
)

__all__ = [
    "DEFAULT_MAX_CYCLES",
    "MAX_MAX_CYCLES",
    "Bubble",
    "BubbleReason",
    "CycleSnapshot",
    "DiagramRow",
    "ExMemLatch",
    "Fate",
    "IdExLatch",
    "IfIdLatch",
    "InstructionTimeline",
    "MemWbLatch",
    "PipelineConfig",
    "PipelineLatches",
    "PipelineProcessor",
    "PipelineResult",
    "PipelineStats",
    "PipelineStatus",
    "SlotKind",
    "SlotStatus",
    "StageView",
    "StageVisit",
    "format_cycle",
    "format_pipeline_diagram",
    "pipeline_diagram",
    "run_pipeline",
]
