"""Sequential (non-pipelined) reference interpreter.

Defines the architectural result of every program. The pipelined engine is
verified against it (SIMULATION_RULES invariant I2).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Final

from app.simulation.assembler.parser import assemble
from app.simulation.assembler.program import Instruction, Program
from app.simulation.errors import ConfigurationError, InterpreterStateError
from app.simulation.isa.opcodes import INSTRUCTION_BYTES
from app.simulation.isa.semantics import effective_address, evaluate_branch, execute_alu
from app.simulation.isa.values import to_u32
from app.simulation.reference import explain
from app.simulation.reference.trace import (
    BranchOutcome,
    ExecutionResult,
    ExecutionStatus,
    Fault,
    MemoryRead,
    MemoryWrite,
    TraceEntry,
)
from app.simulation.state.memory import (
    DEFAULT_DATA_MEMORY_SIZE,
    DataMemory,
    InstructionMemory,
    MemoryAccessError,
)
from app.simulation.state.registers import RegisterFile, RegisterWrite

DEFAULT_MAX_STEPS: Final = 10_000
MAX_MAX_STEPS: Final = 100_000


@dataclass(frozen=True, slots=True)
class ReferenceConfig:
    """Initial state and limits for a reference run (SIMULATION_RULES section 1)."""

    data_memory_size: int = DEFAULT_DATA_MEMORY_SIZE
    max_steps: int = DEFAULT_MAX_STEPS
    initial_registers: Mapping[int, int] = field(default_factory=lambda: MappingProxyType({}))
    initial_memory: Mapping[int, int] = field(default_factory=lambda: MappingProxyType({}))

    def __post_init__(self) -> None:
        if not 1 <= self.max_steps <= MAX_MAX_STEPS:
            raise ConfigurationError(
                f"max_steps must be between 1 and {MAX_MAX_STEPS}; got {self.max_steps}."
            )


class ReferenceInterpreter:
    """Executes one instruction per :meth:`step`, recording a full trace."""

    def __init__(self, program: Program, config: ReferenceConfig | None = None) -> None:
        self._program = program
        self._config = config if config is not None else ReferenceConfig()
        self._instruction_memory = InstructionMemory(program)
        self._registers = RegisterFile(self._config.initial_registers)
        self._memory = DataMemory(self._config.data_memory_size, self._config.initial_memory)
        self._pc = 0
        self._status = ExecutionStatus.READY
        self._steps = 0
        self._trace: list[TraceEntry] = []
        self._fault: Fault | None = None

    # ----------------------------------------------------------------- queries

    @property
    def program(self) -> Program:
        return self._program

    @property
    def pc(self) -> int:
        return self._pc

    @property
    def status(self) -> ExecutionStatus:
        return self._status

    @property
    def steps(self) -> int:
        return self._steps

    @property
    def registers(self) -> tuple[int, ...]:
        return self._registers.snapshot()

    @property
    def memory(self) -> Mapping[int, int]:
        return self._memory.snapshot()

    @property
    def trace(self) -> tuple[TraceEntry, ...]:
        return tuple(self._trace)

    # --------------------------------------------------------------- execution

    def step(self) -> TraceEntry:
        """Execute the instruction at PC and return its trace entry."""
        if self._status.is_terminal:
            raise InterpreterStateError(
                f"Cannot step: execution has already finished ({self._status.value})."
            )
        self._status = ExecutionStatus.RUNNING
        instruction = self._instruction_memory.fetch(self._pc)
        step_number = self._steps + 1

        try:
            entry = self._execute(instruction, step_number)
        except MemoryAccessError as error:
            self._fault = Fault(
                kind=error.kind,
                address=error.address,
                pc=self._pc,
                instruction_id=instruction.id,
                message=str(error),
            )
            entry = TraceEntry(
                step=step_number,
                pc=self._pc,
                instruction=instruction,
                next_pc=self._pc,
                register_write=None,
                memory_read=None,
                memory_write=None,
                branch=None,
                fault=self._fault,
                explanation=explain.explain_fault(str(error)),
            )
            self._trace.append(entry)
            self._status = ExecutionStatus.FAULTED
            return entry

        self._trace.append(entry)
        self._steps = step_number
        self._pc = entry.next_pc
        if self._pc == self._program.end_pc:
            self._status = ExecutionStatus.HALTED
        elif self._steps >= self._config.max_steps:
            self._status = ExecutionStatus.LIMIT_EXCEEDED
        return entry

    def run(self) -> ExecutionResult:
        """Step until the program halts, faults or reaches the step limit."""
        while not self._status.is_terminal:
            self.step()
        return self.result()

    def result(self) -> ExecutionResult:
        return ExecutionResult(
            program=self._program,
            status=self._status,
            steps=self._steps,
            final_pc=self._pc,
            registers=self._registers.snapshot(),
            memory=self._memory.snapshot(),
            fault=self._fault,
            trace=tuple(self._trace),
            max_steps=self._config.max_steps,
        )

    def _execute(self, instruction: Instruction, step_number: int) -> TraceEntry:
        """Execute one instruction.

        Every memory check happens before any state is modified, so a
        :class:`MemoryAccessError` leaves the architectural state untouched.
        """
        spec = instruction.spec
        pc = self._pc
        next_pc = pc + INSTRUCTION_BYTES
        register_write: RegisterWrite | None = None
        memory_read: MemoryRead | None = None
        memory_write: MemoryWrite | None = None
        branch: BranchOutcome | None = None

        rs1_value = self._registers.read(instruction.rs1) if instruction.rs1 is not None else 0
        rs2_value = self._registers.read(instruction.rs2) if instruction.rs2 is not None else 0
        imm = instruction.imm if instruction.imm is not None else 0

        if spec.is_branch:
            if instruction.target_pc is None:  # pragma: no cover - assembler guarantees it
                raise AssertionError("branch without a resolved target")
            taken = evaluate_branch(instruction.opcode, rs1_value, rs2_value)
            branch = BranchOutcome(taken, instruction.target_pc, rs1_value, rs2_value)
            if taken:
                next_pc = instruction.target_pc
            explanation = explain.explain_branch(instruction, branch, next_pc, self._program)
        elif spec.is_load:
            address = effective_address(rs1_value, imm)
            value = self._memory.load_word(address)
            memory_read = MemoryRead(address, value)
            register_write = self._registers.write(self._rd(instruction), value)
            explanation = explain.explain_load(instruction, rs1_value, address, register_write)
        elif spec.is_store:
            address = effective_address(rs1_value, imm)
            old = self._memory.store_word(address, rs2_value)
            memory_write = MemoryWrite(address, old, rs2_value)
            explanation = explain.explain_store(instruction, rs1_value, memory_write)
        else:
            rhs = rs2_value if spec.reads_rs2 else to_u32(imm)
            result = execute_alu(instruction.opcode, rs1_value, rhs)
            register_write = self._registers.write(self._rd(instruction), result)
            explanation = explain.explain_alu(instruction, rs1_value, rhs, register_write)

        return TraceEntry(
            step=step_number,
            pc=pc,
            instruction=instruction,
            next_pc=next_pc,
            register_write=register_write,
            memory_read=memory_read,
            memory_write=memory_write,
            branch=branch,
            fault=None,
            explanation=explanation,
        )

    @staticmethod
    def _rd(instruction: Instruction) -> int:
        if instruction.rd is None:  # pragma: no cover - assembler guarantees it
            raise AssertionError(f"{instruction.text} has no destination register")
        return instruction.rd


def run_program(source: str, config: ReferenceConfig | None = None) -> ExecutionResult:
    """Assemble ``source`` and run it to completion on the reference interpreter."""
    return ReferenceInterpreter(assemble(source), config).run()
