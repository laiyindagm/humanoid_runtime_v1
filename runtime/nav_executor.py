from __future__ import annotations

import time
import uuid
from typing import Optional

from .types import NavigationSession, StopReason, TaskRequest, TaskStatus


class NavExecutor:
    def __init__(self, nav_stack) -> None:
        self._nav_stack = nav_stack
        self._session: Optional[NavigationSession] = None

    def create_session(self, task: TaskRequest) -> NavigationSession:
        if not task.instruction:
            raise ValueError("navigate task requires instruction")
        session = NavigationSession(
            session_id=f"nav-{uuid.uuid4().hex[:8]}",
            task_id=task.task_id,
            instruction=task.instruction,
            metadata=dict(task.metadata),
        )
        self._session = session
        return session

    def start(self) -> bool:
        session = self._require_session()
        ok = self._nav_stack.start_navigation(session.instruction)
        session.status = TaskStatus.RUNNING if ok else TaskStatus.FAILED
        if not ok:
            session.finished_at = time.time()
            session.stop_reason = StopReason.NAV_FAILED
        return ok

    def pause(self) -> None:
        session = self._require_session()
        self._nav_stack.pause_navigation()
        session.status = TaskStatus.PAUSED

    def resume(self) -> None:
        session = self._require_session()
        self._nav_stack.resume_navigation()
        session.status = TaskStatus.RUNNING

    def stop(self, reason: StopReason = StopReason.USER_STOP) -> None:
        session = self._session
        self._nav_stack.stop_navigation()
        if session is None:
            return
        if session.status not in (TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.CANCELLED):
            session.status = TaskStatus.CANCELLED
        session.finished_at = time.time()
        session.stop_reason = reason

    def sync(self) -> Optional[NavigationSession]:
        session = self._session
        if session is None:
            return None
        if session.status == TaskStatus.CANCELLED:
            return session

        nav_state = self._nav_stack.get_state()
        nav_state_name = self._state_name(nav_state)
        if session.status == TaskStatus.PAUSED and nav_state_name == "RUNNING":
            return session
        if nav_state_name == "RUNNING":
            session.status = TaskStatus.RUNNING
        elif nav_state_name == "PAUSED":
            session.status = TaskStatus.PAUSED
        elif nav_state_name == "COMPLETED":
            session.status = TaskStatus.SUCCEEDED
            if session.finished_at is None:
                session.finished_at = time.time()
                session.stop_reason = StopReason.NAV_COMPLETED
        elif nav_state_name == "FAILED":
            session.status = TaskStatus.FAILED
            if session.finished_at is None:
                session.finished_at = time.time()
                session.stop_reason = StopReason.NAV_FAILED
        return session

    def get_session(self) -> Optional[NavigationSession]:
        return self._session

    def get_nav_state(self):
        return self._nav_stack.get_state()

    def get_obstacle_state(self):
        return self._nav_stack.get_obstacle_state()

    def _require_session(self) -> NavigationSession:
        if self._session is None:
            raise RuntimeError("navigation session not created")
        return self._session

    @staticmethod
    def _state_name(value) -> str | None:
        if value is None:
            return None
        return getattr(value, "name", str(value)).split(".")[-1]
