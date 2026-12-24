"""Read-only navigation over a run's immutable snapshots.

Rewinding is an index lookup: snapshots are never reconstructed or reversed.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Sequence

from app.simulation.pipeline.events import RetireEvent
from app.simulation.pipeline.snapshot import CycleSnapshot


class SimulationHistory:
    def __init__(self, snapshots: Sequence[CycleSnapshot]) -> None:
        if not snapshots or snapshots[0].cycle != 0:
            raise ValueError("History must start with the reset snapshot (cycle 0).")
        for index, snapshot in enumerate(snapshots):
            if snapshot.cycle != index:
                raise ValueError(f"Snapshot at index {index} is for cycle {snapshot.cycle}.")
        self._snapshots = tuple(snapshots)
        self._retire_cycles = tuple(
            s.cycle for s in self._snapshots if any(isinstance(e, RetireEvent) for e in s.events)
        )

    @property
    def last_cycle(self) -> int:
        return len(self._snapshots) - 1

    @property
    def retire_cycles(self) -> tuple[int, ...]:
        """Cycles in which at least one instruction retired (for step-one-instruction)."""
        return self._retire_cycles

    def __len__(self) -> int:
        return len(self._snapshots)

    def at(self, cycle: int) -> CycleSnapshot:
        if not 0 <= cycle <= self.last_cycle:
            raise IndexError(f"Cycle {cycle} is outside 0..{self.last_cycle}.")
        return self._snapshots[cycle]

    def clamp(self, cycle: int) -> int:
        return max(0, min(cycle, self.last_cycle))

    def next_retire_cycle(self, after: int) -> int | None:
        """First cycle > ``after`` in which an instruction retires."""
        index = bisect_right(self._retire_cycles, after)
        return self._retire_cycles[index] if index < len(self._retire_cycles) else None

    def previous_retire_cycle(self, before: int) -> int | None:
        """Last cycle < ``before`` in which an instruction retires."""
        index = bisect_left(self._retire_cycles, before)
        return self._retire_cycles[index - 1] if index > 0 else None
