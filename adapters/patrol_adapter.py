from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any


class PatrolLoopAdapter:
    def __init__(self, project_root: str | Path, cfg: dict[str, Any], robot: Any, n1: Any) -> None:
        self._project_root = Path(project_root)
        self._cfg = cfg
        self._robot = robot
        self._n1 = n1
        self._loop = None

    def run_one_segment(self) -> str:
        if self._loop is None:
            patrol_module = self._import_patrol_module()
            self._loop = patrol_module.PatrolLoop(self._cfg, self._robot, self._n1)
        return self._loop.run_one_segment()

    def _import_patrol_module(self):
        patrol_dir = self._project_root / "legacy_copy" / "vlm_patrol"
        if str(patrol_dir) not in sys.path:
            sys.path.insert(0, str(patrol_dir))
        return importlib.import_module("patrol_loop")
