"""Branch predictors in isolation: state machines, indexing, unseen branches."""

import pytest

from app.simulation.errors import ConfigurationError
from app.simulation.prediction import (
    AlwaysNotTakenPredictor,
    AlwaysTakenPredictor,
    OneBitPredictor,
    OneBitState,
    PredictorKind,
    TwoBitPredictor,
    TwoBitState,
    create_predictor,
)

SNT, WNT, WT, ST = (
    TwoBitState.STRONGLY_NOT_TAKEN,
    TwoBitState.WEAKLY_NOT_TAKEN,
    TwoBitState.WEAKLY_TAKEN,
    TwoBitState.STRONGLY_TAKEN,
)


@pytest.mark.parametrize("pc", [0, 4, 400])
def test_static_predictors(pc: int) -> None:
    taken, not_taken = AlwaysTakenPredictor(), AlwaysNotTakenPredictor()

    assert taken.predict(pc).taken is True
    assert not_taken.predict(pc).taken is False
    # Training never changes a static predictor.
    for outcome in (False, False, True):
        update = taken.update(pc, outcome)
        assert (update.before, update.after) == (None, None)
    assert taken.predict(pc).taken is True
    assert taken.snapshot().entries == ()


def test_one_bit_follows_last_outcome() -> None:
    predictor = OneBitPredictor()
    observed = []
    for outcome in (True, True, False, True, False, False):
        observed.append(predictor.predict(8).taken)
        predictor.update(8, outcome)

    # Each prediction equals the previous outcome; the first uses the initial state (not taken).
    assert observed == [False, True, True, False, True, False]


def test_one_bit_update_records_before_and_after() -> None:
    predictor = OneBitPredictor()

    first = predictor.update(4, True)
    second = predictor.update(4, False)

    assert (first.before, first.after) == (OneBitState.NOT_TAKEN, OneBitState.TAKEN)
    assert (second.before, second.after) == (OneBitState.TAKEN, OneBitState.NOT_TAKEN)


@pytest.mark.parametrize(
    ("start", "taken", "end"),
    [
        (SNT, True, WNT),
        (SNT, False, SNT),  # saturates low
        (WNT, True, WT),
        (WNT, False, SNT),
        (WT, True, ST),
        (WT, False, WNT),
        (ST, True, ST),  # saturates high
        (ST, False, WT),
    ],
)
def test_two_bit_transitions(start: TwoBitState, taken: bool, end: TwoBitState) -> None:
    predictor = TwoBitPredictor(initial=start)

    update = predictor.update(0, taken)

    assert (update.before, update.after) == (start, end)


@pytest.mark.parametrize(("state", "taken"), [(SNT, False), (WNT, False), (WT, True), (ST, True)])
def test_two_bit_prediction_by_state(state: TwoBitState, taken: bool) -> None:
    assert TwoBitPredictor(initial=state).predict(0).taken is taken


def test_two_bit_needs_two_surprises_to_flip() -> None:
    predictor = TwoBitPredictor(initial=ST)
    predictor.update(0, False)  # ST -> WT

    assert predictor.predict(0).taken is True
    predictor.update(0, False)  # WT -> WNT
    assert predictor.predict(0).taken is False


def test_counter_values() -> None:
    assert [s.counter for s in (SNT, WNT, WT, ST)] == [0, 1, 2, 3]
    assert TwoBitState.from_counter(2) is WT
    assert WT.label == "Weakly Taken"


def test_unseen_branch_uses_initial_state_and_prediction_is_pure() -> None:
    predictor = TwoBitPredictor(initial=WT)

    first = predictor.predict(12)
    again = predictor.predict(12)

    assert (first.taken, first.state, first.seen) == (True, WT, False)
    assert again == first
    assert predictor.snapshot().entries == ()  # predicting creates no entry
    predictor.update(12, True)
    assert predictor.predict(12).seen is True
    assert predictor.snapshot().state_for_pc(12) is ST


def test_entries_are_independent_per_branch_pc() -> None:
    predictor = TwoBitPredictor()
    for _ in range(2):
        predictor.update(0, True)
        predictor.update(4, False)

    assert predictor.predict(0).state is ST
    assert predictor.predict(4).state is SNT
    assert [(e.index, e.pcs) for e in predictor.snapshot().entries] == [(0, (0,)), (1, (4,))]


def test_limited_table_makes_branches_alias() -> None:
    predictor = OneBitPredictor(index_bits=1)  # 2 entries: index = (pc >> 2) mod 2

    predictor.update(0, True)

    assert predictor.predict(8).taken is True  # pc 8 -> index 0, shares pc 0's entry
    assert predictor.predict(4).taken is False  # pc 4 -> index 1, untouched
    predictor.update(8, False)
    (entry,) = predictor.snapshot().entries
    assert (entry.index, entry.pcs, entry.state) == (0, (0, 8), OneBitState.NOT_TAKEN)


def test_factory_and_validation() -> None:
    assert create_predictor(PredictorKind.TWO_BIT).predict(0).state is WNT
    assert create_predictor(PredictorKind.ONE_BIT, OneBitState.TAKEN).predict(0).taken
    with pytest.raises(ConfigurationError, match="not a 2-bit state"):
        create_predictor(PredictorKind.TWO_BIT, OneBitState.TAKEN)
    with pytest.raises(ConfigurationError, match="not a 1-bit state"):
        create_predictor(PredictorKind.ONE_BIT, ST)
    with pytest.raises(ConfigurationError, match="has no state"):
        create_predictor(PredictorKind.ALWAYS_TAKEN, ST)
    with pytest.raises(ConfigurationError, match="index_bits"):
        create_predictor(PredictorKind.TWO_BIT, index_bits=13)
