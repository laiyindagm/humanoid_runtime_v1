from __future__ import annotations

import math
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from qwen_vlm_test.collect.odom_interface import OdomInterface
from qwen_vlm_test.collect.robot_interface import G1RobotController
from qwen_vlm_test.collect.camera_interface import RealSenseCamera


@dataclass
class G1RobotAdapterConfig:
    network_interface: str = "eth10"
    rgb_width: int = 640
    rgb_height: int = 480
    rgb_fps: int = 30
    odom_wait_timeout_s: float = 5.0
    rotate_speed: float = 0.3
    move_speed: float = 0.2
    yaw_tolerance_deg: float = 3.0
    forward_step_m: float = 0.25
    turn_angle_deg: float = 15.0
    use_mock: bool = False


class G1PatrolRobot:
    def __init__(self, config: G1RobotAdapterConfig) -> None:
        self.config = config
        self._camera = RealSenseCamera(
            width=config.rgb_width,
            height=config.rgb_height,
            fps=config.rgb_fps,
            use_mock=config.use_mock,
        )
        self._odom = OdomInterface(use_mock=config.use_mock)
        self._motion = G1RobotController(
            network_interface=config.network_interface,
            odom=self._odom,
            rotate_speed=config.rotate_speed,
            move_speed=config.move_speed,
            yaw_tolerance=config.yaw_tolerance_deg,
            use_mock=config.use_mock,
        )
        self._started = False

    @classmethod
    def from_runtime_config(cls, runtime_cfg: dict[str, Any], use_mock: bool = False) -> "G1PatrolRobot":
        return cls(
            G1RobotAdapterConfig(
                network_interface=runtime_cfg.get("network_interface", "eth10"),
                rgb_width=int(runtime_cfg.get("rgb_width", 640)),
                rgb_height=int(runtime_cfg.get("rgb_height", 480)),
                rgb_fps=int(runtime_cfg.get("rgb_fps", 30)),
                use_mock=use_mock,
            )
        )

    def start(self) -> None:
        if self._started:
            return
        if not self.config.use_mock and not self._odom.wait_for_data(timeout=self.config.odom_wait_timeout_s):
            raise RuntimeError("odom data not ready")
        self._motion.start()
        self._started = True

    def shutdown(self) -> None:
        self.emergency_stop()
        self._camera.close()
        self._odom.shutdown()
        self._started = False

    def get_rgb(self):
        bgr = self._camera.snapshot()
        return bgr[:, :, ::-1].copy()

    def get_obs(self) -> dict[str, Any]:
        pos = self._odom.get_position()
        yaw = self._odom.get_yaw()
        return {
            "rgb": self.get_rgb(),
            "depth": None,
            "globalgps": pos,
            "globalrotation": self._yaw_to_quaternion(yaw),
            "timestamp": time.time(),
        }

    def rotate_relative_deg(self, deg: float):
        if self.config.use_mock:
            pos, yaw_deg = self._odom.get_pose_deg()
            self._odom.set_mock_pose(pos, yaw_deg - deg)
            return True
        return self._motion.rotate_relative(-deg)

    def execute_discrete_action(self, action_id: int):
        if action_id == 0:
            self.emergency_stop()
            return True
        if action_id == 1:
            if self.config.use_mock:
                self._advance_mock_pose(self.config.forward_step_m)
                return True
            return self._motion.move_forward(self.config.forward_step_m)
        if action_id == 2:
            return self.rotate_relative_deg(-self.config.turn_angle_deg)
        if action_id == 3:
            return self.rotate_relative_deg(self.config.turn_angle_deg)
        if action_id == 5:
            return True
        raise ValueError(f"unsupported action_id: {action_id}")

    def emergency_stop(self):
        self._motion.stop()

    def _advance_mock_pose(self, distance_m: float) -> None:
        pos, yaw_deg = self._odom.get_pose_deg()
        yaw_rad = math.radians(yaw_deg)
        next_pos = [
            pos[0] + distance_m * math.cos(yaw_rad),
            pos[1] + distance_m * math.sin(yaw_rad),
            pos[2],
        ]
        self._odom.set_mock_pose(next_pos, yaw_deg)

    @staticmethod
    def _yaw_to_quaternion(yaw_rad: float) -> list[float]:
        half = yaw_rad / 2.0
        return [0.0, 0.0, math.sin(half), math.cos(half)]
