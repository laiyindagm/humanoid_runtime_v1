from __future__ import annotations

import threading

from .types import RuntimeState


class SupervisorStateMachine:
    VALID_TRANSITIONS = {
        RuntimeState.IDLE: {
            RuntimeState.PATROL,
            RuntimeState.NAV_ACTIVE,
            RuntimeState.COMPLETED,
            RuntimeState.ABORTED,
        },
        RuntimeState.PATROL: {
            RuntimeState.IDLE,
            RuntimeState.NAV_ACTIVE,
            RuntimeState.COMPLETED,
            RuntimeState.ABORTED,
        },
        RuntimeState.NAV_ACTIVE: {
            RuntimeState.IDLE,
            RuntimeState.HUMAN_PAUSE,
            RuntimeState.SAFETY_PAUSE,
            RuntimeState.COMPLETED,
            RuntimeState.ABORTED,
        },
        RuntimeState.HUMAN_PAUSE: {
            RuntimeState.NAV_ACTIVE,
            RuntimeState.IDLE,
            RuntimeState.ABORTED,
        },
        RuntimeState.SAFETY_PAUSE: {
            RuntimeState.NAV_ACTIVE,
            RuntimeState.IDLE,
            RuntimeState.ABORTED,
        },
        RuntimeState.COMPLETED: {
            RuntimeState.IDLE,
            RuntimeState.NAV_ACTIVE,
            RuntimeState.PATROL,
        },
        RuntimeState.ABORTED: {
            RuntimeState.IDLE,
            RuntimeState.NAV_ACTIVE,
            RuntimeState.PATROL,
        },
    }

    def __init__(self) -> None:
        self._state = RuntimeState.IDLE
        self._lock = threading.Lock()

    def get_state(self) -> RuntimeState:
        with self._lock:
            return self._state

    def transition(self, new_state: RuntimeState) -> bool:
        with self._lock:
            if new_state in self.VALID_TRANSITIONS.get(self._state, set()):
                self._state = new_state
                return True
            return False

    def force_transition(self, new_state: RuntimeState) -> None:
        with self._lock:
            self._state = new_state
