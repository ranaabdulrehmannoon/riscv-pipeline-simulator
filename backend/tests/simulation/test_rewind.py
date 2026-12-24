"""Rewinding restores the complete processor state; execution after a rewind is identical."""

import itertools
import random

import pytest

from app.simulation.assembler import assemble
from app.simulation.errors import ConfigurationError, InvalidCycleError
from app.simulation.pipeline import PipelineConfig, PipelineProcessor, PipelineStatus
from app.simulation.prediction import (
    OneBitPredictor,
    PredictorKind,
    TwoBitPredictor,
    TwoBitState,
    create_predictor,
)
from app.simulation.stages import Stage
from app.simulation.state import DataMemory, MemoryAccessError, RegisterFile
from tests.simulation.test_pipeline_vs_reference import CORPUS, MEMORY, random_program
from tests.simulation.test_prediction_vs_reference import random_loop_program

CONFIGS = list(
    itertools.product((True, False), tuple(PredictorKind), (Stage.ID, Stage.EX, Stage.MEM))
)


def config_for(
    forwarding: bool, predictor: PredictorKind, stage: Stage, **extra: object
) -> PipelineConfig:
    return PipelineConfig(
        forwarding=forwarding,
        predictor=predictor,
        branch_resolution_stage=stage,
        **extra,  # type: ignore[arg-type]
    )


def assert_rewind_reproduces(source: str, config: PipelineConfig, cut_points: list[int]) -> None:
    program = assemble(source)
    expected = PipelineProcessor(program, config).run()

    processor = PipelineProcessor(program, config)
    processor.run()
    for cut in cut_points:
        cycle = min(cut, expected.total_cycles)
        restored = processor.rewind(cycle)
        assert restored == expected.snapshots[cycle]
        assert processor.cycle == cycle
        assert processor.result().snapshots == expected.snapshots[: cycle + 1]
        assert processor.run() == expected  # identical future, including timeline and ghosts


@pytest.mark.parametrize(("forwarding", "predictor", "stage"), CONFIGS)
def test_rewind_then_run_reproduces_corpus(
    forwarding: bool, predictor: PredictorKind, stage: Stage
) -> None:
    config = config_for(forwarding, predictor, stage, initial_memory=MEMORY)
    for source in CORPUS.values():
        assert_rewind_reproduces(source, config, [0, 1, 3, 7, 12, 20, 10**6])


@pytest.mark.parametrize("seed", range(30))
def test_rewind_random_programs(seed: int) -> None:
    rng = random.Random(77_000 + seed)
    source = random_loop_program(rng) if seed % 2 else random_program(rng)
    forwarding, predictor, stage = rng.choice(CONFIGS)
    registers = {7: rng.randint(1, 4), 3: rng.getrandbits(32)}
    config = config_for(
        forwarding, predictor, stage, initial_registers=registers, initial_memory=MEMORY
    )
    total = PipelineProcessor(assemble(source), config).run().total_cycles
    cuts = sorted({rng.randint(0, total) for _ in range(4)} | {total})
    assert_rewind_reproduces(source, config, cuts)


def test_rewind_restores_every_part_of_the_state() -> None:
    source = "addi x1, x0, 3\nloop: sw x1, 0(x0)\naddi x1, x1, -1\nbne x1, x0, loop"
    config = PipelineConfig(predictor=PredictorKind.TWO_BIT)
    processor = PipelineProcessor(assemble(source), config)
    full = processor.run()
    middle = 9

    snapshot = processor.rewind(middle)

    target = full.snapshots[middle]
    assert snapshot is target
    assert processor.status is target.status
    result = processor.result()
    assert result.registers == target.registers
    assert result.memory == target.memory
    assert result.predictor == target.predictor
    assert result.total_cycles == middle
    assert all(t.fetch_cycle <= middle for t in result.timeline)
    assert all(v.cycle <= middle for t in result.timeline for v in t.visits)
    assert result.stats.retired == sum(
        1
        for s in full.snapshots[1 : middle + 1]
        for e in s.events
        if type(e).__name__ == "RetireEvent"
    )


def test_rewind_during_stall_keeps_held_instruction() -> None:
    processor = PipelineProcessor(assemble("lw x1, 0(x0)\nadd x2, x1, x1\nsub x3, x4, x5"))
    full = processor.run()
    assert full.snapshots[3].held_fetch is not None  # cycle 3 is the load-use stall

    processor.rewind(3)

    assert processor.run() == full


def test_rewind_from_faulted_and_limited_runs() -> None:
    faulting = PipelineProcessor(assemble("addi x1, x0, 1\nlw x2, 2(x0)\naddi x3, x0, 3"))
    faulted = faulting.run()
    assert faulted.status is PipelineStatus.FAULTED
    faulting.rewind(faulted.total_cycles)
    assert faulting.result().fault == faulted.fault
    faulting.rewind(2)
    assert faulting.run() == faulted

    looping = PipelineProcessor(assemble("loop: beq x0, x0, loop"), PipelineConfig(max_cycles=30))
    limited = looping.run()
    looping.rewind(10)
    assert looping.status is PipelineStatus.RUNNING
    assert looping.run() == limited


def test_rewind_to_zero_equals_reset() -> None:
    program = assemble("addi x1, x0, 1\naddi x2, x1, 1")
    processor = PipelineProcessor(program)
    processor.run()

    processor.rewind(0)

    assert processor.result() == PipelineProcessor(program).result()


@pytest.mark.parametrize("cycle", [-1, 99])
def test_rewind_outside_history(cycle: int) -> None:
    processor = PipelineProcessor(assemble("addi x1, x0, 1"))
    processor.step()

    with pytest.raises(InvalidCycleError, match="outside the history"):
        processor.rewind(cycle)


# ---------------------------------------------------------------- component restore


def test_predictor_restore_roundtrip() -> None:
    original = TwoBitPredictor(index_bits=2)
    for pc, taken in [(0, True), (4, False), (16, True), (0, True)]:
        original.update(pc, taken)

    copy = TwoBitPredictor(index_bits=2)
    copy.restore(original.snapshot())

    assert copy.snapshot() == original.snapshot()
    assert copy.predict(0) == original.predict(0)
    with pytest.raises(ConfigurationError, match="Cannot restore"):
        OneBitPredictor().restore(original.snapshot())
    static = create_predictor(PredictorKind.ALWAYS_TAKEN)
    static.restore(static.snapshot())
    assert TwoBitState.STRONGLY_TAKEN is copy.snapshot().state_for_pc(0)


def test_register_and_memory_restore() -> None:
    registers = RegisterFile()
    registers.restore((0, 5, *([0] * 30)))
    assert registers.read(1) == 5
    with pytest.raises(ConfigurationError):
        registers.restore((1,) + (0,) * 31)

    memory = DataMemory(initial={0: 1})
    memory.restore({8: 3})
    assert memory.snapshot() == {8: 3}
    with pytest.raises(MemoryAccessError):
        memory.restore({2: 1})
