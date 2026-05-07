from __future__ import annotations

import threading
import time
from enum import Enum
from typing import Any, Callable, Optional


class RuntimeStateAggregator:
    def __init__(
        self,
        nav_state_getter: Callable[[], Any],
        obstacle_state_getter: Callable[[], Any],
        extra_state_getter: Optional[Callable[[], dict[str, Any]]] = None,
        poll_hz: float = 5.0,
    ) -> None:
        self._nav_state_getter = nav_state_getter
        self._obstacle_state_getter = obstacle_state_getter
        self._extra_state_getter = extra_state_getter
        self._poll_hz = poll_hz
        self._state: dict[str, Any] = self._empty_state()
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._running = False

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._poll_loop, name="RuntimeStateAggregator", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)

    def get_state(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)

    @staticmethod
    def _empty_state() -> dict[str, Any]:
        return {
            "timestamp": 0.0,
            "nav_state": None,
            "obstacle_state": None,
            "extra": {},
        }

    def _poll_loop(self) -> None:
        interval = 1.0 / self._poll_hz
        while self._running:
            self._poll_once()
            time.sleep(interval)

    def _poll_once(self) -> None:
        nav_state = None
        obstacle_state = None
        extra = {}

        try:
            nav_state = self._serialize(self._nav_state_getter())
        except Exception as exc:
            extra["nav_state_error"] = str(exc)

        try:
            obstacle_state = self._serialize(self._obstacle_state_getter())
        except Exception as exc:
            extra["obstacle_state_error"] = str(exc)

        if self._extra_state_getter is not None:
            try:
                extra.update(self._extra_state_getter() or {})
            except Exception as exc:
                extra["extra_state_error"] = str(exc)

        with self._lock:
            self._state = {
                "timestamp": time.time(),
                "nav_state": nav_state,
                "obstacle_state": obstacle_state,
                "extra": extra,
            }

    def _serialize(self, value: Any) -> Any:
        if isinstance(value, Enum):
            return value.name
        if value is None or isinstance(value, (str, int, float, bool, list, dict)):
            return value
        if hasattr(value, "__dict__"):
            return {
                key: self._serialize(val)
                for key, val in value.__dict__.items()
                if not key.startswith("_")
            }
        return str(value)
