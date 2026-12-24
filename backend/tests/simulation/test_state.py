"""Register file, data memory and instruction memory."""

import pytest

from app.simulation.assembler import assemble
from app.simulation.errors import ConfigurationError
from app.simulation.state import (
    DataMemory,
    InstructionFetchError,
    InstructionMemory,
    MemoryAccessError,
    MemoryFaultKind,
    RegisterFile,
)

# ---------------------------------------------------------------- registers


def test_registers_reset_to_zero() -> None:
    assert RegisterFile().snapshot() == (0,) * 32


def test_register_write_and_read() -> None:
    registers = RegisterFile()

    record = registers.write(5, 42)

    assert registers.read(5) == 42
    assert (record.register, record.old, record.new, record.discarded) == (5, 0, 42, False)


def test_register_values_wrap_to_32_bits() -> None:
    registers = RegisterFile()

    registers.write(1, -1)
    registers.write(2, 2**32 + 7)

    assert registers.read(1) == 0xFFFFFFFF
    assert registers.read(2) == 7


def test_x0_writes_are_discarded() -> None:
    registers = RegisterFile()

    record = registers.write(0, 123)

    assert registers.read(0) == 0
    assert record.discarded
    assert (record.old, record.new, record.attempted) == (0, 0, 123)


def test_initial_register_values() -> None:
    registers = RegisterFile({1: -5, 31: 0xFFFFFFFF})

    assert registers.read(1) == 0xFFFFFFFB
    assert registers.read(31) == 0xFFFFFFFF


@pytest.mark.parametrize(("register", "value"), [(0, 1), (32, 1), (1, 2**32), (1, -(2**31) - 1)])
def test_invalid_initial_registers(register: int, value: int) -> None:
    with pytest.raises(ConfigurationError):
        RegisterFile({register: value})


@pytest.mark.parametrize("register", [-1, 32])
def test_register_index_is_checked(register: int) -> None:
    with pytest.raises(IndexError):
        RegisterFile().read(register)
    with pytest.raises(IndexError):
        RegisterFile().write(register, 1)


# ---------------------------------------------------------------- data memory


def test_memory_reads_zero_until_written() -> None:
    memory = DataMemory()

    assert memory.size == 4096
    assert memory.load_word(0) == 0
    assert memory.load_word(4092) == 0


def test_store_returns_previous_value_and_wraps() -> None:
    memory = DataMemory()

    assert memory.store_word(8, 10) == 0
    assert memory.store_word(8, -1) == 10
    assert memory.load_word(8) == 0xFFFFFFFF


@pytest.mark.parametrize("address", [1, 2, 3, 6, 4095])
def test_misaligned_access_faults(address: int) -> None:
    memory = DataMemory()

    with pytest.raises(MemoryAccessError) as load_error:
        memory.load_word(address)
    with pytest.raises(MemoryAccessError):
        memory.store_word(address, 1)
    assert load_error.value.kind is MemoryFaultKind.MISALIGNED
    assert "not word-aligned" in str(load_error.value)


@pytest.mark.parametrize("address", [4096, 8192, 0xFFFFFFFC, -4])
def test_out_of_bounds_access_faults(address: int) -> None:
    with pytest.raises(MemoryAccessError) as error:
        DataMemory().load_word(address)

    assert error.value.kind is MemoryFaultKind.OUT_OF_BOUNDS
    assert "outside data memory" in str(error.value)


def test_failed_store_does_not_modify_memory() -> None:
    memory = DataMemory(initial={0: 7})

    with pytest.raises(MemoryAccessError):
        memory.store_word(2, 99)

    assert memory.snapshot() == {0: 7}


@pytest.mark.parametrize("size", [64, 4096, 65536])
def test_valid_memory_sizes(size: int) -> None:
    memory = DataMemory(size)

    assert memory.load_word(size - 4) == 0
    with pytest.raises(MemoryAccessError):
        memory.load_word(size)


@pytest.mark.parametrize("size", [0, 60, 63, 66, 65540])
def test_invalid_memory_sizes(size: int) -> None:
    with pytest.raises(ConfigurationError):
        DataMemory(size)


@pytest.mark.parametrize("initial", [{2: 1}, {4096: 1}, {0: 2**32}, {0: -(2**31) - 1}])
def test_invalid_initial_memory(initial: dict[int, int]) -> None:
    with pytest.raises(ConfigurationError):
        DataMemory(initial=initial)


def test_snapshot_omits_zero_words_and_is_sorted() -> None:
    memory = DataMemory(initial={12: 3, 0: 1, 4: 0})
    memory.store_word(8, 5)
    memory.store_word(12, 0)

    assert list(memory.snapshot().items()) == [(0, 1), (8, 5)]


def test_byte_view_is_little_endian() -> None:
    memory = DataMemory()
    memory.store_word(8, 0x11223344)

    assert [memory.read_byte(a) for a in range(8, 12)] == [0x44, 0x33, 0x22, 0x11]
    with pytest.raises(MemoryAccessError):
        memory.read_byte(4096)


# ---------------------------------------------------------------- instruction memory


def test_instruction_memory_fetch() -> None:
    program = assemble("addi x1, x0, 1\naddi x2, x0, 2")
    memory = InstructionMemory(program)

    assert memory.end_pc == 8
    assert memory.fetch(4).text == "addi x2, x0, 2"


@pytest.mark.parametrize("pc", [8, 2, -4])
def test_instruction_fetch_outside_program_raises(pc: int) -> None:
    memory = InstructionMemory(assemble("addi x1, x0, 1\naddi x2, x0, 2"))

    with pytest.raises(InstructionFetchError):
        memory.fetch(pc)
