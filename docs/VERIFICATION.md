# Verification Report (Phase 7)

This report records the final audit of the simulator: what was checked, how, what was found and
fixed, and the measured results. Earlier phases were **not** assumed to be correct because their
tests passed. Every area was re-examined with checks written independently of the engine code.

Related: [SIMULATION_RULES](SIMULATION_RULES.md) (rules and metric definitions) ·
[PIPELINE_DESIGN](PIPELINE_DESIGN.md) (timing) · [SYSTEM_ARCHITECTURE §5.1](SYSTEM_ARCHITECTURE.md)
(performance).

---

## 1. Method

| Technique | Where | What it establishes |
|---|---|---|
| **Independent code audit** | A separate reviewer read every engine file against the specification and wrote its own timing model from PIPELINE_DESIGN §4.2/§5.2. | Second opinion that is not anchored on the implementer's reading. |
| **Differential fuzzing against an independent timing model** | Audit scripts (not part of the repository). | 200 random programs × 42 configurations, compared against the reference interpreter and the model's retire cycles, stall counts, redirects and C. Rewind round-trips were checked on a random 20% of runs. **0 failures.** |
| **Hand-computed final states** | `tests/verification/test_program_suite.py` | 20 programs whose expected registers and memory were computed by hand. The *reference interpreter* is checked against them too, not trusted. |
| **24-configuration correctness** | same file | Every program × 4 predictors × 3 resolution stages × forwarding on/off: equal to the reference interpreter and to the hand-computed state. |
| **Independent predictor model** | `tests/verification/checks.py` | The 1-bit and 2-bit state machines are written out as explicit transition tables. Every branch is replayed with the documented update timing (the update lands at the end of the resolution cycle, and a fetch in that cycle reads the old state). Initial states, transitions, saturation, predictions, counts, accuracy and the final table are all checked. |
| **Pipeline lifecycle invariants** | same file | Checked on every run (see §3). |
| **Hand-computed metrics** | `tests/verification/test_hand_computed_metrics.py` | Cycle counts, stall counts, penalties, CPI, IPC and accuracy are derived on paper from the timing rules, each derivation written in a comment. |
| **Mutation check** | Injected engine bugs | Each one must make the suite fail (§5). |
| **Statistics cross-check** | `checks.py`, `test_live_statistics_survive_rewinds` | The incremental statistics equal the specification fold `compute_stats` after every run and after rewinds to arbitrary cycles. |
| **End-to-end cross-check** | `frontend/e2e/workflow.spec.ts` | Values shown in the browser (registers, metrics, rewind state) equal the API's values. |

---

## 2. Audit findings

| # | Area | Finding | Severity | Resolution |
|---|---|---|---|---|
| F1 | Metrics | In MEM-resolution mode, a wrong-path instruction in EX still uses the forwarding unit, and its `forward` event was counted in the per-path forward metrics. This was inconsistent with R-D8, which excludes the stalls of squashed instructions. | Minor (metric) | **Fixed.** Forwards into later-squashed instructions are removed from the counts, in both `compute_stats` and the incremental accumulator. The events are still shown. Regression test: `test_forwards_into_squashed_instructions_are_not_counted`. SIMULATION_RULES §9 updated. |
| F2 | Fault cycle | The instruction fetched in the cycle of a memory fault stays in the timeline as `in_flight`. PIPELINE_DESIGN §8 only said that IF results are "discarded". | Specification ambiguity | **Clarified, not changed.** Snapshots describe occupancy *during* a cycle, and the ID and EX occupants of the fault cycle are already treated the same way. None of them commits (I6). PIPELINE_DESIGN §8 now states this. |
| F3 | Performance | `frozenset.issubset(dict)` in the stage view was O(resolved branches) per call, so the cost per cycle grew with run length (O(n²) in total). | Performance | **Fixed** (SYSTEM_ARCHITECTURE §5.1). A 48k-cycle engine run went from 85 s to 4.1 s. |
| F4 | Performance | Every step response rebuilt the full timeline and re-folded the statistics over the whole history. | Performance | **Fixed** with incremental statistics. At cycle 48k, `state`/`metrics` dropped from about 700 ms to under 10 ms. |
| F5 | Performance | The UI re-downloaded the entire timeline after every step; the payload grows by about 500 bytes per cycle. | Performance | **Fixed** with a windowed timeline endpoint. The payload is about 22 kB at any length, and a request takes 30–50 ms at cycle 48k. |
| F6 | Frontend | The datapath and the pipeline diagram rendered twice per step. | Performance | **Fixed** with `React.memo` and stable props: 1 render per step (measured). |

The audit found **no correctness defect** in the ISA semantics, the assembler, the forwarding
priority, hazard detection, stall insertion, the predictors, misprediction recovery, wrong-path
squashing, commits, termination, snapshot restoration or the metric formulas.

---

## 3. Pipeline invariants checked on every run

`check_lifecycle`, `check_predictor` and `check_cycle_accounting` in
`backend/tests/verification/checks.py` run on all 480 program × configuration combinations:

* Snapshot 0 is empty and cycles are numbered consecutively.
* Each stage holds at most one instruction, an instruction occupies one stage at a time, and
  older instructions are always further down the pipeline.
* **Fetch:** at most one instruction enters per cycle, in sequence order, in its recorded fetch
  cycle.
* Every instruction moves forward by at most one stage per cycle, without gaps. Only IF and ID
  can repeat, and only while marked *stalled*. EX, MEM and WB are each visited at most once.
* **Retired** instructions end with EX → MEM → WB and retire in the cycle of their WB.
  **Squashed** instructions never reach MEM or WB, end with status *squashed*, and name an older
  retired branch as the culprit. No instruction is left in flight at halt; only faults and the
  cycle limit can leave instructions in flight.
* **Retirement** happens in order, exactly once, and at most once per cycle.
* **Commits:** register writes happen only in the retire cycle of the writer. Memory writes happen
  only in the MEM cycle of a store that retires. A faulting instruction never retires.
* The retired instruction stream equals the reference interpreter's sequential trace, PC by PC.
* **Stalls:** the stalled instruction is in ID and marked *stalled*, it is still in ID the next
  cycle, and a bubble enters EX.
* **Flushes** squash exactly the stages before the resolution stage. The redirect PC is latched,
  and the next fetch uses it.
* **Drain:** the run halts in the cycle the last instruction retires, with nothing but WB occupied.
* **Branch records:** each resolved branch retires. Its target, actual and predicted next PC,
  correctness, redirect flag and recovery PC/cycle are mutually consistent. Its direction equals
  the reference interpreter's.
* **I1:** `C = N + 4 + S_D + S_C`. CPI, IPC and steady-state CPI follow their formulas. The bubble
  count is `S_D + R_B`. `R_B` = penalty × redirects. `W` = Σ squashed per flush.

---

## 4. Hand-computed metrics

Counting conventions are in SIMULATION_RULES §9 and the README. The loop program is
`addi x1,x0,3; loop: addi x1,x1,-1; bne x1,x0,loop`: N = 7, and the branch goes T, T, NT.

| Configuration | Derivation | C | S_D | S_C | Accuracy |
|---|---|---|---|---|---|
| Always Not Taken, EX | 2 mispredictions × 2 flushed slots | 15 | 0 | 4 | 1/3 |
| Always Taken, EX | only the final NT is wrong; it redirects to the end of the program, which is free | 11 | 0 | 0 | 2/3 |
| 2-bit (WNT), EX | NT✗ → WT, T✓ → ST; the 3rd fetch is in the 2nd's resolution cycle, so it reads WT → T✗ (free) | 13 | 0 | 2 | 1/3 |
| 1-bit (NT), EX | NT✗, T✓, T✗ (free) | 13 | 0 | 2 | 1/3 |
| Always Not Taken, MEM | penalty 3 | 17 | 0 | 6 | 1/3 |
| Always Not Taken, ID | 1 branch-operand stall per branch + penalty 1 | 16 | 3 | 2 | 1/3 |
| Always Not Taken, EX, no forwarding | 2 stalls per distance-1 dependency: 2 + 3 × 2 | 23 | 8 | 4 | 1/3 |

The tests also check:
* the data-stall table (README: *How the pipeline behaves*) for every listed case;
* the hazard-free program: instruction *k* is fetched in cycle *k + 1* and retires in cycle
  *k + 5*, and five instructions are in flight in cycle 5;
* that the misprediction penalty, measured as the cycle difference between a correctly predicted
  run and a mispredicted run, is exactly 1, 2 and 3 for ID, EX and MEM resolution.

All values matched the engine on the first run.

---

## 5. Mutation check

Each engine bug was injected with a monkeypatch, then the verification suite was run:

| Injected bug | Caught |
|---|---|
| 2-bit counter loses hysteresis (ST + not taken → SNT) | yes |
| 1-bit predictor never returns to not-taken | yes |
| MEM/WB forwarding wins over EX/MEM | yes |
| No EX/MEM → ID forwarding for branches resolved in ID | yes |

Earlier phases mutation-checked the pipeline (3 injected bugs), the predictors (3) and rewind.

---

## 6. Results

Final run of `scripts/check.ps1`, which runs every gate in order:

| Gate | Result |
|---|---|
| ruff lint + format | clean |
| mypy (strict, app + tests) | no issues |
| pytest | **1,583 passed** |
| TypeScript `tsc -b` (strict) | clean |
| ESLint, Prettier | clean |
| Vitest | **97 passed** |
| Production build (`vite build`) | succeeds |
| Playwright end-to-end (real backend + frontend) | **20 passed** |

Also run:
* backend startup and `GET /api/health`, by the Playwright web-server check and `health.spec.ts`;
* `npm audit`: 0 vulnerabilities.

### Coverage (measured)

| Code | Tool | Result |
|---|---|---|
| `backend/app` | Line tracer built on `sys.settrace` and the compiler's line tables. This is the same basis as coverage.py, which could not be installed because PyPI was unreachable from the build machine. Lines marked `pragma: no cover` are excluded. | **98.4% of lines** (4,531 / 4,605). Uncovered: failure-description paths in `verification.py`, a few defensive guards and trivial accessors. |
| `frontend/src` (Vitest only) | `@vitest/coverage-v8` (`npm run test:coverage`) | **88.4% statements, 78.7% branches, 85.4% functions, 90.8% lines** |

Playwright flows exercise more of the frontend, but that coverage was not measured. Coverage is
**not** 100%, and no such claim is made.

### Performance (one laptop, Python 3.11)

| Operation | Before Phase 7 | After |
|---|---|---|
| Engine run, 4k cycles | — | 0.25 s |
| Engine run, 48k cycles | 85 s | 4.1 s |
| API `create` | 1.4 s | 0.05 s |
| API `run` to 48k cycles | 83 s | 6.7 s |
| API `state` / `metrics` at cycle 48k | about 700 ms | under 10 ms |
| API `step` late in a 48k run | about 700 ms | about 15–35 ms |
| Diagram timeline per UI step at cycle 48k | 24 MB, 3.5 s (whole timeline) | 22 kB, 30–50 ms (window) |
| Memory per recorded cycle | 3.1 kB | 3.1 kB (linear, copy-on-write memory images) |

---

## 7. Frontend QA coverage

| Area | Tests |
|---|---|
| Every navigation item | `app.test.tsx` (all 6 screens, active state), `app.spec.ts` |
| Assembly editor, validation, diagnostics, formatting, examples | `app.test.tsx`, `app.spec.ts` |
| Simulation creation, loading state, creation errors | `app.test.tsx` |
| Single-cycle, single-instruction, run to end, play/pause, reset, rewind, history navigation | `app.test.tsx`, `app.spec.ts`, `workflow.spec.ts` |
| Predictor and forwarding selection reaching the backend | `workflow.spec.ts` (configuration cross-checked) |
| Register and memory inspection, change highlighting | `components.test.tsx`, `workflow.spec.ts` (values equal the API) |
| Analytics (exactly the backend metrics) | `phase6.test.tsx`, `workflow.spec.ts` |
| Comparison presets A–D, charts, insights | `app.test.tsx`, `workflow.spec.ts` |
| Branch Lab stepper, state machine | `phase6.test.tsx`, `workflow.spec.ts` |
| Error messages: failed step, expired session, backend unreachable, invalid responses | `app.test.tsx`, `client.test.ts`, `health.spec.ts` |
| Responsive layout: no horizontal page overflow on any screen at 390 px and 768 px | `responsive.spec.ts`; laptop layout in `app.spec.ts` |
| Session isolation, no state leaks | `phase6.test.tsx`, `workflow.spec.ts`, `test_integration_workflow.py` |
| Windowed timeline requests | `phase6.test.tsx` |

A source sweep found no `TODO`/`FIXME`, placeholder actions, debug output or hardcoded metrics.
