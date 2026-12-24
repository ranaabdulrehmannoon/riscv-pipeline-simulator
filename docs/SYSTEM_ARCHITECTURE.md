# System Architecture

Status: **Implemented (Phases 0–7).** This started as the Phase 0 design baseline and has been
updated in every phase that changed it. Section 5.1 records the Phase 7 performance work.

Related documents:
[PIPELINE_DESIGN](PIPELINE_DESIGN.md) ·
[SIMULATION_RULES](SIMULATION_RULES.md) ·
[ISA_SPECIFICATION](ISA_SPECIFICATION.md) ·
[API_SPECIFICATION](API_SPECIFICATION.md) ·
[DEVELOPMENT_ROADMAP](DEVELOPMENT_ROADMAP.md)

---

## 1. Goals that drive the architecture

| Goal | Architectural consequence |
|---|---|
| One source of truth for processor behaviour | Every architectural and micro-architectural fact is computed by the Python engine. The frontend only renders and indexes data the engine produced. |
| Engine usable without the web stack | `app/simulation` imports only the standard library. An automated test (`tests/test_architecture.py`) fails the build if it imports FastAPI, Pydantic, or any other `app` layer. |
| Verifiable correctness | A sequential **reference interpreter** defines the architectural result of every program. The pipelined engine must reach the identical final architectural state for every configuration (differential testing). |
| Inspect any past cycle | The engine emits an immutable snapshot per cycle. History is a list of snapshots, so rewinding is an index lookup, not a re-simulation or a reversal of state. |
| Explanations come from real events | The pipeline emits typed events (stall, forward, predict, resolve, flush and so on). The explanation text is generated from those events by the engine's `explain` module. |
| No hidden constants | Penalties, stall counts and metrics come from counted events. The documents give formulas, never fixed values. |

---

## 2. High-level component view

```
┌──────────────────────────── Browser ────────────────────────────┐
│ React + TypeScript (Vite)                                       │
│                                                                 │
│  pages/ ── components/pipeline (SVG) ── charts                  │
│      │            │                                             │
│      │      playback controller (cycle index, play/pause, speed)│
│      │            │   indexes snapshots; never simulates        │
│      └──── api/ (typed client + runtime type guards) ───────────┼──┐
└─────────────────────────────────────────────────────────────────┘  │ HTTP/JSON
                                                                     │ /api   
┌──────────────────────────── FastAPI ─────────────────────────────┐ │
│ app/api      routers: HTTP mapping and validation only           │◄┘
│ app/models   Pydantic schemas = public API contract              │
│ app/services session store, simulation/comparison services,      │
│              engine → API model mappers                          │
│ app/core     settings, error types, app factory helpers          │
└───────────────┬──────────────────────────────────────────────────┘
                │ plain Python calls (dataclasses in, dataclasses out)
┌───────────────▼──────── app/simulation (pure Python) ────────────┐
│ assembler → Program ─┬─► reference interpreter (sequential)      │
│                      └─► pipeline engine                         │
│                            ├─ hazards (detection + forwarding)   │
│                            ├─ prediction (predictor interface)   │
│                            ├─ state (registers, memories)        │
│                            ├─ history (immutable snapshots)      │
│                            ├─ metrics (counters → derived)       │
│                            └─ explain (events → text)            │
└──────────────────────────────────────────────────────────────────┘
```

Dependencies point **downward only**: `api → services → simulation` and
`api → models`. `services` imports `models` to build responses. `simulation` imports nothing
above it.

---

## 3. Repository structure

```
riscv-pipeline-simulator/
├── backend/
│   ├── app/
│   │   ├── api/            FastAPI routers (routes/<resource>.py) + router.py
│   │   ├── core/           settings (pydantic-settings), errors, logging setup
│   │   ├── models/         Pydantic request/response schemas
│   │   ├── services/       sessions, simulation & comparison services, mappers
│   │   ├── simulation/     pure-Python engine (see §4)
│   │   ├── utils/          small helpers for non-engine layers
│   │   └── main.py         create_app() factory + ASGI `app`
│   ├── tests/              pytest suites (engine, services, API, architecture)
│   ├── pyproject.toml      pytest / ruff / mypy configuration
│   ├── requirements.txt    pinned runtime dependencies
│   └── requirements-dev.txt
├── frontend/
│   ├── src/
│   │   ├── api/            typed HTTP client, contract types + type guards
│   │   ├── components/ui/  shadcn/ui primitives (added as needed)
│   │   ├── components/pipeline/  custom SVG pipeline visualisation (planned)
│   │   ├── lib/            framework-free utilities (formatting, cn)
│   │   └── test/           Vitest setup
│   ├── e2e/                Playwright end-to-end specs (real backend + frontend)
│   └── vite.config.ts, vitest.config.ts, playwright.config.ts, eslint.config.js, tsconfig*.json
├── docs/                   design documents (this folder)
├── scripts/                setup / dev / check scripts (PowerShell + POSIX)
└── README.md
```

### 3.1 Structural decisions

1. **The engine lives at `backend/app/simulation`, not in a separate top-level package.** One
   Python project means one virtualenv, one test run and one type-check. Independence is enforced
   by a test, not left to discipline. If the engine is ever published on its own, it can be
   moved out without code changes, because it has no inward dependencies.
2. **The engine has sub-packages per hardware concern** instead of one large module. This mirrors
   the hardware blocks students learn (hazard unit, forwarding unit, predictor) and keeps each unit
   testable on its own.
3. **Engine data types are frozen `dataclasses`, not Pydantic models.** Pydantic belongs to the
   API boundary. `app/services/mappers` converts engine dataclasses into API models. This keeps
   the engine dependency-free and lets the API contract change without touching the engine.
4. **The frontend is organised by feature**, not by file type. Shared visual primitives live in
   `components/`. Server access lives only in `api/`.
5. **A `scripts/` folder was added** to the suggested layout. It gives one-command setup,
   development and quality gates on Windows (PowerShell) and POSIX shells.

---

## 4. Simulation engine (`app/simulation`)

Each sub-package is created in the phase that implements it. **Implemented so far:**
`errors`, `isa`, `assembler`, `state`, `reference` (Phase 1); `stages`, `hazards`, `pipeline`,
`history`, `verification` (Phase 2); `prediction`, `comparison` (Phase 3). Implemented rows are marked ✅ and list their actual
type names; the other rows are still planned.

| Package | Responsibility | Key types (planned names) |
|---|---|---|
| `isa` ✅ | Static description of the supported subset: mnemonic → format, operand roles, which registers are read or written, and the semantics function. A single table drives the assembler, the interpreter and the pipeline, so instruction behaviour is defined in exactly one place. | `Opcode`, `InstructionFormat`, `OpcodeSpec`, `OPCODE_SPECS`; `execute_alu`, `evaluate_branch`, `effective_address`; `to_u32`, `to_signed` |
| `assembler` ✅ | Tokenise, parse, validate operands and ranges, resolve labels (two passes), and produce diagnostics with line and column. | `assemble()`, `Program`, `Instruction`, `AssemblyError`, `Diagnostic`, `DiagnosticCode` |
| `state` ✅ | 32-bit register file (x0 hard-wired), byte-addressed little-endian data memory with alignment and bounds checks, read-only instruction memory. | `RegisterFile`, `RegisterWrite`, `DataMemory`, `MemoryAccessError`, `InstructionMemory` |
| `reference` ✅ | Sequential interpreter: executes one instruction per step, records an execution trace, and enforces the step limit. It defines architectural correctness. | `ReferenceInterpreter`, `ReferenceConfig`, `ExecutionResult`, `ExecutionStatus`, `TraceEntry`, `format_trace()`, `run_program()` |
| `pipeline` ✅ | Five-stage engine: stage logic, pipeline registers, per-cycle evaluation order, PC selection, flush and stall application, typed events, immutable snapshots and per-instruction timelines. | `PipelineProcessor`, `run_pipeline()`, `PipelineConfig`, `IfIdLatch`, `IdExLatch`, `ExMemLatch`, `MemWbLatch`, `Bubble`, `CycleSnapshot`, `StageView`, `InstructionTimeline`, `PipelineResult`, `pipeline_diagram()` |
| `hazards` ✅ | Hazard detection unit (classifies dependencies, decides whether to stall) and forwarding unit (selects the operand source). Pure functions of latched state; they depend only on static instructions, not on pipeline internals. | `HazardDetectionUnit`, `HazardAnalysis`, `Dependency`, `StallDecision`, `ForwardingUnit`, `ProducerValue`, `OperandSource` |
| `prediction` ✅ | Predictor interface and the four implementations, with configurable initial state and table indexing. It knows nothing about the pipeline. | `BranchPredictor`, `create_predictor()`, `PredictorKind`, `OneBitState`, `TwoBitState`, `Prediction`, `PredictorUpdate`, `PredictorSnapshot` |
| `comparison` ✅ | Runs one program under several predictors with otherwise identical configuration. | `compare_predictors()` |
| `history` ✅ | Navigation over the immutable snapshots (cycle lookup, retire-cycle stepping). The snapshot types live in `pipeline/snapshot.py`, next to the engine that produces them. | `SimulationHistory` |
| `verification` ✅ | Architectural equivalence check against the reference interpreter (invariant I2). | `compare_with_reference()`, `EquivalenceReport` |
| `metrics` | Event counters during simulation, and derived metrics afterwards. | `MetricCounters`, `PerformanceMetrics` |
| `explain` | Turns typed events into plain-language explanations. | `explain(event, program) -> str` |

### 4.1 Instruction representation

Two levels, kept strictly apart:

**Static instruction** (produced by the assembler, immutable; one per source instruction):

| Field | Type | Meaning |
|---|---|---|
| `id` | `int` | Index in program order (0-based). `pc == 4 * id`. |
| `pc` | `int` | Byte address in instruction memory. |
| `opcode` | `Opcode` | e.g. `ADD`, `LW`, `BEQ`. |
| `rd` | `int \| None` | Destination register. `None` for `SW` and branches. |
| `rs1`, `rs2` | `int \| None` | Source registers. `None` when the format has none. |
| `imm` | `int \| None` | Sign-extended immediate (I/S types), or the branch byte offset (B type). |
| `target_label` | `str \| None` | Label written in the source, for branches. |
| `target_pc` | `int \| None` | Resolved branch target `pc + imm`. |
| `source_text` | `str` | Normalised assembly text, e.g. `add x3, x1, x2`. |
| `line` | `int` | 1-based source line. |

Derived, not stored: `reads` (the set of source registers actually read, excluding x0) and
`writes` (`rd` if it is not x0). The hazard logic uses only these derived sets, so instructions
that do not read `rs2` never cause false hazards.

**Dynamic instruction** (pipeline only; one per fetch, including wrong-path fetches):

| Field | Meaning |
|---|---|
| `seq` | Fetch sequence number, unique per simulation, increasing with fetch order. |
| `static` | Reference to the static instruction. |
| `fetch_cycle` | Cycle in which it was fetched. |
| `speculative` | `True` while an older unresolved branch exists. Set at fetch; cleared when that branch resolves correctly. |
| `prediction` | For branches: predicted direction, predicted next PC, predictor state used. |
| `fate` | `in_flight` → `retired` or `squashed`. Final. |
| `stage_history` | `(cycle, stage, status)` triples, used for the pipeline diagram. |

### 4.2 Processor state representation

* **Register file**: 32 entries stored as unsigned Python ints in `[0, 2^32)`. Signed views are
  computed on demand. A write to x0 is discarded at the register file boundary, so it cannot
  happen anywhere else.
* **Data memory**: sparse `dict[word_address → u32]` with fixed size `data_memory_size` bytes.
  Uninitialised words read as 0. Every access is checked for 4-byte alignment and bounds before
  it is performed.
* **Instruction memory**: an immutable tuple of static instructions indexed by `pc // 4`.
* **Pipeline registers**: `IF/ID`, `ID/EX`, `EX/MEM`, `MEM/WB`. Each is either a frozen dataclass
  holding the latched fields of one dynamic instruction, or a **bubble** marker with a reason
  (`stall`, `flush`, `empty`).
* **PC**: the address the IF stage fetches in the next cycle.
* **Status**: `ready` → `running` → `halted` | `faulted` | `limit_exceeded`.

### 4.3 Branch predictor interface

```python
class BranchPredictor(Protocol):
    @property
    def kind(self) -> PredictorKind: ...  # always_taken | always_not_taken | one_bit | two_bit

    def predict(self, pc: int) -> Prediction:
        """Direction for the branch at `pc`. Pure: must not change state."""

    def update(self, pc: int, taken: bool) -> PredictorUpdate:
        """Train on the resolved outcome; returns the state before and after."""

    def snapshot(self) -> PredictorSnapshot:
        """Immutable view of all table entries for visualisation."""
```

* The predictor decides **direction only**. The IF stage computes the target from the fetched
  instruction (PC + B-immediate, see PIPELINE_DESIGN §5.1).
* Static predictors return `state=None` and `update` is a recorded no-op.
* Dynamic predictors keep one entry per branch PC by default (no aliasing). Optionally they use
  a 2^k-entry table indexed by `(pc >> 2) mod 2^k`, which can alias. An unseen branch is
  predicted from the configured initial state (`Prediction.seen = False`), and its entry is
  created by its first `update` (SIMULATION_RULES R-P1, R-P2).

### 4.4 Hazard interfaces

```python
class HazardDetectionUnit:
    def evaluate(self, in_id: DynamicInstruction | None,
                 in_ex: IdEx, in_mem: ExMem, config: PipelineConfig) -> StallDecision | None:
        """Return why the instruction in ID must stall this cycle, or None."""

class ForwardingUnit:
    def select(self, register: int, consumer_stage: Stage,
               ex_mem: ExMem, mem_wb: MemWb, register_file_value: int) -> OperandSource:
        """Pick the newest available value for `register` and report its path."""
```

`StallDecision` names the consumer, the responsible producer, the register and the reason.
`OperandSource` carries the value, the path (`EX/MEM→EX`, `MEM/WB→EX`, `EX/MEM→ID`, `REG`) and the
producer's `seq`. Both are recorded as events. The decision rules are in PIPELINE_DESIGN §4.

### 4.5 Events

Every observable micro-architectural action is a typed, frozen event attached to the cycle where
it happens: `fetch`, `branch_predicted`, `stall`, `forward`, `branch_resolved`, `flush`,
`register_write`, `memory_read`, `memory_write`, `retire`, `fault`, `halt`. Metrics are folds over
events and explanations are renderings of events, so the visualisation, the metrics and the text
cannot disagree.

---

## 5. Snapshot and history architecture

```
PipelineProcessor.step() ──► CycleSnapshot(n) ──► SimulationHistory.append()
                                   │
    immutable: stage views, latched pipeline registers, register-file tuple,
    memory image (copy-on-write), predictor snapshot, events, cumulative counters
```

* `step()` advances exactly one clock cycle and returns the snapshot of that cycle. The engine
  never mutates a snapshot after returning it.
* **Copy-on-write memory**: a snapshot references the memory image that was current at the end of
  its cycle. A new image (a shallow dict copy) is created only in cycles that perform a store, so
  the cost is proportional to the number of stores, not the number of cycles.
* The register file is a 32-tuple per snapshot (a fixed, small cost).
* **Rewind and jump** are index operations on the history list. **Step one instruction** uses the
  `retire` events: the next stop is the next cycle that contains a `retire` event.
* `run_to_completion(max_cycles)` repeatedly calls `step()` until the status is no longer
  `running`. Hitting the cycle limit sets `limit_exceeded` and keeps everything recorded so far.
* Snapshot 0 is the reset state before the first cycle (empty pipeline, initial registers and
  memory). Snapshot *n* (n ≥ 1) is the state during and at the end of cycle *n*, as defined in
  PIPELINE_DESIGN §2.

### 5.1 Cost per cycle (Phase 7 performance audit)

Measured on a loop program, with a profiler and timings before and after each change:

| Finding | Fix | Effect |
|---|---|---|
| `frozenset.issubset(dict)` in the stage view copied *every* resolved branch into a set on each call, so the total cost was O(n²). | Membership test per pending branch (at most a few). | A 48k-cycle run went from 85 s to about 7–10 s; per-cycle cost is close to flat. |
| Every `step` response rebuilt the full result (timeline and a stats fold over all snapshots), so playing a long run got slower with every cycle. | `StatsAccumulator` keeps the statistics incrementally (rebuilt on rewind). The full result is built once per terminal cycle, for the cached reference check. | At cycle 48k, `state`/`metrics` dropped from about 700 ms to about 15 ms, and `create` from 1.4 s to 0.1 s. |
| The frontend re-downloaded the whole timeline after every state change. The payload grew by about 500 bytes per cycle (24 MB at 48k cycles). | `GET /timeline?from_cycle=&to_cycle=` returns one window, built by `PipelineProcessor.timeline_window` without building the whole result. The UI fetches only the 40-cycle window its diagram shows, and fetches again when history navigation leaves it. | The payload is about 22 kB for any run length. A window at cycle 48k takes about 30–50 ms, compared with 3–6 s for the whole timeline. |
| The datapath SVG and the pipeline diagram re-rendered on busy/idle state changes. | `React.memo` with stable props (`useCallback` and `useMemo` in the page). | Renders per step dropped from 2 to 1 for both components (measured). |

Memory: a snapshot costs about 3.1 kB (measured with `tracemalloc`: 149 MB retained for 48k
cycles), and it is linear in cycles because memory images are copy-on-write. The 50,000-cycle cap
and the LRU session limit bound the total.

---

## 6. Data flow between frontend and backend

The API is a **stateful stepping API** (Phase 4, as issued). See API_SPECIFICATION for the
contracts.

1. **Editing.** The editor sends the source to `POST /api/assembly/validate` (debounced) and gets
   the program listing, or diagnostics with line and column for inline display.
2. **Create.** `POST /api/simulations` with source and config. The backend assembles the program
   and creates a session that owns one `PipelineProcessor` at cycle 0.
3. **Execute.** `step` (1–1000 cycles) and `run` (until the end or a cycle budget) advance the
   engine inside the request and return the new state.
4. **Inspect.** `GET /history` (paged) and `GET /history/{cycle}` return recorded immutable
   snapshots without changing the simulation. The frontend playback controller can move through
   them freely. `rewind` and `reset` restore the engine to an earlier cycle; the engine is
   deterministic, so stepping again reproduces the same future. `GET /timeline` returns the
   pipeline-diagram data, ghost instructions and branch history.
5. **Compare.** `POST /api/simulations/compare` runs the same program under several
   configurations and returns metrics for each.

The frontend never computes processor behaviour. Every value it displays comes from an engine
snapshot or a value derived by the engine.

**Design change (Phase 4).** The Phase 0 design ran each simulation to completion at creation and
served cycle windows. Phase 4 specified a stateful step/run/rewind API instead. History reads
still never mutate state, so the frontend keeps the read-only playback model, and true rewinding
is now an engine operation (`PipelineProcessor.rewind`) rather than only an index move.

### 6.1 Session store

`app/services/sessions.py` is an in-memory LRU bounded by `RISCV_SIM_MAX_SESSIONS` (default 32),
with an idle time-to-live of `RISCV_SIM_SESSION_TTL_SECONDS` (default 1800). Sessions are keyed
by a random UUID. Each session has its own lock, so concurrent requests on one simulation are
serialised. An expired session returns `404 session_not_found`. Recreating it gives identical
results, because the engine is deterministic.

### 6.2 Backend layering in practice

* `app/api/routes/*`: thin routers, which validate input through the Pydantic models and
  delegate.
* `app/services/simulation_service.py`: the use cases (create, step, run, rewind, compare and so
  on); this layer only calls the engine.
* `app/services/mappers.py`: converts immutable engine dataclasses into response models.
* `app/core/errors.py`: maps every engine exception to the single error envelope.
* `app/core/logging.py`: request logging with `X-Request-ID`.

---

## 7. Frontend architecture

Status: **implemented in Phase 5**, integrated and extended with analytics in Phase 6 (`frontend/src`).

| Concern | Approach |
|---|---|
| Build / language | Vite + React 19 + TypeScript (strict, `noUncheckedIndexedAccess`). Heavy screens (CodeMirror, Recharts) are lazy-loaded route chunks. |
| Styling | Tailwind CSS v4 with design tokens in `src/index.css` (`@theme`): light, high-contrast theme with white panels on a warm neutral background; teal primary; violet = branch prediction; green = correct; red = misprediction and flush; amber = stalls and hazards; one hue per pipeline stage. shadcn/ui-style primitives on Radix in `components/ui`. |
| Icons / motion / charts | Lucide React. A CSS animation gives a short fade-in when a stage's occupant changes (no exit animation, so a stale instruction is never shown; reduced-motion respected). Recharts for the comparison bar charts (one measure per chart, one series per chart). |
| Server access | Only through `src/api`. `schemas.ts` holds Zod schemas that mirror API_SPECIFICATION and generate the TypeScript types. Every response is parsed through them, and error envelopes are decoded into `ApiError` (`code`, `message`, `diagnostics`). |
| Workspace state | `state/workspace.tsx` holds the source and configuration (localStorage as a guarded convenience). |
| Simulation state | `state/simulation.tsx` is a provider over a pure, unit-tested reducer (`state/simulationReducer.ts`). It stores only backend data: the live `SimulationState`, a cache of backend snapshots keyed by cycle, and the timeline. The displayed cycle is either the live cycle or a cached recorded cycle. |
| Controls | Every control maps to backend requests. Next (one cycle), Step instruction (repeated `step` until a `retire` event, capped at 64), Run to end, Rewind (`steps: 1`, or to the inspected cycle), Reset. **Play/Pause** plays by requesting one backend cycle per tick at the chosen speed; Pause stops requesting, because backend runs are synchronous. The cycle slider and arrows read recorded history (`history/{cycle}`) without changing the engine. |
| Routing | React Router: `/` dashboard, `/editor`, `/simulator`, `/branch-lab`, `/analytics`, `/compare`, plus a not-found screen. |
| Ref-consistent actions | The simulation provider updates a `sessionRef` synchronously through `commit(action)` (reducer applied to the ref, then `dispatch`). Chained actions, such as `start()` followed by `runToEnd()`, therefore see the new simulation id at once instead of waiting for a render. Phase 6 found and fixed this stale-ref bug. Creating a new simulation releases (DELETEs) the previous session and resets every cache, so no state leaks between sessions. |
| Derived views (Phase 6) | `lib/metrics.ts` (names and meanings of the shown metrics, and the cycle breakdown: clock cycles = instructions + 4 + stall cycles + flush cycles), `lib/insights.ts` (short reasons why the results of a comparison differ) and `lib/explanations.ts` (groups one snapshot's events into questions answered with the engine's own explanation text). None of them simulate anything; they only rearrange backend values. |
| Editor | CodeMirror 6 with a custom RISC-V highlighting mode (mnemonics, registers, labels, immediates, comments), line numbers, undo history and inline lint markers from backend diagnostics. Validation is debounced and also available on demand. A whitespace-only formatter (`lib/riscv.ts`) never changes tokens. |
| Pipeline visualisation | `StageDiagram` (SVG): the pipelined datapath, with only the main parts and lines (PC, instruction memory, control, registers, two Muxes, ALU, data memory, the four pipeline registers, hazard detection unit, forwarding unit, branch predictor) and the instruction of each stage on top. Lines are dark when the instruction uses them; forwarding, stall and flush have their own colour. `PipelineTimeline`: the instruction × cycle grid with ghost rows, windowed to 40 cycles around the displayed cycle. |
| Inspector | 32 registers (decimal and hex), non-zero memory words and pipeline registers, with changes highlighted from the cycle's events; the saved state of the branch predictor; the main results of the run. |
| Testing | Vitest + RTL on fixtures **recorded from the real API** (`backend/scripts/generate_frontend_fixtures.py` → `src/test/fixtures/api.json`), plus a contract test that parses every fixture with the Zod schemas. Playwright runs end-to-end flows against the real backend, plus laptop-viewport layout checks. |

### 7.1 Screens

Implemented: **Dashboard**, **Assembly Editor**, **Pipeline Simulator** (controls, datapath,
"What is happening in cycle N?", pipeline diagram, results, and the inspector), **Branch
Prediction** screen (a stepper over every checked branch, with an SVG state machine for the 1-bit and
2-bit predictors), **Performance Analytics** (the main metrics with their meaning, and a cycle
breakdown bar) and **Performance Comparison** (presets A forwarding on/off, B Always Taken vs
Always Not Taken, C 1-bit vs 2-bit, D all four predictors; a table, bar charts, and the reasons
for the differences).

The screens use simple words and leave out the advanced settings. `toConfigInput` in `state/workspaceModel.ts` always sends branch resolution in EX and a
limit of 5000 cycles; the API still accepts every setting.

Planned: Learning panel and Documentation/About screens. A dedicated register and memory screen
may be added; its function is already part of the simulator's inspector.

---

## 8. Error-handling strategy

* **Engine**: specific exception types: `AssemblyError` (with a list of diagnostics),
  `MemoryAccessError` (misaligned or out-of-bounds; becomes a *fault* in the simulation), and
  `SimulationInvariantError` (an internal bug, such as a forwarding request from a load still in
  EX). Faults are part of the simulation result. Invariant errors are never swallowed.
* **API**: a single error envelope (API_SPECIFICATION §3). Assembly errors return `422` with
  diagnostics. Unknown sessions return `404`. Unexpected exceptions are logged with a stack trace
  and return `500` with a generic message. Exceptions are never caught and ignored silently
  (`ruff` rule `S110` is enabled).
* **Frontend**: `ApiError` with `kind` ∈ {`network`, `http`, `invalid-response`}. Every screen
  renders an explicit error state.

---

## 9. Testing strategy

| Level | Tooling | What it proves |
|---|---|---|
| Unit (engine) | pytest | Each instruction's semantics, assembler diagnostics, register and memory rules, predictor state machines, hazard and forwarding decisions. |
| Golden timing | pytest | Hand-derived pipeline diagrams for canonical sequences (forwarding, load-use, no-forwarding, each resolution stage × predictor) match cycle for cycle. |
| Differential | pytest | Pipeline final registers and memory equal the reference interpreter for a corpus of programs × every configuration (forwarding on/off × 4 predictors × 3 resolution stages). |
| Invariants | pytest | E.g. `C = N + 4 + data_stalls + control_stalls`. Squashed instructions never write. x0 is always 0. Each stage holds at most one instruction. |
| Architecture | pytest (`ast`) | `app.simulation` imports nothing from the web stack. |
| API | pytest + `TestClient` | Contracts, status codes, error envelope. |
| Frontend unit | Vitest + RTL | API client and guards, playback reducer, components. |
| End-to-end | Playwright | Edit → simulate → step/rewind → inspect, against the real backend, plus phone and tablet layouts. |
| Independent verification (Phase 7) | pytest (`tests/verification`) | Hand-written predictor model, per-instruction lifecycle invariants, hand-computed metrics and hand-computed final states for 20 programs × 24 configurations. Mutation-checked. See [VERIFICATION.md](VERIFICATION.md). |

Quality gates in one command: `scripts/check.ps1` (or `scripts/check.sh`).
