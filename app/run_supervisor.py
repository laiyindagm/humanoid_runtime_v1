from __future__ import annotations

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from adapters.nav_controller_adapter import LegacyNavStack, LegacyNavStackConfig
from runtime import JsonlTelemetryLogger, NavExecutor, RuntimeSnapshotStore, RuntimeStateAggregator, SupervisorRuntime
from runtime.types import TaskRequest, TaskType


def main() -> None:
    nav_stack = LegacyNavStack(LegacyNavStackConfig())
    if not nav_stack.initialize():
        raise RuntimeError("failed to initialize legacy navigation stack")

    nav_executor = NavExecutor(nav_stack)
    telemetry = JsonlTelemetryLogger(PROJECT_ROOT / "logs" / "runtime")
    state_store = RuntimeSnapshotStore()
    aggregator = RuntimeStateAggregator(
        nav_state_getter=nav_executor.get_nav_state,
        obstacle_state_getter=nav_executor.get_obstacle_state,
    )
    runtime = SupervisorRuntime(
        nav_executor=nav_executor,
        telemetry=telemetry,
        state_store=state_store,
        aggregator=aggregator,
    )
    runtime.start()
    try:
        runtime.submit_task(
            TaskRequest(
                task_id="supervisor-demo",
                task_type=TaskType.NAVIGATE_ATOMIC,
                instruction="move forward and stop",
            )
        )
        print(runtime.tick().to_dict())
    finally:
        runtime.stop_active_task()
        runtime.shutdown()
        nav_stack.shutdown()


if __name__ == "__main__":
    main()
