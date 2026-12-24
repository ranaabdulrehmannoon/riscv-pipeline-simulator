# Simulation Rules

Status: **Fully implemented and verified (Phase 7).** This covers data hazards, forwarding,
branch prediction and recovery, and every metric in section 9; see
[VERIFICATION.md](VERIFICATION.md). These are the numbered rules the engine implements and the
tests cite. PIPELINE_DESIGN explains the mechanism; this document states the rules, the
configuration, the metric formulas and the invariants precisely.

---

## 1. Configuration

| Parameter | Type / range | Default | Effect |
|---|---|---|---|
| `forwarding` | bool | `true` | Enables EX/MEM→EX, MEM/WB→EX (and EX/MEM→ID in ID-resolution mode). |
| `predictor` | `always_taken` \| `always_not_taken` \| `one_bit` \| `two_bit` | `two_bit` | Direction predictor used in IF. |
| `predictor_initial_state` | 1-bit: `not_taken` \| `taken`; 2-bit: `strongly_not_taken` \| `weakly_not_taken` \| `weakly_taken` \| `strongly_taken` | `not_taken` / `weakly_not_taken` | State of a dynamic-predictor entry the first time a branch PC is seen. |
| `predictor_index_bits` | `null` or 1 … 12 | `null` | `null`: one entry per branch PC (no aliasing). *k*: a 2^*k*-entry table indexed by `(pc >> 2) mod 2^k`, so different branches can share (alias) an entry. Dynamic predictors only. |
| `branch_resolution_stage` | `ID` \| `EX` \| `MEM` | `EX` | Stage where the branch outcome redirects fetch (PIPELINE_DESIGN §5.2). |
| `max_cycles` | 1 … 50 000 | 5 000 | Pipeline cycle limit. |
| `data_memory_size` | 64 … 65 536 bytes, multiple of 4 | 4 096 | Size of data memory. |
| `initial_registers` | map `x1`…`x31` → 32-bit value | all 0 | Values accepted in `[−2^31, 2^32)` and stored modulo 2^32. `x0` may not be set. |
| `initial_memory` | map word-aligned address → 32-bit value | empty | Same value rules. Addresses must be inside data memory. |

The reference interpreter takes the same `initial_registers`, `initial_memory` and
`data_memory_size`, plus `max_steps` (1 … 100 000, default 10 000).

---

## 2. Architectural rules

* **R-A1** x0 reads as 0 at all times. A write to x0 is discarded and recorded as discarded in the
  trace, so students can see that it happened.
* **R-A2** Register and memory values are 32-bit patterns. Arithmetic wraps modulo 2^32.
* **R-A3** `SLT`, `BLT` and `BGE` compare as signed two's-complement. `BEQ` and `BNE` compare bit
  patterns.
* **R-A4** The data memory is byte-addressed and little-endian. `LW`/`SW` need `addr mod 4 = 0`
  and `addr + 4 ≤ data_memory_size`. A violation is a precise fault (ISA §3).
* **R-A5** Architectural results (final registers, memory, fault) depend only on the program and
  the initial state. They never depend on the pipeline configuration. This is checked
  differentially against the reference interpreter.

## 3. Timing rules

* **R-T1** Cycles are numbered from 1. Snapshot *n* describes cycle *n* (PIPELINE_DESIGN §2).
* **R-T2** Every pipeline register and the PC latch at the end of the cycle, simultaneously.
* **R-T3** Split-cycle register file: a WB write in cycle *n* is visible to an ID read in cycle *n*.
* **R-T4** ALU results are available at the end of EX. Loaded data is available at the end of MEM.
* **R-T5** Each stage holds at most one instruction, bubble or empty slot per cycle.

## 4. Data-hazard rules

* **R-D1** Only registers in `reads(C)` (x0 excluded) can cause a hazard. Only producers with
  `rd ≠ x0` can cause a hazard.
* **R-D2** Stall conditions are exactly those in PIPELINE_DESIGN §4.2. No other cause of a data
  stall exists.
* **R-D3** The stall is attributed to the youngest matching producer.
* **R-D4** A stall holds PC and IF/ID and inserts one `stall` bubble into ID/EX. The condition is
  re-evaluated every cycle.
* **R-D5** Forwarding priority: EX/MEM before MEM/WB before the register file.
* **R-D6** Store data (`rs2` of `SW`) is needed in EX. A load immediately followed by a store of
  the loaded register therefore stalls one cycle (forwarding on). A WB→MEM forwarding path, which
  would remove this stall, is intentionally not modelled.
* **R-D7** A stall requested in a cycle in which a redirect squashes the stalled instruction is
  cancelled and not counted (R-C6).
* **R-D8** A wrong-path instruction can also stall one cycle *before* its branch redirects.
  This happens with forwarding off and MEM resolution, when the wrong-path instruction depends
  on the instruction just before the branch. The stall really happens and is recorded as a
  `stall` event. But its bubble is then flushed with the other wrong-path slots and costs no
  extra cycle: the redirect happens in the same cycle either way. Such stalls are counted
  separately as `wrong_path_stall_cycles` and are excluded from S_D. The full
  configuration-matrix test found this case.

## 5. Control-hazard rules

* **R-C0 (history)** Phase 2 used the fixed policy "fetch PC + 4, resolve in EX". That is
  exactly the Always Not Taken predictor with EX resolution, which Phase 3 made one of the
  configurable options.
* **R-C1** The IF stage predecodes each fetched instruction. For a branch it computes
  `target = PC + imm` and asks the predictor for a direction. The predictor's direction decides
  the next fetch address. There is no BTB; the predecode adder makes the target available in IF.
  Consequence: a correctly predicted branch costs no cycles, whatever its direction.
* **R-C2** The outcome is computed in ID (ID mode) or EX (EX and MEM modes). The redirect happens
  at the end of the cycle in which the branch is in the resolution stage *R*.
* **R-C3** Direction correctness is `predicted_taken == actual_taken`.
* **R-C4** A redirect (flush) happens iff `predicted_next_pc ≠ actual_next_pc`. If
  `target == pc + 4`, a direction misprediction needs no redirect: it counts as incorrect for
  accuracy but causes no flush.
* **R-C5** On a redirect, every stage with index < index(*R*) is flushed (`flush` bubble), all
  dynamic instructions there are marked `squashed`, and PC ← `actual_next_pc`. The recovery cycle
  is the next cycle.
* **R-C6** Flush takes priority over stall.
* **R-C7** Dynamic predictors are trained once per resolved branch, at the end of its resolution
  cycle. Fetches in that cycle observe the pre-update state.
* **R-C8** Only correct-path branches are ever resolved. Squashed branches never train the
  predictor and are never counted as branches.

## 6. Branch predictors

**Always Taken / Always Not Taken.** Fixed direction. No state. Training is a no-op.

**One-bit.** One entry per branch PC (or per table index, see `predictor_index_bits`), holding
`taken` or `not_taken`. The prediction equals the stored bit. On resolution the bit is set to
the actual outcome.

**2-bit predictor (saturating counter).** One entry per branch PC (or table index), holding a counter
value 0–3:

| Value | State | Predicts | On taken → | On not taken → |
|---|---|---|---|---|
| 0 | Strongly Not Taken | not taken | 1 (WNT) | 0 (SNT) |
| 1 | Weakly Not Taken | not taken | 2 (WT) | 0 (SNT) |
| 2 | Weakly Taken | taken | 3 (ST) | 1 (WNT) |
| 3 | Strongly Taken | taken | 3 (ST) | 2 (WT) |

**Unseen branches (R-P1).** A branch whose entry does not exist yet is predicted from the
configured initial state, and the `branch_predicted` event says so (`seen = false`).
Predicting never changes the table. The entry is created by the first training, at the end of
that branch's resolution cycle.

**Indexing (R-P2).** With `predictor_index_bits = null`, the entry key is the branch PC, so
every branch is independent. With *k* bits the key is `(pc >> 2) mod 2^k`. The table snapshot
lists, for each entry, the branch PCs that trained it, so aliasing is visible.

Every prediction records the state that was read. Every resolution records the state immediately
before and after training. These can differ from the prediction-time state if another instance
of the same branch trained the entry in between (R-C7).

## 7. Wrong-path rules

* **R-W1** An instruction is `speculative` from fetch until every older branch has resolved
  correctly. If an older branch redirects, the instruction is squashed.
* **R-W2** Squashed instructions keep their stage history for the ghost visualisation, ending in
  the cycle in which they were squashed.
* **R-W3** Squashed instructions never write registers or memory, never fault, never train the
  predictor and are never counted as retired.
* **R-W4** A wrong-path fetch at `end_pc` fetches nothing. The empty slot is flushed like any
  other wrong-path slot.

## 8. Termination rules

* **R-E1** `halted`: after the end of cycle *t*, `PC == end_pc` and no pipeline register holds an
  instruction. `C = t`.
* **R-E2** `faulted`: a correct-path `LW`/`SW` fails its address check in MEM in cycle *t*.
  Execution stops after cycle *t*. The state is precise (PIPELINE_DESIGN §8).
* **R-E3** `limit_exceeded`: *t* reached `max_cycles` without halting. Results are marked partial.
* **R-E4** An empty program is rejected by the assembler. It never reaches the engine.

---

## 9. Performance metrics

All metrics are computed by folding the recorded events. None are stored constants. Symbols are
used in the formulas below.

| Metric | Symbol | Definition |
|---|---|---|
| Total clock cycles | **C** | Number of simulated cycles (the final value of *t*). |
| Retired instructions | **N** | Dynamic instructions that completed WB (fate `retired`). Includes `SW` and branches. Excludes bubbles and squashed instructions. |
| CPI | — | `C / N`. Undefined (`null`) if N = 0. **Primary CPI metric.** Includes the pipeline fill and drain. |
| IPC | — | `N / C`. `null` if C = 0. |
| Steady-state CPI | — | `(C − 4) / N`. Removes the 4-cycle fill latency (depth 5 − 1), so an ideal hazard-free run gives exactly 1.00. Equivalent to `1 + (S_D + S_C) / N` for halted runs (see invariant I1). Reported separately; never replaces CPI. `null` if N = 0. |
| Data hazard stalls | **S_D** | Cycles in which the hazard detection unit stalled ID and the stall was not cancelled by a flush (R-D7), excluding stalls of instructions that were later squashed (R-D8). |
| Load-use stalls | **S_L** | Subset of S_D whose responsible producer is a `LW` (with forwarding on or off). `S_D − S_L` are stalls caused by ALU producers. |
| Branch recovery cycles | **R_B** | `Σ over redirects m: flushed_stages(m)`, where `flushed_stages(m)` = index(*R*) is the number of stages flushed by redirect *m* (ID: 1, EX: 2, MEM: 3). Counted from the flush events, not from a table. |
| Control hazard stalls | **S_C** | `Σ over redirects m with actual_next_pc(m) < end_pc: flushed_stages(m)`. The cycles actually lost to mispredictions. A redirect whose correct continuation is the end of the program costs no cycles, because the correct path would not have fetched anything either. |
| Bubble count | **B** | Bubbles injected into the pipeline: `S_D + R_B`. |
| Branch count | **N_B** | Resolved (therefore correct-path) conditional branches. |
| Correct predictions | — | Resolved branches with `predicted_taken == actual_taken`. |
| Incorrect predictions | — | `N_B − correct`. |
| Prediction accuracy | — | `correct / N_B`. `null` if N_B = 0. |
| Redirects (flushes) | — | Number of flush events. Equals incorrect predictions, except in the R-C4 case. |
| Wrong-path instructions squashed | **W** | Dynamic instructions with fate `squashed`. Empty slots are not instructions and are not counted. |
| Forwards per path | — | `forward` events (EX/MEM→EX, MEM/WB→EX, EX/MEM→ID) whose consumer was not later squashed. In MEM-resolution mode, a wrong-path instruction in EX still uses the forwarding unit. Its event is shown, but, like its stalls (R-D8), it is not counted. (Phase 7 audit.) |

**Implementation status.** `PipelineStats` computes these counts from events: C, N, CPI, S_D
(`stall_cycles`), S_L (`load_use_stall_cycles`), `wrong_path_stall_cycles`, forwards per path,
N_B (`branches`), taken branches, correct and incorrect predictions, prediction accuracy,
redirects (`flushes`), R_B (`branch_recovery_cycles`), S_C (`control_stall_cycles`) and W
(`squashed_instructions`), plus IPC, steady-state CPI and the bubble count (Phase 4). All
section 9 metrics are now implemented and exposed by `GET /api/simulations/{id}/metrics`.

The processor maintains them incrementally: `StatsAccumulator` folds each cycle's events as the
cycle is recorded and is rebuilt on rewind, so reading the live metrics costs O(1).
`compute_stats` remains the specification fold over the whole history. The Phase 7 suite asserts
that the two are equal after every run and after rewinds to arbitrary cycles.

**Partial runs.** For `faulted` and `limit_exceeded` runs, all metrics are computed over the
recorded cycles, and the response carries `"partial": true`.

---

## 10. Invariants (asserted by tests)

* **I0 (rewind).** Rewinding to any cycle and running on reproduces the original run exactly:
  snapshots, timeline, ghosts, branch history and metrics.

* **I1 (cycle accounting).** For every halted run with N ≥ 1: `C = N + 4 + S_D + S_C`.
* **I2 (architectural equivalence).** Final registers and memory (and the fault, if any) equal the
  reference interpreter's, for every configuration.
* **I3 (no wrong-path effects).** No `register_write` or `memory_write` event belongs to a
  squashed instruction.
* **I4** x0 is 0 in every snapshot.
* **I5** Each stage holds at most one item per cycle. Dynamic instructions leave the stages in
  fetch order (in-order pipeline).
* **I6** `N + W` equals the number of instructions fetched (plus the in-flight instructions, for
  partial runs).
* **I7** Changing only the predictor never changes N, the final registers or the memory.

---

## 11. Explanations

Explanations are produced by `app/simulation/explain` from event data only: instruction text,
registers, values, stages, predictor states and cycle numbers. Each event type has an explanation
template that answers a specific question:

| Event | Question answered | Content |
|---|---|---|
| `stall` | Why is this instruction stalled? Which dependency caused it? | Consumer, register, responsible producer and its current stage, reason (load-use / no forwarding / branch operand in ID), and when the value will become available. |
| `forward` | Where is the forwarded value coming from? | Register, value, path (EX/MEM→EX, MEM/WB→EX, EX/MEM→ID), producing instruction. |
| `branch_predicted` | Why was this branch predicted taken or not taken? | Predictor kind and the state read (e.g. "2-bit counter for PC 0x0008 is Weakly Taken (2)"), and the predicted next PC. |
| `branch_resolved` | Why was the prediction correct or incorrect? | Operand values and the comparison result, the actual direction, the predictor state before → after. |
| `flush` | Which instructions were flushed? Why did execution resume here? | The squashed instructions and stages, the redirect address and its label, and the fact that this is the branch's actual path. |
| `fault` | Why did execution stop? | Address, alignment or bounds reason, faulting instruction. |
| `retire` / `register_write` / `memory_write` | What changed? | Old → new values. Discarded x0 writes are called out. |

The `forward` explanation names the source pipeline register and the destination, for example
"from the EX/MEM pipeline register into the branch comparator in ID (path EX/MEM→ID)". It also
says that the producer has not written the value back yet.

In the UI, the simulator's "What is happening in cycle N?" panel (`frontend/src/lib/explanations.ts`)
groups the displayed snapshot's events by topic: stall, hazard, forward, prediction, outcome,
flush, fault, retire and halt. Each topic becomes a question, for example "Why is `lw x2, 0(x1)`
waiting?", and the answers are these engine explanations verbatim. A hazard that already
produced a stall event is not repeated. The frontend never writes its own explanation of
pipeline behaviour.

---

## 12. Resolved ambiguities

| Topic | Decision | Where |
|---|---|---|
| Memory addressing | Byte-addressed, little-endian, word-aligned LW/SW, trap on violation | R-A4 |
| Register file timing | Split cycle | R-T3 |
| Forwarding paths | EX/MEM→EX, MEM/WB→EX, EX/MEM→ID (ID mode only) | PIPELINE_DESIGN §4.4 |
| Branch target availability without a BTB | IF predecode adder | R-C1 |
| Misprediction penalty | Emerges from the flush of index(*R*) stages; never a constant | R-C5, §9 |
| Stall vs flush priority | Flush wins | R-C6 |
| Target equal to fall-through | No flush; counts as a direction misprediction | R-C4 |
| Store-data dependency on a load | Stall (no WB→MEM path) | R-D6 |
| Primary CPI | Total CPI `C/N`; steady-state CPI is reported separately | §9 |
| Infinite loops | Cycle and step limits with an explicit status | R-E3, ISA §6 |
