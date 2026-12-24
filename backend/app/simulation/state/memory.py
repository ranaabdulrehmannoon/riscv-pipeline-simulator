"""Data memory and instruction memory (ISA_SPECIFICATION section 2)."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from app.simulation.assembler.program import Instruction, Program
from app.simulation.errors import ConfigurationError, SimulationError
from app.simulation.isa.opcodes import INSTRUCTION_BYTES
from app.simulation.isa.values import format_hex, is_valid_word_input, to_u32

WORD_BYTES: Final = 4
MIN_DATA_MEMORY_SIZE: Final = 64
MAX_DATA_MEMORY_SIZE: Final = 65_536
DEFAULT_DATA_MEMORY_SIZE: Final = 4_096


class MemoryFaultKind(StrEnum):
    MISALIGNED = "misaligned"
    OUT_OF_BOUNDS = "out_of_bounds"


class MemoryAccessError(SimulationError):
    """A load or store used an invalid address. Becomes a precise fault."""

    def __init__(self, kind: MemoryFaultKind, address: int, size: int) -> None:
        self.kind = kind
        self.address = address
        self.size = size
        if kind is MemoryFaultKind.MISALIGNED:
            message = (
                f"Address {format_hex(address)} is not word-aligned "
                f"(LW/SW addresses must be multiples of 4)."
            )
        else:
            message = (
                f"Address {format_hex(address)} is outside data memory "
                f"({format_hex(0)} to {format_hex(size - WORD_BYTES)} for word accesses)."
            )
        super().__init__(message)


class DataMemory:
    """Byte-addressed, little-endian data memory accessed in aligned 32-bit words.

    Only word accesses exist in the supported ISA, so storage is a sparse map
    from word-aligned byte address to a 32-bit pattern. Byte ``a + k`` of the
    word at ``a`` holds bits ``8k .. 8k+7`` (little-endian); see :meth:`read_byte`.
    """

    def __init__(
        self,
        size: int = DEFAULT_DATA_MEMORY_SIZE,
        initial: Mapping[int, int] | None = None,
    ) -> None:
        if not MIN_DATA_MEMORY_SIZE <= size <= MAX_DATA_MEMORY_SIZE or size % WORD_BYTES:
            raise ConfigurationError(
                f"Data memory size {size} is invalid; it must be a multiple of 4 between "
                f"{MIN_DATA_MEMORY_SIZE} and {MAX_DATA_MEMORY_SIZE} bytes."
            )
        self._size = size
        self._words: dict[int, int] = {}
        for address, value in (initial or {}).items():
            try:
                self.check_address(address)
            except MemoryAccessError as error:
                raise ConfigurationError(f"Invalid initial memory address: {error}") from error
            if not is_valid_word_input(value):
                raise ConfigurationError(
                    f"Initial memory value {value} at {format_hex(address)} "
                    "does not fit in 32 bits."
                )
            self._words[address] = to_u32(value)

    @property
    def size(self) -> int:
        return self._size

    def check_address(self, address: int) -> None:
        """Raise :class:`MemoryAccessError` unless ``address`` is a valid word address."""
        if address % WORD_BYTES != 0:
            raise MemoryAccessError(MemoryFaultKind.MISALIGNED, address, self._size)
        if not 0 <= address <= self._size - WORD_BYTES:
            raise MemoryAccessError(MemoryFaultKind.OUT_OF_BOUNDS, address, self._size)

    def load_word(self, address: int) -> int:
        self.check_address(address)
        return self._words.get(address, 0)

    def store_word(self, address: int, value: int) -> int:
        """Store ``value`` (reduced to 32 bits) and return the previous word."""
        self.check_address(address)
        old = self._words.get(address, 0)
        self._words[address] = to_u32(value)
        return old

    def restore(self, words: Mapping[int, int]) -> None:
        """Replace the whole contents with ``words`` (e.g. from a snapshot)."""
        for address in words:
            self.check_address(address)
        self._words = {address: to_u32(value) for address, value in words.items()}

    def read_byte(self, address: int) -> int:
        """Byte view of memory (little-endian). For display only; not an ISA operation."""
        if not 0 <= address < self._size:
            raise MemoryAccessError(MemoryFaultKind.OUT_OF_BOUNDS, address, self._size)
        word_address = address - address % WORD_BYTES
        shift = 8 * (address % WORD_BYTES)
        return (self._words.get(word_address, 0) >> shift) & 0xFF

    def snapshot(self) -> Mapping[int, int]:
        """Immutable view of every non-zero word, ordered by address.

        Zero words are omitted so that "never written" and "written with 0"
        compare equal, which is what architectural equivalence requires.
        """
        return MappingProxyType({a: v for a, v in sorted(self._words.items()) if v != 0})


class InstructionFetchError(SimulationError):
    """The PC does not address an instruction. Indicates an engine bug."""


class InstructionMemory:
    """Read-only instruction memory holding an assembled program."""

    def __init__(self, program: Program) -> None:
        self._instructions = program.instructions
        self._end_pc = program.end_pc

    @property
    def end_pc(self) -> int:
        return self._end_pc

    def fetch(self, pc: int) -> Instruction:
        if pc % INSTRUCTION_BYTES != 0 or not 0 <= pc < self._end_pc:
            raise InstructionFetchError(
                f"PC {format_hex(pc)} does not address an instruction "
                f"(program occupies {format_hex(0)} to {format_hex(self._end_pc - 4)})."
            )
        return self._instructions[pc // INSTRUCTION_BYTES]
