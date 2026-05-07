from __future__ import annotations

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import yaml

from adapters.g1_robot_adapter import G1PatrolRobot
from adapters.internnav_adapter import InternNavAgentAdapter, InternNavAdapterConfig
from adapters.patrol_adapter import PatrolLoopAdapter
from runtime import JsonlTelemetryLogger, PatrolManager, RuntimeSnapshotStore, RuntimeStateAggregator, SupervisorRuntime
from runtime.nav_executor import NavExecutor
from runtime.types import TaskRequest, TaskType


class NullNavStack:
    def start_navigation(self, instruction: str) -> bool:
        return False

    def stop_navigation(self) -> None:
        return None

    def pause_navigation(self) -> None:
        return None

    def resume_navigation(self) -> None:
        return None

    def get_state(self):
        return None

    def get_obstacle_state(self):
        return None



def load_yaml(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def build_internnav_config(runtime_cfg: dict) -> InternNavAdapterConfig:
    internnav_cfg = runtime_cfg.get("internnav", {})
    return InternNavAdapterConfig(
        model_path=internnav_cfg.get("model_path", "/root/dualvln"),
        device=internnav_cfg.get("device", "cuda:0"),
        resize_w=int(internnav_cfg.get("resize_w", 384)),
        resize_h=int(internnav_cfg.get("resize_h", 384)),
        num_history=int(internnav_cfg.get("num_history", 8)),
        plan_step_gap=int(internnav_cfg.get("plan_step_gap", 4)),
        rgb_width=int(runtime_cfg.get("rgb_width", 640)),
        rgb_height=int(runtime_cfg.get("rgb_height", 480)),
        max_linear_x=float(internnav_cfg.get("max_linear_x", 0.3)),
        max_angular_z=float(internnav_cfg.get("max_angular_z", 0.4)),
        save_debug=bool(internnav_cfg.get("save_debug", False)),
        replay_output_dir=str(PROJECT_ROOT / internnav_cfg.get("replay_output_dir", "logs/internnav_replay")),
    )



def main() -> None:
    patrol_cfg = load_yaml(PROJECT_ROOT / "config" / "patrol.yaml")
    runtime_cfg = load_yaml(PROJECT_ROOT / "config" / "runtime.yaml")

    robot = G1PatrolRobot.from_runtime_config(runtime_cfg)
    n1 = InternNavAgentAdapter(build_internnav_config(runtime_cfg))
    patrol_adapter = PatrolLoopAdapter(PROJECT_ROOT, patrol_cfg, robot, n1)
    patrol_manager = PatrolManager(patrol_adapter)
    telemetry = JsonlTelemetryLogger(PROJECT_ROOT / "logs" / "runtime")
    state_store = RuntimeSnapshotStore()
    aggregator = RuntimeStateAggregator(
        nav_state_getter=lambda: None,
        obstacle_state_getter=lambda: None,
        extra_state_getter=lambda: {"mode": "patrol_only"},
    )
    runtime = SupervisorRuntime(
        nav_executor=NavExecutor(NullNavStack()),
        telemetry=telemetry,
        state_store=state_store,
        aggregator=aggregator,
        patrol_manager=patrol_manager,
    )

    robot.start()
    runtime.start()
    try:
        runtime.submit_task(TaskRequest(task_id="patrol-demo", task_type=TaskType.PATROL))
        print(runtime.run_patrol_segment())
        print(runtime.get_snapshot().to_dict())
    finally:
        runtime.stop_active_task()
        runtime.shutdown()
        robot.shutdown()


if __name__ == "__main__":
    main()
