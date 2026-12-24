"""Simulation lifecycle through the API: create, step, run, pause, reset, rewind, delete."""

import pytest
from fastapi.testclient import TestClient

from app.simulation.assembler import assemble
from app.simulation.pipeline import PipelineConfig, run_pipeline
from app.simulation.prediction import PredictorKind
from tests.api.helpers import LOAD_USE, LOOP, assert_error, create, sim_url

# ---------------------------------------------------------------- create


def test_create_returns_cycle_zero_state(client: TestClient) -> None:
    body = create(client, LOAD_USE, predictor="always_taken", forwarding=False)

    state = body["state"]
    assert body["simulation_id"] == state["simulation_id"]
    assert (state["status"], state["cycle"], state["finished"]) == ("ready", 0, False)
    assert state["history"] == {"first_cycle": 0, "last_cycle": 0}
    assert state["reference_match"] is None
    assert state["config"]["predictor"] == "always_taken"
    assert state["config"]["forwarding"] is False
    assert state["config"]["branch_resolution_stage"] == "EX"
    assert [s["kind"] for s in state["snapshot"]["stages"]] == ["empty"] * 5
    assert [i["text"] for i in body["program"]["instructions"]] == [
        "lw x1, 0(x0)",
        "add x3, x1, x4",
        "sub x5, x6, x7",
    ]
    assert body["program"]["end_pc"] == 12


def test_create_resolves_initial_state(client: TestClient) -> None:
    body = create(
        client,
        "add x3, x1, x2",
        predictor="two_bit",
        predictor_initial_state="strongly_taken",
        predictor_index_bits=3,
        branch_resolution_stage="MEM",
        max_cycles=77,
        initial_registers={"x1": 5, "x2": -1},
        initial_memory={"0x10": 9, "8": 4},
    )
    config = body["state"]["config"]

    assert config["predictor_initial_state"] == "strongly_taken"
    assert config["predictor_index_bits"] == 3
    assert config["branch_resolution_stage"] == "MEM"
    assert config["max_cycles"] == 77
    assert config["initial_registers"] == {"x1": 5, "x2": -1}
    assert config["initial_memory"] == {"8": 4, "16": 9}
    snapshot = body["state"]["snapshot"]
    assert snapshot["registers"][1:3] == [5, 0xFFFFFFFF]
    assert snapshot["memory"] == [{"address": 8, "value": 4}, {"address": 16, "value": 9}]


# ---------------------------------------------------------------- step / run


def test_step_one_cycle_at_a_time(client: TestClient) -> None:
    sid = create(client)["simulation_id"]

    first = client.post(sim_url(sid, "step"))
    second = client.post(sim_url(sid, "step"), json={"cycles": 1})

    assert first.status_code == 200
    assert (first.json()["cycles_executed"], first.json()["stop_reason"]) == (1, "cycle_budget")
    assert first.json()["state"]["cycle"] == 1
    assert second.json()["state"]["cycle"] == 2
    stages = second.json()["state"]["snapshot"]["stages"]
    assert [(s["stage"], s["seq"]) for s in stages[:2]] == [("IF", 1), ("ID", 0)]


def test_step_several_cycles_and_stop_at_halt(client: TestClient) -> None:
    sid = create(client)["simulation_id"]

    response = client.post(sim_url(sid, "step"), json={"cycles": 50})

    body = response.json()
    assert body["cycles_executed"] == 8  # the program halts after 8 cycles
    assert body["stop_reason"] == "halted"
    assert body["state"]["finished"] is True
    assert body["state"]["reference_match"] is True


def test_step_returns_real_engine_state(client: TestClient) -> None:
    sid = create(client, LOAD_USE, initial_memory={"0": 6}, initial_registers={"x4": 1})[
        "simulation_id"
    ]

    cycle3 = client.post(sim_url(sid, "step"), json={"cycles": 3}).json()["state"]["snapshot"]

    # Cycle 3 is the load-use stall (PIPELINE_DESIGN 9.2).
    assert [(s["stage"], s["status"]) for s in cycle3["stages"][:3]] == [
        ("IF", "stalled"),
        ("ID", "stalled"),
        ("EX", "normal"),
    ]
    stall = next(e for e in cycle3["events"] if e["type"] == "stall")
    assert (stall["consumer_seq"], stall["producer_seq"], stall["registers"]) == (1, 0, [1])
    assert stall["held_registers"] == ["PC", "IF/ID"]
    assert stall["bubble_inserted_into"] == "ID/EX"
    assert "lw x1, 0(x0)" in stall["explanation"]
    assert cycle3["pipeline_registers"]["id_ex"] == {
        "kind": "bubble",
        "seq": None,
        "instruction_id": None,
        "text": None,
        "bubble_reason": "stall",
        "cause_seq": 1,
        "fields": {},
    }
    assert cycle3["held_fetch_seq"] == 2

    final = client.post(sim_url(sid, "run")).json()["state"]
    engine = run_pipeline(
        assemble(LOAD_USE),
        PipelineConfig(initial_memory={0: 6}, initial_registers={4: 1}),
    )
    assert final["snapshot"]["registers"] == list(engine.registers)
    assert final["snapshot"]["registers"][3] == 7  # 6 + 1, via MEM/WB -> EX forwarding


def test_step_after_finish_is_conflict(client: TestClient) -> None:
    sid = create(client)["simulation_id"]
    client.post(sim_url(sid, "run"))

    assert_error(client.post(sim_url(sid, "step")), 409, "simulation_finished")
    assert_error(client.post(sim_url(sid, "run")), 409, "simulation_finished")


@pytest.mark.parametrize("cycles", [0, -1, 1001])
def test_step_cycle_count_is_validated(client: TestClient, cycles: int) -> None:
    sid = create(client)["simulation_id"]

    error = assert_error(
        client.post(sim_url(sid, "step"), json={"cycles": cycles}), 422, "validation_error"
    )
    assert error["details"][0]["location"][-1] == "cycles"


def test_run_to_completion(client: TestClient) -> None:
    sid = create(client, LOOP, predictor="two_bit")["simulation_id"]

    body = client.post(sim_url(sid, "run")).json()

    assert body["stop_reason"] == "halted"
    engine = run_pipeline(assemble(LOOP), PipelineConfig(predictor=PredictorKind.TWO_BIT))
    assert body["cycles_executed"] == engine.total_cycles
    assert body["state"]["metrics"]["total_cycles"] == engine.total_cycles


def test_run_with_cycle_budget(client: TestClient) -> None:
    sid = create(client, LOOP)["simulation_id"]

    first = client.post(sim_url(sid, "run"), json={"max_cycles": 5}).json()
    second = client.post(sim_url(sid, "run"), json={"max_cycles": 5}).json()

    assert (first["cycles_executed"], first["stop_reason"]) == (5, "cycle_budget")
    assert second["state"]["cycle"] == 10


def test_run_stops_at_configured_cycle_limit(client: TestClient) -> None:
    sid = create(client, "loop: beq x0, x0, loop", max_cycles=40)["simulation_id"]

    body = client.post(sim_url(sid, "run")).json()

    assert body["stop_reason"] == "limit_exceeded"
    assert body["cycles_executed"] == 40
    assert body["state"]["status"] == "limit_exceeded"
    assert body["state"]["finished"] is True
    assert body["state"]["reference_match"] is None
    assert body["state"]["metrics"]["partial"] is True
    assert_error(client.post(sim_url(sid, "step")), 409, "simulation_finished")


def test_faulting_program(client: TestClient) -> None:
    sid = create(client, "addi x1, x0, 1\nlw x2, 2(x0)\naddi x3, x0, 3")["simulation_id"]

    body = client.post(sim_url(sid, "run")).json()

    assert body["stop_reason"] == "faulted"
    assert body["state"]["reference_match"] is True  # same precise fault as the reference
    fault = next(e for e in body["state"]["snapshot"]["events"] if e["type"] == "fault")
    assert (fault["kind"], fault["address"]) == ("misaligned", 2)


# ---------------------------------------------------------------- pause / reset / rewind / delete


def test_pause_reports_no_active_run(client: TestClient) -> None:
    sid = create(client)["simulation_id"]

    error = assert_error(client.post(sim_url(sid, "pause")), 409, "no_active_run")
    assert "synchronously" in error["message"]
    assert_error(client.post(sim_url("missing", "pause")), 404, "session_not_found")


def test_reset_returns_to_cycle_zero_and_replays_identically(client: TestClient) -> None:
    sid = create(client, LOOP)["simulation_id"]
    first = client.post(sim_url(sid, "run")).json()["state"]

    reset = client.post(sim_url(sid, "reset")).json()
    again = client.post(sim_url(sid, "run")).json()["state"]

    assert (reset["cycle"], reset["status"], reset["history"]["last_cycle"]) == (0, "ready", 0)
    assert again == first


def test_rewind_by_cycle_and_by_steps(client: TestClient) -> None:
    sid = create(client, LOOP)["simulation_id"]
    original = [client.post(sim_url(sid, "step")).json()["state"]["snapshot"] for _ in range(9)]

    by_cycle = client.post(sim_url(sid, "rewind"), json={"cycle": 6}).json()
    by_steps = client.post(sim_url(sid, "rewind"), json={"steps": 2}).json()

    assert by_cycle["cycle"] == 6
    assert by_cycle["snapshot"] == original[5]
    assert by_cycle["history"]["last_cycle"] == 6  # later history is discarded
    assert by_steps["cycle"] == 4
    assert by_steps["snapshot"] == original[3]


def test_rewind_does_not_corrupt_subsequent_execution(client: TestClient) -> None:
    sid = create(client, LOOP, predictor="one_bit", branch_resolution_stage="MEM")["simulation_id"]
    original_run = client.post(sim_url(sid, "run")).json()["state"]
    original_history = client.get(sim_url(sid, "history")).json()["snapshots"]

    client.post(sim_url(sid, "rewind"), json={"cycle": 7})
    replay = [client.post(sim_url(sid, "step")).json()["state"]["snapshot"] for _ in range(3)]
    rerun = client.post(sim_url(sid, "run")).json()["state"]

    assert replay == original_history[8:11]
    assert rerun == original_run


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        ({"cycle": 99}, 400, "invalid_cycle"),
        ({"steps": 99}, 400, "invalid_cycle"),
        ({"cycle": 1, "steps": 1}, 422, "validation_error"),
        ({}, 422, "validation_error"),
        ({"cycle": -1}, 422, "validation_error"),
    ],
)
def test_invalid_rewind_requests(
    client: TestClient, body: dict[str, int], status: int, code: str
) -> None:
    sid = create(client)["simulation_id"]
    client.post(sim_url(sid, "step"), json={"cycles": 3})

    assert_error(client.post(sim_url(sid, "rewind"), json=body), status, code)


def test_rewind_after_finish_allows_stepping_again(client: TestClient) -> None:
    sid = create(client)["simulation_id"]
    client.post(sim_url(sid, "run"))

    client.post(sim_url(sid, "rewind"), json={"steps": 1})
    step = client.post(sim_url(sid, "step"))

    assert step.status_code == 200
    assert step.json()["stop_reason"] == "halted"


def test_delete_simulation(client: TestClient) -> None:
    sid = create(client)["simulation_id"]

    assert client.delete(sim_url(sid)).status_code == 204
    assert_error(client.get(sim_url(sid, "state")), 404, "session_not_found")
    assert_error(client.delete(sim_url(sid)), 404, "session_not_found")


@pytest.mark.parametrize(
    ("method", "action"),
    [
        ("post", "step"),
        ("post", "run"),
        ("post", "reset"),
        ("get", "state"),
        ("get", "history"),
        ("get", "history/0"),
        ("get", "metrics"),
        ("get", "timeline"),
    ],
)
def test_unknown_simulation_is_404_everywhere(client: TestClient, method: str, action: str) -> None:
    response = getattr(client, method)(sim_url("does-not-exist", action))

    assert_error(response, 404, "session_not_found")
