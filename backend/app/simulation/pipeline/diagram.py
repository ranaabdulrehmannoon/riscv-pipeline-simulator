"""Text renderings of a pipelined run, for debugging, tests and documentation."""

from __future__ import annotations

from dataclasses import dataclass

from app.simulation.isa.values import format_hex
from app.simulation.pipeline.result import PipelineResult
from app.simulation.pipeline.snapshot import CycleSnapshot, SlotKind, SlotStatus

_STATUS_SUFFIX = {SlotStatus.NORMAL: "", SlotStatus.STALLED: "*", SlotStatus.SQUASHED: "x"}


@dataclass(frozen=True, slots=True)
class DiagramRow:
    seq: int
    text: str
    cells: tuple[str, ...]  # one cell per cycle 1..C; "" when not in the pipeline

    def compact(self) -> str:
        """Cells joined by spaces with '.' for cycles outside the pipeline."""
        return " ".join(cell or "." for cell in self.cells)


def pipeline_diagram(result: PipelineResult) -> tuple[DiagramRow, ...]:
    """Instruction x cycle grid. ``ID*`` = stalled, ``IFx`` = squashed that cycle."""
    rows: list[DiagramRow] = []
    for entry in result.timeline:
        cells = [""] * result.total_cycles
        for visit in entry.visits:
            cells[visit.cycle - 1] = visit.stage.value + _STATUS_SUFFIX[visit.status]
        rows.append(DiagramRow(entry.seq, entry.instruction.text, tuple(cells)))
    return tuple(rows)


def format_pipeline_diagram(result: PipelineResult) -> str:
    rows = pipeline_diagram(result)
    width = max((len(r.text) for r in rows), default=0) + 6
    header = " " * width + "".join(f"{c:<5}" for c in range(1, result.total_cycles + 1))
    lines = [header.rstrip()]
    for row in rows:
        name = f"#{row.seq:<3} {row.text}"
        lines.append((f"{name:<{width}}" + "".join(f"{cell:<5}" for cell in row.cells)).rstrip())
    return "\n".join(lines)


def format_cycle(snapshot: CycleSnapshot) -> str:
    """One cycle: stage occupancy followed by every event message."""
    parts: list[str] = []
    for view in snapshot.stages:
        if view.kind is SlotKind.INSTRUCTION:
            suffix = _STATUS_SUFFIX[view.status] if view.status is not None else ""
            parts.append(f"{view.stage.value}: {view.text} #{view.seq}{suffix}")
        elif view.kind is SlotKind.BUBBLE and view.bubble_reason is not None:
            parts.append(f"{view.stage.value}: bubble ({view.bubble_reason.value})")
        else:
            parts.append(f"{view.stage.value}: -")
    lines = [
        f"cycle {snapshot.cycle} [{snapshot.status.value}] "
        f"fetch PC {format_hex(snapshot.fetch_pc)}",
        "  " + " | ".join(parts),
    ]
    lines.extend(f"  - {event.message}" for event in snapshot.events)
    return "\n".join(lines)
