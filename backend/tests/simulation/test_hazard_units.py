"""Hazard detection unit and forwarding unit, tested in isolation."""

import pytest

from app.simulation.assembler import Instruction, assemble
from app.simulation.errors import SimulationInvariantError
from app.simulation.hazards import (
    DependencyKind,
    ForwardingUnit,
    ForwardPath,
    HazardDetectionUnit,
    InFlight,
    ProducerValue,
    Resolution,
    StallReason,
)
from app.simulation.stages import Stage


def ins(text: str) -> Instruction:
    return assemble(text).instructions[0]


def flight(seq: int, text: str) -> InFlight:
    return InFlight(seq, ins(text))


# ---------------------------------------------------------------- detection


def test_no_dependency_no_stall() -> None:
    unit = HazardDetectionUnit(forwarding_enabled=True)

    analysis = unit.analyze(
        flight(2, "add x3, x4, x5"), flight(1, "add x1, x2, x2"), flight(0, "lw x6, 0(x0)")
    )

    assert analysis.dependencies == ()
    assert analysis.stall is None


def test_ex_dependency_is_forwarded_when_enabled() -> None:
    analysis = HazardDetectionUnit(True).analyze(
        flight(1, "sub x4, x1, x5"), flight(0, "add x1, x2, x3"), None
    )

    (dependency,) = analysis.dependencies
    assert dependency.kind is DependencyKind.EX_DEPENDENCY
    assert dependency.registers == (1,)
    assert dependency.producer_stage is Stage.EX
    assert dependency.resolution is Resolution.FORWARD
    assert dependency.forward_path is ForwardPath.EX_MEM_TO_EX
    assert analysis.stall is None


def test_mem_dependency_is_forwarded_when_enabled() -> None:
    analysis = HazardDetectionUnit(True).analyze(
        flight(2, "or x6, x1, x7"), None, flight(0, "add x1, x2, x3")
    )

    (dependency,) = analysis.dependencies
    assert dependency.kind is DependencyKind.MEM_DEPENDENCY
    assert dependency.forward_path is ForwardPath.MEM_WB_TO_EX
    assert analysis.stall is None


def test_load_use_stalls_one_cycle_with_forwarding() -> None:
    analysis = HazardDetectionUnit(True).analyze(
        flight(1, "add x3, x1, x4"), flight(0, "lw x1, 0(x2)"), None
    )

    (dependency,) = analysis.dependencies
    assert dependency.kind is DependencyKind.LOAD_USE
    assert dependency.resolution is Resolution.STALL
    stall = analysis.stall
    assert stall is not None
    assert (stall.consumer_seq, stall.producer_seq, stall.registers) == (1, 0, (1,))
    assert stall.reason is StallReason.LOAD_USE
    assert stall.producer_is_load
    assert stall.remaining_cycles == 1


def test_load_in_mem_does_not_stall_with_forwarding() -> None:
    analysis = HazardDetectionUnit(True).analyze(
        flight(2, "add x3, x1, x4"), None, flight(0, "lw x1, 0(x2)")
    )

    assert analysis.stall is None
    assert analysis.dependencies[0].producer_is_load


@pytest.mark.parametrize(
    ("in_ex", "in_mem", "stage", "remaining"),
    [
        ("add x1, x2, x3", None, Stage.EX, 2),
        (None, "add x1, x2, x3", Stage.MEM, 1),
        ("lw x1, 0(x2)", None, Stage.EX, 2),
        (None, "lw x1, 0(x2)", Stage.MEM, 1),
    ],
)
def test_without_forwarding_every_raw_dependency_stalls(
    in_ex: str | None, in_mem: str | None, stage: Stage, remaining: int
) -> None:
    analysis = HazardDetectionUnit(False).analyze(
        flight(5, "sub x4, x1, x5"),
        flight(4, in_ex) if in_ex else None,
        flight(3, in_mem) if in_mem else None,
    )

    stall = analysis.stall
    assert stall is not None
    assert stall.reason is StallReason.NO_FORWARDING
    assert stall.producer_stage is stage
    assert stall.remaining_cycles == remaining


def test_youngest_producer_is_responsible_and_shadows_older_writer() -> None:
    analysis = HazardDetectionUnit(False).analyze(
        flight(2, "add x5, x1, x1"), flight(1, "addi x1, x0, 2"), flight(0, "addi x1, x0, 1")
    )

    assert [d.producer_seq for d in analysis.dependencies] == [1]
    stall = analysis.stall
    assert stall is not None
    assert stall.producer_seq == 1


def test_two_producers_for_two_different_registers() -> None:
    analysis = HazardDetectionUnit(True).analyze(
        flight(2, "add x3, x1, x2"), flight(1, "addi x2, x0, 4"), flight(0, "addi x1, x0, 3")
    )

    assert [(d.kind, d.registers) for d in analysis.dependencies] == [
        (DependencyKind.EX_DEPENDENCY, (2,)),
        (DependencyKind.MEM_DEPENDENCY, (1,)),
    ]


@pytest.mark.parametrize(
    ("consumer", "producer"),
    [
        ("add x3, x0, x0", "lw x0, 0(x2)"),  # x0 never creates a hazard
        ("addi x3, x4, 1", "lw x1, 0(x2)"),  # ADDI does not read rs2
        ("lw x3, 0(x4)", "lw x1, 0(x2)"),  # LW reads only its base register
        ("sw x3, 0(x4)", "lw x1, 0(x2)"),  # unrelated store
    ],
)
def test_no_false_hazards(consumer: str, producer: str) -> None:
    analysis = HazardDetectionUnit(True).analyze(flight(1, consumer), flight(0, producer), None)

    assert analysis.dependencies == ()


def test_store_data_and_branch_operands_are_hazard_sources() -> None:
    unit = HazardDetectionUnit(True)

    store = unit.analyze(flight(1, "sw x1, 0(x5)"), flight(0, "lw x1, 0(x2)"), None)
    branch = unit.analyze(flight(1, "beq x5, x1, 0"), flight(0, "lw x1, 0(x2)"), None)

    assert store.stall is not None
    assert branch.stall is not None


# ---------------------------------------------------------------- forwarding


def producer(seq: int, text: str, value: int | None) -> ProducerValue:
    return ProducerValue(seq, ins(text), value)


def test_forwarding_priority_prefers_ex_mem() -> None:
    unit = ForwardingUnit(enabled=True)

    source = unit.select(1, 0, producer(1, "addi x1, x0, 2", 2), producer(0, "addi x1, x0, 1", 1))

    assert (source.value, source.path, source.producer_seq) == (2, ForwardPath.EX_MEM_TO_EX, 1)


def test_forwarding_from_mem_wb_including_loaded_data() -> None:
    source = ForwardingUnit(True).select(1, 0, None, producer(0, "lw x1, 0(x2)", 99))

    assert (source.value, source.path) == (99, ForwardPath.MEM_WB_TO_EX)


def test_register_file_value_used_when_no_producer_matches() -> None:
    source = ForwardingUnit(True).select(4, 77, producer(1, "addi x1, x0, 2", 2), None)

    assert (source.value, source.path, source.forwarded) == (77, ForwardPath.REGISTER_FILE, False)


def test_x0_is_never_forwarded() -> None:
    source = ForwardingUnit(True).select(0, 0, producer(1, "addi x0, x0, 5", 5), None)

    assert (source.value, source.path) == (0, ForwardPath.REGISTER_FILE)


def test_disabled_forwarding_always_uses_register_file() -> None:
    source = ForwardingUnit(False).select(1, 5, producer(1, "addi x1, x0, 2", 2), None)

    assert (source.value, source.path) == (5, ForwardPath.REGISTER_FILE)


def test_unavailable_load_result_is_never_forwarded() -> None:
    with pytest.raises(SimulationInvariantError, match="not available"):
        ForwardingUnit(True).select(1, 0, producer(0, "lw x1, 0(x2)", None), None)
