from __future__ import annotations

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import yaml

from adapters.nav_controller_adapter import LegacyNavStack, LegacyNavStackConfig
from legacy_copy.high_level_planner.rgb_resource import RGBResource
from runtime import JsonlTelemetryLogger, NavExecutor, RuntimeEvent, RuntimeEventType, RuntimeSnapshotStore, RuntimeStateAggregator, SupervisorRuntime
from runtime.types import TaskRequest, TaskType


def load_runtime_config() -> dict:
    config_path = PROJECT_ROOT / "config" / "runtime.yaml"
    with config_path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def camera_health(rgb_resource: RGBResource) -> dict:
    frame_info = rgb_resource.get_frame_info()
    return {
        "camera_initialized": rgb_resource.is_initialized(),
        "camera_has_frame": frame_info.get("has_frame"),
        "camera_age_ms": frame_info.get("age_ms"),
        "camera_shape": frame_info.get("shape"),
    }


def build_runtime() -> tuple[SupervisorRuntime, LegacyNavStack]:
    cfg = load_runtime_config()
    nav_cfg = LegacyNavStackConfig(**{k: v for k, v in cfg.items() if k in LegacyNavStackConfig.__annotations__})
    rgb_resource = RGBResource(
        width=nav_cfg.rgb_width,
        height=nav_cfg.rgb_height,
        fps=nav_cfg.rgb_fps,
        manual_exposure=nav_cfg.rgb_manual_exposure,
        exposure_us=nav_cfg.rgb_exposure_us,
        gain=nav_cfg.rgb_gain,
    )
    nav_stack = LegacyNavStack(nav_cfg, rgb_resource=rgb_resource, owns_rgb_resource=False)
    if not nav_stack.initialize():
        raise RuntimeError("failed to initialize legacy navigation stack")

    nav_executor = NavExecutor(nav_stack)
    telemetry = JsonlTelemetryLogger(PROJECT_ROOT / cfg["log_dir"])
    state_store = RuntimeSnapshotStore()
    aggregator = RuntimeStateAggregator(
        nav_state_getter=nav_executor.get_nav_state,
        obstacle_state_getter=nav_executor.get_obstacle_state,
        extra_state_getter=lambda: {
            **camera_health(rgb_resource),
            "avoidance": nav_stack.get_avoidance_status(),
        },
        poll_hz=cfg.get("aggregator_poll_hz", 5.0),
    )

    # 可选：启用交互检测和执行
    interaction_detector = None
    interaction_executor = None
    if cfg.get("enable_interaction", False):
        try:
            from runtime.interaction_detector import InteractionDetector
            from runtime.interaction_executor import InteractionExecutor

            interaction_executor = InteractionExecutor()
            interaction_detector = InteractionDetector(
                camera_resource=rgb_resource,
                detect_interval_s=cfg.get("interaction_detect_interval_s", 0.2),
                cooldown_s=cfg.get("interaction_cooldown_s", 10.0),
            )
            print("[Runtime] Interaction enabled")
        except ImportError as e:
            print(f"[Runtime] Interaction disabled: {e}")
        except Exception as e:
            print(f"[Runtime] Failed to initialize interaction: {e}")

    runtime = SupervisorRuntime(
        nav_executor=nav_executor,
        telemetry=telemetry,
        state_store=state_store,
        aggregator=aggregator,
        camera_resource=rgb_resource,
        interaction_detector=interaction_detector,
        interaction_executor=interaction_executor,
    )
    return runtime, nav_stack


def format_status(runtime: SupervisorRuntime) -> str:
    snapshot = runtime.tick()
    data = snapshot.to_dict()
    aggregate_state = data.get("aggregate_state", {})
    camera = aggregate_state.get("extra", {})
    avoidance = camera.get("avoidance", {})
    return (
        f"runtime_state={data['runtime_state']} | "
        f"nav_state={data.get('nav_state')} | "
        f"task_id={data['active_task_id']} | "
        f"task_type={data['active_task_type']} | "
        f"task_status={data['task_status']} | "
        f"session_id={data['session_id']} | "
        f"last_event={data['last_event']} | "
        f"last_stop_reason={data['last_stop_reason']} | "
        f"camera_init={camera.get('camera_initialized')} | "
        f"camera_frame={camera.get('camera_has_frame')} | "
        f"camera_age_ms={camera.get('camera_age_ms')} | "
        f"obstacle_state={data.get('obstacle_state')} | "
        f"avoid_modified={avoidance.get('modified')} | "
        f"avoid_reason={avoidance.get('avoid_reason')} | "
        f"nominal_cmd={avoidance.get('nominal_cmd')} | "
        f"modified_cmd={avoidance.get('modified_cmd')} | "
        f"filtered_cmd={avoidance.get('filtered_cmd')}"
    )


def submit_runtime_event(runtime: SupervisorRuntime, event_type: RuntimeEventType, reason: str) -> None:
    runtime.submit_event(RuntimeEvent(event_type=event_type, reason=reason))


def print_help() -> None:
    print(
        "Commands: start, pause, resume, stop, status, instruction, "
        "human_pause, human_resume, safety_pause, safety_resume, user_stop, help, quit"
    )


def prompt_instruction(current_instruction: str | None) -> str | None:
    prompt = "Navigation instruction"
    if current_instruction:
        prompt += f" [{current_instruction}]"
    prompt += ": "
    value = input(prompt).strip()
    if value:
        return value
    return current_instruction


def main() -> None:
    runtime, nav_stack = build_runtime()
    runtime.start()
    task_counter = 0
    current_instruction: str | None = None
    current_task_active = False

    print("Interactive atomic navigation CLI ready.")
    print_help()
    current_instruction = prompt_instruction(current_instruction)

    try:
        while True:
            command = input("> ").strip().lower()

            if command == "":
                continue

            if command == "help":
                print_help()
                continue

            if command == "instruction":
                if current_task_active:
                    print("Stop current navigation before changing instruction.")
                    continue
                current_instruction = prompt_instruction(current_instruction)
                print(f"instruction={current_instruction}")
                continue

            if command == "start":
                if current_task_active:
                    print("Navigation already active. Use status/pause/resume/stop.")
                    continue
                current_instruction = prompt_instruction(current_instruction)
                if not current_instruction:
                    print("Instruction is required before start.")
                    continue
                task_counter += 1
                task = TaskRequest(
                    task_id=f"atomic-nav-{task_counter:03d}",
                    task_type=TaskType.NAVIGATE_ATOMIC,
                    instruction=current_instruction,
                )
                session_id = runtime.submit_task(task)
                current_task_active = True
                print(f"started session_id={session_id}")
                print(format_status(runtime))
                continue

            if command == "pause":
                if not current_task_active:
                    print("No active navigation task.")
                    continue
                runtime.pause_active_navigation(reason="manual_pause")
                print(format_status(runtime))
                continue

            if command == "resume":
                if not current_task_active:
                    print("No active navigation task.")
                    continue
                runtime.resume_active_navigation()
                print(format_status(runtime))
                continue

            if command == "stop":
                if not current_task_active:
                    print("No active navigation task.")
                    continue
                runtime.stop_active_task()
                current_task_active = False
                print(format_status(runtime))
                continue

            if command == "human_pause":
                if not current_task_active:
                    print("No active navigation task.")
                    continue
                submit_runtime_event(runtime, RuntimeEventType.HUMAN_PAUSE, "manual_human_pause")
                print(format_status(runtime))
                continue

            if command == "human_resume":
                if not current_task_active:
                    print("No active navigation task.")
                    continue
                submit_runtime_event(runtime, RuntimeEventType.HUMAN_RESUME, "manual_human_resume")
                print(format_status(runtime))
                continue

            if command == "safety_pause":
                if not current_task_active:
                    print("No active navigation task.")
                    continue
                submit_runtime_event(runtime, RuntimeEventType.SAFETY_PAUSE, "manual_safety_pause")
                print(format_status(runtime))
                continue

            if command == "safety_resume":
                if not current_task_active:
                    print("No active navigation task.")
                    continue
                submit_runtime_event(runtime, RuntimeEventType.SAFETY_RESUME, "manual_safety_resume")
                print(format_status(runtime))
                continue

            if command == "user_stop":
                if not current_task_active:
                    print("No active navigation task.")
                    continue
                submit_runtime_event(runtime, RuntimeEventType.USER_STOP, "manual_user_stop")
                current_task_active = False
                print(format_status(runtime))
                continue

            if command == "status":
                print(format_status(runtime))
                continue

            if command in {"quit", "exit"}:
                break

            print("Unknown command.")
            print_help()
    finally:
        if current_task_active:
            runtime.stop_active_task()
        runtime.shutdown()
        nav_stack.shutdown()


if __name__ == "__main__":
    main()
