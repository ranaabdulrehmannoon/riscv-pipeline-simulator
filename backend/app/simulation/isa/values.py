"""32-bit value helpers (ISA_SPECIFICATION section 2.1).

Registers and memory words are stored as unsigned integers in ``[0, 2**32)``.
Signed views are computed on demand with two's-complement interpretation.
"""

WORD_BITS = 32
WORD_MASK = (1 << WORD_BITS) - 1
SIGN_BIT = 1 << (WORD_BITS - 1)
SIGNED_MIN = -SIGN_BIT
UNSIGNED_MAX = WORD_MASK


def to_u32(value: int) -> int:
    """Reduce any integer to its 32-bit pattern (modulo 2**32)."""
    return value & WORD_MASK


def to_signed(value: int) -> int:
    """Interpret a 32-bit pattern as a two's-complement signed integer."""
    pattern = value & WORD_MASK
    return pattern - (1 << WORD_BITS) if pattern & SIGN_BIT else pattern


def fits_signed(value: int, bits: int) -> bool:
    """Whether ``value`` is representable as a ``bits``-wide signed integer."""
    return -(1 << (bits - 1)) <= value < (1 << (bits - 1))


def is_valid_word_input(value: int) -> bool:
    """Whether ``value`` is acceptable as an initial 32-bit value (signed or unsigned form)."""
    return SIGNED_MIN <= value <= UNSIGNED_MAX


def format_hex(value: int) -> str:
    """Format a 32-bit pattern as ``0x`` followed by 8 upper-case hex digits."""
    return f"0x{value & WORD_MASK:08X}"
