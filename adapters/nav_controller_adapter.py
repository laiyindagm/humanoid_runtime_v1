from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from legacy_copy.high_level_planner.rgb_resource import RGBResource
from legacy_copy.high_level_planner.navigation_controller import NavigationController


@dataclass
class LegacyNavStackConfig:
    network_interface: str = "eth10"
    server_ip: str = "127.0.0.1"
    img_port: str = "5555"
    cmd_port: str = "5557"
    rgb_width: int = 640
    rgb_height: int = 480
    rgb_fps: int = 30
    rgb_manual_exposure: bool = False
    rgb_exposure_us: int = 50
    rgb_gain: int = 0
    lidar_pitch_deg: float = -22.044507806343795
    lidar_z_offset: float = 1.2384500516697403
    lidar_inverted: bool = True
    enable_lidar: bool = True


class LegacyNavStack:
    def __init__(
        self,
        config: LegacyNavStackConfig,
        rgb_resource: Optional[RGBResource] = None,
        owns_rgb_resource: bool = True,
    ) -> None:
        self.config = config
        self._owns_rgb_resource = owns_rgb_resource
        self.rgb_resource = rgb_resource or RGBResource(
            width=config.rgb_width,
            height=config.rgb_height,
            fps=config.rgb_fps,
            manual_exposure=config.rgb_manual_exposure,
            exposure_us=config.rgb_exposure_us,
            gain=config.rgb_gain,
        )
        self.controller = NavigationController(
            network_interface=config.network_interface,
            rgb_resource=self.rgb_resource,
            server_ip=config.server_ip,
            img_port=config.img_port,
            cmd_port=config.cmd_port,
            lidar_pitch_deg=config.lidar_pitch_deg,
            lidar_z_offset=config.lidar_z_offset,
            lidar_inverted=config.lidar_inverted,
            enable_lidar=config.enable_lidar,
        )

    def initialize(self) -> bool:
        initialized_rgb_here = False
        if self._owns_rgb_resource:
            if not self.rgb_resource.initialize():
                return False
            initialized_rgb_here = True
        if not self.controller.initialize():
            if initialized_rgb_here:
                self.rgb_resource.shutdown()
            return False
        return True

    def shutdown(self) -> None:
        self.controller.shutdown()
        if self._owns_rgb_resource:
            self.rgb_resource.shutdown()

    def start_navigation(self, instruction: str) -> bool:
        return self.controller.start_navigation(instruction)

    def stop_navigation(self) -> None:
        self.controller.stop_navigation()

    def pause_navigation(self) -> None:
        self.controller.pause_navigation()

    def resume_navigation(self) -> None:
        self.controller.resume_navigation()

    def get_state(self):
        return self.controller.get_state()

    def get_obstacle_state(self):
        return self.controller.get_obstacle_state()

    def get_avoidance_status(self):
        return self.controller.get_avoidance_status()

    def is_completed(self) -> bool:
        return self.controller.is_completed()
