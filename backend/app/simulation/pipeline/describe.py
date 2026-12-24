"""Short, easy sentences for pipeline events, built only from event data.

The same few words are used everywhere: stall, nop (bubble), forward
from MEM to EX, forward from WB to EX, load-use data hazard, flush.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.simulation.assembler.program import Instruction, Program
from app.simulation.hazards.detection import (
    Dependency,
    DependencyKind,
    Resolution,
    StallDecision,
    StallReason,
)
from app.simulation.hazards.forwarding import ForwardPath, OperandSource
from app.simulation.isa.values import to_signed
from app.simulation.prediction.predictors import PredictorKind, PredictorState
from app.simulation.stages import Stage

# The forwarded value sits in EX/MEM while its producer is in MEM, and in
# MEM/WB while its producer is in WB. The paths are named by those stages.
_FORWARD_NAME = {
    ForwardPath.EX_MEM_TO_EX: "MEM to EX",
    ForwardPath.MEM_WB_TO_EX: "WB to EX",
    ForwardPath.EX_MEM_TO_ID: "MEM to ID",
}


def label(instruction: Instruction) -> str:
    return f"'{instruction.text}'"


def _join(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _address(address: int) -> str:
    """Short form, as on the screens: 0x0014."""
    return f"0x{address:04X}"


def register_list(registers: Sequence[int]) -> str:
    return _join([f"x{r}" for r in registers])


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def fetch(instruction: Instruction) -> str:
    return f"{label(instruction)} is fetched from address {_address(instruction.pc)}."


def hazard(dependency: Dependency, consumer: Instruction, producer: Instruction) -> str:
    who = label(consumer)
    source = label(producer)
    registers = register_list(dependency.registers)
    if dependency.kind is DependencyKind.LOAD_USE:
        situation = (
            f"Load-use data hazard: {who} needs {registers}, but the load {source} "
            "has not read the memory yet"
        )
    else:
        situation = (
            f"Data hazard: {who} needs {registers}, but {source} has not written it "
            "to the registers yet"
        )
    if dependency.resolution is Resolution.FORWARD and dependency.forward_path is not None:
        route = _FORWARD_NAME[dependency.forward_path]
        return f"{situation}. Solution: forward from {route} in the next cycle."
    return f"{situation}. Solution: stall."


def stall(decision: StallDecision, consumer: Instruction, producer: Instruction) -> str:
    who = label(consumer)
    source = label(producer)
    registers = register_list(decision.registers)
    if decision.reason is StallReason.LOAD_USE:
        cause = (
            f"{who} needs {registers}, but the load {source} is still in EX. The data comes "
            "from memory at the end of MEM, so a stall is needed even with forwarding"
        )
    elif decision.reason is StallReason.BRANCH_OPERAND:
        cause = f"the branch {who} is checked in ID and needs {registers} from {source}"
    else:
        cause = (
            f"{who} needs {registers}, but {source} has not written it yet. Forwarding is "
            f"off, so it must wait until {source} is in WB"
        )
    return (
        f"Stall: {cause}. PC and IF/ID do not change, and a nop (bubble) goes into EX. "
        f"Stall cycles left: {decision.remaining_cycles}."
    )


def forward(source: OperandSource, consumer: Instruction, producer: Instruction) -> str:
    return (
        f"Forward from {_FORWARD_NAME[source.path]}: {label(consumer)} gets "
        f"x{source.register} = {to_signed(source.value)} directly from {label(producer)}, "
        "before it is written to the registers. No need to wait."
    )


def _where(pc: int, program: Program) -> str:
    labels = program.labels_at(pc)
    name = f" ({labels[0]})" if labels else ""
    end = ", the end of the program" if pc == program.end_pc else ""
    return f"{_address(pc)}{name}{end}"


def _direction(taken: bool) -> str:
    return "TAKEN" if taken else "NOT TAKEN"


def branch_predicted(
    instruction: Instruction,
    kind: PredictorKind,
    state: PredictorState | None,
    seen: bool,
    taken: bool,
    predicted_next_pc: int,
    program: Program,
) -> str:
    if state is None:
        reason = "this predictor always gives the same answer"
    elif not seen:
        reason = f"this branch is new, so the {kind.label} starts with {state.label}"
    else:
        reason = f"the {kind.label} has saved {state.label} for this branch"
    return (
        f"Prediction for {label(instruction)}: {_direction(taken)}, because {reason}. "
        f"The next fetch is from {_where(predicted_next_pc, program)}."
    )


def branch_resolved(
    instruction: Instruction,
    stage: Stage,
    actual_taken: bool,
    predicted_taken: bool,
    lhs: int,
    rhs: int,
    redirected: bool,
    before: PredictorState | None,
    after: PredictorState | None,
) -> str:
    comparison = (
        f"x{instruction.rs1} is {to_signed(lhs)} and x{instruction.rs2} is {to_signed(rhs)}"
    )
    verdict = "CORRECT" if actual_taken == predicted_taken else "WRONG"
    text = (
        f"{label(instruction)} is checked in {stage}: {comparison}, so the branch is "
        f"{_direction(actual_taken)}. The prediction was {_direction(predicted_taken)}: "
        f"{verdict}."
    )
    if actual_taken != predicted_taken and not redirected:
        text += " Both ways go to the same next instruction, so no flush is needed."
    if before is not None and after is not None:
        text += f" Predictor state: {before.label} -> {after.label}."
    return text


def flush(
    branch: Instruction,
    squashed: Sequence[Instruction],
    redirect_pc: int,
    recovery_cycle: int,
    program: Program,
) -> str:
    victims = (
        f"{_join([label(i) for i in squashed])} came from the wrong path and "
        f"{'is' if len(squashed) == 1 else 'are'} removed. They never change registers or memory"
        if squashed
        else "no instruction had to be removed"
    )
    return (
        f"Flush: the prediction for {label(branch)} was wrong, {'so ' if squashed else 'but '}"
        f"{victims}. The correct fetch is from {_where(redirect_pc, program)} "
        f"in cycle {recovery_cycle}."
    )


def register_write(
    instruction: Instruction, register: int, old: int, new: int, discarded: bool
) -> str:
    if discarded:
        return f"{label(instruction)} writes to x0, but x0 is always 0, so nothing changes."
    return f"{label(instruction)} writes x{register} = {to_signed(new)} (it was {to_signed(old)})."


def memory_read(instruction: Instruction, address: int, value: int) -> str:
    return f"{label(instruction)} reads {to_signed(value)} from memory address {_address(address)}."


def memory_write(instruction: Instruction, address: int, old: int, new: int) -> str:
    return (
        f"{label(instruction)} writes {to_signed(new)} to memory address {_address(address)} "
        f"(it was {to_signed(old)})."
    )


def retire(instruction: Instruction) -> str:
    return f"{label(instruction)} is finished."


def fault(instruction: Instruction, message: str) -> str:
    return (
        f"Error in {label(instruction)} (MEM stage): {message} The program stops here. "
        "Instructions before it are finished; instructions after it change nothing."
    )


def halt(total_cycles: int) -> str:
    return (
        f"The program is finished: every instruction has left the pipeline. "
        f"It took {_plural(total_cycles, 'cycle')}."
    )
