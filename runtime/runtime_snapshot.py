from __future__ import annotations

import copy
import threading

from .types import RuntimeSnapshot


class RuntimeSnapshotStore:
    def __init__(self) -> None:
        self._snapshot = RuntimeSnapshot()
        self._lock = threading.Lock()

    def get(self) -> RuntimeSnapshot:
        with self._lock:
            return copy.deepcopy(self._snapshot)

    def set(self, snapshot: RuntimeSnapshot) -> None:
        with self._lock:
            self._snapshot = copy.deepcopy(snapshot)
