"""In-memory simulation sessions (SYSTEM_ARCHITECTURE section 6.1).

A bounded LRU with an idle time-to-live. Each session owns one engine
processor and a lock, so concurrent requests on the same simulation are
serialised; different simulations run independently.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field

from app.core.errors import ApiError
from app.simulation.assembler.program import Program
from app.simulation.pipeline.config import PipelineConfig
from app.simulation.pipeline.processor import PipelineProcessor

logger = logging.getLogger("app.sessions")


@dataclass(eq=False)
class Session:
    id: str
    program: Program
    config: PipelineConfig
    processor: PipelineProcessor
    last_access: float
    lock: threading.Lock = field(default_factory=threading.Lock)
    # cycle -> reference comparison result, computed once per terminal state
    reference_cache: dict[int, bool | None] = field(default_factory=dict)


class SessionStore:
    def __init__(
        self,
        max_sessions: int,
        ttl_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._max_sessions = max_sessions
        self._ttl = ttl_seconds
        self._clock = clock
        self._sessions: OrderedDict[str, Session] = OrderedDict()
        self._lock = threading.Lock()

    def __len__(self) -> int:
        with self._lock:
            return len(self._sessions)

    def create(self, program: Program, config: PipelineConfig) -> Session:
        now = self._clock()
        session = Session(
            id=uuid.uuid4().hex,
            program=program,
            config=config,
            processor=PipelineProcessor(program, config),
            last_access=now,
        )
        with self._lock:
            self._evict_expired(now)
            while len(self._sessions) >= self._max_sessions:
                evicted, _ = self._sessions.popitem(last=False)
                logger.info("Evicted least recently used simulation %s", evicted)
            self._sessions[session.id] = session
        logger.info(
            "Created simulation %s (%d instructions, predictor %s, resolution %s, forwarding %s)",
            session.id,
            len(program),
            config.predictor.value,
            config.branch_resolution_stage.value,
            config.forwarding,
        )
        return session

    def get(self, simulation_id: str) -> Session:
        now = self._clock()
        with self._lock:
            self._evict_expired(now)
            session = self._sessions.get(simulation_id)
            if session is None:
                raise ApiError(
                    404,
                    "session_not_found",
                    f"Simulation '{simulation_id}' does not exist or has expired.",
                )
            session.last_access = now
            self._sessions.move_to_end(simulation_id)
            return session

    def delete(self, simulation_id: str) -> None:
        with self._lock:
            if self._sessions.pop(simulation_id, None) is None:
                raise ApiError(
                    404,
                    "session_not_found",
                    f"Simulation '{simulation_id}' does not exist or has expired.",
                )

    def _evict_expired(self, now: float) -> None:
        expired = [sid for sid, s in self._sessions.items() if now - s.last_access > self._ttl]
        for sid in expired:
            del self._sessions[sid]
            logger.info("Expired simulation %s", sid)
