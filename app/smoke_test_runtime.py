from __future__ import annotations

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from runtime import JsonlTelemetryLogger, RuntimeEvent, RuntimeEventType, RuntimeSnapshotStore, RuntimeStateAggregator, SupervisorRuntime
from runtime.nav_executor import NavExecutor
from runtime.types import RuntimeState, TaskRequest, TaskType
from runtime.interaction_detector import FakeInteractionDetector
from runtime.interaction_executor import FakeInteractionExecutor


class FakeNavStack:
    def __init__(self) -> None:
        self.started_instruction: str | None = None
        self.stopped = False
        self.paused = False

    def start_navigation(self, instruction: str) -> bool:
        self.started_instruction = instruction
        self.stopped = False
        self.paused = False
        return True

    def stop_navigation(self) -> None:
        self.stopped = True
        self.paused = False

    def pause_navigation(self) -> None:
        self.paused = True

    def resume_navigation(self) -> None:
        self.paused = False

    def get_state(self):
        if self.stopped:
            return "COMPLETED"
        if self.paused:
            return "PAUSED"
        return "RUNNING"

    def get_obstacle_state(self):
        return {"blocked": False, "front_min_dist": 2.0}

    def get_avoidance_status(self):
        return {
            "lidar_enabled": True,
            "avoid_reason": "CLEAR",
            "modified": False,
            "nominal_cmd": {"v": 0.2, "w": 0.0},
            "modified_cmd": {"v": 0.2, "w": 0.0},
            "filtered_cmd": {"v": 0.2, "w": 0.0},
        }


class FakeCameraResource:
    def __init__(self) -> None:
        self.initialize_calls = 0
        self.shutdown_calls = 0
        self.initialized = False

    def initialize(self) -> bool:
        self.initialize_calls += 1
        self.initialized = True
        return True

    def shutdown(self) -> None:
        self.shutdown_calls += 1
        self.initialized = False

    def is_initialized(self) -> bool:
        return self.initialized

    def get_frame_info(self) -> dict:
        return {
            "has_frame": True,
            "age_ms": 12.5,
            "shape": (480, 640, 3),
        }



def main() -> None:
    smoke_dir = PROJECT_ROOT / "logs" / "smoke_test"
    telemetry = JsonlTelemetryLogger(smoke_dir)
    state_store = RuntimeSnapshotStore()
    nav_stack = FakeNavStack()
    nav_executor = NavExecutor(nav_stack)
    camera = FakeCameraResource()
    interaction_detector = FakeInteractionDetector()
    interaction_executor = FakeInteractionExecutor()
    aggregator = RuntimeStateAggregator(
        nav_state_getter=nav_executor.get_nav_state,
        obstacle_state_getter=nav_executor.get_obstacle_state,
        extra_state_getter=lambda: {
            "smoke": True,
            "camera_initialized": camera.is_initialized(),
            "camera_has_frame": camera.get_frame_info()["has_frame"],
            "camera_age_ms": camera.get_frame_info()["age_ms"],
            "camera_shape": camera.get_frame_info()["shape"],
            "avoidance": nav_stack.get_avoidance_status(),
        },
        poll_hz=2.0,
    )
    runtime = SupervisorRuntime(
        nav_executor=nav_executor,
        telemetry=telemetry,
        state_store=state_store,
        aggregator=aggregator,
        camera_resource=camera,
        interaction_detector=interaction_detector,
        interaction_executor=interaction_executor,
    )

    runtime.start()
    try:
        assert camera.initialize_calls == 1
        assert interaction_executor.is_initialized()
        snapshot = runtime.tick()
        print(snapshot.to_dict())
        assert snapshot.aggregate_state["extra"]["camera_initialized"] is True
        assert snapshot.aggregate_state["extra"]["camera_has_frame"] is True
        assert snapshot.obstacle_state["blocked"] is False
        assert snapshot.aggregate_state["extra"]["avoidance"]["modified"] is False

        runtime.submit_task(
            TaskRequest(
                task_id="smoke-nav",
                task_type=TaskType.NAVIGATE_ATOMIC,
                instruction="move forward a little and stop",
            )
        )
        snapshot = runtime.tick()
        print(snapshot.to_dict())
        assert snapshot.runtime_state == RuntimeState.NAV_ACTIVE
        assert snapshot.active_task_id == "smoke-nav"
        assert snapshot.task_instruction == "move forward a little and stop"
        assert nav_stack.started_instruction == "move forward a little and stop"

        runtime.submit_event(RuntimeEvent(event_type=RuntimeEventType.HUMAN_PAUSE, reason="smoke_human_pause"))
        snapshot = runtime.tick()
        print(snapshot.to_dict())
        assert snapshot.runtime_state == RuntimeState.HUMAN_PAUSE
        assert snapshot.task_status.value == "paused"

        runtime.submit_event(RuntimeEvent(event_type=RuntimeEventType.HUMAN_RESUME, reason="smoke_human_resume"))
        snapshot = runtime.tick()
        print(snapshot.to_dict())
        assert snapshot.runtime_state == RuntimeState.NAV_ACTIVE
        assert snapshot.task_status.value == "running"

        runtime.submit_event(RuntimeEvent(event_type=RuntimeEventType.SAFETY_PAUSE, reason="smoke_safety_pause"))
        snapshot = runtime.tick()
        print(snapshot.to_dict())
        assert snapshot.runtime_state == RuntimeState.SAFETY_PAUSE
        assert snapshot.task_status.value == "paused"

        runtime.submit_event(RuntimeEvent(event_type=RuntimeEventType.SAFETY_RESUME, reason="smoke_safety_resume"))
        snapshot = runtime.tick()
        print(snapshot.to_dict())
        assert snapshot.runtime_state == RuntimeState.NAV_ACTIVE
        assert snapshot.task_status.value == "running"

        # 测试招手检测和打招呼流程
        print("[Smoke] Testing wave detection and greeting...")
        interaction_detector.trigger_wave()
        snapshot = runtime.tick()
        print(snapshot.to_dict())
        assert snapshot.runtime_state == RuntimeState.NAV_ACTIVE  # 应该已恢复
        assert snapshot.last_event in ("greeting_completed", "tick")
        assert interaction_executor.greeting_count == 1

        runtime.submit_event(RuntimeEvent(event_type=RuntimeEventType.USER_STOP, reason="smoke_user_stop"))
        snapshot = runtime.tick()
        print(snapshot.to_dict())
        assert snapshot.runtime_state == RuntimeState.IDLE
        assert snapshot.active_task_id is None
        assert snapshot.last_stop_reason.value == "user_stop"
        assert snapshot.aggregate_state["extra"]["camera_initialized"] is True
        assert (smoke_dir / "events.jsonl").exists()
        assert (smoke_dir / "snapshots.jsonl").exists()
        print("[Smoke] All tests passed!")
    finally:
        runtime.stop_active_task()
        runtime.shutdown()
        assert camera.shutdown_calls == 1
        assert camera.is_initialized() is False
        assert not interaction_executor.is_initialized()


if __name__ == "__main__":
    main()
