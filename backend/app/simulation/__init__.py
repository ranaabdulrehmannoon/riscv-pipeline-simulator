"""Pure-Python RISC-V processor simulation engine.

This package must remain independent of FastAPI, Pydantic and every other
``app`` layer so it can be used and tested in isolation. The rule is enforced
by ``tests/test_architecture.py``.

Planned sub-packages, created in the phase that implements them
(see docs/SYSTEM_ARCHITECTURE.md, section 4 and docs/DEVELOPMENT_ROADMAP.md):

* ``isa``        - opcode table, instruction formats, operand roles
* ``assembler``  - tokenizer, parser, label resolution, diagnostics
* ``state``      - register file, data memory, instruction memory
* ``reference``  - sequential (non-pipelined) reference interpreter
* ``pipeline``   - five-stage engine, pipeline registers, stage logic
* ``hazards``    - hazard detection unit and forwarding unit
* ``prediction`` - branch predictors and the predictor interface
* ``history``    - immutable cycle snapshots and the history recorder
* ``metrics``    - performance counters and derived metrics
* ``explain``    - event-to-explanation generation
"""
