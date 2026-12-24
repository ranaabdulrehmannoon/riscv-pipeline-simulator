"""Full configuration matrix against the reference interpreter.

forwarding (2) x predictor (4) x resolution stage (3) = 24 configurations,
each checked for architectural equivalence (I2), cycle accounting (I1), no
architectural effect from squashed instructions (I3) and predictor
independence of the results (I7).
"""

import itertools
import random

import pytest

from app.simulation.assembler import assemble
from app.simulation.comparison import compare_predictors
from app.simulation.pipeline import PipelineConfig, PipelineResult, PipelineStatus
from app.simulation.pipeline.events import MemoryWriteEvent, RegisterWriteEvent
from app.simulation.prediction import PredictorKind
from app.simulation.stages import Stage
from app.simulation.verification import compare_with_reference
from tests.simulation.pipeline_helpers import assert_cycle_accounting, events, pipe
from tests.simulation.test_pipeline_vs_reference import CORPUS, MEMORY, random_program

CONFIGS = list(
    itertools.product((True, False), tuple(PredictorKind), (Stage.ID, Stage.EX, Stage.MEM))
)
CONFIG_IDS = [f"{'fwd' if f else 'nofwd'}-{p.value}-{s.value}" for f, p, s in CONFIGS]


def check(result: PipelineResult, context: str) -> None:
    report = compare_with_reference(result)
    assert report.matches, f"{context}: {report.describe()}"
    if result.status is PipelineStatus.HALTED:
        assert_cycle_accounting(result)
    ghost_seqs = {g.seq for g in result.ghosts}
    writers = {
        e.seq for e in events(result, RegisterWriteEvent) if isinstance(e, RegisterWriteEvent)
    } | {e.seq for e in events(result, MemoryWriteEvent) if isinstance(e, MemoryWriteEvent)}
    assert writers.isdisjoint(ghost_seqs), f"{context}: a squashed instruction wrote state"
    assert result.stats.squashed_instructions == len(result.ghosts)


@pytest.mark.parametrize(("forwarding", "predictor", "stage"), CONFIGS, ids=CONFIG_IDS)
def test_corpus_in_every_configuration(
    forwarding: bool, predictor: PredictorKind, stage: Stage
) -> None:
    for name, source in CORPUS.items():
        result = pipe(
            source,
            forwarding=forwarding,
            predictor=predictor,
            resolution=stage,
            memory=MEMORY,
        )
        check(result, name)


def random_loop_program(rng: random.Random) -> str:
    """A bounded loop (counter in x7, never written by the body) around random code."""
    body_length = rng.randint(1, 6)
    lines = ["loop:"]
    for index in range(body_length):
        r = [rng.randint(0, 6) for _ in range(3)]
        kind = rng.random()
        if kind < 0.45:
            op = rng.choice(["add", "sub", "and", "or", "xor", "slt"])
            line = f"{op} x{r[0]}, x{r[1]}, x{r[2]}"
        elif kind < 0.65:
            line = f"addi x{r[0]}, x{r[1]}, {rng.randint(-50, 50)}"
        elif kind < 0.8:
            line = f"lw x{r[0]}, {rng.randrange(0, 32, 4)}(x0)"
        elif kind < 0.9:
            line = f"sw x{r[0]}, {rng.randrange(0, 32, 4)}(x0)"
        else:
            op = rng.choice(["beq", "bne", "blt", "bge"])
            line = f"{op} x{r[0]}, x{r[1]}, B{rng.randint(index + 1, body_length)}"
        lines.append(f"B{index}: {line}")
    lines.append(f"B{body_length}: addi x7, x7, -1")
    lines.append("bne x7, x0, loop")
    return "\n".join(lines)


@pytest.mark.parametrize("seed", range(40))
def test_random_programs_in_every_configuration(seed: int) -> None:
    rng = random.Random(10_000 + seed)
    source = random_loop_program(rng) if seed % 2 else random_program(rng)
    registers = {i: rng.getrandbits(32) for i in range(1, 7) if rng.random() < 0.5}
    registers[7] = rng.randint(1, 5)  # loop trip count (unused by straight-line programs)
    memory = {a: rng.getrandbits(32) for a in range(0, 64, 4) if rng.random() < 0.5}

    for forwarding, predictor, stage in CONFIGS:
        result = pipe(
            source,
            forwarding=forwarding,
            predictor=predictor,
            resolution=stage,
            registers=registers,
            memory=memory,
        )
        check(result, f"seed {seed} {forwarding=} {predictor.value} {stage.value}\n{source}")


@pytest.mark.parametrize("name", sorted(CORPUS))
def test_predictor_never_changes_architectural_results(name: str) -> None:
    results = compare_predictors(
        assemble(CORPUS[name]), PipelineConfig(initial_memory=MEMORY)
    ).values()

    assert len({r.registers for r in results}) == 1
    assert len({tuple(r.memory.items()) for r in results}) == 1
    assert len({r.stats.retired for r in results}) == 1
