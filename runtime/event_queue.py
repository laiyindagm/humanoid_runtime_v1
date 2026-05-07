from __future__ import annotations

import queue

from .types import RuntimeEvent


class RuntimeEventQueue:
    def __init__(self) -> None:
        self._queue: queue.SimpleQueue[RuntimeEvent] = queue.SimpleQueue()

    def push(self, event: RuntimeEvent) -> None:
        self._queue.put(event)

    def drain(self) -> list[RuntimeEvent]:
        events: list[RuntimeEvent] = []
        while True:
            try:
                events.append(self._queue.get_nowait())
            except queue.Empty:
                return events
