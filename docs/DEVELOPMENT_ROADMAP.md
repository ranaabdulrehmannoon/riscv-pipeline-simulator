# Development Roadmap

The project is built in phases. **Each phase starts only when its instructions are issued.**
The phase list below is the planned sequence. If the issued instructions for a phase differ,
the instructions take precedence and this document is updated in that phase.

## Definition of done (every phase)

1. Existing code and documents inspected before changes are made.
2. Only the requested scope implemented, consistent with the design documents.
3. Automated tests written for the new behaviour.
4. **All** quality gates executed and passing: `scripts/check.ps1` (ruff, mypy, pytest, tsc,
   eslint, prettier, vitest, build, Playwright e2e).
5. Earlier functionality re-verified (the full suite, not just new tests).
6. Documents updated: any design change is reflected in `docs/`.
7. A report stating exactly what was implemented, what was tested (commands and results) and
   what remains.

---

## Phases

| # | Phase | Main deliverables | Key acceptance tests | Status |
|---|---|---|---|---|
| 0 | Architecture & initialisation | Monorepo, design documents, FastAPI + React/Vite/Tailwind scaffolds, tooling (strict TS, ESLint, Prettier, pytest, Vitest, ruff, mypy), health check end to end | Backend health tests; architecture import rule; frontend client/component tests; production build; Playwright E2E against live backend + frontend | **Done** |
| 1 | Assembly interpreter | `isa` table, assembler (labels, diagnostics), register file, data/instruction memory, **sequential reference interpreter** with trace (HTTP endpoints deferred to the API phase; not requested) | Every instruction; negative immediates; x0; load/store; alignment and bounds faults; branches taken/not taken; labels; invalid programs; termination; overflow and signed compares; step limit; randomised oracle comparison | **Done** |
| 2 | Five-stage pipeline & hazard detection (planned rows 2 and 3 merged, as issued) | Pipeline registers, stage logic, evaluation order, PC select, draining and termination, snapshots and timelines; hazard detection unit, forwarding unit, stalls and bubbles, forwarding on/off, typed events; branches with the fixed predict-not-taken / EX policy; reference comparison | Golden diagrams (PIPELINE_DESIGN §9.1–9.4) cycle-exact; stall-count table §4.3 × 5 consumer types; invariant I1; differential vs reference (corpus + 400 random program runs); mutation check (3 injected bugs all caught) | **Done** |
| 3 | *(merged into 2)* | — | — | — |
| 4 | Branch prediction & recovery (issued as Phase 3) | Four predictors (initial state and table indexing configurable), IF predecode prediction, resolution in ID/EX/MEM with EX/MEM→ID forwarding and branch-operand stalls, flush and recovery, speculative tagging, ghost instructions, complete branch history, predictor comparison | Predictor state machines; golden diagrams with penalties 1/2/3 that come from the flush; predictor update timing (stale read); I1/I2/I3/I7 across all 24 configurations (corpus + random programs and loops); mutation check (3 injected bugs all caught) | **Done** |
| 5 | History, metrics & explanations | History recorder, cycle navigation helpers, metrics fold, explanation generator | Metric formulas on hand-computed programs; explanation content derived from events | **Done**: navigation (Phase 2), metrics fold incl. IPC / steady-state CPI / bubbles (Phase 4), event messages (Phases 2–3), per-cycle question-and-answer explanations and analytics UI (Phase 6) |
| 6 | Backend API (issued as Phase 4) | Stateful session API (create/step/run/pause/reset/rewind/state/history/metrics/timeline/delete, compare, assembly validation, health) under `/api`; engine-level rewind with full state restore; error envelope; request logging; LRU + TTL sessions | TestClient tests for every endpoint, invalid inputs and error codes; rewind reproduces the original run in all 24 configurations (mutation-checked) | **Done** |
| 7–9 | Professional frontend (issued as Phase 5; planned rows 7, 8 and 9 merged) | Design system and app shell; Zod-validated API layer; CodeMirror editor with diagnostics, formatting and examples; SVG datapath (forwarding arrows, stalls, bubbles, ghosts, flushes) and windowed pipeline diagram; backend-driven controls (play/pause, step cycle/instruction, run, rewind, reset, history); register/memory/pipeline-register inspector with change highlights; event timeline; Branch Prediction Lab; Performance Comparison | 75 Vitest/RTL tests on fixtures recorded from the real API (contract, reducer, components, whole-app flows, loading and error states); 10 new Playwright flows against the real backend, including laptop viewport layouts | **Done** |
| — | System integration & performance analytics (issued as Phase 6) | Full workflow wired end to end (write → validate → configure → create → step → inspect → rewind → compare → analyse); Performance Analytics screen from `/metrics` with the cycle equation C = N + 4 + S_D + S_C; Branch Lab stepper per branch with an SVG state machine for the 1-bit and 2-bit predictors (state before/after, active transition), flushed instructions and recovery PC; comparisons A (forwarding on/off), B (Always Taken vs Not Taken), C (1-bit vs 2-bit), D (all four) with side-by-side cards, table, four bar charts and measured "why it differs" insights; "What is happening in cycle N?" panel built from engine events; session isolation on new simulations | Backend: 6 integration tests (workflow vs `run_pipeline`, rewind to several cycles restores state/metrics/history and replays identically, compare = metrics, session isolation, predictor transition chaining). Frontend: 21 new Vitest tests (analytics helpers, insights, explanations, state machine, analytics page shows exactly the backend metrics, Branch Lab stepper, no state leaks between sessions). Playwright: 3 new flows against the real backend cross-checking UI values with the API | **Done** |
| — | Final testing, debugging, optimisation & delivery (issued as Phase 7) | Independent engine audit (code review plus differential fuzzing against a separate timing model); verification suite (20 hand-checked programs × 24 configurations, independent predictor model, lifecycle invariants, hand-computed metrics); fixes: wrong-path forwards excluded from metrics, fault-cycle semantics clarified; performance: O(n²) stage-view cost removed, incremental statistics, windowed timeline API, memoised diagram components; complete README, verification report | 1,583 pytest (628 in `tests/verification`, mutation-checked), 97 Vitest, 20 Playwright (2 new responsive-layout flows); measured coverage 98.4% backend lines, 88.4% frontend statements | **Done** |
| 10 | Learning, documentation & polish | Event-driven learning panel, docs/about screen, responsive polish, performance pass, full E2E suite | Full Playwright suite; final differential and invariant sweep | **Covered by the issued Phases 6–7**: the event-driven explanation panel is the learning panel; documentation lives in the README and `docs/`; Phase 7 did the performance pass, the responsive checks, the full end-to-end suite and the invariant sweep. A separate in-app docs screen was not part of the issued phases and was not built. |

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| Subtle timing bugs (off-by-one between stages) | Golden diagrams derived by hand in PIPELINE_DESIGN §9; invariant I1; differential tests against the reference interpreter. |
| Frontend drifting into computing behaviour | All views derive from snapshots; the playback controller only holds an index; code review checks for this in UI phases. |
| Large histories (long loops) | `max_cycles` cap, copy-on-write memory, windowed snapshot fetching. |
| Dependency churn (e.g. TypeScript 7 not yet supported by typescript-eslint) | Exact version pins; TypeScript held at 6.0.x until the lint tooling supports 7. |
