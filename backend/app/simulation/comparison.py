"""Run one program under several branch predictors with otherwise identical settings."""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Mapping
from types import MappingProxyType

from app.simulation.assembler.program import Program
from app.simulation.pipeline.config import PipelineConfig
from app.simulation.pipeline.processor import run_pipeline
from app.simulation.pipeline.result import PipelineResult
from app.simulation.prediction.predictors import PredictorKind


def compare_predictors(
    program: Program,
    config: PipelineConfig | None = None,
    kinds: Iterable[PredictorKind] = tuple(PredictorKind),
) -> Mapping[PredictorKind, PipelineResult]:
    """Run ``program`` once per predictor.

    Every run uses the same program, initial registers and memory, forwarding
    setting, resolution stage, memory size and cycle limit. Only the predictor
    changes. Each dynamic predictor starts from its default initial state, and
    the table size (``predictor_index_bits``) is kept for dynamic predictors
    only, because static predictors have no table.
    """
    base = config if config is not None else PipelineConfig()
    index_bits = base.predictor_index_bits
    results: dict[PredictorKind, PipelineResult] = {}
    for kind in kinds:
        variant = dataclasses.replace(
            base,
            predictor=kind,
            predictor_initial_state=None,
            predictor_index_bits=index_bits if kind.is_dynamic else None,
        )
        results[kind] = run_pipeline(program, variant)
    return MappingProxyType(results)
