"""State, history, metrics, timeline, comparison and assembly validation endpoints."""

import pytest
from fastapi.testclient import TestClient

from tests.api.helpers import LOAD_USE, LOOP, MISPREDICT, assert_error, create, sim_url

# ---------------------------------------------------------------- state


def test_state_matches_last_execution_response(client: TestClient) -> None:
    sid = create(client, LOOP)["simulation_id"]
    stepped = client.post(sim_url(sid, "step"), json={"cycles": 6}).json()["state"]

    assert client.get(sim_url(sid, "state")).json() == stepped


def test_state_is_not_changed_by_reading(client: TestClient) -> None:
    sid = create(client)["simulation_id"]
    client.post(sim_url(sid, "step"), json={"cycles": 2})

    first = client.get(sim_url(sid, "state")).json()
    second = client.get(sim_url(sid, "state")).json()

    assert first == second
    assert first["cycle"] == 2


def test_event_json_shape(client: TestClient) -> None:
    sid = create(client, "addi x1, x0, 5\nadd x2, x1, x1")["simulation_id"]
    history = client.get(sim_url(sid, "history")).json()
    client.post(sim_url(sid, "run"))
    events = [
        e for s in client.get(sim_url(sid, "history")).json()["snapshots"] for e in s["events"]
    ]

    assert history["snapshots"][0]["events"] == []
    write = next(e for e in events if e["type"] == "register_write" and e["seq"] == 0)
    assert write == {
        "type": "register_write",
        "cycle": 5,
        "seq": 0,
        "register": 1,
        "old": 0,
        "new": 5,
        "discarded": False,
        "explanation": "'addi x1, x0, 5' writes x1 = 5 (it was 0).",
    }
    forward = next(e for e in events if e["type"] == "forward")
    assert (forward["register"], forward["path"], forward["value"]) == (1, "EX/MEM->EX", 5)


# ---------------------------------------------------------------- history


def test_history_lists_every_cycle(client: TestClient) -> None:
    sid = create(client)["simulation_id"]
    stepped = [client.post(sim_url(sid, "step")).json()["state"]["snapshot"] for _ in range(8)]

    history = client.get(sim_url(sid, "history")).json()

    assert (history["first_cycle"], history["last_cycle"]) == (0, 8)
    assert (history["start"], history["end"], history["next_start"]) == (0, 8, None)
    assert history["retire_cycles"] == [5, 7, 8]
    assert [s["cycle"] for s in history["snapshots"]] == list(range(9))
    assert history["snapshots"][1:] == stepped


def test_history_paging(client: TestClient) -> None:
    sid = create(client, "loop: beq x0, x0, loop", max_cycles=250)["simulation_id"]
    client.post(sim_url(sid, "run"))

    page1 = client.get(sim_url(sid, "history")).json()
    page2 = client.get(sim_url(sid, "history"), params={"start": page1["next_start"]}).json()
    window = client.get(sim_url(sid, "history"), params={"start": 240, "end": 260}).json()

    assert (page1["start"], page1["end"], page1["next_start"]) == (0, 99, 100)
    assert len(page1["snapshots"]) == 100
    assert (page2["start"], page2["end"], page2["next_start"]) == (100, 199, 200)
    assert (window["start"], window["end"], window["next_start"]) == (240, 250, None)


def test_single_history_cycle(client: TestClient) -> None:
    sid = create(client)["simulation_id"]
    client.post(sim_url(sid, "run"))

    cycle3 = client.get(sim_url(sid, "history/3")).json()

    assert cycle3["cycle"] == 3
    assert (
        cycle3
        == client.get(sim_url(sid, "history"), params={"start": 3, "end": 3}).json()["snapshots"][0]
    )
    assert client.get(sim_url(sid, "state")).json()["cycle"] == 8  # reading history changes nothing


@pytest.mark.parametrize(
    ("path", "params", "status", "code"),
    [
        ("history", {"start": 50}, 400, "invalid_cycle"),
        ("history", {"start": 3, "end": 1}, 400, "invalid_cycle"),
        ("history", {"start": -1}, 422, "validation_error"),
        ("history/99", {}, 400, "invalid_cycle"),
        ("history/-1", {}, 400, "invalid_cycle"),
        ("history/abc", {}, 422, "validation_error"),
    ],
)
def test_invalid_history_requests(
    client: TestClient, path: str, params: dict[str, int], status: int, code: str
) -> None:
    sid = create(client)["simulation_id"]
    client.post(sim_url(sid, "step"), json={"cycles": 4})

    assert_error(client.get(sim_url(sid, path), params=params), status, code)


# ---------------------------------------------------------------- metrics


def test_metrics_match_hand_computed_values(client: TestClient) -> None:
    sid = create(client, LOAD_USE)["simulation_id"]
    client.post(sim_url(sid, "run"))

    body = client.get(sim_url(sid, "metrics")).json()

    metrics = body["metrics"]
    assert (body["cycle"], body["status"]) == (8, "halted")
    # PIPELINE_DESIGN 9.2: C = 8, N = 3, one load-use stall.
    assert metrics["total_cycles"] == 8
    assert metrics["retired_instructions"] == 3
    assert metrics["cpi"] == pytest.approx(8 / 3)
    assert metrics["ipc"] == pytest.approx(3 / 8)
    assert metrics["steady_state_cpi"] == pytest.approx((8 - 4) / 3)
    assert (metrics["data_hazard_stalls"], metrics["load_use_stalls"]) == (1, 1)
    assert metrics["forwards_mem_wb_to_ex"] == 1
    assert metrics["bubble_count"] == 1
    assert metrics["branch_count"] == 0
    assert metrics["prediction_accuracy"] is None
    assert metrics["partial"] is False


def test_metrics_mid_run_are_partial(client: TestClient) -> None:
    sid = create(client)["simulation_id"]
    client.post(sim_url(sid, "step"), json={"cycles": 5})

    metrics = client.get(sim_url(sid, "metrics")).json()["metrics"]

    assert metrics["partial"] is True
    assert (metrics["total_cycles"], metrics["retired_instructions"]) == (5, 1)


def test_branch_metrics(client: TestClient) -> None:
    sid = create(client, LOOP, predictor="always_not_taken")["simulation_id"]
    client.post(sim_url(sid, "run"))

    metrics = client.get(sim_url(sid, "metrics")).json()["metrics"]

    assert (metrics["branch_count"], metrics["taken_branches"]) == (4, 3)
    assert (metrics["correct_predictions"], metrics["incorrect_predictions"]) == (1, 3)
    assert metrics["prediction_accuracy"] == pytest.approx(0.25)
    assert metrics["redirects"] == 3
    assert metrics["branch_recovery_cycles"] == 6  # 3 redirects x 2 flushed stages (EX)
    assert metrics["control_hazard_stalls"] == 6  # each redirect target (loop) is in the program
    # bne is the last instruction, so the predicted fall-through path is the end of the
    # program: IF fetched nothing, the flushed slots were empty, no instruction was squashed.
    assert metrics["wrong_path_instructions_squashed"] == 0


# ---------------------------------------------------------------- timeline


def test_timeline_ghosts_and_branch_history(client: TestClient) -> None:
    sid = create(client, MISPREDICT, predictor="always_not_taken", branch_resolution_stage="MEM")[
        "simulation_id"
    ]
    client.post(sim_url(sid, "run"))

    body = client.get(sim_url(sid, "timeline")).json()

    assert [(i["seq"], i["fate"]) for i in body["instructions"]] == [
        (0, "retired"),
        (1, "squashed"),
        (2, "squashed"),
        (3, "squashed"),
        (4, "retired"),
    ]
    ghosts = body["ghosts"]
    assert [(g["text"], g["squashed_in_stage"], g["squashed_by_seq"]) for g in ghosts] == [
        ("addi x5, x0, 1", "EX", 0),
        ("addi x6, x0, 1", "ID", 0),
        ("addi x7, x0, 1", "IF", 0),
    ]
    assert ghosts[0]["visits"][-1] == {"cycle": 4, "stage": "EX", "status": "squashed"}
    (branch,) = body["branches"]
    assert (branch["predicted_taken"], branch["actual_taken"], branch["correct"]) == (
        False,
        True,
        False,
    )
    assert (branch["recovery_pc"], branch["recovery_cycle"], branch["flushed_seqs"]) == (
        16,
        5,
        [1, 2, 3],
    )
    assert branch["predictor"] == "always_not_taken"
    assert (body["from_cycle"], body["to_cycle"]) == (None, None)


def test_timeline_window_returns_only_instructions_in_the_window(client: TestClient) -> None:
    sid = create(client, LOOP, predictor="always_not_taken")["simulation_id"]
    client.post(sim_url(sid, "run"))
    full = client.get(sim_url(sid, "timeline")).json()

    window = client.get(sim_url(sid, "timeline"), params={"from_cycle": 6, "to_cycle": 9}).json()

    def overlaps(entry: dict[str, object]) -> bool:
        return any(6 <= v["cycle"] <= 9 for v in entry["visits"])  # type: ignore[attr-defined]

    assert (window["from_cycle"], window["to_cycle"], window["cycle"]) == (6, 9, full["cycle"])
    assert window["instructions"] == [i for i in full["instructions"] if overlaps(i)]
    assert window["ghosts"] == [g for g in full["ghosts"] if overlaps(g)]
    assert window["branches"] == [b for b in full["branches"] if 6 <= b["cycle"] <= 9]
    assert 0 < len(window["instructions"]) < len(full["instructions"])

    clamped = client.get(sim_url(sid, "timeline"), params={"from_cycle": 10, "to_cycle": 999})
    assert clamped.json()["to_cycle"] == full["cycle"]
    beyond = client.get(sim_url(sid, "timeline"), params={"from_cycle": full["cycle"] + 1})
    assert_error(beyond, 400, "invalid_cycle")
    reversed_window = client.get(sim_url(sid, "timeline"), params={"from_cycle": 5, "to_cycle": 4})
    assert_error(reversed_window, 400, "invalid_cycle")


# ---------------------------------------------------------------- compare


def test_compare_predictors_on_one_program(client: TestClient) -> None:
    configs = [
        {"label": name, "config": {"predictor": name}}
        for name in ("always_taken", "always_not_taken", "one_bit", "two_bit")
    ]

    body = client.post("/api/simulations/compare", json={"source": LOOP, "configs": configs}).json()

    results = {r["label"]: r for r in body["results"]}
    assert {k: r["metrics"]["incorrect_predictions"] for k, r in results.items()} == {
        "always_taken": 1,
        "always_not_taken": 3,
        "one_bit": 2,
        "two_bit": 2,
    }
    assert len({tuple(r["registers"]) for r in results.values()}) == 1
    assert all(r["reference_match"] is True for r in results.values())
    assert results["always_taken"]["total_cycles"] < results["always_not_taken"]["total_cycles"]
    assert body["program"]["end_pc"] == 12


def test_compare_forwarding_and_default_labels(client: TestClient) -> None:
    body = client.post(
        "/api/simulations/compare",
        json={
            "source": "add x1, x2, x3\nsub x4, x1, x5",
            "configs": [{"config": {"forwarding": True}}, {"config": {"forwarding": False}}],
        },
    ).json()

    on, off = body["results"]
    assert (on["label"], off["label"]) == ("Configuration 1", "Configuration 2")
    assert (on["metrics"]["data_hazard_stalls"], off["metrics"]["data_hazard_stalls"]) == (0, 2)
    assert off["config"]["forwarding"] is False


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        ({"source": LOOP, "configs": []}, 422, "validation_error"),
        ({"source": LOOP, "configs": [{}] * 13}, 422, "validation_error"),
        ({"source": "mul x1, x2, x3", "configs": [{}]}, 422, "assembly_error"),
        (
            {
                "source": LOOP,
                "configs": [
                    {"config": {"predictor": "always_taken", "predictor_initial_state": "taken"}}
                ],
            },
            400,
            "invalid_config",
        ),
    ],
)
def test_invalid_compare_requests(
    client: TestClient, body: dict[str, object], status: int, code: str
) -> None:
    assert_error(client.post("/api/simulations/compare", json=body), status, code)


# ---------------------------------------------------------------- assembly validation


def test_validate_valid_program(client: TestClient) -> None:
    body = client.post("/api/assembly/validate", json={"source": LOOP}).json()

    assert body["valid"] is True
    assert body["diagnostics"] == []
    assert body["program"]["labels"] == {"loop": 4}
    assert body["program"]["instructions"][2]["target_pc"] == 4


def test_validate_invalid_program_is_not_an_http_error(client: TestClient) -> None:
    response = client.post("/api/assembly/validate", json={"source": "add x1, x2, x99\nfoo x1"})

    assert response.status_code == 200
    body = response.json()
    assert (body["valid"], body["program"]) == (False, None)
    assert [(d["line"], d["code"]) for d in body["diagnostics"]] == [
        (1, "invalid_register"),
        (2, "unknown_mnemonic"),
    ]
    assert body["diagnostics"][0]["column"] == 13


@pytest.mark.parametrize(
    "body", [{}, {"source": 5}, {"source": "x" * 200_001}, {"source": "", "x": 1}]
)
def test_validate_request_validation(client: TestClient, body: dict[str, object]) -> None:
    assert_error(client.post("/api/assembly/validate", json=body), 422, "validation_error")
