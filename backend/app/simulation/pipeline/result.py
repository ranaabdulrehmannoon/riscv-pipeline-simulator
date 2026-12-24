"""Result of a pipelined run and summary statistics derived from its events."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.simulation.assembler.program import Program
from app.simulation.hazards.forwarding import ForwardPath
from app.simulation.isa.values import to_signed
from app.simulation.pipeline.config import PipelineConfig
from app.simulation.pipeline.events import (
    BranchResolvedEvent,
    FaultEvent,
    FlushEvent,
    ForwardEvent,
    RetireEvent,
    StallEvent,
)
from app.simulation.pipeline.snapshot import (
    CycleSnapshot,
    Fate,
    InstructionTimeline,
    PipelineStatus,
    StageVisit,
)
from app.simulation.prediction.predictors import PredictorSnapshot
from app.simulation.stages import PIPELINE_DEPTH, Stage


@dataclass(frozen=True, slots=True)
class PipelineStats:
    """Counts folded from the recorded events (no stored constants).

    The full metric set of SIMULATION_RULES section 9 is produced by the
    metrics phase; these counts cover what this pipeline phase can observe.
    """

    total_cycles: int
    retired: int
    stall_cycles: int  # S_D: stalls of instructions that were not squashed (R-D8)
    load_use_stall_cycles: int  # S_L: the part of S_D whose responsible producer is a load
    wrong_path_stall_cycles: int  # stalls of squashed instructions, absorbed by the flush
    forwards_ex_mem: int
    forwards_mem_wb: int
    forwards_ex_mem_to_id: int
    branches: int
    taken_branches: int
    correct_predictions: int
    incorrect_predictions: int
    flushes: int  # redirects; equals incorrect predictions except when target == PC + 4
    flushed_stage_slots: int
    control_stall_cycles: int  # flushed slots whose redirect target is inside the program
    squashed_instructions: int

    @property
    def cpi(self) -> float | None:
        return self.total_cycles / self.retired if self.retired else None

    @property
    def ipc(self) -> float | None:
        return self.retired / self.total_cycles if self.total_cycles else None

    @property
    def steady_state_cpi(self) -> float | None:
        """``(C - 4) / N``: CPI without the pipeline fill latency (SIMULATION_RULES 9)."""
        if not self.retired:
            return None
        return (self.total_cycles - self.fill_cycles) / self.retired

    @property
    def bubble_count(self) -> int:
        """Bubbles injected: data-stall bubbles plus flushed stage slots (S_D + R_B)."""
        return self.stall_cycles + self.flushed_stage_slots

    @property
    def prediction_accuracy(self) -> float | None:
        return self.correct_predictions / self.branches if self.branches else None

    @property
    def branch_recovery_cycles(self) -> int:
        """Pipeline stages flushed over all redirects (SIMULATION_RULES R_B)."""
        return self.flushed_stage_slots

    @property
    def fill_cycles(self) -> int:
        return PIPELINE_DEPTH - 1


def compute_stats(
    snapshots: tuple[CycleSnapshot, ...],
    timeline: tuple[InstructionTimeline, ...],
    total_cycles: int,
    end_pc: int,
) -> PipelineStats:
    events = [event for snapshot in snapshots for event in snapshot.events]
    squashed = {t.seq for t in timeline if t.fate is Fate.SQUASHED}
    all_stalls = [e for e in events if isinstance(e, StallEvent)]
    # A wrong-path instruction can stall (forwarding off, MEM resolution) one cycle before
    # its branch redirects. That bubble is then flushed with the other wrong-path slots and
    # costs no extra cycle, so it is excluded from S_D (SIMULATION_RULES R-D8).
    stalls = [e for e in all_stalls if e.consumer_seq not in squashed]
    # Likewise, a wrong-path instruction in EX (MEM resolution) still uses the forwarding
    # unit; the event is kept for the visualisation, but only correct-path forwards count.
    forwards = [e for e in events if isinstance(e, ForwardEvent) and e.consumer_seq not in squashed]
    branches = [e for e in events if isinstance(e, BranchResolvedEvent)]
    flushes = [e for e in events if isinstance(e, FlushEvent)]
    return PipelineStats(
        total_cycles=total_cycles,
        retired=sum(isinstance(e, RetireEvent) for e in events),
        stall_cycles=len(stalls),
        load_use_stall_cycles=sum(s.producer_is_load for s in stalls),
        wrong_path_stall_cycles=len(all_stalls) - len(stalls),
        forwards_ex_mem=sum(f.path is ForwardPath.EX_MEM_TO_EX for f in forwards),
        forwards_mem_wb=sum(f.path is ForwardPath.MEM_WB_TO_EX for f in forwards),
        forwards_ex_mem_to_id=sum(f.path is ForwardPath.EX_MEM_TO_ID for f in forwards),
        branches=len(branches),
        taken_branches=sum(b.actual_taken for b in branches),
        correct_predictions=sum(b.correct for b in branches),
        incorrect_predictions=sum(not b.correct for b in branches),
        flushes=len(flushes),
        flushed_stage_slots=sum(len(f.flushed_stages) for f in flushes),
        # A redirect to the end of the program costs nothing: the correct path
        # would not have fetched anything either (SIMULATION_RULES section 9).
        control_stall_cycles=sum(len(f.flushed_stages) for f in flushes if f.redirect_pc < end_pc),
        squashed_instructions=sum(t.fate is Fate.SQUASHED for t in timeline),
    )


class StatsAccumulator:
    """Incremental form of :func:`compute_stats`, folded one cycle at a time.

    The processor feeds every recorded snapshot, so the live statistics cost
    O(1) per cycle instead of a pass over the whole history. It must always
    equal ``compute_stats`` over the same snapshots (checked by the test suite).

    R-D8 needs to know which stalled instructions are later squashed. A squash
    always comes from a flush event that names the squashed instructions, and a
    squashed instruction never stalls again, so the stalls already counted for
    those instructions move from S_D to the wrong-path count when the flush is seen.
    Forwards into squashed instructions are removed from the per-path counts the
    same way.
    """

    def __init__(self) -> None:
        self._stalls_by_consumer: dict[int, tuple[int, int]] = {}  # seq -> (stalls, load stalls)
        self._forwards_by_consumer: dict[int, list[ForwardPath]] = {}
        self.retired = 0
        self.stall_cycles = 0
        self.load_use_stall_cycles = 0
        self.wrong_path_stall_cycles = 0
        self.forwards = dict.fromkeys(ForwardPath, 0)
        self.branches = 0
        self.taken_branches = 0
        self.correct_predictions = 0
        self.flushes = 0
        self.flushed_stage_slots = 0
        self.control_stall_cycles = 0
        self.squashed_instructions = 0

    def add(self, snapshot: CycleSnapshot, end_pc: int) -> None:
        flushes: list[FlushEvent] = []
        for event in snapshot.events:
            if isinstance(event, RetireEvent):
                self.retired += 1
            elif isinstance(event, StallEvent):
                stalls, loads = self._stalls_by_consumer.get(event.consumer_seq, (0, 0))
                self._stalls_by_consumer[event.consumer_seq] = (
                    stalls + 1,
                    loads + event.producer_is_load,
                )
                self.stall_cycles += 1
                self.load_use_stall_cycles += event.producer_is_load
            elif isinstance(event, ForwardEvent):
                self.forwards[event.path] += 1
                self._forwards_by_consumer.setdefault(event.consumer_seq, []).append(event.path)
            elif isinstance(event, BranchResolvedEvent):
                self.branches += 1
                self.taken_branches += event.actual_taken
                self.correct_predictions += event.correct
            elif isinstance(event, FlushEvent):
                flushes.append(event)
        # Flushes last: a stall recorded in the same cycle as its instruction's squash
        # is still a wrong-path stall.
        for flush in flushes:
            self.flushes += 1
            self.flushed_stage_slots += len(flush.flushed_stages)
            if flush.redirect_pc < end_pc:
                self.control_stall_cycles += len(flush.flushed_stages)
            self.squashed_instructions += len(flush.squashed_seqs)
            for seq in flush.squashed_seqs:
                stalls, loads = self._stalls_by_consumer.pop(seq, (0, 0))
                self.stall_cycles -= stalls
                self.load_use_stall_cycles -= loads
                self.wrong_path_stall_cycles += stalls
                for path in self._forwards_by_consumer.pop(seq, ()):
                    self.forwards[path] -= 1

    def stats(self, total_cycles: int) -> PipelineStats:
        return PipelineStats(
            total_cycles=total_cycles,
            retired=self.retired,
            stall_cycles=self.stall_cycles,
            load_use_stall_cycles=self.load_use_stall_cycles,
            wrong_path_stall_cycles=self.wrong_path_stall_cycles,
            forwards_ex_mem=self.forwards[ForwardPath.EX_MEM_TO_EX],
            forwards_mem_wb=self.forwards[ForwardPath.MEM_WB_TO_EX],
            forwards_ex_mem_to_id=self.forwards[ForwardPath.EX_MEM_TO_ID],
            branches=self.branches,
            taken_branches=self.taken_branches,
            correct_predictions=self.correct_predictions,
            incorrect_predictions=self.branches - self.correct_predictions,
            flushes=self.flushes,
            flushed_stage_slots=self.flushed_stage_slots,
            control_stall_cycles=self.control_stall_cycles,
            squashed_instructions=self.squashed_instructions,
        )


@dataclass(frozen=True, slots=True)
class GhostInstruction:
    """A wrong-path instruction that was fetched speculatively and squashed.

    Its stage history is preserved so the frontend can draw it faded.
    """

    seq: int
    instruction_id: int
    text: str
    pc: int
    squashed_by_seq: int  # the mispredicted branch responsible
    squashed_by_pc: int
    squashed_by_text: str
    fetch_cycle: int
    squash_cycle: int
    squashed_in_stage: Stage
    visits: tuple[StageVisit, ...]
    status: str = "squashed"


@dataclass(frozen=True, slots=True)
class PipelineResult:
    program: Program
    config: PipelineConfig
    status: PipelineStatus
    total_cycles: int
    snapshots: tuple[CycleSnapshot, ...]  # index = cycle number; 0 is the reset state
    timeline: tuple[InstructionTimeline, ...]
    ghosts: tuple[GhostInstruction, ...]  # squashed wrong-path instructions
    branches: tuple[BranchResolvedEvent, ...]  # full history of every resolved branch
    registers: tuple[int, ...]
    memory: Mapping[int, int]
    fault: FaultEvent | None
    predictor: PredictorSnapshot  # final predictor table
    stats: PipelineStats

    def snapshot(self, cycle: int) -> CycleSnapshot:
        if not 0 <= cycle <= self.total_cycles:
            raise IndexError(f"Cycle {cycle} is outside 0..{self.total_cycles}.")
        return self.snapshots[cycle]

    def register(self, number: int) -> int:
        return self.registers[number]

    def signed_register(self, number: int) -> int:
        return to_signed(self.registers[number])

    def timeline_for(self, seq: int) -> InstructionTimeline:
        return self.timeline[seq]
