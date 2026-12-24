# API Specification

Status: **Implemented in Phase 4.** This document describes the API as built. FastAPI also serves
the live OpenAPI schema at `/openapi.json` and interactive docs at `/docs`. Both are generated from
the same Pydantic models (`app/models`), so they cannot drift from the code.

Conventions:

* Base path: **`/api`**. JSON only. Field names are `snake_case`. Enumerations are lowercase
  strings, except stage names (`IF`, `ID`, `EX`, `MEM`, `WB`).
* 32-bit register and memory values are returned **unsigned** (`0 … 2^32−1`). Clients format the
  signed and hex views. Request bodies also accept signed values (`−2^31 … 2^32−1`).
* Dynamic instructions are identified by `seq` (fetch order, stable for the whole run). Static
  instructions are identified by `instruction_id` (`pc = 4 × instruction_id`).
* Request bodies reject unknown fields. A typo returns `422`; it is never silently ignored.
* Every response carries an `X-Request-ID` header (echoed if the client sent one). The same ID is
  written to the request log.
* Versioning: this is API version `v1`, as reported by `/api/health`. A breaking change would move
  to `/api/v2`. New fields may be added within v1.

---

## 1. Endpoints

| Method | Path | Purpose | Success |
|---|---|---|---|
| GET | `/api/health` | Liveness, version, number of active simulations | 200 |
| POST | `/api/assembly/validate` | Assemble without executing; returns the program or diagnostics | 200 |
| POST | `/api/simulations` | Create a simulation (assembled, at cycle 0) | 201 |
| POST | `/api/simulations/compare` | Run one program under 1–12 configurations | 200 |
| POST | `/api/simulations/{id}/step` | Execute 1 (default) to 1000 cycles | 200 |
| POST | `/api/simulations/{id}/run` | Run until the simulation ends, or for `max_cycles` more cycles | 200 |
| POST | `/api/simulations/{id}/pause` | Pause an asynchronous run. Runs are synchronous, so this always returns `409 no_active_run` | — |
| POST | `/api/simulations/{id}/reset` | Restore cycle 0 | 200 |
| POST | `/api/simulations/{id}/rewind` | Restore an earlier cycle (`cycle`, or `steps` back) | 200 |
| GET | `/api/simulations/{id}/state` | Current state (snapshot, metrics, status) | 200 |
| GET | `/api/simulations/{id}/history?start=&end=` | Recorded snapshots, at most 100 per page | 200 |
| GET | `/api/simulations/{id}/history/{cycle}` | One recorded snapshot (read-only) | 200 |
| GET | `/api/simulations/{id}/metrics` | Performance metrics up to the current cycle | 200 |
| GET | `/api/simulations/{id}/timeline?from_cycle=&to_cycle=` | Pipeline-diagram data, ghost instructions, branch history (whole run, or only a cycle window) | 200 |
| DELETE | `/api/simulations/{id}` | Delete a simulation | 204 |

### 1.1 Execution model

A simulation is a server-side session that owns one engine processor. `step` and `run` advance it
synchronously within the request. Every response is built from copies of the engine's immutable
snapshots; no mutable engine object is ever serialised.

* **History.** Every executed cycle is kept as an immutable snapshot, so `history` and
  `history/{cycle}` can show any earlier cycle without changing the simulation.
* **Rewind** restores the full processor state of an earlier cycle and discards the later history.
  That state is the PC, the pipeline registers, the instruction held in IF by a stall, the
  registers, memory, the predictor table, the status, the events and the metrics. The engine is
  deterministic, so stepping again reproduces exactly the same future. Tests verify this across all
  24 configurations. **Reset** is a rewind to cycle 0.
* **Limits.** `step` executes at most 1000 cycles per request. `run` is bounded by the
  configuration's `max_cycles` (at most 50 000). Reaching `max_cycles` ends the simulation with
  status `limit_exceeded`. Further `step` or `run` calls then return `409 simulation_finished`
  until the simulation is reset or rewound.
* **Sessions** live in memory. There are at most `RISCV_SIM_MAX_SESSIONS` of them (default 32; the
  least recently used is evicted), and each expires after `RISCV_SIM_SESSION_TTL_SECONDS` of
  inactivity (default 1800). An unknown or expired ID returns `404 session_not_found`. Requests on
  one simulation are serialised by a per-session lock.

---

## 2. Error envelope

```json
{
  "error": {
    "code": "assembly_error",
    "message": "The program contains 2 errors.",
    "diagnostics": [
      { "line": 1, "column": 5, "end_column": 11, "severity": "error",
        "code": "operand_count", "message": "'add' expects 3 operands (add rd, rs1, rs2) but 2 were given." }
    ],
    "details": null
  }
}
```

| HTTP | `code` | When |
|---|---|---|
| 400 | `invalid_config` | Configuration values that pass the schema but are invalid together (e.g. a 1-bit state for the 2-bit predictor, `x0` in `initial_registers`, a misaligned `initial_memory` address) |
| 400 | `invalid_cycle` | A rewind or history cycle outside the recorded history |
| 404 | `session_not_found` | Unknown or expired simulation ID |
| 404 | `not_found` | Unknown route |
| 405 | `method_not_allowed` | Wrong HTTP method |
| 409 | `simulation_finished` | `step` or `run` after the simulation halted, faulted or reached `max_cycles` |
| 409 | `no_active_run` | `pause` (runs are synchronous) |
| 422 | `assembly_error` | The source does not assemble; `diagnostics` lists every error |
| 422 | `validation_error` | The body or query fails the schema; `details` is `[{location, message, type}]` |
| 500 | `internal_error` | Unexpected error: logged with a stack trace; the client gets a generic message |

Program **faults** and **limit_exceeded** are simulation outcomes reported in `status`, not HTTP
errors.

---

## 3. Request schemas

### 3.1 `SimulationConfig` (every field optional)

```json
{
  "forwarding": true,
  "predictor": "two_bit",
  "predictor_initial_state": "weakly_not_taken",
  "predictor_index_bits": null,
  "branch_resolution_stage": "EX",
  "max_cycles": 5000,
  "data_memory_size": 4096,
  "initial_registers": { "x5": 10, "x6": -1 },
  "initial_memory": { "0": 7, "0x10": 4294967295 }
}
```

| Field | Values |
|---|---|
| `predictor` | `always_taken` \| `always_not_taken` \| `one_bit` \| `two_bit` |
| `predictor_initial_state` | 1-bit: `not_taken` \| `taken`; 2-bit: `strongly_not_taken` \| `weakly_not_taken` \| `weakly_taken` \| `strongly_taken`. Must be `null` for static predictors. |
| `predictor_index_bits` | `null` (one entry per branch PC) or 1–12 (a 2^k-entry table, so branches can alias) |
| `branch_resolution_stage` | `ID` \| `EX` \| `MEM` |
| `max_cycles` | 1–50 000 |
| `data_memory_size` | 64–65 536 bytes, multiple of 4 |
| `initial_registers` | Keys `x1`–`x31` |
| `initial_memory` | Keys are byte addresses (decimal or `0x` hex), word-aligned and inside data memory |

Responses always contain the **resolved** configuration, with defaults filled in.

### 3.2 Bodies

| Endpoint | Body |
|---|---|
| `POST /simulations` | `{ "source": "...", "config": SimulationConfig }` |
| `POST /simulations/compare` | `{ "source": "...", "configs": [ { "label": "No forwarding", "config": SimulationConfig } ] }` (1–12 entries; the label defaults to `Configuration N`) |
| `POST /{id}/step` | Optional `{ "cycles": 1 }` (1–1000) |
| `POST /{id}/run` | Optional `{ "max_cycles": 100 }`; omit it to run until the end |
| `POST /{id}/rewind` | Exactly one of `{ "cycle": 12 }` or `{ "steps": 1 }` |
| `POST /assembly/validate` | `{ "source": "..." }` (at most 200 000 characters) |

---

## 4. Response schemas

### 4.1 `SimulationState`

Returned by `GET /state`, `reset` and `rewind`, and included in the create, `step` and `run`
responses.

```json
{
  "simulation_id": "8f0c…",
  "status": "running",
  "cycle": 3,
  "finished": false,
  "config": { "...": "resolved SimulationConfig" },
  "history": { "first_cycle": 0, "last_cycle": 3 },
  "snapshot": Snapshot,
  "metrics": Metrics,
  "reference_match": null
}
```

`status` is one of `ready | running | draining | halted | faulted | limit_exceeded`.
`reference_match` becomes `true` or `false` once the simulation halts or faults: it compares the
final architectural state with the sequential reference interpreter. Before that it is `null`.

* `POST /simulations` returns `{ simulation_id, program: Program, state: SimulationState }`.
* `step` and `run` return `{ cycles_executed, stop_reason, state }`, where `stop_reason` is one of
  `halted | faulted | limit_exceeded | cycle_budget`.

### 4.2 `Snapshot`: one cycle

```json
{
  "cycle": 3,
  "status": "running",
  "fetch_pc": 8,
  "next_pc": 8,
  "stages": [
    { "stage": "IF", "kind": "instruction", "seq": 2, "instruction_id": 2, "pc": 8,
      "text": "sub x5, x6, x7", "status": "stalled", "bubble_reason": null, "speculative": false },
    { "stage": "ID", "kind": "instruction", "seq": 1, "...": "..." },
    { "stage": "EX", "kind": "instruction", "seq": 0, "...": "..." },
    { "stage": "MEM", "kind": "empty", "...": null },
    { "stage": "WB", "kind": "empty", "...": null }
  ],
  "pipeline_registers": {
    "if_id":  { "kind": "instruction", "seq": 1, "instruction_id": 1, "text": "add x3, x1, x4",
                "fields": { "pc": 4, "predicted_next_pc": 8, "predicted_taken": null } },
    "id_ex":  { "kind": "bubble", "bubble_reason": "stall", "cause_seq": 1, "fields": {} },
    "ex_mem": { "kind": "instruction", "seq": 0, "fields": { "alu_result": 0, "store_value": 0, "branch_taken": null } },
    "mem_wb": { "kind": "empty", "fields": {} }
  },
  "held_fetch_seq": 2,
  "registers": [0, 0, "… 32 unsigned values at the end of the cycle"],
  "memory": [{ "address": 0, "value": 6 }],
  "predictor": { "kind": "two_bit", "initial_state": "weakly_not_taken", "index_bits": null,
                 "entries": [{ "index": 2, "state": "weakly_taken", "pcs": [8] }] },
  "events": [ Event ]
}
```

`stages` describe what each stage works on **during** the cycle. Everything else is the state at
the **end** of the cycle (PIPELINE_DESIGN §2). Stage `status` is `normal | stalled | squashed`,
where `squashed` means the instruction occupies the stage this cycle and is flushed at its end.
`memory` lists non-zero words only. The pipeline-register `fields` are:

* IF/ID: `pc`, `predicted_next_pc`, `predicted_taken`
* ID/EX: `rs1_value`, `rs2_value`, `branch_taken`
* EX/MEM: `alu_result`, `store_value`, `branch_taken`
* MEM/WB: `value`

### 4.3 `Event`

Events are discriminated by `type`. Every event also has `cycle` and `explanation`.

| `type` | Fields |
|---|---|
| `fetch` | `seq`, `pc`, `instruction_id` |
| `hazard` | `kind` (`ex_dependency` \| `load_use` \| `mem_dependency`), `consumer_seq`, `producer_seq`, `registers`, `producer_stage`, `resolution` (`forward` \| `stall`), `forward_path` |
| `stall` | `consumer_seq`, `producer_seq`, `registers`, `producer_stage`, `producer_is_load`, `reason` (`load_use` \| `no_forwarding` \| `branch_operand`), `remaining_cycles`, `held_seqs`, `held_registers` (`["PC","IF/ID"]`), `bubble_inserted_into` (`"ID/EX"`) |
| `forward` | `consumer_seq`, `producer_seq`, `register`, `operand` (`rs1` \| `rs2`), `value`, `path` (`EX/MEM->EX` \| `MEM/WB->EX` \| `EX/MEM->ID`) |
| `branch_predicted` | `seq`, `pc`, `predictor`, `state`, `seen`, `predicted_taken`, `target_pc`, `predicted_next_pc` |
| `branch_resolved` | `seq`, `pc`, `stage`, `predictor`, `fetch_cycle`, `state_at_prediction`, `predicted_taken`, `predicted_next_pc`, `actual_taken`, `correct`, `target_pc`, `actual_next_pc`, `redirected`, `recovery_pc`, `recovery_cycle`, `flushed_seqs`, `state_before_update`, `state_after_update`, `lhs`, `rhs` |
| `flush` | `branch_seq`, `resolution_stage`, `squashed_seqs`, `flushed_stages`, `redirect_pc`, `recovery_cycle` |
| `register_write` | `seq`, `register`, `old`, `new`, `discarded` |
| `memory_read` | `seq`, `address`, `value` |
| `memory_write` | `seq`, `address`, `old`, `new` |
| `retire` | `seq`, `instruction_id` |
| `fault` | `seq`, `kind` (`misaligned` \| `out_of_bounds`), `address` |
| `halt` | `total_cycles` |

`explanation` is the sentence the engine generates for the event (SIMULATION_RULES §11).

### 4.4 `Metrics`

`GET /metrics` returns `{ simulation_id, cycle, status, metrics }`. The `metrics` fields are:

`total_cycles, retired_instructions, cpi, ipc, steady_state_cpi, data_hazard_stalls,
load_use_stalls, wrong_path_stalls, control_hazard_stalls, branch_recovery_cycles, bubble_count,
branch_count, taken_branches, correct_predictions, incorrect_predictions, prediction_accuracy,
redirects, wrong_path_instructions_squashed, forwards_ex_mem_to_ex, forwards_mem_wb_to_ex,
forwards_ex_mem_to_id, partial`.

The definitions are in SIMULATION_RULES §9. A ratio is `null` when it is undefined (e.g. accuracy
with no branches). `partial` is `true` unless the simulation halted normally.

### 4.5 Other responses

* **History**: `{ simulation_id, first_cycle, last_cycle, retire_cycles, start, end, next_start,
  snapshots: [Snapshot] }`. `retire_cycles` supports "step one instruction" without any
  client-side simulation. `next_start` is set when more pages follow.
* **Timeline**: `{ simulation_id, cycle, from_cycle, to_cycle, instructions, ghosts: [Ghost],
  branches: [branch_resolved event] }`. Without query parameters it covers the whole run and
  `from_cycle`/`to_cycle` are `null`. With `from_cycle` and/or `to_cycle` (clamped to the
  history) it returns only the instructions and ghosts that occupy a stage in that window and the
  branches resolved in it; a window that does not overlap the history is `400 invalid_cycle`. The
  simulator UI fetches only the 40-cycle window its diagram shows, so the response size does not
  grow with the run. Each entry in `instructions` is `{ seq, instruction_id, pc, text,
  fate (in_flight|retired|squashed), fetch_cycle, end_cycle, squashed_by, visits: [{cycle, stage,
  status}] }`.
* **Ghost**: `{ seq, instruction_id, text, pc, squashed_by_seq, squashed_by_pc, squashed_by_text,
  fetch_cycle, squash_cycle, squashed_in_stage, status: "squashed", visits }`.
* **Compare**: `{ program, results: [ { label, config, status, total_cycles, metrics, registers,
  memory, reference_match } ] }`. Each configuration is a full, independent engine run.
* **Validate**: `{ valid, program | null, diagnostics }`. An invalid program is a normal `200`
  result here.
* **Health**: `{ status: "ok", service, version, api_version: "v1", environment,
  active_simulations }`.
