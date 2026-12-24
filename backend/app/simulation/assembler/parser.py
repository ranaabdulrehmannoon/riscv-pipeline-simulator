"""Two-pass assembler for the supported RISC-V subset (ISA_SPECIFICATION section 4).

Pass 1 parses every line, validates operands and records label addresses.
Pass 2 resolves branch targets once every label (including forward
references) is known. All diagnostics from both passes are collected and
reported together.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from app.simulation.assembler.diagnostics import AssemblyError, Diagnostic, DiagnosticCode
from app.simulation.assembler.program import Instruction, Program
from app.simulation.isa.opcodes import (
    BRANCH_OFFSET_MAX,
    BRANCH_OFFSET_MIN,
    IMM12_MAX,
    IMM12_MIN,
    INSTRUCTION_BYTES,
    MAX_PROGRAM_INSTRUCTIONS,
    NUM_REGISTERS,
    OPCODE_SPECS,
    Opcode,
    OperandSyntax,
)
from app.simulation.isa.values import format_hex

_IDENTIFIER: Final = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_REGISTER: Final = re.compile(r"[xX](0|[1-9][0-9]*)\Z")
_REGISTER_LEADING_ZERO: Final = re.compile(r"[xX]0[0-9]+\Z")
_IMMEDIATE: Final = re.compile(r"[+-]?(?:0[xX][0-9a-fA-F]+|0[bB][01]+|[0-9]+)\Z")
_LABEL_DEFINITION: Final = re.compile(r"\s*([^\s:,()]+)\s*:")
_MEMORY_OPERAND: Final = re.compile(r"(?P<offset>[^()]*)\((?P<base>[^()]*)\)\s*\Z")
_LINE_BREAK: Final = re.compile(r"\r\n|\r|\n")
_COMMENT_MARKERS: Final = ("#", "//")

_ABI_REGISTERS: Final = MappingProxyType(
    {
        "zero": 0,
        "ra": 1,
        "sp": 2,
        "gp": 3,
        "tp": 4,
        "t0": 5,
        "t1": 6,
        "t2": 7,
        "s0": 8,
        "fp": 8,
        "s1": 9,
        **{f"a{i}": 10 + i for i in range(8)},
        **{f"s{i}": 16 + i for i in range(2, 12)},
        **{f"t{i}": 25 + i for i in range(3, 7)},
    }
)

_PSEUDO_INSTRUCTIONS: Final = frozenset(
    {
        "nop", "li", "la", "mv", "not", "neg", "j", "jr", "ret", "call", "tail",
        "beqz", "bnez", "blez", "bgez", "bltz", "bgtz", "bgt", "ble", "bgtu", "bleu",
        "seqz", "snez", "sltz", "sgtz",
    }
)  # fmt: skip

_UNSUPPORTED_RISCV: Final = frozenset(
    {
        "lui", "auipc", "jal", "jalr", "bltu", "bgeu", "lb", "lh", "lbu", "lhu", "sb", "sh",
        "slti", "sltiu", "xori", "ori", "andi", "slli", "srli", "srai", "sll", "srl", "sra",
        "sltu", "fence", "ecall", "ebreak",
    }
)  # fmt: skip

_MNEMONICS: Final = tuple(op.value for op in Opcode)


@dataclass(frozen=True, slots=True)
class _Token:
    """A piece of source text and its 0-based start index within its line."""

    text: str
    start: int

    @property
    def column(self) -> int:
        return self.start + 1

    @property
    def end_column(self) -> int:
        return self.start + max(len(self.text), 1) + 1


@dataclass(frozen=True, slots=True)
class _ParsedInstruction:
    """Pass-1 result: everything except the resolved branch target."""

    slot: int
    line: int
    opcode: Opcode
    rd: int | None
    rs1: int | None
    rs2: int | None
    imm: int | None
    target: _Token | None
    target_is_label: bool
    source_text: str

    @property
    def pc(self) -> int:
        return self.slot * INSTRUCTION_BYTES


def assemble(source: str) -> Program:
    """Assemble ``source`` into a :class:`Program`.

    Raises:
        AssemblyError: with every diagnostic found, if the program is invalid.
    """
    return _Assembler(source).run()


def _strip_comment(line: str) -> str:
    cut = len(line)
    for marker in _COMMENT_MARKERS:
        index = line.find(marker)
        if index != -1:
            cut = min(cut, index)
    return line[:cut]


def _parse_integer(text: str) -> int:
    """Parse text already validated by ``_IMMEDIATE``."""
    sign = -1 if text.startswith("-") else 1
    body = text.lstrip("+-").lower()
    if body.startswith("0x"):
        magnitude = int(body[2:], 16)
    elif body.startswith("0b"):
        magnitude = int(body[2:], 2)
    else:
        magnitude = int(body, 10)
    return sign * magnitude


def _is_reserved_name(name: str) -> bool:
    lowered = name.lower()
    if lowered in _MNEMONICS or lowered in _PSEUDO_INSTRUCTIONS:
        return True
    match = _REGISTER.match(name)
    return match is not None and int(match.group(1)) < NUM_REGISTERS


def _normalise(
    opcode: Opcode,
    rd: int | None,
    rs1: int | None,
    rs2: int | None,
    imm: int | None,
    target: str | None,
) -> str:
    syntax = OPCODE_SPECS[opcode].syntax
    name = opcode.value
    match syntax:
        case OperandSyntax.REG_REG_REG:
            return f"{name} x{rd}, x{rs1}, x{rs2}"
        case OperandSyntax.REG_REG_IMM:
            return f"{name} x{rd}, x{rs1}, {imm}"
        case OperandSyntax.LOAD:
            return f"{name} x{rd}, {imm}(x{rs1})"
        case OperandSyntax.STORE:
            return f"{name} x{rs2}, {imm}(x{rs1})"
        case OperandSyntax.BRANCH:
            return f"{name} x{rs1}, x{rs2}, {target}"


class _Assembler:
    def __init__(self, source: str) -> None:
        self._source = source
        self._diagnostics: list[Diagnostic] = []
        self._labels: dict[str, int] = {}
        self._label_lines: dict[str, int] = {}
        self._parsed: list[_ParsedInstruction] = []
        # Every instruction line occupies a slot, even if it has errors, so that
        # label addresses and later diagnostics match what the student wrote.
        self._slot_count = 0
        self._too_large_reported = False

    # ------------------------------------------------------------------ driver

    def run(self) -> Program:
        for line_number, raw_line in enumerate(_LINE_BREAK.split(self._source), start=1):
            self._parse_line(raw_line, line_number)

        if self._slot_count == 0:
            self._error(
                1,
                _Token("", 0),
                DiagnosticCode.EMPTY_PROGRAM,
                "The program contains no instructions.",
            )

        instructions = self._resolve_branches()

        if self._diagnostics:
            ordered = sorted(self._diagnostics, key=lambda d: (d.line, d.column))
            raise AssemblyError(tuple(ordered))

        return Program(
            instructions=tuple(instructions),
            labels=MappingProxyType(dict(self._labels)),
            source=self._source,
        )

    # ------------------------------------------------------------------ helpers

    def _error(self, line: int, token: _Token, code: DiagnosticCode, message: str) -> None:
        self._error_span(line, token.column, token.end_column, code, message)

    def _error_span(
        self, line: int, column: int, end_column: int, code: DiagnosticCode, message: str
    ) -> None:
        self._diagnostics.append(Diagnostic(line, column, end_column, code, message))

    # ------------------------------------------------------------------ pass 1

    def _parse_line(self, raw_line: str, line: int) -> None:
        code = _strip_comment(raw_line)
        position = 0
        while (match := _LABEL_DEFINITION.match(code, position)) is not None:
            self._define_label(_Token(match.group(1), match.start(1)), line)
            position = match.end()

        rest = code[position:]
        if not rest.strip():
            return
        start = position + (len(rest) - len(rest.lstrip()))
        self._parse_instruction(code[start:].rstrip(), start, line)

    def _define_label(self, token: _Token, line: int) -> None:
        name = token.text
        if _IDENTIFIER.match(name) is None:
            self._error(
                line,
                token,
                DiagnosticCode.INVALID_LABEL,
                f"'{name}' is not a valid label: labels must start with a letter or '_' "
                "and contain only letters, digits and '_'.",
            )
        elif _is_reserved_name(name):
            self._error(
                line,
                token,
                DiagnosticCode.INVALID_LABEL,
                f"'{name}' is an instruction or register name and cannot be used as a label.",
            )
        elif name in self._labels:
            self._error(
                line,
                token,
                DiagnosticCode.DUPLICATE_LABEL,
                f"Label '{name}' is already defined on line {self._label_lines[name]}.",
            )
        else:
            self._labels[name] = self._slot_count * INSTRUCTION_BYTES
            self._label_lines[name] = line

    def _parse_instruction(self, text: str, offset: int, line: int) -> None:
        slot = self._slot_count
        self._slot_count += 1
        if self._slot_count > MAX_PROGRAM_INSTRUCTIONS and not self._too_large_reported:
            self._too_large_reported = True
            self._error(
                line,
                _Token(text, offset),
                DiagnosticCode.PROGRAM_TOO_LARGE,
                f"Programs are limited to {MAX_PROGRAM_INSTRUCTIONS} instructions.",
            )

        mnemonic_match = re.match(r"\S+", text)
        if mnemonic_match is None:  # pragma: no cover - caller guarantees non-blank text
            raise AssertionError("instruction text must not be blank")
        mnemonic = _Token(mnemonic_match.group(0), offset)
        operand_text = text[mnemonic_match.end() :]
        operand_offset = offset + mnemonic_match.end()

        colon = text.find(":")
        if colon != -1:
            self._error(
                line,
                _Token(":", offset + colon),
                DiagnosticCode.SYNTAX_ERROR,
                "Unexpected ':'. Labels must appear at the start of a line, "
                "before the instruction.",
            )
            return

        opcode = self._parse_mnemonic(mnemonic, line)
        if opcode is None:
            return

        spec = OPCODE_SPECS[opcode]
        operands = self._split_operands(operand_text, operand_offset, line)
        if operands is None:
            return
        expected = spec.syntax.operand_count
        if len(operands) != expected:
            self._report_operand_count(mnemonic, operands, expected, spec.template, line)
            return

        self._parse_operands(slot, line, opcode, spec.syntax, operands, text)

    def _parse_mnemonic(self, token: _Token, line: int) -> Opcode | None:
        name = token.text.lower()
        if name.startswith("."):
            self._error(
                line,
                token,
                DiagnosticCode.UNSUPPORTED_DIRECTIVE,
                f"Assembler directive '{token.text}' is not supported. Write instructions "
                "only; initial data memory is set in the simulation configuration.",
            )
            return None
        if name in _PSEUDO_INSTRUCTIONS:
            self._error(
                line,
                token,
                DiagnosticCode.UNSUPPORTED_PSEUDO_INSTRUCTION,
                f"Pseudo-instruction '{token.text}' is not supported. Write the base "
                "instruction instead (e.g. 'addi x1, x0, 5' instead of 'li x1, 5').",
            )
            return None
        if name in _UNSUPPORTED_RISCV:
            self._error(
                line,
                token,
                DiagnosticCode.UNSUPPORTED_INSTRUCTION,
                f"'{token.text}' is a RISC-V instruction outside the supported subset "
                f"({', '.join(m.upper() for m in _MNEMONICS)}).",
            )
            return None
        try:
            return Opcode(name)
        except ValueError:
            suggestion = difflib.get_close_matches(name, _MNEMONICS, n=1)
            hint = f" Did you mean '{suggestion[0]}'?" if suggestion else ""
            self._error(
                line,
                token,
                DiagnosticCode.UNKNOWN_MNEMONIC,
                f"Unknown instruction '{token.text}'.{hint}",
            )
            return None

    def _split_operands(self, text: str, offset: int, line: int) -> list[_Token] | None:
        if not text.strip():
            return []
        tokens: list[_Token] = []
        cursor = 0
        valid = True
        for part in text.split(","):
            leading = len(part) - len(part.lstrip())
            token = _Token(part.strip(), offset + cursor + leading)
            if not token.text:
                valid = False
                self._error(
                    line,
                    _Token(",", offset + max(cursor - 1, 0)),
                    DiagnosticCode.SYNTAX_ERROR,
                    "Empty operand: check for a doubled, leading or trailing comma.",
                )
            tokens.append(token)
            cursor += len(part) + 1
        return tokens if valid else None

    def _report_operand_count(
        self,
        mnemonic: _Token,
        operands: list[_Token],
        expected: int,
        template: str,
        line: int,
    ) -> None:
        if len(operands) < expected:
            for token in operands:
                if any(ch.isspace() for ch in token.text):
                    self._error(
                        line,
                        token,
                        DiagnosticCode.SYNTAX_ERROR,
                        f"Missing comma between operands in '{token.text}'. Expected: {template}.",
                    )
                    return
        if operands:
            column = operands[0].column
            end_column = operands[-1].start + len(operands[-1].text) + 1
        else:
            column, end_column = mnemonic.column, mnemonic.end_column
        self._error_span(
            line,
            column,
            end_column,
            DiagnosticCode.OPERAND_COUNT,
            f"'{mnemonic.text}' expects {expected} operands ({template}) "
            f"but {len(operands)} {'was' if len(operands) == 1 else 'were'} given.",
        )

    def _parse_operands(
        self,
        slot: int,
        line: int,
        opcode: Opcode,
        syntax: OperandSyntax,
        operands: list[_Token],
        source_text: str,
    ) -> None:
        rd = rs1 = rs2 = imm = None
        target: _Token | None = None
        target_is_label = False
        ok = True

        def register(token: _Token) -> int | None:
            nonlocal ok
            value = self._parse_register(token, line)
            ok = ok and value is not None
            return value

        def immediate(token: _Token, description: str) -> int | None:
            nonlocal ok
            value = self._parse_immediate(token, line, IMM12_MIN, IMM12_MAX, description)
            ok = ok and value is not None
            return value

        def memory(token: _Token) -> tuple[int | None, int | None]:
            nonlocal ok
            parsed = self._parse_memory_operand(token, line)
            if parsed is None:
                ok = False
                return None, None
            offset_value, base = parsed
            ok = ok and offset_value is not None and base is not None
            return offset_value, base

        match syntax:
            case OperandSyntax.REG_REG_REG:
                rd, rs1, rs2 = (register(t) for t in operands)
            case OperandSyntax.REG_REG_IMM:
                rd = register(operands[0])
                rs1 = register(operands[1])
                imm = immediate(operands[2], "Immediate")
            case OperandSyntax.LOAD:
                rd = register(operands[0])
                imm, rs1 = memory(operands[1])
            case OperandSyntax.STORE:
                rs2 = register(operands[0])
                imm, rs1 = memory(operands[1])
            case OperandSyntax.BRANCH:
                rs1 = register(operands[0])
                rs2 = register(operands[1])
                target = operands[2]
                if _IMMEDIATE.match(target.text):
                    imm = self._parse_branch_offset(target, line)
                    ok = ok and imm is not None
                elif _IDENTIFIER.match(target.text):
                    target_is_label = True
                else:
                    ok = False
                    self._error(
                        line,
                        target,
                        DiagnosticCode.INVALID_BRANCH_TARGET,
                        f"'{target.text}' is not a valid branch target: use a label "
                        "or a byte offset such as -8.",
                    )

        if ok:
            self._parsed.append(
                _ParsedInstruction(
                    slot=slot,
                    line=line,
                    opcode=opcode,
                    rd=rd,
                    rs1=rs1,
                    rs2=rs2,
                    imm=imm,
                    target=target,
                    target_is_label=target_is_label,
                    source_text=source_text,
                )
            )

    def _parse_register(self, token: _Token, line: int) -> int | None:
        text = token.text
        match = _REGISTER.match(text)
        if match is not None and int(match.group(1)) < NUM_REGISTERS:
            return int(match.group(1))

        lowered = text.lower()
        if lowered in _ABI_REGISTERS:
            message = (
                f"ABI register name '{text}' is not supported; "
                f"write x{_ABI_REGISTERS[lowered]} instead."
            )
        elif _REGISTER_LEADING_ZERO.match(text):
            message = (
                f"'{text}' is not a valid register name; write registers without "
                f"leading zeros (x{int(text[1:])})."
            )
        elif match is not None:
            message = f"'{text}' does not exist; registers are x0 to x31."
        elif _IMMEDIATE.match(text):
            message = f"Expected a register (x0 to x31) but found the number '{text}'."
        else:
            message = f"'{text}' is not a valid register; use x0 to x31."
        self._error(line, token, DiagnosticCode.INVALID_REGISTER, message)
        return None

    def _parse_immediate(
        self, token: _Token, line: int, low: int, high: int, description: str
    ) -> int | None:
        text = token.text
        if _IMMEDIATE.match(text) is None:
            if _REGISTER.match(text):
                message = f"Expected an immediate value but found register '{text}'."
            else:
                message = (
                    f"'{text}' is not a valid immediate; use decimal (-12), "
                    "hexadecimal (0x1F) or binary (0b101)."
                )
            self._error(line, token, DiagnosticCode.INVALID_IMMEDIATE, message)
            return None
        value = _parse_integer(text)
        if not low <= value <= high:
            self._error(
                line,
                token,
                DiagnosticCode.IMMEDIATE_OUT_OF_RANGE,
                f"{description} {value} is out of range; it must be between "
                f"{low} and {high} (12-bit signed).",
            )
            return None
        return value

    def _parse_memory_operand(
        self, token: _Token, line: int
    ) -> tuple[int | None, int | None] | None:
        match = _MEMORY_OPERAND.match(token.text)
        if match is None:
            self._error(
                line,
                token,
                DiagnosticCode.INVALID_MEMORY_OPERAND,
                f"Expected a memory operand of the form offset(rs1), e.g. 8(x2), "
                f"but found '{token.text}'.",
            )
            return None

        def sub_token(group: str) -> _Token:
            raw = match.group(group)
            leading = len(raw) - len(raw.lstrip())
            return _Token(raw.strip(), token.start + match.start(group) + leading)

        offset_token = sub_token("offset")
        base_token = sub_token("base")

        offset_value: int | None = 0
        if offset_token.text:
            offset_value = self._parse_immediate(offset_token, line, IMM12_MIN, IMM12_MAX, "Offset")
        if not base_token.text:
            self._error(
                line,
                token,
                DiagnosticCode.INVALID_MEMORY_OPERAND,
                "Missing base register inside the parentheses, e.g. 8(x2).",
            )
            return offset_value, None
        return offset_value, self._parse_register(base_token, line)

    def _parse_branch_offset(self, token: _Token, line: int) -> int | None:
        value = _parse_integer(token.text)
        if value % INSTRUCTION_BYTES != 0:
            self._error(
                line,
                token,
                DiagnosticCode.BRANCH_OFFSET_INVALID,
                f"Branch offset {value} is not a multiple of 4 (every instruction is 4 bytes).",
            )
            return None
        if not BRANCH_OFFSET_MIN <= value <= BRANCH_OFFSET_MAX:
            self._error(
                line,
                token,
                DiagnosticCode.BRANCH_OFFSET_INVALID,
                f"Branch offset {value} is out of range; it must be between "
                f"{BRANCH_OFFSET_MIN} and {BRANCH_OFFSET_MAX}.",
            )
            return None
        return value

    # ------------------------------------------------------------------ pass 2

    def _resolve_branches(self) -> list[Instruction]:
        end_pc = self._slot_count * INSTRUCTION_BYTES
        instructions: list[Instruction] = []
        for parsed in self._parsed:
            imm = parsed.imm
            target_pc: int | None = None
            label_name: str | None = None
            if parsed.target is not None:
                if parsed.target_is_label:
                    label_name = parsed.target.text
                    resolved = self._resolve_label(parsed, parsed.target)
                    if resolved is None:
                        continue
                    target_pc = resolved
                    imm = target_pc - parsed.pc
                else:
                    if imm is None:  # pragma: no cover - guaranteed by pass 1
                        raise AssertionError("numeric branch without offset")
                    target_pc = parsed.pc + imm
                    if not 0 <= target_pc <= end_pc:
                        self._error(
                            parsed.line,
                            parsed.target,
                            DiagnosticCode.BRANCH_TARGET_OUTSIDE_PROGRAM,
                            f"Branch target {format_hex(target_pc)} (PC "
                            f"{format_hex(parsed.pc)} {imm:+d}) is outside the program; "
                            f"valid targets are {format_hex(0)} to {format_hex(end_pc)}.",
                        )
                        continue

            target_text = label_name if label_name is not None else str(imm)
            instructions.append(
                Instruction(
                    id=parsed.slot,
                    pc=parsed.pc,
                    opcode=parsed.opcode,
                    rd=parsed.rd,
                    rs1=parsed.rs1,
                    rs2=parsed.rs2,
                    imm=imm,
                    target_label=label_name,
                    target_pc=target_pc,
                    text=_normalise(
                        parsed.opcode, parsed.rd, parsed.rs1, parsed.rs2, imm, target_text
                    ),
                    source_text=parsed.source_text,
                    line=parsed.line,
                )
            )
        return instructions

    def _resolve_label(self, parsed: _ParsedInstruction, token: _Token) -> int | None:
        name = token.text
        if name not in self._labels:
            suggestion = difflib.get_close_matches(name, list(self._labels), n=1)
            hint = f" Did you mean '{suggestion[0]}'?" if suggestion else ""
            self._error(
                parsed.line,
                token,
                DiagnosticCode.UNDEFINED_LABEL,
                f"Label '{name}' is not defined.{hint}",
            )
            return None
        target = self._labels[name]
        offset = target - parsed.pc
        if not BRANCH_OFFSET_MIN <= offset <= BRANCH_OFFSET_MAX:
            self._error(
                parsed.line,
                token,
                DiagnosticCode.BRANCH_OFFSET_INVALID,
                f"Label '{name}' is {offset} bytes away; branch offsets must be between "
                f"{BRANCH_OFFSET_MIN} and {BRANCH_OFFSET_MAX}.",
            )
            return None
        return target
