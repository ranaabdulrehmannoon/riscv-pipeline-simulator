"""End-to-end workflow through the API, checked against the engine itself.

assembly -> validation -> configuration -> creation -> cycle-by-cycle execution
-> rewind -> continue -> comparison -> metrics, with every value compared to a
direct engine run and to the states recorded before the rewind.
"""

import itertools
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.simulation.assembler import assemble
from app.simulation.pipeline import PipelineConfig, run_pipeline
from app.simulation.prediction import PredictorKind, TwoBitState
from app.simulation.stages import Stage
from tests.api.helpers import create, sim_url

PROGRAM = """
    addi x1, x0, 3          # loop counter
    lw   x2, 0(x0)
loop:
    add  x3, x3, x2         # load-use stall on the first pass
    addi x1, x1, -1
    bne  x1, x0, loop
    sw   x3, 8(x0)
"""
CONFIG = {
    "predictor": "two_bit",
    "predictor_initial_state": "weakly_taken",
    "branch_resolution_stage": "MEM",
    "initial_memory": {"0": 7},
}


def step_all(client: TestClient, sid: str) -> list[dict[str, Any]]:
    states = [client.get(sim_url(sid, "state")).json()]
    while not states[-1]["finished"]:
        states.append(client.post(sim_url(sid, "step")).json()["state"])
    return states


def test_complete_workflow_matches_engine_and_survives_rewind(client: TestClient) -> None:
    # 1-2. write + validate
    validation = client.post("/api/assembly/validate", json={"source": PROGRAM}).json()
    assert validation["valid"] is True

    # 3-5. configure, create, execute cycle by cycle
    sid = create(client, PROGRAM, **CONFIG)["simulation_id"]
    states = step_all(client, sid)

    engine = run_pipeline(
        assemble(PROGRAM),
        PipelineConfig(
            predictor=PredictorKind.TWO_BIT,
            predictor_initial_state=TwoBitState.WEAKLY_TAKEN,
            branch_resolution_stage=Stage.MEM,
            initial_memory={0: 7},
        ),
    )
    final = states[-1]
    assert final["cycle"] == engine.total_cycles
    assert final["snapshot"]["registers"] == list(engine.registers)
    expected_memory = [{"address": a, "value": v} for a, v in engine.memory.items()]
    assert final["snapshot"]["memory"] == expected_memory
    assert final["metrics"]["retired_instructions"] == engine.stats.retired
    assert final["metrics"]["data_hazard_stalls"] == engine.stats.stall_cycles
    assert final["metrics"]["incorrect_predictions"] == engine.stats.incorrect_predictions
    assert final["reference_match"] is True
    assert final["snapshot"]["registers"][3] == 21  # 7 + 7 + 7

    # 6-9. the recorded history shows hazards, forwarding, predictions and recovery
    history = client.get(sim_url(sid, "history")).json()["snapshots"]
    event_types = {e["type"] for s in history for e in s["events"]}
    assert {"stall", "forward", "branch_predicted", "branch_resolved", "flush"} <= event_types
    assert history == [s["snapshot"] for s in states]

    # 10. rewind restores the complete state (pipeline, registers, memory, predictor,
    #     metrics, history) and continuing reproduces the same future
    for cycle in (len(states) - 2, 9, 4, 0):
        rewound = client.post(sim_url(sid, "rewind"), json={"cycle": cycle}).json()
        expected = states[cycle]
        for key in ("cycle", "status", "snapshot", "metrics", "finished"):
            assert rewound[key] == expected[key], (cycle, key)
        assert rewound["history"] == {"first_cycle": 0, "last_cycle": cycle}
        assert client.get(sim_url(sid, "metrics")).json()["metrics"] == expected["metrics"]
        replay = step_all(client, sid)
        assert replay == states[cycle:], cycle

    # 11. comparison with the same program and initial state agrees with the session
    comparison = client.post(
        "/api/simulations/compare",
        json={"source": PROGRAM, "configs": [{"label": "same", "config": CONFIG}]},
    ).json()["results"][0]
    assert comparison["metrics"] == final["metrics"]
    assert comparison["registers"] == final["snapshot"]["registers"]

    # 12. metrics endpoint reports the same final values
    assert client.get(sim_url(sid, "metrics")).json()["metrics"] == final["metrics"]


def test_sessions_are_isolated(client: TestClient) -> None:
    first = create(client, PROGRAM, **CONFIG)["simulation_id"]
    first_states = step_all(client, first)

    second_body = create(client, "addi x5, x0, 1\naddi x6, x5, 1", forwarding=False)
    second = second_body["simulation_id"]
    second_start = second_body["state"]

    # A new simulation starts clean: nothing from the first one leaks in.
    assert second != first
    assert second_start["cycle"] == 0
    assert second_start["metrics"]["total_cycles"] == 0
    assert second_start["snapshot"]["registers"] == [0] * 32
    assert second_start["snapshot"]["memory"] == []
    assert second_start["snapshot"]["predictor"]["entries"] == []
    assert second_start["config"]["forwarding"] is False
    assert client.get(sim_url(second, "history")).json()["last_cycle"] == 0
    second_states = step_all(client, second)
    assert second_states[-1]["snapshot"]["registers"][6] == 2

    # The first simulation is untouched, and deleting it does not affect the second.
    assert client.get(sim_url(first, "state")).json() == first_states[-1]
    assert client.delete(sim_url(first)).status_code == 204
    assert client.get(sim_url(second, "state")).json() == second_states[-1]


@pytest.mark.parametrize("predictor", ["always_taken", "always_not_taken", "one_bit", "two_bit"])
def test_predictor_transitions_come_from_branch_events(client: TestClient, predictor: str) -> None:
    sid = create(client, PROGRAM, predictor=predictor, initial_memory={"0": 7})["simulation_id"]
    client.post(sim_url(sid, "run"))

    branches = client.get(sim_url(sid, "timeline")).json()["branches"]
    final_predictor = client.get(sim_url(sid, "state")).json()["snapshot"]["predictor"]

    assert [b["actual_taken"] for b in branches] == [True, True, False]
    if predictor in ("one_bit", "two_bit"):
        # Consecutive resolutions of the same branch chain: after(n) == before(n+1).
        for older, newer in itertools.pairwise(branches):
            assert older["state_after_update"] == newer["state_before_update"]
        assert final_predictor["entries"][0]["state"] == branches[-1]["state_after_update"]
    else:
        assert final_predictor["entries"] == []
        assert all(b["state_before_update"] is None for b in branches)
