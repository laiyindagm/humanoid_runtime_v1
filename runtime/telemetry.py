from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from .types import RuntimeSnapshot


class JsonlTelemetryLogger:
    def __init__(self, log_dir: str | Path) -> None:
        self._log_dir = Path(log_dir)
        self._log_dir.mkdir(parents=True, exist_ok=True)
        self._events_path = self._log_dir / "events.jsonl"
        self._snapshots_path = self._log_dir / "snapshots.jsonl"
        self._lock = threading.Lock()

    def log_event(self, event: str, payload: dict[str, Any] | None = None) -> None:
        record = {
            "timestamp": time.time(),
            "event": event,
            "payload": payload or {},
        }
        self._append(self._events_path, record)

    def log_snapshot(self, snapshot: RuntimeSnapshot) -> None:
        self._append(self._snapshots_path, snapshot.to_dict())

    def _append(self, path: Path, record: dict[str, Any]) -> None:
        with self._lock:
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
