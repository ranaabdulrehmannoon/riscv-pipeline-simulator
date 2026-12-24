"""Pipeline stage identifiers shared by the pipeline and hazard units."""

from enum import StrEnum


class Stage(StrEnum):
    IF = "IF"
    ID = "ID"
    EX = "EX"
    MEM = "MEM"
    WB = "WB"

    @property
    def position(self) -> int:
        """Position in the pipeline: IF = 0 ... WB = 4 (PIPELINE_DESIGN section 1)."""
        return _ORDER.index(self)


_ORDER = tuple(Stage)
STAGES: tuple[Stage, ...] = _ORDER
PIPELINE_DEPTH = len(_ORDER)
