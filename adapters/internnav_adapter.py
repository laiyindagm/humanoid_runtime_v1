from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


@dataclass
class InternNavAdapterConfig:
    model_path: str = "/root/dualvln"
    device: str = "cuda:0"
    resize_w: int = 384
    resize_h: int = 384
    num_history: int = 8
    plan_step_gap: int = 4
    rgb_width: int = 640
    rgb_height: int = 480
    max_linear_x: float = 0.3
    max_angular_z: float = 0.4
    save_debug: bool = False
    replay_output_dir: str = "logs/internnav_replay"


class InternNavAgentAdapter:
    def __init__(self, config: InternNavAdapterConfig) -> None:
        self.config = config
        self._instruction: str | None = None
        self._build_agent = None
        self._normalize_depth = None
        self._trajectory_to_discrete = None
        self._agent = self._create_agent()

    def reset(self):
        self._agent.reset()
        self._instruction = None

    def set_instruction(self, instruction: str):
        self._instruction = instruction
        self._agent.reset()

    def step(self, obs: dict[str, Any]) -> int:
        instruction = self._instruction or obs.get("instruction") or ""
        if not instruction:
            raise ValueError("instruction not set")

        rgb = np.asarray(obs.get("rgb"))
        if rgb.ndim != 3 or rgb.shape[2] != 3:
            raise ValueError("obs['rgb'] must be HxWx3 RGB image")

        depth = self._normalize_depth(obs.get("depth"), obs, rgb.shape[:2])
        output = self._agent.step(rgb, depth, instruction)
        if output.output_action is not None and output.output_action == [5]:
            output = self._agent.step(rgb, depth, instruction, look_down=True)

        if output.output_action is not None:
            actions = [int(action) for action in output.output_action]
        elif output.output_trajectory is not None:
            traj = np.asarray(output.output_trajectory, dtype=np.float32)
            actions = self._trajectory_to_discrete(traj) if traj.ndim == 2 else [0]
        else:
            actions = [0]
        return int(actions[0]) if actions else 0

    def get_handle(self):
        return self._agent

    def _create_agent(self):
        self._load_helpers()
        return self._build_agent(self._build_args(), instruction="hello")

    def _load_helpers(self) -> None:
        if self._build_agent is not None:
            return
        from zmq_internnav_server import build_agent, normalize_depth, trajectory_to_discrete

        self._build_agent = build_agent
        self._normalize_depth = normalize_depth
        self._trajectory_to_discrete = trajectory_to_discrete

    def _build_args(self) -> SimpleNamespace:
        return SimpleNamespace(
            model_path=self.config.model_path,
            device=self.config.device,
            resize_w=self.config.resize_w,
            resize_h=self.config.resize_h,
            num_history=self.config.num_history,
            plan_step_gap=self.config.plan_step_gap,
            height=self.config.rgb_height,
            width=self.config.rgb_width,
            max_linear_x=self.config.max_linear_x,
            max_angular_z=self.config.max_angular_z,
            save_debug=self.config.save_debug,
            replay_output_dir=self.config.replay_output_dir,
        )
