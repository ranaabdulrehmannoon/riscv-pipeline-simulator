"""Differential testing: the pipeline must match the sequential reference interpreter.

Every program runs with forwarding on and off; final registers, memory,
retired-instruction count and faults must equal the reference interpreter's,
and the cycle-accounting invariant must hold.
"""

import random

import pytest

from app.simulation.pipeline import PipelineStatus
from app.simulation.verification import compare_with_reference
from tests.simulation.pipeline_helpers import assert_cycle_accounting, pipe

CORPUS = {
    "independent": "addi x1, x0, 1\naddi x2, x0, 2\naddi x3, x0, 3",
    "dependency chain": (
        "addi x1, x0, 3\nadd x2, x1, x1\nsub x3, x2, x1\nadd x4, x3, x2\n"
        "xor x5, x4, x1\nand x6, x5, x2\nor x7, x6, x1\nslt x8, x7, x4"
    ),
    "load use chain": "lw x1, 0(x0)\nlw x2, 0(x1)\nadd x3, x2, x1\nsw x3, 8(x0)",
    "store after compute": "addi x1, x0, 5\naddi x2, x0, 12\nsw x1, 0(x2)\nlw x3, 0(x2)",
    "overwrite same register": "addi x1, x0, 1\naddi x1, x0, 2\naddi x1, x0, 3\nadd x2, x1, x1",
    "sum loop": (
        "addi x1, x0, 10\naddi x2, x0, 0\nloop: add x2, x2, x1\naddi x1, x1, -1\nbne x1, x0, loop"
    ),
    "array sum": (
        "addi x1, x0, 0\naddi x2, x0, 4\naddi x3, x0, 0\nloop: lw x4, 0(x1)\n"
        "add x3, x3, x4\naddi x1, x1, 4\naddi x2, x2, -1\nbne x2, x0, loop\nsw x3, 16(x0)"
    ),
    "nested loop": (
        "addi x1, x0, 3\nouter: addi x2, x0, 3\ninner: addi x3, x3, 1\naddi x2, x2, -1\n"
        "bne x2, x0, inner\naddi x1, x1, -1\nbne x1, x0, outer"
    ),
    "signed compare branches": (
        "addi x1, x0, -5\naddi x2, x0, 3\nblt x1, x2, a\naddi x9, x0, 1\na: bge x1, x2, b\n"
        "addi x10, x0, 1\nb: slt x11, x1, x2"
    ),
    "branch to end": "addi x1, x0, 1\nbeq x1, x1, end\naddi x2, x0, 2\nend:",
    "load then branch": "lw x1, 0(x0)\nbeq x1, x0, skip\naddi x2, x0, 7\nskip: addi x3, x0, 1",
    "bubble sort pair": (
        "lw x1, 0(x0)\nlw x2, 4(x0)\nblt x1, x2, done\nsw x2, 0(x0)\nsw x1, 4(x0)\ndone:"
    ),
    "fault after work": "addi x1, x0, 9\nsw x1, 0(x0)\nlw x2, 2(x0)\naddi x3, x0, 1",
}
MEMORY = {0: 4, 4: 2, 8: 10, 12: 7}


@pytest.mark.parametrize("forwarding", [True, False], ids=["fwd-on", "fwd-off"])
@pytest.mark.parametrize("name", sorted(CORPUS))
def test_corpus_matches_reference(name: str, forwarding: bool) -> None:
    result = pipe(CORPUS[name], forwarding=forwarding, memory=MEMORY)

    report = compare_with_reference(result)
    assert report.matches, report.describe()
    if result.status is PipelineStatus.HALTED:
        assert_cycle_accounting(result)


def test_forwarding_reduces_cycles_but_not_results() -> None:
    on = pipe(CORPUS["dependency chain"])
    off = pipe(CORPUS["dependency chain"], forwarding=False)

    assert on.registers == off.registers
    assert on.stats.retired == off.stats.retired
    assert on.total_cycles < off.total_cycles


# ---------------------------------------------------------------- random programs

REGISTERS = range(0, 8)  # few registers -> many dependencies (and some x0 traffic)


def random_program(rng: random.Random) -> str:
    """Terminating program: straight-line code with forward branches only."""
    length = rng.randint(4, 24)
    lines: list[str] = []
    for index in range(length):
        r = [rng.choice(REGISTERS) for _ in range(3)]
        kind = rng.random()
        if kind < 0.40:
            op = rng.choice(["add", "sub", "and", "or", "xor", "slt"])
            line = f"{op} x{r[0]}, x{r[1]}, x{r[2]}"
        elif kind < 0.60:
            line = f"addi x{r[0]}, x{r[1]}, {rng.randint(-2048, 2047)}"
        elif kind < 0.75:
            base = 0 if rng.random() < 0.8 else r[1]  # occasional register base may fault
            line = f"lw x{r[0]}, {rng.randrange(0, 64, 4)}(x{base})"
        elif kind < 0.88:
            base = 0 if rng.random() < 0.8 else r[1]
            line = f"sw x{r[0]}, {rng.randrange(0, 64, 4)}(x{base})"
        else:
            op = rng.choice(["beq", "bne", "blt", "bge"])
            target = rng.randint(index + 1, length)  # forward only => always terminates
            line = f"{op} x{r[0]}, x{r[1]}, L{target}"
        lines.append(f"L{index}: {line}")
    lines.append(f"L{length}:")
    return "\n".join(lines)


@pytest.mark.parametrize("seed", range(200))
def test_random_programs_match_reference(seed: int) -> None:
    rng = random.Random(seed)
    source = random_program(rng)
    registers = {i: rng.getrandbits(32) for i in range(1, 8) if rng.random() < 0.5}
    memory = {a: rng.getrandbits(32) for a in range(0, 64, 4) if rng.random() < 0.5}

    for forwarding in (True, False):
        result = pipe(source, forwarding=forwarding, registers=registers, memory=memory)
        report = compare_with_reference(result)
        assert report.matches, (
            f"seed {seed}, forwarding={forwarding}: {report.describe()}\n{source}"
        )
        if result.status is PipelineStatus.HALTED:
            assert_cycle_accounting(result)
