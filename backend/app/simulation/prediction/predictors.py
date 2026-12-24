"""Branch direction predictors (SIMULATION_RULES section 6).

A predictor decides *direction only*; the IF stage computes the target from
the fetched instruction. Predictors know nothing about the pipeline.

Indexing: with ``index_bits = None`` (default) every branch PC has its own
entry (no aliasing). With ``index_bits = k`` the table has ``2**k`` entries
indexed by ``(pc >> 2) mod 2**k``, so branches can alias - useful for
demonstrating interference.

Unseen branches: a branch whose entry does not exist yet is predicted using
the configured initial state. :meth:`BranchPredictor.predict` never changes
state; the entry is created by the first :meth:`BranchPredictor.update`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, Generic, Protocol, TypeVar

from app.simulation.errors import ConfigurationError
from app.simulation.isa.opcodes import INSTRUCTION_BYTES

MAX_INDEX_BITS: Final = 12


class PredictorKind(StrEnum):
    ALWAYS_TAKEN = "always_taken"
    ALWAYS_NOT_TAKEN = "always_not_taken"
    ONE_BIT = "one_bit"
    TWO_BIT = "two_bit"

    @property
    def is_dynamic(self) -> bool:
        return self in (PredictorKind.ONE_BIT, PredictorKind.TWO_BIT)

    @property
    def label(self) -> str:
        return _KIND_LABELS[self]


_KIND_LABELS: Final = {
    PredictorKind.ALWAYS_TAKEN: "Always Taken",
    PredictorKind.ALWAYS_NOT_TAKEN: "Always Not Taken",
    PredictorKind.ONE_BIT: "1-bit predictor",
    PredictorKind.TWO_BIT: "2-bit predictor",
}


class OneBitState(StrEnum):
    NOT_TAKEN = "not_taken"
    TAKEN = "taken"

    @property
    def predicts_taken(self) -> bool:
        return self is OneBitState.TAKEN

    @property
    def label(self) -> str:
        return "Taken" if self.predicts_taken else "Not Taken"


class TwoBitState(StrEnum):
    STRONGLY_NOT_TAKEN = "strongly_not_taken"
    WEAKLY_NOT_TAKEN = "weakly_not_taken"
    WEAKLY_TAKEN = "weakly_taken"
    STRONGLY_TAKEN = "strongly_taken"

    @property
    def counter(self) -> int:
        """Saturating counter value 0..3."""
        return _TWO_BIT_ORDER.index(self)

    @classmethod
    def from_counter(cls, counter: int) -> TwoBitState:
        return _TWO_BIT_ORDER[counter]

    @property
    def predicts_taken(self) -> bool:
        return self.counter >= 2

    @property
    def label(self) -> str:
        return self.value.replace("_", " ").title()

    def after(self, taken: bool) -> TwoBitState:
        """Saturating transition on an actual outcome."""
        counter = min(self.counter + 1, 3) if taken else max(self.counter - 1, 0)
        return TwoBitState.from_counter(counter)


_TWO_BIT_ORDER: Final = tuple(TwoBitState)

PredictorState = OneBitState | TwoBitState


@dataclass(frozen=True, slots=True)
class Prediction:
    """A direction prediction for the branch at ``pc``.

    ``state`` is the entry state that was read (``None`` for static
    predictors); ``seen`` is false when the entry did not exist yet and the
    initial state was used.
    """

    pc: int
    taken: bool
    state: PredictorState | None
    seen: bool
    index: int | None


@dataclass(frozen=True, slots=True)
class PredictorUpdate:
    pc: int
    taken: bool
    before: PredictorState | None
    after: PredictorState | None
    index: int | None


@dataclass(frozen=True, slots=True)
class PredictorEntry:
    index: int
    state: PredictorState
    pcs: tuple[int, ...]  # branch PCs that have trained this entry (several => aliasing)


@dataclass(frozen=True, slots=True)
class PredictorSnapshot:
    kind: PredictorKind
    initial_state: PredictorState | None
    index_bits: int | None
    entries: tuple[PredictorEntry, ...]

    def state_for_pc(self, pc: int) -> PredictorState | None:
        for entry in self.entries:
            if pc in entry.pcs:
                return entry.state
        return None


class BranchPredictor(Protocol):
    @property
    def kind(self) -> PredictorKind: ...

    def predict(self, pc: int) -> Prediction:
        """Direction for the branch at ``pc``. Must not change any state."""
        ...

    def update(self, pc: int, taken: bool) -> PredictorUpdate:
        """Train on the resolved outcome; returns the entry state before and after."""
        ...

    def snapshot(self) -> PredictorSnapshot:
        """Immutable view of every table entry."""
        ...

    def restore(self, snapshot: PredictorSnapshot) -> None:
        """Replace the whole table with ``snapshot`` (used to rewind a simulation)."""
        ...


class _StaticPredictor:
    def __init__(self, kind: PredictorKind, taken: bool) -> None:
        self._kind = kind
        self._taken = taken
        self._snapshot = PredictorSnapshot(kind, None, None, ())

    @property
    def kind(self) -> PredictorKind:
        return self._kind

    def predict(self, pc: int) -> Prediction:
        return Prediction(pc, self._taken, None, True, None)

    def update(self, pc: int, taken: bool) -> PredictorUpdate:
        return PredictorUpdate(pc, taken, None, None, None)

    def snapshot(self) -> PredictorSnapshot:
        return self._snapshot

    def restore(self, snapshot: PredictorSnapshot) -> None:
        _check_restorable(self._kind, snapshot)


class AlwaysTakenPredictor(_StaticPredictor):
    def __init__(self) -> None:
        super().__init__(PredictorKind.ALWAYS_TAKEN, taken=True)


class AlwaysNotTakenPredictor(_StaticPredictor):
    def __init__(self) -> None:
        super().__init__(PredictorKind.ALWAYS_NOT_TAKEN, taken=False)


S = TypeVar("S", OneBitState, TwoBitState)


class _TablePredictor(ABC, Generic[S]):
    """Dynamic predictor with one state entry per index."""

    def __init__(self, kind: PredictorKind, initial: S, index_bits: int | None) -> None:
        if index_bits is not None and not 1 <= index_bits <= MAX_INDEX_BITS:
            raise ConfigurationError(
                f"predictor index_bits must be between 1 and {MAX_INDEX_BITS}; got {index_bits}."
            )
        self._kind = kind
        self._initial: S = initial
        self._index_bits = index_bits
        self._table: dict[int, S] = {}
        self._pcs: dict[int, list[int]] = {}
        self._snapshot: PredictorSnapshot | None = None

    @property
    def kind(self) -> PredictorKind:
        return self._kind

    def index_of(self, pc: int) -> int:
        word = pc // INSTRUCTION_BYTES
        return word if self._index_bits is None else word % (1 << self._index_bits)

    def predict(self, pc: int) -> Prediction:
        index = self.index_of(pc)
        seen = index in self._table
        state = self._table.get(index, self._initial)
        return Prediction(pc, state.predicts_taken, state, seen, index)

    def update(self, pc: int, taken: bool) -> PredictorUpdate:
        index = self.index_of(pc)
        before = self._table.get(index, self._initial)
        after = self._transition(before, taken)
        self._table[index] = after
        pcs = self._pcs.setdefault(index, [])
        if pc not in pcs:
            pcs.append(pc)
        self._snapshot = None
        return PredictorUpdate(pc, taken, before, after, index)

    def snapshot(self) -> PredictorSnapshot:
        if self._snapshot is None:
            self._snapshot = PredictorSnapshot(
                self._kind,
                self._initial,
                self._index_bits,
                tuple(
                    PredictorEntry(index, state, tuple(self._pcs[index]))
                    for index, state in sorted(self._table.items())
                ),
            )
        return self._snapshot

    def restore(self, snapshot: PredictorSnapshot) -> None:
        _check_restorable(self._kind, snapshot)
        table: dict[int, S] = {}
        for entry in snapshot.entries:
            if not isinstance(entry.state, type(self._initial)):
                raise ConfigurationError(
                    f"Predictor entry state {entry.state!r} does not belong to {self._kind.label}."
                )
            table[entry.index] = entry.state
        self._table = table
        self._pcs = {entry.index: list(entry.pcs) for entry in snapshot.entries}
        self._snapshot = None

    @abstractmethod
    def _transition(self, state: S, taken: bool) -> S: ...


class OneBitPredictor(_TablePredictor[OneBitState]):
    """Remembers the last outcome of each branch."""

    def __init__(
        self, initial: OneBitState = OneBitState.NOT_TAKEN, index_bits: int | None = None
    ) -> None:
        super().__init__(PredictorKind.ONE_BIT, initial, index_bits)

    def _transition(self, state: OneBitState, taken: bool) -> OneBitState:
        return OneBitState.TAKEN if taken else OneBitState.NOT_TAKEN


class TwoBitPredictor(_TablePredictor[TwoBitState]):
    """Two-bit saturating counter: two consecutive surprises are needed to flip."""

    def __init__(
        self,
        initial: TwoBitState = TwoBitState.WEAKLY_NOT_TAKEN,
        index_bits: int | None = None,
    ) -> None:
        super().__init__(PredictorKind.TWO_BIT, initial, index_bits)

    def _transition(self, state: TwoBitState, taken: bool) -> TwoBitState:
        return state.after(taken)


def _check_restorable(kind: PredictorKind, snapshot: PredictorSnapshot) -> None:
    if snapshot.kind is not kind:
        raise ConfigurationError(
            f"Cannot restore a {snapshot.kind.label} snapshot into a {kind.label}."
        )


def default_initial_state(kind: PredictorKind) -> PredictorState | None:
    if kind is PredictorKind.ONE_BIT:
        return OneBitState.NOT_TAKEN
    if kind is PredictorKind.TWO_BIT:
        return TwoBitState.WEAKLY_NOT_TAKEN
    return None


def validate_predictor_settings(
    kind: PredictorKind, initial_state: PredictorState | None, index_bits: int | None
) -> None:
    if kind is PredictorKind.ONE_BIT and not (
        initial_state is None or isinstance(initial_state, OneBitState)
    ):
        raise ConfigurationError(
            f"Initial state {initial_state!r} is not a 1-bit state (not_taken or taken)."
        )
    if kind is PredictorKind.TWO_BIT and not (
        initial_state is None or isinstance(initial_state, TwoBitState)
    ):
        raise ConfigurationError(
            f"Initial state {initial_state!r} is not a 2-bit state "
            "(strongly_not_taken, weakly_not_taken, weakly_taken, strongly_taken)."
        )
    if not kind.is_dynamic and (initial_state is not None or index_bits is not None):
        raise ConfigurationError(
            f"{kind.label} has no state: initial_state and index_bits must not be set."
        )
    if index_bits is not None and not 1 <= index_bits <= MAX_INDEX_BITS:
        raise ConfigurationError(
            f"predictor index_bits must be between 1 and {MAX_INDEX_BITS}; got {index_bits}."
        )


def create_predictor(
    kind: PredictorKind,
    initial_state: PredictorState | None = None,
    index_bits: int | None = None,
) -> BranchPredictor:
    validate_predictor_settings(kind, initial_state, index_bits)
    match kind:
        case PredictorKind.ALWAYS_TAKEN:
            return AlwaysTakenPredictor()
        case PredictorKind.ALWAYS_NOT_TAKEN:
            return AlwaysNotTakenPredictor()
        case PredictorKind.ONE_BIT:
            one = initial_state if isinstance(initial_state, OneBitState) else None
            return OneBitPredictor(one or OneBitState.NOT_TAKEN, index_bits)
        case PredictorKind.TWO_BIT:
            two = initial_state if isinstance(initial_state, TwoBitState) else None
            return TwoBitPredictor(two or TwoBitState.WEAKLY_NOT_TAKEN, index_bits)


def describe_state(kind: PredictorKind, state: PredictorState | None) -> str:
    if state is None:
        return f"{kind.label} (no state)"
    return state.label
