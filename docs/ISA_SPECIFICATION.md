# ISA Specification

Status: **Implemented in Phase 1** (`app/simulation/isa`, `assembler`, `state`, `reference`).
The assembler and the reference interpreter implement exactly this specification. Anything not listed here is rejected with a diagnostic;
it is never silently ignored.

---

## 1. Scope

A 32-bit, integer-only subset of **RISC-V**: 13 instructions.

| Class | Instructions |
|---|---|
| Arithmetic / logical (register) | `ADD`, `SUB`, `AND`, `OR`, `XOR`, `SLT` |
| Arithmetic (immediate) | `ADDI` |
| Memory | `LW`, `SW` |
| Conditional branch | `BEQ`, `BNE`, `BLT`, `BGE` |

---

## 2. Architectural state

| Element | Definition |
|---|---|
| Registers | `x0`–`x31`, 32 bits each. **`x0` always reads 0; writes to `x0` are discarded.** All other registers reset to 0 unless the simulation config provides initial values. |
| PC | 32-bit byte address. Starts at `0x00000000`. Advances by 4. |
| Instruction memory | Separate and read-only. Instruction *i* (0-based, in source order) is at address `4·i`. `end_pc = 4 · (number of instructions)`. |
| Data memory | Separate, **byte-addressed, little-endian**, `data_memory_size` bytes (default 4096; configurable 64–65 536, multiple of 4). Address range `[0, data_memory_size)`. Uninitialised words read as 0. Optional initial contents come from the simulation config (word-aligned address → 32-bit value). |

### 2.1 Value representation

* Registers and memory words hold 32-bit patterns. The engine stores them as unsigned integers in
  `[0, 2^32)`.
* `signed(v)` interprets a pattern as two's complement: `v − 2^32` if `v ≥ 2^31`, else `v`.
* All arithmetic is **modulo 2^32** (wrap-around). Overflow never traps, as in RISC-V.
* `sext12(i)` sign-extends a 12-bit immediate.

---

## 3. Instruction semantics

`R[n]` is register *n*, `M[a]` is the 32-bit word at byte address *a*. All results are taken
modulo 2^32 before being written. Unless stated otherwise, `PC ← PC + 4`.

| Instr. | Format | Syntax | Semantics | Reads | Writes |
|---|---|---|---|---|---|
| `ADD` | R | `add rd, rs1, rs2` | `R[rd] ← R[rs1] + R[rs2]` | rs1, rs2 | rd |
| `SUB` | R | `sub rd, rs1, rs2` | `R[rd] ← R[rs1] − R[rs2]` | rs1, rs2 | rd |
| `AND` | R | `and rd, rs1, rs2` | `R[rd] ← R[rs1] & R[rs2]` | rs1, rs2 | rd |
| `OR` | R | `or rd, rs1, rs2` | `R[rd] ← R[rs1] \| R[rs2]` | rs1, rs2 | rd |
| `XOR` | R | `xor rd, rs1, rs2` | `R[rd] ← R[rs1] ^ R[rs2]` | rs1, rs2 | rd |
| `SLT` | R | `slt rd, rs1, rs2` | `R[rd] ← (signed(R[rs1]) < signed(R[rs2])) ? 1 : 0` | rs1, rs2 | rd |
| `ADDI` | I | `addi rd, rs1, imm` | `R[rd] ← R[rs1] + sext12(imm)` | rs1 | rd |
| `LW` | I | `lw rd, offset(rs1)` | `a ← R[rs1] + sext12(offset)`; check `a`; `R[rd] ← M[a]` | rs1 | rd |
| `SW` | S | `sw rs2, offset(rs1)` | `a ← R[rs1] + sext12(offset)`; check `a`; `M[a] ← R[rs2]` | rs1, rs2 | memory |
| `BEQ` | B | `beq rs1, rs2, target` | `if R[rs1] = R[rs2]: PC ← target` | rs1, rs2 | PC |
| `BNE` | B | `bne rs1, rs2, target` | `if R[rs1] ≠ R[rs2]: PC ← target` | rs1, rs2 | PC |
| `BLT` | B | `blt rs1, rs2, target` | `if signed(R[rs1]) < signed(R[rs2]): PC ← target` | rs1, rs2 | PC |
| `BGE` | B | `bge rs1, rs2, target` | `if signed(R[rs1]) ≥ signed(R[rs2]): PC ← target` | rs1, rs2 | PC |

**Address check** (LW/SW): with `a` computed modulo 2^32, the access is valid iff
`a mod 4 = 0` **and** `a + 4 ≤ data_memory_size`. Otherwise a **memory access fault** is raised:
* `misaligned`: `a mod 4 ≠ 0` (checked first);
* `out_of_bounds`: the aligned word is not inside data memory.

A fault stops execution precisely: the faulting instruction has no effect, and all earlier
instructions have completed.

"Reads" lists the registers used for hazard detection. x0 is excluded from hazard detection
because it is constant.

---

## 4. Assembly language syntax

### 4.1 Lines, comments and whitespace

* One instruction per line. Blank lines are allowed.
* Comments start with `#` or `//` and run to the end of the line.
* Spaces and tabs are interchangeable. Any amount of whitespace is accepted around commas and
  parentheses (`lw x1,8( x2 )` is valid).
* **Mnemonics and register names are case-insensitive.** Labels are case-sensitive.

### 4.2 Registers

* Only `x0` … `x31` (decimal, no leading zeros: `x01` is invalid).
* ABI names (`zero`, `ra`, `sp`, `a0`, …) are **not** supported (intentional limitation, §7).

### 4.3 Immediates

* Decimal (`42`, `-7`, `+3`), hexadecimal (`0x2A`, `-0x10`), binary (`0b1010`).
* The parsed value must be in range for the field:

| Field | Range | Used by |
|---|---|---|
| I-type immediate | −2048 … 2047 | `ADDI`, `LW` offset |
| S-type immediate | −2048 … 2047 | `SW` offset |
| B-type offset | −4096 … 4092, multiple of 4 | numeric branch targets |

A value is range-checked as written. For example, `addi x1, x0, 0xFFF` (4095) is rejected rather
than silently wrapped to −1.

### 4.4 Memory operands

`offset(rs1)` where `offset` is an immediate. The offset may be omitted: `lw x1, (x2)` means
offset 0.

### 4.5 Labels

* Syntax: `identifier:` with `identifier = [A-Za-z_][A-Za-z0-9_]*`.
* A label can stand on its own line or come before an instruction on the same line.
* Several labels may name the same address. A label after the last instruction names `end_pc`
  (branching there ends the program).
* Duplicate labels, and labels that equal a supported mnemonic, a pseudo-instruction name or a
  register name `x0`–`x31` (`add:`, `nop:`, `x5:`), are errors (case-insensitive check).

### 4.6 Branch targets

* A **label** (recommended) or a **numeric byte offset** relative to the branch's own PC
  (`beq x1, x2, -8` means `target = PC − 8`).
* The target must be a multiple of 4 and lie in `[0, end_pc]`. This is checked at assembly time,
  so the PC can never leave the program at run time.

### 4.7 Not supported

Directives (`.text`, `.data`, `.word`, `.globl`, …) and pseudo-instructions (`nop`, `li`, `mv`,
`j`, `ret`, …) are rejected with a specific diagnostic that names the unsupported construct.
Initial data memory is provided through the simulation configuration instead of `.data`.

---

## 5. Diagnostics

The assembler reports **all** errors it can find (not just the first). Each diagnostic has a
1-based line, a 1-based `column`, an **exclusive** `end_column` (the marked text is
`line[column-1 : end_column-1]`; a tab counts as one column), a stable code and a
human-readable message. Lines with errors still occupy an instruction slot, so label addresses
and later diagnostics match the source as written.

| Code | Example trigger |
|---|---|
| `unknown_mnemonic` | `mul x1, x2, x3` (with a "did you mean" hint for near misses such as `addd`) |
| `unsupported_instruction` | `jal x1, 8`: a real RISC-V instruction outside the supported subset |
| `unsupported_directive` | `.data` |
| `unsupported_pseudo_instruction` | `li x1, 5` |
| `operand_count` | `add x1, x2` |
| `invalid_register` | `add x1, x2, x32` · `add x1, x2, a0` |
| `invalid_immediate` | `addi x1, x0, 12abc` |
| `immediate_out_of_range` | `addi x1, x0, 4096` |
| `invalid_memory_operand` | `lw x1, x2` · `lw x1, 4[x2]` |
| `invalid_label` | `1loop:` · `add:` |
| `duplicate_label` | two `loop:` definitions |
| `undefined_label` | `beq x1, x2, nowhere` |
| `invalid_branch_target` | `beq x1, x2, @@` (neither a label nor a number) |
| `branch_offset_invalid` | `beq x1, x2, 6` (not a multiple of 4) or out of range |
| `branch_target_outside_program` | `beq x1, x2, 400` in a 3-instruction program |
| `syntax_error` | missing comma (`add x1 x2 x3`), empty operand (`add x1,, x3`), `:` after an instruction |
| `empty_program` | no instructions |
| `program_too_large` | more than 1024 instructions |

---

## 6. Program execution model

1. PC = 0. Registers and data memory hold their initial values.
2. Repeat: if `PC == end_pc`, **halt** (normal termination). Otherwise execute the instruction at
   PC as specified in §3.
3. A memory fault stops execution with status `faulted`.
4. A configurable step limit (reference interpreter: default 10 000 instructions, maximum
   100 000) guards against infinite loops. Reaching it stops execution with status
   `limit_exceeded`. Execution is never truncated silently.

Branch targets are validated to be in `[0, end_pc]`, so step 2 covers every way a program can end
normally.

### 6.1 Reference interpreter results

* `steps` counts instructions that **completed**. A faulting instruction appears as the last
  trace entry (with `fault` set, no register or memory change, and `next_pc == pc`) but is not
  counted.
* The final memory image lists only **non-zero** words, in address order, so "never written" and
  "written with 0" compare equal. This is the form used for architectural-equivalence checks.
* Each trace entry records the PC, the next PC, the register write (old, new, and whether it was
  a discarded x0 write), the memory read or write (old and new), the branch outcome, and a
  plain-language explanation built from the actual values (for example
  `x3 = x1 + x2 = 2147483647 + 1 = -2147483648 (signed overflow: ...)`).
  `format_trace()` renders a whole run as text.

---

## 7. Intentional limitations

| Limitation | Reason |
|---|---|
| No `LUI`, `AUIPC`, `JAL`, `JALR`, shifts, unsigned compares, byte/half-word memory access, `ECALL`/`EBREAK`, CSRs | Outside the required subset. The design (opcode table in `app/simulation/isa`) allows adding them later without touching pipeline logic. |
| No machine-code encoding | Instructions are kept as decoded fields. IF predecode (PIPELINE_DESIGN §5.1) relies on the fixed bit positions of RISC-V fields, which the model represents directly. |
| No ABI register names, directives or pseudo-instructions | Keeps the parser small and diagnostics precise. Explicit errors tell the student what to write instead. |
| Maximum 1024 instructions; data memory ≤ 64 KiB | Bounded snapshot sizes for an interactive tool. |
| Separate instruction and data memories | Standard for the five-stage teaching pipeline. Removes structural hazards; self-modifying code is impossible. |
