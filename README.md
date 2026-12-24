<div align="center">

<img src="docs/images/logo.svg" alt="" width="96">

# RISC-V Pipeline Simulator

**Write RISC-V assembly and watch it move through a five-stage pipeline, one clock cycle at a time.**

An educational, cycle-accurate simulator of data hazards, forwarding, stalls and branch prediction.

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-19-20232A?logo=react&logoColor=61DAFB)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-strict-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-4-06B6D4?logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)

[Quick start](#quick-start) · [Screenshots](#screenshots) · [Guided tour](#guided-tour) · [Architecture](#architecture) · [REST API](#rest-api) · [Documentation](#documentation)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/simulator-dark.png">
  <img src="docs/images/simulator-light.png" alt="The pipeline simulator at cycle 5 of a load-use hazard: a bubble is in MEM, and the loaded value x1 = 21 is forwarded from WB to EX" width="900">
</picture>

<sub>A load-use hazard in cycle 5: the bubble is in MEM, and x1 is forwarded from WB to EX.</sub>

</div>

## Overview

The simulator models the classic in-order **IF → ID → EX → MEM → WB** processor from computer
architecture courses. Load an example or write your own program, then step through it to see why
each stall, forward and flush happens, and what it costs.

A pure-Python engine is the only source of truth for processor behaviour. The React frontend draws
the engine's snapshots and never computes pipeline behaviour itself. The final state of a run is
checked against an independent sequential interpreter.

## Features

- **Animated datapath.** See the instruction in each stage and the lines it uses, with forwarding, stalls and flushes in their own colours.
- **Full time control.** Step by cycle or by instruction, play, run to the end, or rewind to any earlier cycle and continue from there.
- **Plain-language explanations.** Ask what is happening in any cycle and get a short answer.
- **Four branch predictors.** Always Taken, Always Not Taken, 1-bit and 2-bit, with the state change after every branch.
- **Performance metrics.** Clock cycles, CPI, stall cycles, flush cycles and prediction accuracy, with a breakdown of where the cycles went.
- **Side-by-side comparison.** Run one program under several settings and read why the results differ.
- **Assembly editor.** Syntax highlighting, errors as you type, built-in examples, and initial register and memory values.
- **Light and dark mode.**

## Screenshots

<table>
  <tr>
    <td width="50%" align="center">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/editor-dark.png">
        <img src="docs/images/editor-light.png" alt="Assembly editor with a counting loop and the processor settings">
      </picture>
      <br><b>Assembly Editor</b>
    </td>
    <td width="50%" align="center">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/branch-dark.png">
        <img src="docs/images/branch-light.png" alt="Branch prediction screen with the state machine of the 2-bit predictor">
      </picture>
      <br><b>Branch Prediction</b>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/analytics-dark.png">
        <img src="docs/images/analytics-light.png" alt="Performance analytics with a breakdown of 38 clock cycles">
      </picture>
      <br><b>Performance Analytics</b>
    </td>
    <td width="50%" align="center">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="docs/images/compare-dark.png">
        <img src="docs/images/compare-light.png" alt="Performance comparison of all four branch predictors">
      </picture>
      <br><b>Performance Comparison</b>
    </td>
  </tr>
</table>

## Quick start

You need **Python 3.11+** and **Node.js 20.19+** with npm.

```bash
git clone https://github.com/ranaabdulrehmannoon/riscv-pipeline-simulator.git
cd riscv-pipeline-simulator
```

### Windows (PowerShell)

```powershell
./scripts/setup.ps1          # install everything, once
./scripts/dev-backend.ps1    # terminal 1: API on http://127.0.0.1:8000
./scripts/dev-frontend.ps1   # terminal 2: app on http://localhost:5173
```

### Linux and macOS

```bash
# Terminal 1: backend
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```bash
# Terminal 2: frontend
cd frontend
npm ci
npm run dev
```

Then open **http://localhost:5173**.

<details>
<summary><b>Configuration and production build</b></summary>

<br>

The defaults work without any configuration. To change them, copy `backend/.env.example` to
`backend/.env`, or `frontend/.env.example` to `frontend/.env.local`.

| Variable | Default | Purpose |
|---|---|---|
| `RISCV_SIM_ENVIRONMENT` | `development` | `development`, `test` or `production` |
| `RISCV_SIM_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Origins that may call the API directly |
| `RISCV_SIM_LOG_LEVEL` | `INFO` | Python logging level |
| `RISCV_SIM_MAX_SESSIONS` | `32` | Simulations kept in memory |
| `RISCV_SIM_SESSION_TTL_SECONDS` | `1800` | Idle lifetime of a simulation |
| `VITE_API_BASE_URL` | `/api` | API address used by the browser |
| `VITE_DEV_API_PROXY_TARGET` | `http://127.0.0.1:8000` | Where the dev server forwards `/api` |

`npm run build` in `frontend/` writes the production build to `frontend/dist`. `npm run preview`
serves it locally.

</details>

## Guided tour

In the Assembly Editor, choose **Load example**, then press **Run**.

| Example | What to look for |
|---|---|
| **Load-use stall** | The `and` waits in ID in cycle 3, a bubble enters EX in cycle 4, and the value is forwarded from WB in cycle 5. |
| **Forwarding from MEM and WB** | `x2 = -20` reaches EX from MEM in cycle 4 and from WB in cycle 5. |
| **Scheduling: before** and **after** | Moving one load up removes both stalls: 13 cycles become 11. |
| **Dependency chain** | Compare forwarding on and off to see how many stall cycles forwarding saves. |
| **Wrong prediction** | The branch is checked in EX in cycle 4, and two wrong-path instructions are flushed. |
| **Counting loop** | Compare all four predictors: Always Taken needs 36 cycles, Always Not Taken needs 54. |

To go back in time, click any cycle in the pipeline diagram and press **Rewind**.

## Instruction set

Thirteen RISC-V instructions are supported:

| Type | Instructions | Syntax |
|---|---|---|
| Arithmetic and logic | `add` `sub` `and` `or` `xor` `slt` | `add rd, rs1, rs2` |
| Immediate | `addi` | `addi rd, rs1, imm` |
| Memory | `lw` `sw` | `lw rd, offset(rs1)` · `sw rs2, offset(rs1)` |
| Branch | `beq` `bne` `blt` `bge` | `beq rs1, rs2, label` |

```asm
# Sum 1..10 into x2
    addi x1, x0, 10         # counter
    addi x2, x0, 0          # sum
loop:
    add  x2, x2, x1
    addi x1, x1, -1
    bne  x1, x0, loop       # taken 9 times, then not taken
```

Registers are `x0` to `x31`. Immediates can be decimal, `0x` hexadecimal or `0b` binary, and
comments start with `#` or `//`. See the [ISA specification](docs/ISA_SPECIFICATION.md) for exact
semantics and error messages.

## How the pipeline behaves

```mermaid
flowchart LR
    PC[PC] --> IF
    subgraph Pipeline
      IF["IF<br/>fetch, predict"] --> L1[["IF/ID"]] --> ID["ID<br/>decode,<br/>register read"]
      ID --> L2[["ID/EX"]] --> EX["EX<br/>ALU, address,<br/>branch check"] --> L3[["EX/MEM"]] --> MEM["MEM<br/>data memory"] --> L4[["MEM/WB"]] --> WB["WB<br/>register write"]
    end
    L3 -. "forward" .-> EX
    L4 -. "forward" .-> EX
    HDU{{"Hazard detection unit"}} -. "stall" .-> ID
    BP{{"Branch predictor"}} -. "taken / not taken" .-> IF
    EX -. "flush, redirect" .-> PC
```

**Data hazards.** Stall cycles when an instruction needs a register written *d* instructions earlier:

| Producer | Distance *d* | Forwarding on | Forwarding off |
|---|:---:|:---:|:---:|
| ALU instruction | 1 | 0 | 2 |
| ALU instruction | 2 | 0 | 1 |
| `lw` | 1 | **1** (load-use) | 2 |
| `lw` | 2 | 0 | 1 |
| any | ≥ 3 | 0 | 0 |

**Control hazards.** Branches are predicted in IF and checked in EX, so a wrong prediction costs up
to 2 cycles. Through the API, branches can also be checked in ID (1 cycle) or MEM (3 cycles).

**Cycle count.** Every completed run of *N* instructions satisfies:

> clock cycles = *N* + 4 + stall cycles + flush cycles

<details>
<summary><b>Pipeline diagrams: load-use hazard and wrong prediction</b></summary>

<br>

`*` marks a stalled stage and `x` a flushed one.

Load-use hazard with forwarding on: one stall, then a forward from WB to EX.

```text
                    1    2    3    4    5    6    7    8
#0   lw x1, 0(x0)   IF   ID   EX   MEM  WB
#1   add x2, x1, x1      IF   ID*  ID   EX   MEM  WB
#2   sub x3, x2, x1           IF*  IF   ID   EX   MEM  WB
```

Taken branch predicted not taken: two wrong-path instructions are flushed.

```text
                      1    2    3    4    5    6    7    8    9
#0   addi x1, x0, 1   IF   ID   EX   MEM  WB
#1   beq x1, x1, skip      IF   ID   EX   MEM  WB
#2   addi x2, x0, 2             IF   IDx
#3   addi x3, x0, 3                  IFx
#4   addi x4, x0, 4                       IF   ID   EX   MEM  WB
```

</details>

<details>
<summary><b>State machine of the 2-bit predictor</b></summary>

<br>

Each branch starts in Weakly Not Taken. `T` means the branch was taken, `NT` not taken.

```mermaid
stateDiagram-v2
    direction LR
    SNT: Strongly Not Taken
    WNT: Weakly Not Taken
    WT: Weakly Taken
    ST: Strongly Taken
    SNT --> SNT: NT
    SNT --> WNT: T
    WNT --> SNT: NT
    WNT --> WT: T
    WT --> WNT: NT
    WT --> ST: T
    ST --> WT: NT
    ST --> ST: T
```

</details>

The full rules are in [Pipeline design](docs/PIPELINE_DESIGN.md) and
[Simulation rules](docs/SIMULATION_RULES.md).

## Architecture

```mermaid
flowchart LR
    UI["React frontend<br/>editor, datapath, charts"] <-->|"JSON over HTTP"| API["FastAPI service<br/>sessions, validation"]
    API <--> ENG["Simulation engine<br/>pure Python"]
    ENG --- REF["Reference interpreter<br/>independent check"]
```

- **Engine:** uses only the Python standard library. Each cycle produces an immutable snapshot and typed events. Metrics are computed from those events, and rewinding restores a snapshot.
- **API:** keeps simulation sessions in memory and maps engine results to Pydantic models.
- **Frontend:** validates every API response with Zod before drawing it.

| Layer | Technology |
|---|---|
| Backend | Python, FastAPI, Pydantic, Uvicorn |
| Frontend | React, TypeScript, Vite, Tailwind CSS, Radix UI, CodeMirror, Recharts, Zod |
| Quality | pytest, mypy, Ruff, Vitest, React Testing Library, Playwright, ESLint, Prettier |

```text
backend/    FastAPI app, simulation engine (app/simulation) and tests
frontend/   React app (src) and Playwright tests (e2e)
docs/       Design, API and verification documents
scripts/    Setup, development and quality-check scripts
```

## REST API

Everything the interface does goes through the API. With the backend running, interactive
documentation is at **http://127.0.0.1:8000/docs**.

```bash
curl -X POST http://127.0.0.1:8000/api/simulations \
  -H "Content-Type: application/json" \
  -d '{"source": "addi x1, x0, 5\nadd x2, x1, x1", "config": {"forwarding": true, "predictor": "two_bit"}}'
```

<details>
<summary><b>Endpoints</b></summary>

<br>

All paths start with `/api`.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Service status |
| `POST` | `/assembly/validate` | Check a program without running it |
| `POST` | `/simulations` | Create a simulation at cycle 0 |
| `POST` | `/simulations/compare` | Run one program under 1 to 12 configurations |
| `POST` | `/simulations/{id}/step` | Execute 1 to 1000 cycles |
| `POST` | `/simulations/{id}/run` | Run to the end |
| `POST` | `/simulations/{id}/reset` | Go back to cycle 0 |
| `POST` | `/simulations/{id}/rewind` | Go back to an earlier cycle |
| `GET` | `/simulations/{id}/state` | Current processor state |
| `GET` | `/simulations/{id}/metrics` | Performance metrics |
| `GET` | `/simulations/{id}/history` | Recorded snapshots, paged |
| `GET` | `/simulations/{id}/history/{cycle}` | Snapshot of one cycle |
| `GET` | `/simulations/{id}/timeline` | Pipeline diagram and branch history |
| `DELETE` | `/simulations/{id}` | Delete a simulation |

</details>

Request and response formats are in the [API specification](docs/API_SPECIFICATION.md).

## Testing

Run every check (linting, types, tests and the production build) with one command:

```bash
bash scripts/check.sh        # Windows PowerShell: ./scripts/check.ps1
```

| Suite | Command | Covers |
|---|---|---|
| Backend | `python -m pytest` in `backend/`, using its `.venv` | 1,500+ tests: ISA, timing, hazards, predictors, rewind, API, and 20 programs in 24 configurations |
| Frontend | `npm test` in `frontend/` | Components, state and the API contract |
| End to end | `npm run test:e2e` in `frontend/` | Complete workflows in a browser against the real backend |

The end-to-end tests need a browser: run `npx playwright install chromium` in `frontend/` once. The
method is described in the [verification report](docs/VERIFICATION.md).

## Limitations

- Only the 13 instructions above are supported: no jumps, shifts, byte access, pseudo-instructions, directives or ABI register names.
- There are no caches, structural hazards, multiple issue or out-of-order execution.
- Branch targets are computed in IF, so a correctly predicted taken branch costs no extra cycle.
- Simulations are kept in server memory and are lost when the backend restarts.

## Documentation

| Document | Contents |
|---|---|
| [System architecture](docs/SYSTEM_ARCHITECTURE.md) | Components, data flow, snapshots and frontend design |
| [Pipeline design](docs/PIPELINE_DESIGN.md) | Stage logic, hazards, forwarding, prediction and worked diagrams |
| [ISA specification](docs/ISA_SPECIFICATION.md) | Instructions, semantics, syntax and diagnostics |
| [Simulation rules](docs/SIMULATION_RULES.md) | Numbered rules, configuration and metric formulas |
| [API specification](docs/API_SPECIFICATION.md) | Request, response and error formats |
| [Verification report](docs/VERIFICATION.md) | Verification method and results |
| [Development roadmap](docs/DEVELOPMENT_ROADMAP.md) | Project phases and status |
