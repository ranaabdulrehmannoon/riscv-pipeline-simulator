"""Five-stage, in-order, single-issue pipeline engine (PIPELINE_DESIGN).

Each call to :meth:`PipelineProcessor.step` simulates exactly one clock cycle:

1. Every stage reads only the pipeline registers latched at the *start* of the
   cycle (``old``) and computes its contribution to the *next* set of latches.
2. Stages are evaluated WB -> MEM -> EX -> ID -> IF. This order only matters
   for the split-cycle register file (WB writes before ID reads); no stage can
   observe another stage's *next* latch, so no instruction can move through
   more than one stage per cycle.
3. Flush, stall or normal advance is applied, the predictor is trained on a
   branch resolved this cycle, and all latches plus the PC are replaced at
   once. An immutable :class:`CycleSnapshot` is recorded.

Branches (PIPELINE_DESIGN section 5): IF predecodes each fetched branch,
computes its target and asks the predictor for a direction, then continues
fetching along the predicted path. The branch resolves in the configured
stage (ID, EX or MEM); if the predicted next PC was wrong, every younger
instruction (all of them are in earlier stages) is squashed and fetch
restarts at the correct address in the next cycle.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from app.simulation.assembler.program import Instruction, Program
from app.simulation.errors import InterpreterStateError, InvalidCycleError
from app.simulation.hazards.detection import HazardAnalysis, HazardDetectionUnit, InFlight
from app.simulation.hazards.forwarding import ForwardingUnit, OperandSource, ProducerValue
from app.simulation.isa.opcodes import INSTRUCTION_BYTES
from app.simulation.isa.semantics import effective_address, evaluate_branch, execute_alu
from app.simulation.isa.values import to_u32
from app.simulation.pipeline import describe
from app.simulation.pipeline.config import PipelineConfig
from app.simulation.pipeline.events import (
    BUBBLE_ON_STALL,
    HELD_ON_STALL,
    BranchPredictedEvent,
    BranchResolvedEvent,
    FaultEvent,
    FetchEvent,
    FlushEvent,
    ForwardEvent,
    HaltEvent,
    HazardEvent,
    MemoryReadEvent,
    MemoryWriteEvent,
    PipelineEvent,
    RegisterWriteEvent,
    RetireEvent,
    StallEvent,
)
from app.simulation.pipeline.latches import (
    Bubble,
    BubbleReason,
    ExMemLatch,
    ExMemSlot,
    IdExLatch,
    IdExSlot,
    IfIdLatch,
    IfIdSlot,
    MemWbLatch,
    MemWbSlot,
    PipelineLatches,
)
from app.simulation.pipeline.result import (
    GhostInstruction,
    PipelineResult,
    PipelineStats,
    StatsAccumulator,
)
from app.simulation.pipeline.snapshot import (
    CycleSnapshot,
    Fate,
    InstructionTimeline,
    PipelineStatus,
    SlotKind,
    SlotStatus,
    StageView,
    StageVisit,
    empty_stages,
)
from app.simulation.prediction.predictors import PredictorState, create_predictor
from app.simulation.stages import STAGES, Stage
from app.simulation.state.memory import DataMemory, InstructionMemory, MemoryAccessError
from app.simulation.state.registers import RegisterFile


@dataclass(slots=True)
class _Record:
    """Mutable bookkeeping for one dynamic instruction (engine-internal)."""

    seq: int
    instruction: Instruction
    fetch_cycle: int
    pending_at_fetch: frozenset[int]  # older branches unresolved when this was fetched
    predicted_taken: bool | None = None
    predicted_next_pc: int = 0
    state_at_prediction: PredictorState | None = None
    fate: Fate = Fate.IN_FLIGHT
    end_cycle: int | None = None
    squashed_by: int | None = None
    squashed_in: Stage | None = None
    visits: list[StageVisit] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class _Resolution:
    """A branch outcome computed this cycle in the resolution stage."""

    seq: int
    instruction: Instruction
    stage: Stage
    actual_taken: bool
    actual_next_pc: int
    lhs: int
    rhs: int


class PipelineProcessor:
    def __init__(self, program: Program, config: PipelineConfig | None = None) -> None:
        self._program = program
        self._config = config if config is not None else PipelineConfig()
        self._resolution_stage = self._config.branch_resolution_stage
        self._instruction_memory = InstructionMemory(program)
        self._registers = RegisterFile(self._config.initial_registers)
        self._memory = DataMemory(self._config.data_memory_size, self._config.initial_memory)
        self._hazard_unit = HazardDetectionUnit(self._config.forwarding, self._resolution_stage)
        self._forwarding_unit = ForwardingUnit(self._config.forwarding)
        self._predictor = create_predictor(
            self._config.predictor,
            self._config.predictor_initial_state,
            self._config.predictor_index_bits,
        )

        self._cycle = 0
        self._pc = 0
        self._latches = PipelineLatches()
        self._held_fetch: IfIdLatch | None = None  # instruction frozen in IF by a stall
        self._next_seq = 0
        self._records: dict[int, _Record] = {}
        self._unresolved_branches: list[int] = []  # fetched, not yet resolved or squashed
        self._resolved: dict[int, int] = {}  # branch seq -> cycle it resolved
        self._memory_image: Mapping[int, int] = self._memory.snapshot()
        self._fault: FaultEvent | None = None
        self._status = PipelineStatus.READY
        self._snapshots: list[CycleSnapshot] = [
            CycleSnapshot(
                cycle=0,
                fetch_pc=0,
                next_pc=0,
                stages=empty_stages(),
                latches=self._latches,
                registers=self._registers.snapshot(),
                memory=self._memory_image,
                events=(),
                status=self._status,
                predictor=self._predictor.snapshot(),
            )
        ]
        self._stats = StatsAccumulator()

    # ------------------------------------------------------------------ queries

    @property
    def stats(self) -> PipelineStats:
        """Statistics up to the current cycle, maintained incrementally (O(1) to read)."""
        return self._stats.stats(self._cycle)

    @property
    def status(self) -> PipelineStatus:
        return self._status

    @property
    def cycle(self) -> int:
        return self._cycle

    @property
    def snapshots(self) -> tuple[CycleSnapshot, ...]:
        return tuple(self._snapshots)

    # ---------------------------------------------------------------- execution

    def run(self) -> PipelineResult:
        while not self._status.is_terminal:
            self.step()
        return self.result()

    def step(self) -> CycleSnapshot:
        """Simulate one clock cycle and return its snapshot."""
        if self._status.is_terminal:
            raise InterpreterStateError(
                f"Cannot step: the simulation has already finished ({self._status.value})."
            )
        self._cycle += 1
        cycle = self._cycle
        old = self._latches
        fetch_pc = self._pc

        wb_events: list[PipelineEvent] = []
        mem_events: list[PipelineEvent] = []
        ex_events: list[PipelineEvent] = []
        id_events: list[PipelineEvent] = []
        if_events: list[PipelineEvent] = []
        control_events: list[PipelineEvent] = []

        # IF occupant: the instruction held by a stall, or a new fetch along the
        # predicted path (the predictor is read before any update this cycle).
        fetched = self._fetch(cycle, if_events)
        views: dict[Stage, StageView] = {
            Stage.IF: self._view(Stage.IF, fetched),
            Stage.ID: self._view(Stage.ID, old.if_id),
            Stage.EX: self._view(Stage.EX, old.id_ex),
            Stage.MEM: self._view(Stage.MEM, old.ex_mem),
            Stage.WB: self._view(Stage.WB, old.mem_wb),
        }

        # WB (first half of the cycle: the register write is visible to ID below).
        if isinstance(old.mem_wb, MemWbLatch):
            self._write_back(old.mem_wb, cycle, wb_events)

        # MEM.
        new_mem_wb, fault = self._memory_access(old.ex_mem, cycle, mem_events)
        if fault is not None:
            completed = (*wb_events, *mem_events, *if_events)
            return self._finish_faulted(cycle, fetch_pc, views, fault, completed)
        resolution: _Resolution | None = None
        if (
            self._resolution_stage is Stage.MEM
            and isinstance(old.ex_mem, ExMemLatch)
            and old.ex_mem.instruction.is_branch
        ):
            resolution = self._resolve_latched(old.ex_mem, Stage.MEM)

        # EX.
        new_ex_mem: ExMemSlot
        if isinstance(old.id_ex, IdExLatch):
            new_ex_mem = self._execute(old.id_ex, old.ex_mem, old.mem_wb, cycle, ex_events)
            if self._resolution_stage is Stage.EX and new_ex_mem.instruction.is_branch:
                resolution = self._resolve_latched(new_ex_mem, Stage.EX)
        else:
            new_ex_mem = old.id_ex

        # ID.
        new_id_ex: IdExSlot
        analysis: HazardAnalysis | None = None
        if isinstance(old.if_id, IfIdLatch):
            analysis = self._hazard_unit.analyze(
                InFlight(old.if_id.seq, old.if_id.instruction),
                self._in_flight(old.id_ex),
                self._in_flight(old.ex_mem),
            )
            if analysis.stall is not None:
                new_id_ex = Bubble(BubbleReason.STALL, old.if_id.seq)
            elif self._hazard_unit.needs_operands_in_id(old.if_id.instruction):
                new_id_ex = self._resolve_in_id(old.if_id, old.ex_mem, cycle, id_events)
                resolution = self._resolve_latched(new_id_ex, Stage.ID)
            else:
                new_id_ex = self._decode(old.if_id)
        else:
            new_id_ex = old.if_id

        # Control: flush > stall > normal advance (SIMULATION_RULES R-C6).
        new_if_id: IfIdSlot
        held_fetch: IfIdLatch | None = None
        redirect = resolution is not None and (
            self._records[resolution.seq].predicted_next_pc != resolution.actual_next_pc
        )
        squashed: tuple[int, ...] = ()
        if resolution is not None and redirect:
            squashed = self._squash_younger(cycle, resolution, fetched, old, views)
            bubble = Bubble(BubbleReason.FLUSH, resolution.seq)
            new_if_id = bubble
            if self._resolution_stage in (Stage.EX, Stage.MEM):
                new_id_ex = bubble
            if self._resolution_stage is Stage.MEM:
                new_ex_mem = bubble
            next_pc = resolution.actual_next_pc
        elif analysis is not None and analysis.stall is not None:
            if not isinstance(old.if_id, IfIdLatch):  # pragma: no cover - analysis implies it
                raise AssertionError("stall without an instruction in ID")
            self._record_hazards(cycle, analysis, id_events)
            self._record_stall(cycle, analysis, old.if_id, fetched, views, id_events)
            new_if_id = old.if_id
            held_fetch = fetched
            next_pc = self._pc
        else:
            if analysis is not None:
                self._record_hazards(cycle, analysis, id_events)
            new_if_id = fetched
            next_pc = fetched.predicted_next_pc if fetched is not None else self._pc

        if resolution is not None:
            control_events.extend(self._finish_resolution(cycle, resolution, redirect, squashed))

        # Latch everything simultaneously.
        self._latches = PipelineLatches(new_if_id, new_id_ex, new_ex_mem, new_mem_wb)
        self._held_fetch = held_fetch
        self._pc = next_pc
        if any(isinstance(e, MemoryWriteEvent) for e in mem_events):
            self._memory_image = self._memory.snapshot()

        self._status = self._status_after_cycle()
        if self._status is PipelineStatus.HALTED:
            control_events.append(HaltEvent(cycle, cycle, describe.halt(cycle)))

        events = (*wb_events, *mem_events, *ex_events, *id_events, *if_events, *control_events)
        return self._record_snapshot(cycle, fetch_pc, views, events)

    def snapshot_at(self, cycle: int) -> CycleSnapshot:
        if not 0 <= cycle <= self._cycle:
            raise InvalidCycleError(f"Cycle {cycle} is outside the history 0..{self._cycle}.")
        return self._snapshots[cycle]

    def rewind(self, cycle: int) -> CycleSnapshot:
        """Restore the complete processor state at the end of ``cycle``.

        PC, pipeline registers, the instruction held in IF, registers, memory,
        predictor table, status and fault come from the immutable snapshot of
        that cycle; per-instruction bookkeeping is rolled back by cycle. Later
        snapshots are discarded. Because the engine is deterministic, stepping
        again reproduces exactly the same future.
        """
        snapshot = self.snapshot_at(cycle)
        del self._snapshots[cycle + 1 :]
        self._cycle = cycle
        self._pc = snapshot.next_pc
        self._latches = snapshot.latches
        self._held_fetch = snapshot.held_fetch
        self._registers.restore(snapshot.registers)
        self._memory.restore(snapshot.memory)
        self._memory_image = snapshot.memory
        self._predictor.restore(snapshot.predictor)
        self._status = snapshot.status
        self._fault = next((e for e in snapshot.events if isinstance(e, FaultEvent)), None)
        self._records = {
            seq: record for seq, record in self._records.items() if record.fetch_cycle <= cycle
        }
        for record in self._records.values():
            record.visits = [v for v in record.visits if v.cycle <= cycle]
            if record.end_cycle is not None and record.end_cycle > cycle:
                record.fate = Fate.IN_FLIGHT
                record.end_cycle = None
                record.squashed_by = None
                record.squashed_in = None
        self._next_seq = len(self._records)
        self._resolved = {b: c for b, c in self._resolved.items() if c <= cycle}
        self._unresolved_branches = [
            seq
            for seq, record in sorted(self._records.items())
            if record.instruction.is_branch
            and record.fate is not Fate.SQUASHED
            and seq not in self._resolved
        ]
        self._stats = StatsAccumulator()
        for kept in self._snapshots:
            self._stats.add(kept, self._program.end_pc)
        return snapshot

    @staticmethod
    def _timeline_entry(r: _Record) -> InstructionTimeline:
        return InstructionTimeline(
            seq=r.seq,
            instruction=r.instruction,
            fetch_cycle=r.fetch_cycle,
            fate=r.fate,
            end_cycle=r.end_cycle,
            visits=tuple(r.visits),
            squashed_by=r.squashed_by,
        )

    def timeline_window(
        self, first: int, last: int
    ) -> tuple[
        tuple[InstructionTimeline, ...],
        tuple[GhostInstruction, ...],
        tuple[BranchResolvedEvent, ...],
    ]:
        """Timeline entries, ghosts and resolved branches of the cycles ``first..last``.

        Equal to filtering :meth:`result` by window, without building the whole
        result: only the instructions occupying a stage in the window are
        converted, and only the snapshots inside the window are scanned.
        """
        # Visits are contiguous, one per cycle from the fetch cycle on (checked by the
        # lifecycle invariants), so overlap needs only the first and the last visit.
        selected = sorted(
            (
                r
                for r in self._records.values()
                if r.visits and r.fetch_cycle <= last and r.visits[-1].cycle >= first
            ),
            key=lambda record: record.seq,
        )
        branches = tuple(
            event
            for snapshot in self._snapshots[max(first, 0) : last + 1]
            for event in snapshot.events
            if isinstance(event, BranchResolvedEvent)
        )
        return (
            tuple(self._timeline_entry(r) for r in selected),
            tuple(self._ghost(r) for r in selected if r.fate is Fate.SQUASHED),
            branches,
        )

    def result(self) -> PipelineResult:
        ordered = sorted(self._records.values(), key=lambda record: record.seq)
        timeline = tuple(self._timeline_entry(r) for r in ordered)
        ghosts = tuple(self._ghost(r) for r in ordered if r.fate is Fate.SQUASHED)
        snapshots = tuple(self._snapshots)
        branches = tuple(
            event
            for snapshot in snapshots
            for event in snapshot.events
            if isinstance(event, BranchResolvedEvent)
        )
        return PipelineResult(
            program=self._program,
            config=self._config,
            status=self._status,
            total_cycles=self._cycle,
            snapshots=snapshots,
            timeline=timeline,
            ghosts=ghosts,
            branches=branches,
            registers=self._registers.snapshot(),
            memory=self._memory.snapshot(),
            fault=self._fault,
            predictor=self._predictor.snapshot(),
            stats=self.stats,
        )

    # ------------------------------------------------------------------- stages

    def _fetch(self, cycle: int, events: list[PipelineEvent]) -> IfIdLatch | None:
        if self._held_fetch is not None:
            return self._held_fetch
        if self._pc >= self._instruction_memory.end_pc:
            return None
        pc = self._pc
        instruction = self._instruction_memory.fetch(pc)
        seq = self._next_seq
        self._next_seq += 1
        record = _Record(seq, instruction, cycle, frozenset(self._unresolved_branches))
        self._records[seq] = record
        events.append(FetchEvent(cycle, seq, pc, instruction.id, describe.fetch(instruction)))

        if not instruction.is_branch:
            record.predicted_next_pc = pc + INSTRUCTION_BYTES
            return IfIdLatch(seq, instruction, pc, record.predicted_next_pc)

        if instruction.target_pc is None:  # pragma: no cover - assembler guarantees it
            raise AssertionError("branch without a resolved target")
        prediction = self._predictor.predict(pc)
        predicted_next = instruction.target_pc if prediction.taken else pc + INSTRUCTION_BYTES
        record.predicted_taken = prediction.taken
        record.predicted_next_pc = predicted_next
        record.state_at_prediction = prediction.state
        self._unresolved_branches.append(seq)
        events.append(
            BranchPredictedEvent(
                cycle=cycle,
                seq=seq,
                pc=pc,
                predictor=self._predictor.kind,
                state=prediction.state,
                seen=prediction.seen,
                predicted_taken=prediction.taken,
                target_pc=instruction.target_pc,
                predicted_next_pc=predicted_next,
                message=describe.branch_predicted(
                    instruction,
                    self._predictor.kind,
                    prediction.state,
                    prediction.seen,
                    prediction.taken,
                    predicted_next,
                    self._program,
                ),
            )
        )
        return IfIdLatch(seq, instruction, pc, predicted_next, prediction.taken)

    def _write_back(self, latch: MemWbLatch, cycle: int, events: list[PipelineEvent]) -> None:
        instruction = latch.instruction
        if instruction.spec.writes_rd and instruction.rd is not None:
            write = self._registers.write(instruction.rd, latch.value)
            events.append(
                RegisterWriteEvent(
                    cycle,
                    latch.seq,
                    write.register,
                    write.old,
                    write.attempted,
                    write.discarded,
                    describe.register_write(
                        instruction,
                        write.register,
                        write.old,
                        write.attempted,
                        write.discarded,
                    ),
                )
            )
        record = self._records[latch.seq]
        record.fate = Fate.RETIRED
        record.end_cycle = cycle
        events.append(RetireEvent(cycle, latch.seq, instruction.id, describe.retire(instruction)))

    def _memory_access(
        self, slot: ExMemSlot, cycle: int, events: list[PipelineEvent]
    ) -> tuple[MemWbSlot, FaultEvent | None]:
        if not isinstance(slot, ExMemLatch):
            return slot, None
        instruction = slot.instruction
        try:
            if instruction.is_load:
                value = self._memory.load_word(slot.alu_result)
                events.append(
                    MemoryReadEvent(
                        cycle,
                        slot.seq,
                        slot.alu_result,
                        value,
                        describe.memory_read(instruction, slot.alu_result, value),
                    )
                )
                return MemWbLatch(slot.seq, instruction, value), None
            if instruction.is_store:
                old = self._memory.store_word(slot.alu_result, slot.store_value)
                events.append(
                    MemoryWriteEvent(
                        cycle,
                        slot.seq,
                        slot.alu_result,
                        old,
                        slot.store_value,
                        describe.memory_write(instruction, slot.alu_result, old, slot.store_value),
                    )
                )
                return MemWbLatch(slot.seq, instruction, 0), None
        except MemoryAccessError as error:
            fault = FaultEvent(
                cycle,
                slot.seq,
                error.kind,
                error.address,
                describe.fault(instruction, str(error)),
            )
            return None, fault
        return MemWbLatch(slot.seq, instruction, slot.alu_result), None

    def _execute(
        self,
        latch: IdExLatch,
        ex_mem: ExMemSlot,
        mem_wb: MemWbSlot,
        cycle: int,
        events: list[PipelineEvent],
    ) -> ExMemLatch:
        instruction = latch.instruction
        spec = instruction.spec

        if spec.is_branch and latch.branch_taken is not None:
            # Already resolved in ID: EX has nothing left to compute.
            return ExMemLatch(
                latch.seq, instruction, 0, 0, latch.branch_taken, latch.branch_operands
            )

        ex_mem_producer = self._producer(ex_mem)
        mem_wb_producer = self._producer(mem_wb)

        def operand(register: int | None, latched: int, name: str) -> int:
            if register is None:
                return 0
            source = self._forwarding_unit.select(
                register, latched, ex_mem_producer, mem_wb_producer
            )
            self._record_forward(cycle, source, name, latch.seq, instruction, events)
            return source.value

        lhs = operand(instruction.rs1, latch.rs1_value, "rs1")
        rhs = operand(instruction.rs2 if spec.reads_rs2 else None, latch.rs2_value, "rs2")
        imm = instruction.imm if instruction.imm is not None else 0

        if spec.is_branch:
            taken = evaluate_branch(instruction.opcode, lhs, rhs)
            return ExMemLatch(latch.seq, instruction, 0, 0, taken, (lhs, rhs))
        if spec.is_load or spec.is_store:
            address = effective_address(lhs, imm)
            store_value = rhs if spec.is_store else 0
            return ExMemLatch(latch.seq, instruction, address, store_value, None)
        second = rhs if spec.reads_rs2 else to_u32(imm)
        result = execute_alu(instruction.opcode, lhs, second)
        return ExMemLatch(latch.seq, instruction, result, 0, None)

    def _decode(self, latch: IfIdLatch) -> IdExLatch:
        instruction = latch.instruction
        rs1 = self._registers.read(instruction.rs1) if instruction.rs1 is not None else 0
        rs2 = self._registers.read(instruction.rs2) if instruction.rs2 is not None else 0
        return IdExLatch(latch.seq, instruction, rs1, rs2)

    def _resolve_in_id(
        self,
        latch: IfIdLatch,
        ex_mem: ExMemSlot,
        cycle: int,
        events: list[PipelineEvent],
    ) -> IdExLatch:
        """Compare a branch's operands in ID (ID-resolution mode)."""
        decoded = self._decode(latch)
        instruction = latch.instruction
        producer = self._producer(ex_mem)
        values: list[int] = []
        for register, read, name in (
            (instruction.rs1, decoded.rs1_value, "rs1"),
            (instruction.rs2, decoded.rs2_value, "rs2"),
        ):
            if register is None:  # pragma: no cover - branches always have two sources
                raise AssertionError("branch without two source registers")
            source = self._forwarding_unit.select_for_id(register, read, producer)
            self._record_forward(cycle, source, name, latch.seq, instruction, events)
            values.append(source.value)
        lhs, rhs = values
        taken = evaluate_branch(instruction.opcode, lhs, rhs)
        return IdExLatch(
            latch.seq, instruction, decoded.rs1_value, decoded.rs2_value, taken, (lhs, rhs)
        )

    # ------------------------------------------------------------------ control

    def _resolve_latched(self, latch: ExMemLatch | IdExLatch, stage: Stage) -> _Resolution:
        instruction = latch.instruction
        if (
            latch.branch_taken is None
            or latch.branch_operands is None
            or (instruction.target_pc is None)
        ):  # pragma: no cover - guaranteed for branches by construction
            raise AssertionError("branch latch without an outcome")
        taken = latch.branch_taken
        actual_next = instruction.target_pc if taken else instruction.pc + INSTRUCTION_BYTES
        lhs, rhs = latch.branch_operands
        return _Resolution(latch.seq, instruction, stage, taken, actual_next, lhs, rhs)

    def _squash_younger(
        self,
        cycle: int,
        resolution: _Resolution,
        fetched: IfIdLatch | None,
        old: PipelineLatches,
        views: dict[Stage, StageView],
    ) -> tuple[int, ...]:
        """Mark every instruction in a stage before the resolution stage as squashed."""
        candidates: list[tuple[Stage, IfIdSlot | IdExSlot]] = [(Stage.IF, fetched)]
        if self._resolution_stage.position > Stage.ID.position:
            candidates.append((Stage.ID, old.if_id))
        if self._resolution_stage is Stage.MEM:
            candidates.append((Stage.EX, old.id_ex))
        squashed: list[int] = []
        for stage, slot in candidates:
            if not isinstance(slot, IfIdLatch | IdExLatch):
                continue
            record = self._records[slot.seq]
            record.fate = Fate.SQUASHED
            record.end_cycle = cycle
            record.squashed_by = resolution.seq
            record.squashed_in = stage
            if slot.seq in self._unresolved_branches:
                self._unresolved_branches.remove(slot.seq)
            squashed.append(slot.seq)
            views[stage] = StageView(
                stage,
                SlotKind.INSTRUCTION,
                slot.seq,
                slot.instruction,
                SlotStatus.SQUASHED,
                speculative=views[stage].speculative,
            )
        return tuple(sorted(squashed))

    def _finish_resolution(
        self, cycle: int, resolution: _Resolution, redirect: bool, squashed: tuple[int, ...]
    ) -> list[PipelineEvent]:
        """Train the predictor (end of cycle), clear speculation, and record the outcome."""
        record = self._records[resolution.seq]
        instruction = resolution.instruction
        update = self._predictor.update(instruction.pc, resolution.actual_taken)
        if resolution.seq in self._unresolved_branches:
            self._unresolved_branches.remove(resolution.seq)
        self._resolved[resolution.seq] = cycle

        predicted_taken = bool(record.predicted_taken)
        target = instruction.target_pc if instruction.target_pc is not None else 0
        recovery_cycle = cycle + 1 if redirect else None
        events: list[PipelineEvent] = []
        if redirect and recovery_cycle is not None:
            flushed_stages = tuple(s for s in STAGES if s.position < resolution.stage.position)
            victims = [self._records[seq].instruction for seq in squashed]
            events.append(
                FlushEvent(
                    cycle=cycle,
                    branch_seq=resolution.seq,
                    resolution_stage=resolution.stage,
                    squashed_seqs=squashed,
                    flushed_stages=flushed_stages,
                    redirect_pc=resolution.actual_next_pc,
                    recovery_cycle=recovery_cycle,
                    message=describe.flush(
                        instruction,
                        victims,
                        resolution.actual_next_pc,
                        recovery_cycle,
                        self._program,
                    ),
                )
            )
        events.insert(
            0,
            BranchResolvedEvent(
                cycle=cycle,
                seq=resolution.seq,
                pc=instruction.pc,
                stage=resolution.stage,
                predictor=self._predictor.kind,
                fetch_cycle=record.fetch_cycle,
                state_at_prediction=record.state_at_prediction,
                predicted_taken=predicted_taken,
                predicted_next_pc=record.predicted_next_pc,
                actual_taken=resolution.actual_taken,
                correct=predicted_taken == resolution.actual_taken,
                target_pc=target,
                actual_next_pc=resolution.actual_next_pc,
                redirected=redirect,
                recovery_pc=resolution.actual_next_pc if redirect else None,
                recovery_cycle=recovery_cycle,
                flushed_seqs=squashed,
                state_before_update=update.before,
                state_after_update=update.after,
                lhs=resolution.lhs,
                rhs=resolution.rhs,
                message=describe.branch_resolved(
                    instruction,
                    resolution.stage,
                    resolution.actual_taken,
                    predicted_taken,
                    resolution.lhs,
                    resolution.rhs,
                    redirect,
                    update.before,
                    update.after,
                ),
            ),
        )
        return events

    def _record_forward(
        self,
        cycle: int,
        source: OperandSource,
        operand: str,
        consumer_seq: int,
        consumer: Instruction,
        events: list[PipelineEvent],
    ) -> None:
        if not source.forwarded or source.producer_seq is None:
            return
        producer = self._records[source.producer_seq].instruction
        events.append(
            ForwardEvent(
                cycle,
                consumer_seq,
                source.producer_seq,
                source.register,
                operand,
                source.value,
                source.path,
                describe.forward(source, consumer, producer),
            )
        )

    def _record_hazards(
        self, cycle: int, analysis: HazardAnalysis, events: list[PipelineEvent]
    ) -> None:
        for dependency in analysis.dependencies:
            consumer = self._records[dependency.consumer_seq].instruction
            producer = self._records[dependency.producer_seq].instruction
            events.append(
                HazardEvent(
                    cycle,
                    dependency.kind,
                    dependency.consumer_seq,
                    dependency.producer_seq,
                    dependency.registers,
                    dependency.producer_stage,
                    dependency.resolution,
                    dependency.forward_path,
                    describe.hazard(dependency, consumer, producer),
                )
            )

    def _record_stall(
        self,
        cycle: int,
        analysis: HazardAnalysis,
        in_id: IfIdLatch,
        in_if: IfIdLatch | None,
        views: dict[Stage, StageView],
        events: list[PipelineEvent],
    ) -> None:
        decision = analysis.stall
        if decision is None:  # pragma: no cover - caller checks
            raise AssertionError("no stall decision")
        held = [in_id.seq] if in_if is None else [in_id.seq, in_if.seq]
        views[Stage.ID] = StageView(
            Stage.ID,
            SlotKind.INSTRUCTION,
            in_id.seq,
            in_id.instruction,
            SlotStatus.STALLED,
            speculative=views[Stage.ID].speculative,
        )
        if in_if is not None:
            views[Stage.IF] = StageView(
                Stage.IF,
                SlotKind.INSTRUCTION,
                in_if.seq,
                in_if.instruction,
                SlotStatus.STALLED,
                speculative=views[Stage.IF].speculative,
            )
        producer = self._records[decision.producer_seq].instruction
        events.append(
            StallEvent(
                cycle=cycle,
                consumer_seq=decision.consumer_seq,
                producer_seq=decision.producer_seq,
                registers=decision.registers,
                producer_stage=decision.producer_stage,
                producer_is_load=decision.producer_is_load,
                reason=decision.reason,
                remaining_cycles=decision.remaining_cycles,
                held_seqs=tuple(held),
                held_registers=HELD_ON_STALL,
                bubble_inserted_into=BUBBLE_ON_STALL,
                message=describe.stall(
                    decision,
                    in_id.instruction,
                    producer,
                ),
            )
        )

    # ------------------------------------------------------------------ helpers

    def _view(self, stage: Stage, slot: IfIdSlot | IdExSlot | ExMemSlot | MemWbSlot) -> StageView:
        if slot is None:
            return StageView(stage, SlotKind.EMPTY)
        if isinstance(slot, Bubble):
            return StageView(stage, SlotKind.BUBBLE, bubble_reason=slot.reason)
        record = self._records[slot.seq]
        return StageView(
            stage,
            SlotKind.INSTRUCTION,
            slot.seq,
            slot.instruction,
            SlotStatus.NORMAL,
            # Membership per pending branch: pending_at_fetch holds at most a few seqs,
            # while ``frozenset.issubset(dict)`` would copy every resolved branch into a set.
            speculative=any(seq not in self._resolved for seq in record.pending_at_fetch),
        )

    @staticmethod
    def _in_flight(slot: IdExSlot | ExMemSlot) -> InFlight | None:
        if isinstance(slot, IdExLatch | ExMemLatch):
            return InFlight(slot.seq, slot.instruction)
        return None

    @staticmethod
    def _producer(slot: ExMemSlot | MemWbSlot) -> ProducerValue | None:
        if isinstance(slot, ExMemLatch):
            # A load in EX/MEM has only its address; the data appears at the end of MEM.
            value = None if slot.instruction.is_load else slot.alu_result
            return ProducerValue(slot.seq, slot.instruction, value)
        if isinstance(slot, MemWbLatch):
            return ProducerValue(slot.seq, slot.instruction, slot.value)
        return None

    def _ghost(self, record: _Record) -> GhostInstruction:
        if record.squashed_by is None or record.squashed_in is None or record.end_cycle is None:
            raise AssertionError("squashed record without squash details")  # pragma: no cover
        branch = self._records[record.squashed_by].instruction
        return GhostInstruction(
            seq=record.seq,
            instruction_id=record.instruction.id,
            text=record.instruction.text,
            pc=record.instruction.pc,
            squashed_by_seq=record.squashed_by,
            squashed_by_pc=branch.pc,
            squashed_by_text=branch.text,
            fetch_cycle=record.fetch_cycle,
            squash_cycle=record.end_cycle,
            squashed_in_stage=record.squashed_in,
            visits=tuple(record.visits),
        )

    def _status_after_cycle(self) -> PipelineStatus:
        nothing_to_fetch = self._pc >= self._instruction_memory.end_pc
        if nothing_to_fetch and self._held_fetch is None and not self._latches.holds_instruction():
            return PipelineStatus.HALTED
        if self._cycle >= self._config.max_cycles:
            return PipelineStatus.LIMIT_EXCEEDED
        return PipelineStatus.DRAINING if nothing_to_fetch else PipelineStatus.RUNNING

    def _finish_faulted(
        self,
        cycle: int,
        fetch_pc: int,
        views: dict[Stage, StageView],
        fault: FaultEvent,
        events: tuple[PipelineEvent, ...],
    ) -> CycleSnapshot:
        """A precise fault: no latching happens, nothing younger takes effect."""
        self._fault = fault
        self._status = PipelineStatus.FAULTED
        return self._record_snapshot(cycle, fetch_pc, views, (*events, fault))

    def _record_snapshot(
        self,
        cycle: int,
        fetch_pc: int,
        views: dict[Stage, StageView],
        events: tuple[PipelineEvent, ...],
    ) -> CycleSnapshot:
        stages = tuple(views[stage] for stage in STAGES)
        for view in stages:
            if view.seq is not None and view.status is not None:
                self._records[view.seq].visits.append(StageVisit(cycle, view.stage, view.status))
        snapshot = CycleSnapshot(
            cycle=cycle,
            fetch_pc=fetch_pc,
            next_pc=self._pc,
            stages=stages,
            latches=self._latches,
            registers=self._registers.snapshot(),
            memory=self._memory_image,
            events=events,
            status=self._status,
            predictor=self._predictor.snapshot(),
            held_fetch=self._held_fetch,
        )
        self._snapshots.append(snapshot)
        self._stats.add(snapshot, self._program.end_pc)
        return snapshot


def run_pipeline(program: Program, config: PipelineConfig | None = None) -> PipelineResult:
    """Run ``program`` on the pipeline until it halts, faults or hits the cycle limit."""
    return PipelineProcessor(program, config).run()
