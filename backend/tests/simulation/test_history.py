"""History navigation over recorded snapshots."""

import pytest

from app.simulation.history import SimulationHistory
from tests.simulation.pipeline_helpers import pipe


def test_navigation_over_retire_cycles() -> None:
    result = pipe("lw x1, 0(x0)\nadd x2, x1, x1\naddi x3, x0, 1")
    history = SimulationHistory(result.snapshots)

    assert len(history) == result.total_cycles + 1
    assert history.last_cycle == 8
    assert history.retire_cycles == (5, 7, 8)  # the load-use bubble delays the add
    assert history.next_retire_cycle(0) == 5
    assert history.next_retire_cycle(5) == 7
    assert history.next_retire_cycle(8) is None
    assert history.previous_retire_cycle(7) == 5
    assert history.previous_retire_cycle(5) is None
    assert history.at(3) is result.snapshots[3]
    assert history.clamp(-4) == 0
    assert history.clamp(100) == 8


def test_out_of_range_cycle() -> None:
    history = SimulationHistory(pipe("addi x1, x0, 1").snapshots)

    with pytest.raises(IndexError):
        history.at(6)


def test_history_validates_snapshot_order() -> None:
    snapshots = pipe("addi x1, x0, 1").snapshots

    with pytest.raises(ValueError, match="reset snapshot"):
        SimulationHistory(snapshots[1:])
    with pytest.raises(ValueError, match="index 1"):
        SimulationHistory((snapshots[0], snapshots[2]))
