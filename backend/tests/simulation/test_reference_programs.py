"""Reference interpreter: whole programs, termination, faults and the trace."""

import pytest

from app.simulation.assembler import AssemblyError, assemble
from app.simulation.errors import ConfigurationError, InterpreterStateError
from app.simulation.reference import (
    ExecutionStatus,
    ReferenceConfig,
    ReferenceInterpreter,
    format_trace,
    run_program,
)
from app.simulation.state import MemoryFaultKind
from tests.simulation.helpers import run

# ---------------------------------------------------------------- dependencies


def test_register_dependency_chain() -> None:
    result = run(
        """
        addi x1, x0, 3      # x1 = 3
        add  x2, x1, x1     # x2 = 6
        sub  x3, x2, x1     # x3 = 3
        add  x4, x3, x2     # x4 = 9
        xor  x5, x4, x1     # x5 = 0b1001 ^ 0b0011 = 0b1010 = 10
        and  x6, x5, x2     # x6 = 0b1010 & 0b0110 = 0b0010 = 2
        or   x7, x6, x1     # x7 = 0b0010 | 0b0011 = 3
        slt  x8, x7, x4     # x8 = (3 < 9) = 1
        add  x1, x1, x1     # x1 = 6 (reads and writes the same register)
        """
    )

    assert result.registers[1:9] == (6, 6, 3, 9, 10, 2, 3, 1)


def test_load_value_feeds_next_instruction() -> None:
    result = run("lw x1, 0(x0)\naddi x2, x1, 1\nsw x2, 4(x0)", memory={0: 41})

    assert result.memory == {0: 41, 4: 42}


# ---------------------------------------------------------------- loops / labels


def test_counting_loop_sums_one_to_ten() -> None:
    result = run(
        """
            addi x1, x0, 10     # counter
            addi x2, x0, 0      # sum
        loop:
            add  x2, x2, x1
            addi x1, x1, -1
            bne  x1, x0, loop
        """
    )

    assert result.status is ExecutionStatus.HALTED
    assert result.register(2) == 55  # 10 + 9 + ... + 1
    assert result.register(1) == 0
    assert result.steps == 2 + 3 * 10
    assert result.final_pc == 20


def test_array_sum_through_memory() -> None:
    result = run(
        """
            addi x1, x0, 0      # pointer
            addi x2, x0, 4      # elements left
            addi x3, x0, 0      # sum
        loop:
            lw   x4, 0(x1)
            add  x3, x3, x4
            addi x1, x1, 4
            addi x2, x2, -1
            bne  x2, x0, loop
            sw   x3, 16(x0)
        """,
        memory={0: 5, 4: -3, 8: 10, 12: 7},
    )

    assert result.memory[16] == 19  # 5 - 3 + 10 + 7
    assert result.steps == 3 + 4 * 5 + 1


def test_forward_branch_skips_code_and_backward_branch_loops() -> None:
    result = run(
        """
            addi x1, x0, 0
        top:
            addi x1, x1, 1
            blt  x1, x2, top    # loop while x1 < 3
            beq  x0, x0, done   # always skip the next instruction
            addi x5, x0, 99
        done:
            addi x6, x0, 1
        """,
        registers={2: 3},
    )

    assert result.register(1) == 3
    assert result.register(5) == 0
    assert result.register(6) == 1


def test_pc_changes_are_tracked() -> None:
    result = run("addi x1, x0, 2\nloop: addi x1, x1, -1\nbne x1, x0, loop")

    assert [(e.pc, e.next_pc) for e in result.trace] == [
        (0, 4),
        (4, 8),
        (8, 4),
        (4, 8),
        (8, 12),
    ]


# ---------------------------------------------------------------- termination


def test_program_halts_when_pc_reaches_end() -> None:
    result = run("addi x1, x0, 1\naddi x2, x0, 2")

    assert result.status is ExecutionStatus.HALTED
    assert result.final_pc == result.program.end_pc == 8
    assert result.steps == 2
    assert result.fault is None


def test_branch_to_end_label_halts_immediately() -> None:
    result = run("beq x0, x0, end\naddi x1, x0, 1\nend:")

    assert result.status is ExecutionStatus.HALTED
    assert result.steps == 1
    assert result.register(1) == 0
    assert "the end of the program" in result.trace[0].explanation


def test_infinite_loop_stops_at_step_limit() -> None:
    result = run("loop: beq x0, x0, loop", max_steps=50)

    assert result.status is ExecutionStatus.LIMIT_EXCEEDED
    assert result.steps == 50
    assert result.final_pc == 0
    assert "step limit of 50" in format_trace(result)


def test_program_finishing_exactly_at_the_limit_halts() -> None:
    result = run("addi x1, x0, 1\naddi x1, x1, 1\naddi x1, x1, 1", max_steps=3)

    assert result.status is ExecutionStatus.HALTED
    assert result.register(1) == 3


def test_step_by_step_status_and_no_step_after_halt() -> None:
    interpreter = ReferenceInterpreter(assemble("addi x1, x0, 1\naddi x1, x1, 1"))
    observed = [(interpreter.status, interpreter.pc, interpreter.steps)]

    interpreter.step()
    observed.append((interpreter.status, interpreter.pc, interpreter.steps))
    interpreter.step()
    observed.append((interpreter.status, interpreter.pc, interpreter.steps))

    assert observed == [
        (ExecutionStatus.READY, 0, 0),
        (ExecutionStatus.RUNNING, 4, 1),
        (ExecutionStatus.HALTED, 8, 2),
    ]
    assert interpreter.registers[1] == 2
    with pytest.raises(InterpreterStateError, match="already finished"):
        interpreter.step()


# ---------------------------------------------------------------- faults


@pytest.mark.parametrize(
    ("source", "kind", "address"),
    [
        ("lw x2, 1(x0)", MemoryFaultKind.MISALIGNED, 1),
        ("sw x2, 2(x0)", MemoryFaultKind.MISALIGNED, 2),
        ("lw x2, 2045(x1)", MemoryFaultKind.MISALIGNED, 4097),  # misaligned AND out of bounds
        ("lw x2, 2044(x1)", MemoryFaultKind.OUT_OF_BOUNDS, 4096),
        ("sw x2, 0(x3)", MemoryFaultKind.OUT_OF_BOUNDS, 0x10000),
        ("lw x2, -4(x0)", MemoryFaultKind.OUT_OF_BOUNDS, 0xFFFFFFFC),  # address wraps
    ],
)
def test_invalid_memory_access_faults(source: str, kind: MemoryFaultKind, address: int) -> None:
    result = run(source, registers={1: 2052, 3: 0x10000})

    assert result.status is ExecutionStatus.FAULTED
    assert result.fault is not None
    assert result.fault.kind is kind
    assert result.fault.address == address
    assert result.steps == 0


def test_fault_is_precise() -> None:
    result = run(
        """
        addi x1, x0, 7
        sw   x1, 0(x0)      # completes
        addi x2, x0, 3
        sw   x1, 0(x2)      # faults: address 3 is misaligned
        addi x3, x0, 9      # never executes
        """
    )

    assert result.status is ExecutionStatus.FAULTED
    assert result.steps == 3
    assert result.final_pc == 12
    assert result.registers[1:4] == (7, 3, 0)
    assert result.memory == {0: 7}
    last = result.trace[-1]
    assert last.step == 4
    assert last.fault is not None
    assert (last.fault.pc, last.fault.instruction_id) == (12, 3)
    assert (last.register_write, last.memory_write, last.next_pc) == (None, None, 12)
    assert "had no effect" in last.explanation


def test_no_step_after_fault() -> None:
    interpreter = ReferenceInterpreter(assemble("lw x1, 1(x0)"))
    interpreter.run()

    with pytest.raises(InterpreterStateError, match="faulted"):
        interpreter.step()


def test_custom_memory_size_bounds() -> None:
    ok = run("sw x1, 60(x0)", registers={1: 1}, data_memory_size=64)
    bad = run("sw x1, 64(x0)", registers={1: 1}, data_memory_size=64)

    assert ok.status is ExecutionStatus.HALTED
    assert bad.status is ExecutionStatus.FAULTED
    assert bad.fault is not None
    assert bad.fault.kind is MemoryFaultKind.OUT_OF_BOUNDS


# ---------------------------------------------------------------- trace


def test_trace_explains_every_instruction() -> None:
    result = run(
        """
            addi x1, x0, -3
            sw   x1, 4(x0)
            lw   x2, 4(x0)
            slt  x3, x2, x0
            and  x4, x1, x3
            beq  x3, x0, end
        end:
        """
    )
    explanations = [e.explanation for e in result.trace]

    assert explanations == [
        "x1 = x0 + (-3) = 0 + (-3) = -3",
        "M[x0 + 4] = M[0 + 4] = M[0x00000004] <- x1 = -3 (previously 0)",
        "x2 = M[x0 + 4] = M[0 + 4] = M[0x00000004] = -3",
        "x3 = (x2 < x0) ? 1 : 0; signed comparison -3 < 0, so x3 = 1",
        "x4 = x1 & x3 = 0xFFFFFFFD & 0x00000001 = 0x00000001 (1)",
        "Branch not taken: x3 = 1, x0 = 0 and 1 != 0, so PC <- PC + 4 = 0x00000018",
    ]


def test_trace_records_register_changes() -> None:
    result = run("addi x1, x0, 5\naddi x1, x1, 1")

    first, second = (e.register_write for e in result.trace)
    assert first is not None
    assert second is not None
    assert (first.register, first.old, first.new) == (1, 0, 5)
    assert (second.register, second.old, second.new) == (1, 5, 6)


def test_format_trace_is_readable() -> None:
    text = format_trace(run("addi x1, x0, 1\nbeq x1, x1, done\naddi x2, x0, 2\ndone:"))
    lines = text.splitlines()

    assert lines[0].startswith("[    1] 0x00000000  addi x1, x0, 1")
    assert "Branch taken" in lines[1]
    assert "(done)" in lines[1]
    assert lines[-1] == (
        "Halted normally after 2 instructions: PC reached the end of the program (0x0000000C)."
    )


def test_format_trace_reports_faults() -> None:
    assert "Faulted after 0 completed instructions" in format_trace(run("lw x1, 2(x0)"))


# ---------------------------------------------------------------- configuration


@pytest.mark.parametrize("max_steps", [0, 100_001])
def test_invalid_step_limit(max_steps: int) -> None:
    with pytest.raises(ConfigurationError, match="max_steps"):
        ReferenceConfig(max_steps=max_steps)


@pytest.mark.parametrize(
    "config",
    [
        ReferenceConfig(initial_registers={0: 1}),
        ReferenceConfig(initial_memory={3: 1}),
        ReferenceConfig(data_memory_size=102),  # not a multiple of 4
    ],
)
def test_invalid_initial_state_is_rejected(config: ReferenceConfig) -> None:
    with pytest.raises(ConfigurationError):
        ReferenceInterpreter(assemble("add x1, x1, x1"), config)


def test_invalid_source_raises_assembly_error() -> None:
    with pytest.raises(AssemblyError):
        run_program("add x1, x2")
