"""32 x 32-bit general-purpose register file with x0 hard-wired to zero."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.simulation.errors import ConfigurationError
from app.simulation.isa.opcodes import NUM_REGISTERS
from app.simulation.isa.values import is_valid_word_input, to_u32


@dataclass(frozen=True, slots=True)
class RegisterWrite:
    """Record of one register write attempt.

    ``discarded`` is true for writes to x0: the value is computed and dropped,
    and ``new`` equals ``old`` (always 0).
    """

    register: int
    old: int
    new: int
    attempted: int
    discarded: bool


class RegisterFile:
    """Register file. Values are stored as unsigned 32-bit patterns."""

    def __init__(self, initial: Mapping[int, int] | None = None) -> None:
        self._values = [0] * NUM_REGISTERS
        for register, value in (initial or {}).items():
            if not 1 <= register < NUM_REGISTERS:
                raise ConfigurationError(
                    f"Initial value given for x{register}; only x1 to x31 can be initialised."
                )
            if not is_valid_word_input(value):
                raise ConfigurationError(
                    f"Initial value {value} for x{register} does not fit in 32 bits."
                )
            self._values[register] = to_u32(value)

    @staticmethod
    def _check_index(register: int) -> None:
        if not 0 <= register < NUM_REGISTERS:
            raise IndexError(f"Register index {register} is outside x0 to x31.")

    def read(self, register: int) -> int:
        self._check_index(register)
        return self._values[register]

    def write(self, register: int, value: int) -> RegisterWrite:
        """Write ``value`` (reduced to 32 bits); writes to x0 are discarded."""
        self._check_index(register)
        old = self._values[register]
        attempted = to_u32(value)
        if register == 0:
            return RegisterWrite(0, old, old, attempted, discarded=True)
        self._values[register] = attempted
        return RegisterWrite(register, old, attempted, attempted, discarded=False)

    def restore(self, values: tuple[int, ...]) -> None:
        """Load all 32 values (e.g. from a snapshot). x0 must be 0."""
        if len(values) != NUM_REGISTERS or values[0] != 0:
            raise ConfigurationError("A register snapshot needs 32 values with x0 = 0.")
        self._values = [to_u32(v) for v in values]

    def snapshot(self) -> tuple[int, ...]:
        """Immutable copy of all 32 values (index = register number)."""
        return tuple(self._values)
