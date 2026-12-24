"""Event schemas: one model per engine event type, discriminated by ``type``.

Field names mirror ``app.simulation.pipeline.events``; ``explanation`` is the
engine-generated message.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import ConfigDict, Field

from app.models.common import ApiModel

StageName = Literal["IF", "ID", "EX", "MEM", "WB"]


class _Event(ApiModel):
    # JSON key "register" maps to ``register_index`` because ``register`` is an
    # attribute of the model metaclass (ABCMeta.register).
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    cycle: int
    explanation: str


class FetchEventModel(_Event):
    type: Literal["fetch"]
    seq: int
    pc: int
    instruction_id: int


class HazardEventModel(_Event):
    type: Literal["hazard"]
    kind: Literal["ex_dependency", "load_use", "mem_dependency"]
    consumer_seq: int
    producer_seq: int
    registers: list[int]
    producer_stage: StageName
    resolution: Literal["forward", "stall"]
    forward_path: str | None


class StallEventModel(_Event):
    type: Literal["stall"]
    consumer_seq: int
    producer_seq: int
    registers: list[int]
    producer_stage: StageName
    producer_is_load: bool
    reason: Literal["load_use", "no_forwarding", "branch_operand"]
    remaining_cycles: int
    held_seqs: list[int]
    held_registers: list[str]
    bubble_inserted_into: str


class ForwardEventModel(_Event):
    type: Literal["forward"]
    consumer_seq: int
    producer_seq: int
    register_index: int = Field(alias="register")
    operand: Literal["rs1", "rs2"]
    value: int
    path: Literal["EX/MEM->EX", "MEM/WB->EX", "EX/MEM->ID"]


class BranchPredictedEventModel(_Event):
    type: Literal["branch_predicted"]
    seq: int
    pc: int
    predictor: str
    state: str | None
    seen: bool
    predicted_taken: bool
    target_pc: int
    predicted_next_pc: int


class BranchResolvedEventModel(_Event):
    type: Literal["branch_resolved"]
    seq: int
    pc: int
    stage: StageName
    predictor: str
    fetch_cycle: int
    state_at_prediction: str | None
    predicted_taken: bool
    predicted_next_pc: int
    actual_taken: bool
    correct: bool
    target_pc: int
    actual_next_pc: int
    redirected: bool
    recovery_pc: int | None
    recovery_cycle: int | None
    flushed_seqs: list[int]
    state_before_update: str | None
    state_after_update: str | None
    lhs: int
    rhs: int


class FlushEventModel(_Event):
    type: Literal["flush"]
    branch_seq: int
    resolution_stage: StageName
    squashed_seqs: list[int]
    flushed_stages: list[StageName]
    redirect_pc: int
    recovery_cycle: int


class RegisterWriteEventModel(_Event):
    type: Literal["register_write"]
    seq: int
    register_index: int = Field(alias="register")
    old: int
    new: int
    discarded: bool


class MemoryReadEventModel(_Event):
    type: Literal["memory_read"]
    seq: int
    address: int
    value: int


class MemoryWriteEventModel(_Event):
    type: Literal["memory_write"]
    seq: int
    address: int
    old: int
    new: int


class RetireEventModel(_Event):
    type: Literal["retire"]
    seq: int
    instruction_id: int


class FaultEventModel(_Event):
    type: Literal["fault"]
    seq: int
    kind: Literal["misaligned", "out_of_bounds"]
    address: int


class HaltEventModel(_Event):
    type: Literal["halt"]
    total_cycles: int


EventModel = Annotated[
    FetchEventModel
    | HazardEventModel
    | StallEventModel
    | ForwardEventModel
    | BranchPredictedEventModel
    | BranchResolvedEventModel
    | FlushEventModel
    | RegisterWriteEventModel
    | MemoryReadEventModel
    | MemoryWriteEventModel
    | RetireEventModel
    | FaultEventModel
    | HaltEventModel,
    Field(discriminator="type"),
]
