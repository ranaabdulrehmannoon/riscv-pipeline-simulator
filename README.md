# RISC-V Pipeline Hazard and Branch Prediction Simulator

An educational, cycle-accurate simulator of a classic five-stage, in-order RISC-V (13-instruction subset)
processor. You write RISC-V assembly and watch every instruction move through
**IF → ID → EX → MEM → WB**. The simulator shows:

* data hazards, forwarding, stalls and bubbles;
* four branch predictors: Always Taken, Always Not Taken, 1-bit and 2-bit;
* mispredictions, wrong-path ("ghost") instructions and flush recovery;
* performance metrics that are derived from what actually happened in the pipeline.

A pure-Python engine is the only source of truth for processor behaviour. The React frontend
draws the engine's snapshots and never computes pipeline behaviour itself. Every run is checked
against an independent sequential interpreter.

> **Status: complete (Phases 0–7).** The final audit and test results are in
> [docs/VERIFICATION.md](docs/VERIFICATION.md).

---

## Contents

1. [Features](#features)
2. [Quick start](#quick-start)
3. [Demonstration walkthrough](#demonstration-walkthrough)
4. [Supported instructions](#supported-instructions)
5. [Processor architecture](#processor-architecture)
6. [Pipeline timing](#pipeline-timing)
7. [Hazards and forwarding](#hazards-and-forwarding)
8. [Branch prediction](#branch-prediction)
9. [Performance metrics](#performance-metrics)
10. [REST API](#rest-api)
11. [Testing](#testing)
12. [Known limitations](#known-limitations)
13. [Repository layout and documentation](#repository-layout-and-documentation)

---

## Features

| Screen | What it does |
|---|---|
| **Dashboard** | Links to every screen, the five pipeline stages, the current program with its settings, and the results of the current run. |
| **Assembly Editor** | Write a program or load an example. Mistakes are shown while you type. Choose forwarding on or off, the branch predictor, and the start values of registers and memory. |
| **Pipeline Simulator** | The pipelined datapath, with the instruction of each stage written on top. Lines in use are dark, forwarding is teal, a stall is brown and a flush is red. The signals fill the lines like progress bars, in the order the hardware works; the *Signal progress* bar holds them, moves them back and forth or shows them again. It also has:<br>• the *Next* button (one clock cycle) and the *Play* button (moves by itself, slowly);<br>• step instruction, run to end, rewind and reset;<br>• *What is happening in cycle N?*, short answers in easy words;<br>• the pipeline diagram (CC1, CC2, …) with stalls and ghost instructions;<br>• the registers, memory, pipeline registers and the saved predictor states. |
| **Branch Prediction Lab** | Look at every branch one by one: the prediction, what really happened, what was flushed, and how the state of the 1-bit or 2-bit predictor changed. |
| **Performance Analytics** | Clock cycles, CPI, stall cycles, flush cycles and accuracy, each with its meaning, and where the clock cycles went. |
| **Performance Comparison** | Runs the same program with one setting changed: forwarding on/off, Always Taken vs Always Not Taken, 1-bit vs 2-bit, or all four predictors. Shows a table, charts and the reasons for the difference. |

Every screen has a button at the top right that switches between light and dark mode. The choice is
saved in the browser.

The screens show only the main ideas of a pipelined processor. The engine and the REST
API can do more (for example, branches checked in ID or MEM, or a chosen start state for the
predictor); the screens always use the standard setting: branches are checked in **EX**.

---

## Quick start

### Prerequisites

* **Python 3.11+**
* **Node.js 20.19+** (developed with Node 24) and npm

### Install

Windows PowerShell, from the repository root:

```powershell
./scripts/setup.ps1
```

Manual equivalent (any OS):

```bash
cd backend
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt   # Linux/macOS: .venv/bin/python
cd ../frontend
npm ci
npx playwright install chromium        # only needed for the end-to-end tests
```

Optional environment files: copy `backend/.env.example` to `backend/.env`, and
`frontend/.env.example` to `frontend/.env.local`. The defaults work without them.

### Run

Use two terminals:

```powershell
./scripts/dev-backend.ps1    # FastAPI on http://127.0.0.1:8000  (interactive API docs at /docs)
./scripts/dev-frontend.ps1   # Vite on   http://localhost:5173   (proxies /api to the backend)
```

Manual equivalent:

```bash
cd backend  && .venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
cd frontend && npm run dev
```

Open **http://localhost:5173**. To check that the backend is running:

```bash
curl http://127.0.0.1:8000/api/health
# {"status":"ok","service":"riscv-pipeline-simulator-api","version":"0.1.0","api_version":"v1",...}
```

Production build of the frontend: `npm run build` (output in `frontend/dist`). Use
`npm run preview` to serve it, with `/api` proxied to the backend.

---

## Demonstration walkthrough

A ten-minute tour with the built-in examples:

1. **Load-use stall** (Assembly Editor → *Load example* → *Run*). Press *Next*:
   * In cycle 3 the `and` waits in ID for x2. The hazard detection unit stops PC and IF/ID.
   * In cycle 4 there is a nop in EX.
   * In cycle 5 the value is forwarded from WB to EX.
2. **Forwarding from MEM and WB**. In cycle 4, x2 = -20 is forwarded from MEM to EX; in cycle 5, from WB
   to EX.
3. **Scheduling: before** and **Scheduling: after**. *Run to end*: 13 cycles, then 11 cycles.
4. **Dependency chain**. *Performance Comparison* → *A · Forwarding on vs off* shows how many
   stall cycles forwarding saves.
5. **Wrong prediction**. In cycle 4 the branch is checked in EX, and the two ghost instructions
   in IF and ID are flushed.
6. **Nested loops** in the *Branch Prediction Lab*. Use the arrows to see the 2-bit predictor
   move between its four states.
7. **Rewind**. Click any cycle in the pipeline diagram, then *Rewind to N*, and go on from there.

---

## Supported instructions

Thirteen RISC-V instructions:

| Instruction | Format | Syntax | Semantics |
|---|---|---|---|
| `add` | R | `add rd, rs1, rs2` | `rd ← rs1 + rs2` (mod 2³²) |
| `sub` | R | `sub rd, rs1, rs2` | `rd ← rs1 − rs2` (mod 2³²) |
| `and` | R | `and rd, rs1, rs2` | `rd ← rs1 & rs2` |
| `or` | R | `or rd, rs1, rs2` | `rd ← rs1 \| rs2` |
| `xor` | R | `xor rd, rs1, rs2` | `rd ← rs1 ^ rs2` |
| `slt` | R | `slt rd, rs1, rs2` | `rd ← (signed rs1 < signed rs2) ? 1 : 0` |
| `addi` | I | `addi rd, rs1, imm` | `rd ← rs1 + sext(imm)`, imm ∈ [−2048, 2047] |
| `lw` | I | `lw rd, offset(rs1)` | `rd ← M[rs1 + sext(offset)]` (word, 4-byte aligned) |
| `sw` | S | `sw rs2, offset(rs1)` | `M[rs1 + sext(offset)] ← rs2` |
| `beq` | B | `beq rs1, rs2, label` | branch if equal |
| `bne` | B | `bne rs1, rs2, label` | branch if not equal |
| `blt` | B | `blt rs1, rs2, label` | branch if signed less than |
| `bge` | B | `bge rs1, rs2, label` | branch if signed greater or equal |

Syntax:
* Registers are `x0`–`x31`, and `x0` always reads 0.
* Immediates can be decimal, `0x` hexadecimal or `0b` binary.
* Comments start with `#` or `//`.
* A label after the last instruction marks the end of the program.

Execution and faults:
* The program ends when the PC reaches the end of the program.
* A misaligned or out-of-bounds `lw`/`sw` stops execution with a precise fault.
* Data memory is byte-addressed, word-accessed and 4 KiB by default.

Pseudo-instructions and directives are rejected with a specific message. The full reference is
in [docs/ISA_SPECIFICATION.md](docs/ISA_SPECIFICATION.md).

---

## Processor architecture

```mermaid
flowchart LR
    PC[PC] --> IF
    subgraph Pipeline
      IF["IF<br/>fetch + predecode<br/>predict, target = PC+imm"] --> L1[["IF/ID"]] --> ID["ID<br/>decode, register read<br/>hazard detection"]
      ID --> L2[["ID/EX"]] --> EX["EX<br/>ALU, address,<br/>branch compare"] --> L3[["EX/MEM"]] --> MEM["MEM<br/>data memory"] --> L4[["MEM/WB"]] --> WB["WB<br/>register write"]
    end
    L3 -. "EX/MEM → EX" .-> EX
    L4 -. "MEM/WB → EX" .-> EX
    L3 -. "EX/MEM → ID (branch in ID)" .-> ID
    HDU{{"Hazard detection unit"}} -. "stall: hold PC + IF/ID,<br/>bubble into ID/EX" .-> ID
    BP{{"Branch predictor"}} -. "taken / not taken" .-> IF
    EX -. "resolve, flush, redirect" .-> PC
```

* **Engine** (`backend/app/simulation`): the assembler, the sequential reference interpreter, the
  pipeline processor, the hazard detection and forwarding units, and the predictors. It uses only
  the Python standard library.
* **Each cycle** produces an immutable snapshot: stage occupancy, the four pipeline registers,
  register file, data memory, predictor table and typed events. Statistics are folds over these
  events, so the pictures, the numbers and the explanations cannot disagree.
* **Rewind** restores the complete processor state (PC, latches, registers, memory, predictor,
  per-instruction bookkeeping) from the snapshot of the target cycle. Stepping on afterwards
  reproduces exactly the same future.
* **API** (`backend/app/api`, `services`): a stateful FastAPI session store (LRU and TTL). It maps
  engine results to Pydantic models.
* **Frontend** (`frontend/src`): React + TypeScript. Every response is validated with Zod
  schemas that mirror the API.

More detail: [docs/SYSTEM_ARCHITECTURE.md](docs/SYSTEM_ARCHITECTURE.md) and
[docs/PIPELINE_DESIGN.md](docs/PIPELINE_DESIGN.md).

---

## Pipeline timing

* Cycle 1 is the first fetch.
* The register file writes in the first half of a cycle and reads in the second, so a value
  written in WB is visible to an ID read in the same cycle.
* A halted run ends in the cycle its last instruction completes WB, so an ideal program of *N*
  instructions takes **N + 4** cycles.

These diagrams were produced by the engine (`format_pipeline_diagram`). `*` marks a stalled
stage and `x` a squashed one.

**Load-use hazard, forwarding on.** One stall, then MEM/WB → EX:

```
                    1    2    3    4    5    6    7    8
#0   lw x1, 0(x0)   IF   ID   EX   MEM  WB
#1   add x2, x1, x1      IF   ID*  ID   EX   MEM  WB
#2   sub x3, x2, x1           IF*  IF   ID   EX   MEM  WB
```

**The same program, forwarding off.** The consumer waits in ID until the producer's WB:

```
                    1    2    3    4    5    6    7    8    9    10   11
#0   lw x1, 0(x0)   IF   ID   EX   MEM  WB
#1   add x2, x1, x1      IF   ID*  ID*  ID   EX   MEM  WB
#2   sub x3, x2, x1           IF*  IF*  IF   ID*  ID*  ID   EX   MEM  WB
```

**Taken branch predicted not taken, resolved in EX.** Two wrong-path slots are squashed:

```
                      1    2    3    4    5    6    7    8    9
#0   addi x1, x0, 1   IF   ID   EX   MEM  WB
#1   beq x1, x1, skip      IF   ID   EX   MEM  WB
#2   addi x2, x0, 2             IF   IDx
#3   addi x3, x0, 3                  IFx
#4   addi x4, x0, 4                       IF   ID   EX   MEM  WB
```

---

## Hazards and forwarding

Hazard detection runs in ID every cycle. A stall holds the PC and IF/ID and inserts a bubble into
ID/EX. Forwarding priority is **EX/MEM before MEM/WB before the register file**. Nothing is
forwarded from `x0` or from a bubble.

Stall cycles for a consumer that needs a register produced *d* instructions earlier:

| Producer | Distance *d* | Forwarding on | Forwarding off |
|---|---|---|---|
| ALU instruction | 1 | 0 (EX/MEM → EX) | 2 |
| ALU instruction | 2 | 0 (MEM/WB → EX) | 1 |
| `lw` | 1 | **1** (load-use), then MEM/WB → EX | 2 |
| `lw` | 2 | 0 (MEM/WB → EX) | 1 |
| any | ≥ 3 | 0 | 0 (split-cycle register file) |

Branches resolved in **ID** need their operands in ID:
* An ALU producer one instruction before the branch costs 1 stall, then EX/MEM → ID forwarding.
* A load one instruction before the branch costs 2 stalls.

A store's data operand is forwarded like any other operand. All of these values are checked by
the test suite (`tests/verification/test_hand_computed_metrics.py`).

---

## Branch prediction

The predictor is read in **IF**: a predecoder recognises the branch and computes `PC + imm`, so
a *predicted-taken* branch redirects fetch in the next cycle at no cost. There is no BTB. The
branch resolves in **ID, EX (default) or MEM**. On a wrong prediction, the instructions in the
stages before the resolution stage are flushed and fetch restarts at the correct PC. The penalty
emerges from those flushed slots:

| Resolution stage | Flushed stages | Misprediction penalty |
|---|---|---|
| ID | IF | 1 cycle |
| EX | IF, ID | 2 cycles |
| MEM | IF, ID, EX | 3 cycles |

Dynamic predictors are updated at the end of the resolution cycle. A branch fetched in that same
cycle still reads the old state (a "stale read", visible in tight loops). Wrong-path instructions
never write registers or memory, and they can never fault.

| Predictor | Prediction | State |
|---|---|---|
| Always Taken | taken | none |
| Always Not Taken | not taken | none |
| 1-bit | the last outcome of this branch | NT / T per entry (initial NT) |
| 2-bit | taken in WT and ST | SNT / WNT / WT / ST per entry (initial WNT) |

```mermaid
stateDiagram-v2
    direction LR
    SNT: Strongly Not Taken (00)
    WNT: Weakly Not Taken (01)
    WT: Weakly Taken (10)
    ST: Strongly Taken (11)
    SNT --> SNT: NT
    SNT --> WNT: T
    WNT --> SNT: NT
    WNT --> WT: T
    WT --> WNT: NT
    WT --> ST: T
    ST --> WT: NT
    ST --> ST: T
```

The table has one entry per branch PC by default. Optionally it can have a `2^k`-entry table
indexed by `(PC >> 2) mod 2^k`, which can alias. The initial state is configurable.

---

## Performance metrics

All metrics are folds over recorded events; none is a stored constant. Definitions follow
[docs/SIMULATION_RULES.md §9](docs/SIMULATION_RULES.md).

| Metric | Definition and counting convention |
|---|---|
| Clock cycles **C** | Simulated cycles. Cycle 1 is the first fetch; the run ends in the cycle the last instruction completes WB. |
| Retired instructions **N** | Instructions that completed WB. Branches and stores count; bubbles and squashed instructions do not. |
| **CPI** | `C / N`. This is the primary metric, and it includes the 4 fill cycles. |
| **IPC** | `N / C` |
| Steady-state CPI | `(C − 4) / N`. Shown separately; equals 1.00 for an ideal run. |
| Data-hazard stalls **S_D** | Cycles in which ID was held by the hazard unit. Stalls of instructions that are later squashed are excluded (rule R-D8). Load-use stalls are the subset caused by a `lw`. |
| Control-hazard stalls **S_C** | Flushed slots of redirects whose correct target is inside the program. A redirect to the end of the program costs nothing. |
| Branch recovery cycles **R_B** | All flushed slots (1, 2 or 3 per redirect). |
| Bubbles | `S_D + R_B` |
| Branches, correct / incorrect predictions, accuracy | Over resolved (correct-path) branches. `accuracy = correct / branches`. |
| Wrong-path instructions squashed | Instructions with fate *squashed*. |
| Forwards per path | Forwarding events into instructions that are not squashed. |

For every halted run, **C = N + 4 + S_D + S_C** holds. The suite checks it in all 24
configurations, and the Analytics screen displays it. The screens call S_D *stall cycles* and S_C
*flush cycles*, and show the main metrics only; the API returns all of them. Faulted runs and runs that hit the cycle
limit are flagged `partial`.

---

## REST API

All endpoints are under `/api`. Interactive documentation is at http://127.0.0.1:8000/docs. Errors
use one envelope: `{"error": {"code", "message", "diagnostics", "details"}}`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness, version, active sessions |
| POST | `/assembly/validate` | Assemble without running: the program or diagnostics |
| POST | `/simulations` | Create a session `{source, config}`, at cycle 0 |
| POST | `/simulations/compare` | Run one program under 1–12 configurations |
| POST | `/simulations/{id}/step` | Execute 1–1000 cycles |
| POST | `/simulations/{id}/run` | Run to the end (or `max_cycles` more) |
| POST | `/simulations/{id}/reset` · `/rewind` | Restore cycle 0, or an earlier cycle (`cycle` or `steps`) |
| GET | `/simulations/{id}/state` · `/metrics` | Current snapshot, status and metrics |
| GET | `/simulations/{id}/history` · `/history/{cycle}` | Recorded snapshots (paged, at most 100 per request) |
| GET | `/simulations/{id}/timeline?from_cycle=&to_cycle=` | Pipeline-diagram data, ghosts and branch history (whole run, or a window) |
| DELETE | `/simulations/{id}` | Release a session |

The configuration fields are `forwarding`, `predictor`, `predictor_initial_state`,
`predictor_index_bits`, `branch_resolution_stage`, `max_cycles` (≤ 50 000), `data_memory_size`,
`initial_registers` and `initial_memory`. Full contracts:
[docs/API_SPECIFICATION.md](docs/API_SPECIFICATION.md).

---

## Testing

Run every quality gate with:

```powershell
./scripts/check.ps1          # or: bash scripts/check.sh
```

It runs these, in order:
* ruff (lint and format) and mypy (strict);
* **pytest**;
* `tsc -b` (strict), ESLint and Prettier;
* **Vitest**;
* the **production build**;
* **Playwright** end-to-end tests against the real backend and frontend, started automatically.

| Area | Command | Contents |
|---|---|---|
| Backend | `cd backend && .venv/Scripts/python -m pytest` | 1,583 tests: ISA, assembler, reference interpreter, pipeline timing, hazards, predictors, rewind, API, and the Phase 7 verification suite (20 programs × 24 configurations with independent checkers) |
| Frontend | `cd frontend && npm test` | 94 Vitest + React Testing Library tests on responses recorded from the real API |
| Frontend coverage | `cd frontend && npm run test:coverage` | v8 coverage of `src/` |
| End-to-end | `cd frontend && npm run test:e2e` | 20 Playwright flows: the full workflow, cross-checked against the API, plus phone and tablet layouts |
| Fixtures | `cd backend && .venv/Scripts/python scripts/generate_frontend_fixtures.py` | Re-record the frontend fixtures after an API change |

Measured coverage and the full verification method are in
[docs/VERIFICATION.md](docs/VERIFICATION.md).

---

## Known limitations

* **ISA subset only.** There is no `lui`, `auipc`, `jal`/`jalr`, shifts, unsigned compares,
  byte or halfword memory access, `ecall` or CSRs. ABI register names, pseudo-instructions and
  directives are rejected; initial memory comes from the configuration instead of `.data`.
* **No machine-code encoding.** Instructions are kept as decoded fields.
* **No BTB and no jump instructions.** Branch targets are computed by predecode in IF, so a
  predicted-taken branch costs no extra cycle.
* **Separate instruction and data memories**, so there are no structural hazards and no
  self-modifying code. At most 1024 instructions; data memory up to 64 KiB.
* **No caches, multiple issue or out-of-order execution**: this is the classic textbook
  five-stage pipeline.
* **Runs are synchronous.** `run` completes within one request, and *Pause* in the UI stops
  further step requests. A run at the 50,000-cycle maximum takes about 7–10 s on a typical
  laptop. The default limit of 5,000 cycles takes well under a second.
* **Sessions live in server memory** (LRU and TTL). They are lost when the backend restarts and
  are not shared between server processes.
* The interface is designed for laptop and desktop screens. On phones and tablets every screen
  fits the viewport, and the wide datapath and diagram scroll inside their panels.

---

## Repository layout and documentation

```
backend/    FastAPI app; pure-Python simulation engine in app/simulation; tests/
frontend/   React + TypeScript + Vite + Tailwind CSS; src/, e2e/ (Playwright)
docs/       Design and verification documents
scripts/    Setup, dev-server and quality-gate scripts
```

| Document | Contents |
|---|---|
| [System architecture](docs/SYSTEM_ARCHITECTURE.md) | Components, layering, data flow, snapshots and history, frontend design |
| [Pipeline design](docs/PIPELINE_DESIGN.md) | Timing convention, stage logic, hazard and forwarding tables, prediction and recovery, worked diagrams |
| [ISA specification](docs/ISA_SPECIFICATION.md) | Instructions, semantics, assembly syntax, diagnostics |
| [Simulation rules](docs/SIMULATION_RULES.md) | Numbered rules, configuration, predictor state machines, metric formulas, invariants |
| [API specification](docs/API_SPECIFICATION.md) | REST contracts and the error envelope |
| [Verification report](docs/VERIFICATION.md) | Phase 7 audit, verification method, test and coverage results |
| [Development roadmap](docs/DEVELOPMENT_ROADMAP.md) | Phases and status |

**Technology.**
* Backend: Python 3.11, FastAPI, Pydantic, pytest, ruff, mypy.
* Frontend: React 19, TypeScript (strict), Vite, Tailwind CSS v4, shadcn/ui-style components on
  Radix, Lucide, React Router, CodeMirror 6, Recharts, Zod, Vitest, React Testing
  Library, Playwright.
