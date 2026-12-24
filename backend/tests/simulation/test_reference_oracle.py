"""Randomised checks against an independent 32-bit oracle.

The oracle uses ``ctypes`` fixed-width integers, which truncate exactly like
32-bit hardware, so it shares no code with ``app.simulation.isa.values``.
"""

import ctypes
import random
from collections.abc import Callable

import pytest

from tests.simulation.helpers import run

CASES_PER_OPERATION = 150


def s32(value: int) -> int:
    return ctypes.c_int32(value).value


def u32(value: int) -> int:
    return ctypes.c_uint32(value).value


ALU_ORACLE: dict[str, Callable[[int, int], int]] = {
    "add": lambda a, b: u32(a + b),
    "sub": lambda a, b: u32(a - b),
    "and": lambda a, b: u32(a & b),
    "or": lambda a, b: u32(a | b),
    "xor": lambda a, b: u32(a ^ b),
    "slt": lambda a, b: 1 if s32(a) < s32(b) else 0,
}

BRANCH_ORACLE: dict[str, Callable[[int, int], bool]] = {
    "beq": lambda a, b: u32(a) == u32(b),
    "bne": lambda a, b: u32(a) != u32(b),
    "blt": lambda a, b: s32(a) < s32(b),
    "bge": lambda a, b: s32(a) >= s32(b),
}

INTERESTING = [0, 1, 2, 0x7FFFFFFF, 0x80000000, 0x80000001, 0xFFFFFFFF, 0xFFFFFFFE]


def operand_pairs(seed: int) -> list[tuple[int, int]]:
    rng = random.Random(seed)
    pairs = [(a, b) for a in INTERESTING for b in INTERESTING]
    pairs += [(rng.getrandbits(32), rng.getrandbits(32)) for _ in range(CASES_PER_OPERATION)]
    return pairs


@pytest.mark.parametrize("mnemonic", sorted(ALU_ORACLE))
def test_alu_matches_oracle(mnemonic: str) -> None:
    oracle = ALU_ORACLE[mnemonic]
    for a, b in operand_pairs(seed=len(mnemonic) * 7919):
        result = run(f"{mnemonic} x3, x1, x2", registers={1: a, 2: b})
        assert result.register(3) == oracle(a, b), (mnemonic, hex(a), hex(b))


def test_addi_matches_oracle() -> None:
    rng = random.Random(2024)
    for _ in range(CASES_PER_OPERATION):
        a = rng.getrandbits(32)
        imm = rng.randint(-2048, 2047)
        result = run(f"addi x2, x1, {imm}", registers={1: a})
        assert result.register(2) == u32(s32(a) + imm), (hex(a), imm)


@pytest.mark.parametrize("mnemonic", sorted(BRANCH_ORACLE))
def test_branches_match_oracle(mnemonic: str) -> None:
    oracle = BRANCH_ORACLE[mnemonic]
    program = f"{mnemonic} x1, x2, skip\naddi x3, x0, 1\nskip:"
    for a, b in operand_pairs(seed=len(mnemonic) * 104729):
        result = run(program, registers={1: a, 2: b})
        taken = result.register(3) == 0
        assert taken is oracle(a, b), (mnemonic, hex(a), hex(b))


def test_memory_roundtrip_matches_oracle() -> None:
    rng = random.Random(77)
    for _ in range(CASES_PER_OPERATION):
        value = rng.getrandbits(32)
        offset = rng.randrange(0, 2044, 4)
        result = run(f"sw x1, {offset}(x0)\nlw x2, {offset}(x0)", registers={1: value})
        assert result.register(2) == u32(value)
        assert result.memory == ({offset: value} if value else {})
