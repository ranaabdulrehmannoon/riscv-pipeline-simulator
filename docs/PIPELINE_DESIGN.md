# Pipeline Design

Status: **Fully implemented** (Phase 2: sections 2-4 and 6-9; Phase 3: section 5, branch
prediction, ID/EX/MEM resolution, recovery and wrong-path tracking) in
`app/simulation/pipeline`, `app/simulation/hazards` and `app/simulation/prediction`. This document is the normative definition of the
micro-architecture. The engine and its golden-timing tests must match it exactly. Any change is
made here first.

Related: [SIMULATION_RULES](SIMULATION_RULES.md) (precise rules and metrics) ·
[ISA_SPECIFICATION](ISA_SPECIFICATION.md) (architectural semantics) ·
[SYSTEM_ARCHITECTURE](SYSTEM_ARCHITECTURE.md)

---

## 1. Overview

A classic five-stage, single-issue, in-order RISC-V pipeline (in the style of
Patterson & Hennessy) with:

* separate instruction and data memories (Harvard; no structural hazards);
* a split-cycle register file (write in the first half, read in the second);
* optional forwarding (EX/MEM→EX, MEM/WB→EX, plus EX/MEM→ID when branches resolve in ID);
* a hazard detection unit in ID;
* branch prediction in IF, with a configurable resolution stage (ID, **EX** (default), or MEM);
* flush and redirect on misprediction.

```
          IF/ID        ID/EX         EX/MEM        MEM/WB
  ┌────┐   ║   ┌────┐   ║   ┌────┐    ║   ┌─────┐   ║   ┌────┐
  │ IF │──►║──►│ ID │──►║──►│ EX │───►║──►│ MEM │──►║──►│ WB │
  └─┬──┘   ║   └─┬──┘   ║   └─┬──┘    ║   └──┬──┘   ║   └─┬──┘
    │ predecode  │ regs │     │ ALU   ║      │ data ║     │ reg write
    │ + predict  │ read │     │ fwd   ║      │ mem  ║     │ (1st half)
    │            │ HDU  │     │ muxes ║      │      ║     │
    ▲            ▲      │     ▲──────EX/MEM──┘      ║     │
    │            │      │     ▲──────────────MEM/WB─┘     │
    │            └──────┴─────────── split-cycle reg file ◄┘
    └──────── PC select: predicted next PC / redirect on mispredict
```

Stage indices used in formulas: **IF = 0, ID = 1, EX = 2, MEM = 3, WB = 4.**

---

## 2. Timing convention

* Cycles are numbered from **1**. Cycle 1 is the cycle in which the first instruction is fetched.
* Snapshot 0 is the reset state: empty pipeline, PC = 0, initial registers and memory.
* All pipeline registers and the PC are edge-triggered. They latch **at the end of a cycle**.
* **Snapshot *n*** shows:
  * which instruction occupies each stage **during** cycle *n*;
  * the events that happened during cycle *n*;
  * the pipeline-register contents latched **at the end** of cycle *n*;
  * the register file and data memory **at the end** of cycle *n*.
* An instruction with no stalls occupies IF, ID, EX, MEM and WB in cycles *f*, *f*+1, … *f*+4,
  where *f* is its fetch cycle.
* **Split-cycle register file.** WB writes during the first half of a cycle and ID reads during
  the second half. A value written in WB in cycle *n* is visible to an ID read in the same cycle
  *n*.
* **Results become available** at the end of the stage that produces them. An ALU result is
  available at the end of EX (latched into EX/MEM). A loaded value is available at the end of MEM
  (latched into MEM/WB).

---

## 3. Stages and pipeline registers

| Stage | Work in the cycle | Latches into |
|---|---|---|
| **IF** | If `PC < end_pc`: fetch the instruction at PC. Predecode it. If it is a branch: compute `target = PC + imm_B` and consult the predictor; the predicted next PC is `target` (taken) or `PC + 4` (not taken). Otherwise the next PC is `PC + 4`. If `PC == end_pc`: fetch nothing. | IF/ID: dynamic instruction, PC, prediction record |
| **ID** | Decode. The hazard detection unit decides stall / no stall. If no stall: read source registers (after this cycle's WB write). In **ID-resolution** mode, branches also compare operands here (with EX/MEM→ID forwarding) and resolve. | ID/EX: decoded fields, register values read, control signals |
| **EX** | The forwarding unit selects operands. ALU operation / effective address (`rs1 + imm`) / branch comparison. In **EX-resolution** mode the branch resolves here. The store data (`rs2`) is also selected here and carried forward. | EX/MEM: ALU result or address, store data, branch outcome, `rd` |
| **MEM** | `LW`: read data memory. `SW`: write data memory. Alignment and bounds checks (a violation is a precise fault). In **MEM-resolution** mode the branch (whose comparison was computed in EX) resolves here. | MEM/WB: ALU result or loaded data, `rd` |
| **WB** | Write `rd` (if any, and not x0) in the first half-cycle. The instruction **retires**. | — |

A pipeline register holds one of the following:
* an **instruction** (the latched fields of one dynamic instruction);
* a **bubble** with a reason (`stall` or `flush`);
* **empty** (nothing has entered yet, the pipeline is draining, or the fetch was past the end).

Bubbles and empty slots perform no work and have no side effects.

---

## 4. Data hazards

### 4.1 Definitions

For the instruction *C* in ID (the consumer):

* `reads(C)` is the set of source registers *C* actually reads, **excluding x0**. ADDI and LW read
  `rs1`. R-type instructions, SW and branches read `rs1` and `rs2`.
* `need(C)` is the stage whose input must hold the value:
  * **ID** if *C* is a branch and the resolution stage is ID;
  * **EX** otherwise. This includes SW's store data: the value is selected in EX and carried to
    MEM. The WB→MEM store-data path is intentionally not modelled (SIMULATION_RULES R-D6).
* `P_EX` is the instruction currently in EX (held in ID/EX) and `P_MEM` the one currently in MEM
  (held in EX/MEM). A producer *writes r* if its `rd == r` and `r != 0`.

### 4.2 Hazard detection unit (in ID): stall conditions

**Forwarding enabled**

| `need(C)` | Stall if… | Typical name |
|---|---|---|
| EX | `P_EX` is a **load** and writes some `r ∈ reads(C)` | load-use hazard |
| ID | `P_EX` writes some `r ∈ reads(C)` (any instruction type), **or** `P_MEM` is a **load** and writes some `r ∈ reads(C)` | branch-operand hazard |

**Forwarding disabled**

| `need(C)` | Stall if… |
|---|---|
| EX or ID | `P_EX` writes some `r ∈ reads(C)`, **or** `P_MEM` writes some `r ∈ reads(C)` |

Without forwarding, values reach the consumer only through the register file. The
split-cycle register file means a producer in WB does not cause a stall.

**Responsible instruction.** When several producers match, the stall is attributed to the youngest
one (`P_EX` before `P_MEM`), because it holds the newest value of the register.

**Effect of a stall** (applied at the end of the cycle): the PC and IF/ID keep their values (the
instructions in IF and ID are held), and a `stall` bubble is latched into ID/EX. The hazard
condition is evaluated again in the next cycle, so multi-cycle stalls come from repeated
evaluation, never from a stored counter. An instruction held in IF keeps its sequence number:
it is one dynamic instruction occupying IF for several cycles, not a re-fetch.

**Recorded data** (Phase 2). Every cycle, the hazard detection unit emits one `hazard` event
per RAW dependency of the instruction in ID: kind `ex_dependency`, `load_use` or
`mem_dependency`, the registers, the producer and the resolution (`forward` with the path that
will deliver the value, or `stall`). A stalling cycle also emits a `stall` event naming the
stalled instruction, the responsible producer and its stage, the registers, the reason
(`load_use` or `no_forwarding`), `remaining_cycles` (stall cycles still needed from this cycle,
derived from where the producer is now; tests check it against the stalls that actually
happen), the held instructions, the held registers (`PC`, `IF/ID`) and where the bubble goes
(`ID/EX`). A register written by both the EX and the MEM instruction is attributed only to the
EX one, because it shadows the older value.

### 4.3 Resulting stall counts (derived, not hard-coded)

Distance *d* means the producer is *d* instructions older than the consumer, with nothing in
between that stalls.

| Producer → consumer | Forwarding on, `need = EX` | Forwarding on, `need = ID` | Forwarding off |
|---|---|---|---|
| ALU, d = 1 | 0 | 1 | 2 |
| ALU, d = 2 | 0 | 0 | 1 |
| LW, d = 1 | 1 | 2 | 2 |
| LW, d = 2 | 0 | 1 | 1 |
| any, d ≥ 3 | 0 | 0 | 0 |

These numbers follow from the rules in §4.2. The golden-timing tests check them.

### 4.4 Forwarding unit

Operands for the instruction in **EX**, for each `r ∈ reads`, in priority order:

1. **EX/MEM → EX** (the "EX-to-EX" forward from the instruction one ahead): if EX/MEM holds an
   instruction that writes `r`, use its ALU result. If that instruction is a load, this is a
   simulator invariant violation, because the hazard detection unit must already have stalled
   (raises `SimulationInvariantError`).
2. **MEM/WB → EX** (the "MEM-to-EX" forward from the instruction two ahead): if MEM/WB holds an
   instruction that writes `r`, use its ALU result or its loaded data.
3. Otherwise, use the value read from the register file in ID (carried in ID/EX).

The newest producer wins (rule 1 before rule 2). This is the standard double-data-hazard
priority.

Operands for a branch resolving in **ID** (ID-resolution mode, forwarding on):

1. **EX/MEM → ID**: if EX/MEM holds a non-load instruction that writes `r`, use its ALU result.
2. Otherwise, use the register file read. A producer in WB is already visible because of the
   split-cycle write.

Forwarding disabled: the forwarding unit always returns the register file value (path `REG`).

Every non-`REG` selection is recorded as a `forward` event (consumer, operand, register, value,
path, producer).

---

## 5. Control hazards

### 5.1 Prediction in IF (target availability)

No branch target buffer (BTB) is modelled. Instead, IF **predecodes** the fetched word. RISC-V
places the opcode and the B-type immediate bits in fixed positions, so IF can recognise a
conditional branch and compute `target = PC + imm_B` with a dedicated adder in the same cycle.
The predictor then supplies the direction:

* predicted taken → next PC = `target`;
* predicted not taken → next PC = `PC + 4`.

Consequently a **correct prediction costs zero cycles** in every predictor mode (including
predicted-taken branches). This is a documented modelling choice, explained further in
SIMULATION_RULES R-C1. The prediction record (direction, predicted next PC, predictor state
read) is stored with the dynamic instruction.

### 5.2 Resolution

The branch's actual direction is computed from its operands:

| Resolution stage *R* | Comparison computed in | Redirect and flush applied at end of cycle in which the branch is in | Stages flushed |
|---|---|---|---|
| ID | ID (EX/MEM→ID forwarding, §4.4) | ID | IF (1) |
| **EX** (default) | EX (normal forwarding) | EX | IF, ID (2) |
| MEM | EX (normal forwarding); latched in EX/MEM | MEM | IF, ID, EX (3) |

In the resolution cycle:

1. `actual_next_pc = target` if the branch is taken, else `pc + 4`.
2. **Direction correctness** (used for accuracy) is `predicted_taken == actual_taken`.
3. **Redirect needed** if `predicted_next_pc != actual_next_pc`. The two differ from direction
   correctness only when `target == pc + 4` (see SIMULATION_RULES R-C4).
4. If a redirect is needed, at the end of the cycle:
   * every instruction in a stage younger than *R* (stage index < index(*R*)) is **squashed**:
     its latch is replaced by a `flush` bubble and its fate becomes `squashed`;
   * PC ← `actual_next_pc`;
   * a stall requested by the hazard detection unit in the same cycle is cancelled. Flush wins,
     because the stalled instruction is being squashed.
5. Dynamic predictors are updated at the end of the resolution cycle. A fetch of the same branch
   PC in the same cycle uses the state from before the update.
6. Instructions younger than the branch that were fetched on the correct path have their
   `speculative` flag cleared (if no other unresolved branch is older than them).

The **recovery cycle** is cycle *t* + 1, where *t* is the resolution cycle. IF fetches
`actual_next_pc` in that cycle.

**Recorded data** (Phase 3). IF emits a `branch_predicted` event: predictor, entry state read,
whether the branch was seen before, predicted direction, target and predicted next PC. The
resolution stage emits one `branch_resolved` event holding the branch's complete history:
fetch cycle, state at prediction, predicted and actual direction, correctness, target,
predicted and actual next PC, whether it redirected, recovery PC and cycle, the squashed
instruction IDs, and the predictor state before and after training. A redirect also emits a
`flush` event. Every squashed instruction stays in the run result as a **ghost instruction**:
its sequence number, static ID, text, PC, the responsible branch, fetch and squash cycles, the
stage it was squashed in, and its full stage history, so the frontend can draw it faded. Stage
views carry `speculative = true` for instructions fetched behind a branch that has not resolved
yet.

### 5.3 Why squashed instructions can never change architectural state

Squashed instructions are always in a stage strictly before *R* ≤ MEM, so they never reach MEM
(memory write) or WB (register write). In MEM-resolution mode the instruction in EX is squashed
before it can enter MEM. Tests assert this invariant for every configuration.

### 5.4 Branch stalls in ID-resolution mode

A branch that resolves in ID but whose operands are not yet available (rules in §4.2) stalls in
ID. It does **not** resolve in a stall cycle; it resolves in the first cycle it is not stalled.
The instruction it holds in IF was already fetched along the predicted path and stays there.

---

## 6. Per-cycle evaluation order (engine algorithm)

The engine evaluates combinational logic from the latched state at the start of cycle *t*, then
latches everything at once. The order below makes the two-phase register file and the
forwarding sources exact:

1. **WB**: write `rd` from MEM/WB (first half-cycle). Emit `register_write` and `retire`.
2. **MEM**: perform the access for EX/MEM. On an alignment or bounds violation, emit `fault` and
   stop (§8). In MEM-resolution mode, resolve a branch held here.
3. **EX**: forwarding (sources: EX/MEM and MEM/WB as latched at the start of cycle *t*), then
   ALU / address / compare. In EX-resolution mode, resolve a branch held here.
4. **ID**: hazard detection, using ID/EX and EX/MEM as latched at the start of cycle *t*. If no
   stall: register read (sees step 1's write), decode. In ID-resolution mode, resolve a branch
   held here.
5. **IF**: fetch at PC and predict (predictor state from the start of the cycle).
6. **Control**: apply flush (if any) else stall (if any) else normal advance. Choose the next PC:
   redirect > hold (stall) > predicted next PC > unchanged (no fetch).
7. **Predictor update** for the branch resolved this cycle.
8. **Latch** every pipeline register and the PC. Build the immutable snapshot.
9. **Termination check** (§7).

---

## 7. Termination

After latching at the end of cycle *t*, the simulation **halts** if:

* `PC == end_pc` (= 4 × number of instructions; nothing left to fetch on the committed path), and
* no pipeline register (IF/ID, ID/EX, EX/MEM, MEM/WB) holds an instruction. Bubbles and empty
  slots count as empty.

Total cycles `C = t`. In a terminated run, the cycle in which the last instruction retires is
the final cycle.

Branch targets are restricted to `[0, end_pc]` at assembly time (ISA_SPECIFICATION §6). The
fetch PC therefore never leaves the program, and wrong-path fetches at `end_pc` simply fetch
nothing until the redirect.

Other end states:

* **limit_exceeded**: `t` reached `max_cycles` without halting. All recorded state is kept and
  the metrics are marked partial.
* While running, a snapshot's status is `draining` when `PC == end_pc` (nothing left to fetch
  on the current path) but instructions are still in flight, and `running` otherwise.
* **faulted**: see §8.

---

## 8. Faults (precise)

A misaligned or out-of-bounds `LW`/`SW` is detected in MEM in cycle *t*. All older instructions
have already completed: the one in WB wrote in step 1 of the same cycle. The faulting instruction
and all younger instructions have no architectural effect. The simulation stops with status
`faulted` and the snapshot of cycle *t* records the `fault` event. No latching happens at the
end of a fault cycle; EX, ID and IF results of that cycle are discarded. The snapshot still shows
what occupied each stage *during* cycle *t*, including an instruction fetched in that cycle (with
its `fetch` event). The faulting instruction and every younger instruction keep the fate
`in_flight` in the timeline: they never retire, write a register or write memory (invariant I6).
(Clarified in Phase 7.) Wrong-path instructions never
reach MEM, so they cannot fault. The reference interpreter must report the same fault with the
same architectural state.

---

## 9. Worked timing examples

Notation: `ID*` = in ID but stalled this cycle (a `stall` bubble enters EX), `IF*` = held in IF
by a stall, `✗` = squashed at the end of that cycle.

### 9.1 Forwarding (forwarding on)

```
                      1    2    3    4    5    6    7    8
add x1, x2, x3        IF   ID   EX   MEM  WB
sub x4, x1, x5             IF   ID   EX   MEM  WB             x1: EX/MEM→EX in cycle 4
or  x6, x1, x7                  IF   ID   EX   MEM  WB        x1: MEM/WB→EX in cycle 5
and x8, x1, x9                       IF   ID   EX   MEM  WB   x1: register file (written by WB in
                                                             cycle 5, first half; read by ID in cycle 5)
```
C = 8, N = 4, stalls = 0. CPI = 8/4 = 2.00. Steady-state CPI = (8 − 4)/4 = 1.00.

### 9.2 Load-use hazard (forwarding on)

```
                      1    2    3    4    5    6    7    8
lw  x1, 0(x2)         IF   ID   EX   MEM  WB
add x3, x1, x4             IF   ID*  ID   EX   MEM  WB        stall in cycle 3 (producer LW in EX);
                                                             x1: MEM/WB→EX in cycle 5
sub x5, x6, x7                  IF   IF*  ID   EX   MEM  WB   held in IF during the stall
```
In cycle 4 the EX stage holds a `stall` bubble. C = 8, N = 3, data stalls = 1 (load-use = 1).
Identity: 3 + 4 + 1 + 0 = 8 ✓.

### 9.3 RAW dependence without forwarding

```
                      1    2    3    4    5    6    7    8
add x1, x2, x3        IF   ID   EX   MEM  WB
sub x4, x1, x5             IF   ID*  ID*  ID   EX   MEM  WB   stalled in cycles 3 (producer in EX)
                                                             and 4 (producer in MEM); reads x1 in
                                                             cycle 5 while add writes it in WB
```
C = 8, N = 2, data stalls = 2. Identity: 2 + 4 + 2 + 0 = 8 ✓.

### 9.4 Misprediction, EX resolution, Always Not Taken

```
                          1    2    3    4    5    6    7    8
0x00 beq x1, x1, L        IF   ID   EX   MEM  WB              resolves taken in cycle 3 (predicted NT)
0x04 addi x5, x0, 1            IF   ID✗                       wrong path: squashed, never writes x5
0x08 addi x6, x0, 1                 IF✗                       wrong path: squashed
0x0C L: addi x7, x0, 1                   IF   ID   EX   MEM  WB   recovery cycle 4: fetch from 0x0C
```
Flushed stages = 2 (IF, ID). Wrong-path instructions squashed = 2. C = 8, N = 2,
control stalls = 2. Identity: 2 + 4 + 0 + 2 = 8 ✓.

### 9.5 Branch operand stall, ID resolution (forwarding on)

```
                      1    2    3    4    5    6    7
add x1, x2, x3        IF   ID   EX   MEM  WB
beq x1, x0, L              IF   ID*  ID   EX   MEM  WB        stalled in cycle 3 (x1 is being computed
                                                             in EX); resolves in cycle 4 with x1
                                                             forwarded EX/MEM→ID
```

---

## 10. Design decisions and resolved ambiguities

| # | Question | Decision | Rationale |
|---|---|---|---|
| D1 | Where is the branch target known without a BTB? | IF predecode + target adder (§5.1). | Makes the predictor decide fetching in every mode; correct predictions cost 0 cycles; misprediction penalty = index(*R*) emerges from the flush. |
| D2 | Store data dependency on a preceding load | Store data is needed in EX; a load→store-data dependency is a normal load-use stall. | Matches the textbook hazard unit; documented conservative choice (R-D6). |
| D3 | Stall vs flush in the same cycle | Flush wins; the stall is not counted. | The stalled instruction is being squashed. |
| D4 | Predictor update timing | End of the resolution cycle. | Realistic. Back-to-back loop iterations can observe stale state. |
| D5 | Branch with `target == pc + 4` | Accuracy uses direction; flush only if the next PCs differ. | Hardware compares next PCs; accuracy is a direction metric. |
| D6 | Which stage resolves a branch in MEM mode? | Compare in EX, act in MEM. | Mirrors the original MIPS pipeline where the branch decision is taken in MEM. |
| D7 | Register file read/write in the same cycle | Write first half, read second half. | Textbook model; removes the distance-3 hazard. |
