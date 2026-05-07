from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional

from .types import TaskRequest, TaskStatus, TaskType


@dataclass
class PatrolSession:
    session_id: str
    task_id: str
    status: TaskStatus = TaskStatus.PENDING
    started_at: float = field(default_factory=time.time)
    finished_at: Optional[float] = None
    last_segment_status: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)


class PatrolManager:
    def __init__(self, patrol_loop_adapter) -> None:
        self._adapter = patrol_loop_adapter
        self._session: Optional[PatrolSession] = None

    def create_session(self, task: TaskRequest) -> PatrolSession:
        if task.task_type != TaskType.PATROL:
            raise ValueError("patrol manager only accepts patrol tasks")
        self._session = PatrolSession(
            session_id=f"patrol-{uuid.uuid4().hex[:8]}",
            task_id=task.task_id,
            metadata=dict(task.metadata),
        )
        return self._session

    def run_one_segment(self) -> str:
        session = self._require_session()
        session.status = TaskStatus.RUNNING
        result = self._adapter.run_one_segment()
        session.last_segment_status = result
        if result not in {"ok", "blocked_rotated", "stuck_forced_forward"}:
            session.status = TaskStatus.FAILED
            session.finished_at = time.time()
        return result

    def stop(self) -> None:
        if self._session is None:
            return
        if self._session.status == TaskStatus.RUNNING:
            self._session.status = TaskStatus.CANCELLED
        self._session.finished_at = time.time()

    def get_session(self) -> Optional[PatrolSession]:
        return self._session

    def _require_session(self) -> PatrolSession:
        if self._session is None:
            raise RuntimeError("patrol session not created")
        return self._session
