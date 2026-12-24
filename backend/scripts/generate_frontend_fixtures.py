"""Generate frontend test fixtures from the real API.

Every fixture is an actual response of the running application (via
FastAPI's TestClient), so frontend tests never use hand-made processor
states. Re-run after any API change:

    .venv/Scripts/python scripts/generate_frontend_fixtures.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

OUTPUT = BACKEND.parent / "frontend" / "src" / "test" / "fixtures" / "api.json"

# Load-use stall, forwarding, a loop whose back edge is mispredicted, and a store.
SCENARIO_SOURCE = """\
    addi x1, x0, 2      # loop counter
    lw   x2, 0(x0)      # x2 = M[0]
loop:
    add  x3, x3, x2     # load-use stall on the first iteration
    addi x1, x1, -1
    bne  x1, x0, loop   # back edge: Always Not Taken mispredicts it
    sw   x3, 4(x0)
"""
SCENARIO_CONFIG = {"predictor": "always_not_taken", "initial_memory": {"0": 5}}


def main() -> None:
    client = TestClient(create_app(Settings(environment="test")))

    def post(path: str, body: dict[str, Any] | None = None) -> Any:
        response = client.post(f"/api{path}", json=body or {})
        return response.status_code, response.json()

    status, created = post("/simulations", {"source": SCENARIO_SOURCE, "config": SCENARIO_CONFIG})
    assert status == 201, created
    sid = created["simulation_id"]
    steps = []
    while True:
        status, step = post(f"/simulations/{sid}/step")
        assert status == 200, step
        steps.append(step)
        if step["state"]["finished"]:
            break
    history = client.get(f"/api/simulations/{sid}/history").json()
    timeline = client.get(f"/api/simulations/{sid}/timeline").json()
    _, finished_error = post(f"/simulations/{sid}/step")
    _, rewound = post(f"/simulations/{sid}/rewind", {"steps": 1})
    _, reset = post(f"/simulations/{sid}/reset")

    _, validate_ok = post("/assembly/validate", {"source": SCENARIO_SOURCE})
    _, validate_error = post("/assembly/validate", {"source": "add x1, x2\nmul x3, x4, x5"})
    _, assembly_error = post("/simulations", {"source": "add x1, x2\nmul x3, x4, x5"})
    _, compare = post(
        "/simulations/compare",
        {
            "source": SCENARIO_SOURCE,
            "configs": [
                {"label": label, "config": {"predictor": label, "initial_memory": {"0": 5}}}
                for label in ("always_taken", "always_not_taken", "one_bit", "two_bit")
            ],
        },
    )

    fixtures = {
        "source": SCENARIO_SOURCE,
        "config": SCENARIO_CONFIG,
        "created": created,
        "steps": steps,
        "history": history,
        "timeline": timeline,
        "finishedError": finished_error,
        "rewound": rewound,
        "reset": reset,
        "validateOk": validate_ok,
        "validateError": validate_error,
        "assemblyError": assembly_error,
        "compare": compare,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(fixtures, indent=1) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT} ({len(steps)} cycles)")


if __name__ == "__main__":
    main()
