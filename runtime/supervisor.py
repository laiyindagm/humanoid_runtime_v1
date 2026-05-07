from __future__ import annotations

import time
from typing import Any, Optional

from .event_queue import RuntimeEventQueue
from .nav_executor import NavExecutor
from .patrol_manager import PatrolManager
from .runtime_snapshot import RuntimeSnapshotStore
from .state_aggregator import RuntimeStateAggregator
from .state_machine import SupervisorStateMachine
from .telemetry import JsonlTelemetryLogger
from .types import (
    RuntimeEvent,
    RuntimeEventType,
    RuntimeSnapshot,
    RuntimeState,
    StopReason,
    TaskRequest,
    TaskStatus,
    TaskType,
)


class SupervisorRuntime:
    def __init__(
        self,
        nav_executor: NavExecutor,
        telemetry: JsonlTelemetryLogger,
        state_store: RuntimeSnapshotStore,
        aggregator: RuntimeStateAggregator,
        patrol_manager: Optional[PatrolManager] = None,
        camera_resource: Optional[object] = None,
        interaction_detector: Optional[object] = None,
        interaction_executor: Optional[object] = None,
    ) -> None:
        self._nav_executor = nav_executor
        self._telemetry = telemetry
        self._state_store = state_store
        self._aggregator = aggregator
        self._patrol_manager = patrol_manager
        self._camera_resource = camera_resource
        self._interaction_detector = interaction_detector
        self._interaction_executor = interaction_executor
        self._state_machine = SupervisorStateMachine()
        self._event_queue = RuntimeEventQueue()
        self._active_task: Optional[TaskRequest] = None
        self._started = False

    def start(self) -> None:
        if self._started:
            return
        if self._camera_resource is not None and not self._camera_resource.initialize():
            raise RuntimeError("failed to initialize shared camera resource")
        if self._interaction_executor is not None:
            if not self._interaction_executor.initialize():
                print("[SupervisorRuntime] Warning: interaction executor initialization failed")
        if self._interaction_detector is not None:
            self._interaction_detector.start()
        self._aggregator.start()
        self._telemetry.log_event("runtime_started")
        self._publish_snapshot(last_event="runtime_started")
        self._started = True

    def shutdown(self) -> None:
        if self._interaction_detector is not None:
            self._interaction_detector.stop()
        if self._interaction_executor is not None:
            self._interaction_executor.shutdown()
        self._aggregator.stop()
        self._telemetry.log_event("runtime_stopped")
        self._publish_snapshot(last_event="runtime_stopped")
        if self._camera_resource is not None:
            self._camera_resource.shutdown()
        self._started = False

    def submit_task(self, task: TaskRequest) -> str:
        self._active_task = task
        self._telemetry.log_event("task_submitted", self._task_payload(task))

        if task.task_type == TaskType.NAVIGATE_ATOMIC:
            session = self._nav_executor.create_session(task)
            if not self._nav_executor.start():
                self._state_machine.force_transition(RuntimeState.ABORTED)
                self._publish_snapshot(
                    last_event="nav_start_failed",
                    last_stop_reason=StopReason.NAV_FAILED,
                )
                return session.session_id
            self._state_machine.force_transition(RuntimeState.NAV_ACTIVE)
            self._publish_snapshot(last_event="nav_started")
            return session.session_id

        if task.task_type == TaskType.PATROL:
            if self._patrol_manager is None:
                raise RuntimeError("patrol manager not configured")
            session = self._patrol_manager.create_session(task)
            self._state_machine.force_transition(RuntimeState.PATROL)
            self._publish_snapshot(last_event="patrol_ready")
            return session.session_id

        raise ValueError(f"unsupported task type: {task.task_type}")

    def submit_event(self, event: RuntimeEvent) -> None:
        self._event_queue.push(event)
        self._telemetry.log_event(
            "runtime_event_submitted",
            {
                "event_type": event.event_type.value,
                "reason": event.reason,
                "metadata": event.metadata,
                "created_at": event.created_at,
            },
        )

    def run_patrol_segment(self) -> str:
        if self._patrol_manager is None:
            raise RuntimeError("patrol manager not configured")
        status = self._patrol_manager.run_one_segment()
        self._telemetry.log_event("patrol_segment_finished", {"status": status})
        if status == "ok":
            self._state_machine.force_transition(RuntimeState.PATROL)
        else:
            self._state_machine.force_transition(RuntimeState.ABORTED)
        self._publish_snapshot(last_event="patrol_segment_finished")
        return status

    def pause_active_navigation(self, reason: str = "manual_pause") -> None:
        self._pause_navigation(RuntimeState.HUMAN_PAUSE, reason, event_name="nav_paused")

    def resume_active_navigation(self) -> None:
        self._resume_navigation(RuntimeState.HUMAN_PAUSE, event_name="nav_resumed")

    def stop_active_task(self, reason: StopReason = StopReason.USER_STOP) -> None:
        if self._active_task is None:
            return
        if self._active_task.task_type == TaskType.NAVIGATE_ATOMIC:
            self._nav_executor.stop(reason)
        elif self._active_task.task_type == TaskType.PATROL and self._patrol_manager is not None:
            self._patrol_manager.stop()
        self._state_machine.force_transition(RuntimeState.IDLE)
        self._telemetry.log_event("task_stopped", {"reason": reason.value})
        self._publish_snapshot(last_event="task_stopped", last_stop_reason=reason)
        self._active_task = None

    def tick(self) -> RuntimeSnapshot:
        self._check_interaction_events()
        self._process_pending_events()
        session = self._nav_executor.sync()
        if session is not None:
            if session.status == TaskStatus.SUCCEEDED:
                self._state_machine.force_transition(RuntimeState.COMPLETED)
            elif session.status == TaskStatus.FAILED:
                self._state_machine.force_transition(RuntimeState.ABORTED)
        snapshot = self._publish_snapshot(last_event="tick")
        return snapshot

    def get_snapshot(self) -> RuntimeSnapshot:
        return self._state_store.get()

    def _pause_navigation(self, pause_state: RuntimeState, reason: str, event_name: str) -> None:
        if not self._has_active_nav_task():
            return
        current_state = self._state_machine.get_state()
        if current_state == pause_state:
            return
        if current_state != RuntimeState.NAV_ACTIVE:
            return
        self._nav_executor.pause()
        self._state_machine.force_transition(pause_state)
        self._telemetry.log_event(event_name, {"reason": reason})
        self._publish_snapshot(last_event=event_name)

    def _resume_navigation(self, paused_state: RuntimeState, event_name: str) -> None:
        if not self._has_active_nav_task():
            return
        if self._state_machine.get_state() != paused_state:
            return
        self._nav_executor.resume()
        self._state_machine.force_transition(RuntimeState.NAV_ACTIVE)
        self._telemetry.log_event(event_name)
        self._publish_snapshot(last_event=event_name)

    def _has_active_nav_task(self) -> bool:
        return self._active_task is not None and self._active_task.task_type == TaskType.NAVIGATE_ATOMIC

    def _process_pending_events(self) -> None:
        for event in self._event_queue.drain():
            self._handle_event(event)

    def _handle_event(self, event: RuntimeEvent) -> None:
        if event.event_type == RuntimeEventType.HUMAN_PAUSE:
            self._pause_navigation(RuntimeState.HUMAN_PAUSE, event.reason or "human_pause", event_name="human_pause")
            return
        if event.event_type == RuntimeEventType.HUMAN_RESUME:
            self._resume_navigation(RuntimeState.HUMAN_PAUSE, event_name="human_resume")
            return
        if event.event_type == RuntimeEventType.SAFETY_PAUSE:
            self._pause_navigation(RuntimeState.SAFETY_PAUSE, event.reason or "safety_pause", event_name="safety_pause")
            return
        if event.event_type == RuntimeEventType.SAFETY_RESUME:
            self._resume_navigation(RuntimeState.SAFETY_PAUSE, event_name="safety_resume")
            return
        if event.event_type == RuntimeEventType.USER_STOP:
            if self._active_task is None:
                return
            self.stop_active_task(StopReason.USER_STOP)
            return
        if event.event_type == RuntimeEventType.WAVE_DETECTED:
            self._handle_wave_detected(event)
            return

    def _check_interaction_events(self) -> None:
        """检查并处理交互检测器产生的事件"""
        if self._interaction_detector is None:
            return
        event = self._interaction_detector.get_latest_event()
        if event is not None:
            self.submit_event(event)

    def _handle_wave_detected(self, event: RuntimeEvent) -> None:
        """处理招手检测事件"""
        if self._interaction_executor is None or not self._interaction_executor.is_initialized():
            print("[SupervisorRuntime] Interaction executor not available, ignoring wave")
            return

        # 暂停当前导航
        self._pause_navigation(
            RuntimeState.HUMAN_PAUSE,
            event.reason or "wave_detected",
            event_name="wave_detected"
        )

        # 执行打招呼动作（阻塞）
        self._telemetry.log_event("greeting_started", {"trigger": "wave_detected"})
        success = self._interaction_executor.execute_greeting()
        self._telemetry.log_event(
            "greeting_completed",
            {"success": success, "trigger": "wave_detected"}
        )

        # 恢复导航
        self._resume_navigation(RuntimeState.HUMAN_PAUSE, event_name="greeting_completed")

    def _publish_snapshot(
        self,
        last_event: str,
        last_stop_reason: Optional[StopReason] = None,
    ) -> RuntimeSnapshot:
        nav_session = self._nav_executor.get_session()
        patrol_session = self._patrol_manager.get_session() if self._patrol_manager is not None else None
        aggregate_state = self._aggregator.get_state()
        active_task_type = self._active_task.task_type if self._active_task else None

        if active_task_type == TaskType.PATROL and patrol_session is not None:
            task_status = patrol_session.status
            session_id = patrol_session.session_id
            session_type = TaskType.PATROL.value
        elif nav_session is not None:
            task_status = nav_session.status
            session_id = nav_session.session_id
            session_type = TaskType.NAVIGATE_ATOMIC.value
        else:
            task_status = None
            session_id = None
            session_type = None

        stop_reason = last_stop_reason or (nav_session.stop_reason if nav_session is not None else StopReason.NONE)

        snapshot = RuntimeSnapshot(
            timestamp=time.time(),
            runtime_state=self._state_machine.get_state(),
            active_task_id=self._active_task.task_id if self._active_task else None,
            active_task_type=active_task_type,
            task_status=task_status,
            task_instruction=self._active_task.instruction if self._active_task else None,
            session_id=session_id,
            session_type=session_type,
            nav_session_id=nav_session.session_id if nav_session is not None else None,
            patrol_session_id=patrol_session.session_id if patrol_session is not None else None,
            nav_state=aggregate_state.get("nav_state"),
            obstacle_state=aggregate_state.get("obstacle_state"),
            last_event=last_event,
            last_stop_reason=stop_reason,
            aggregate_state=aggregate_state,
            metadata={
                "nav_task_id": nav_session.task_id if nav_session is not None else None,
                "patrol_task_id": patrol_session.task_id if patrol_session is not None else None,
                "patrol_last_segment_status": patrol_session.last_segment_status if patrol_session is not None else None,
            },
        )
        self._state_store.set(snapshot)
        self._telemetry.log_snapshot(snapshot)
        return snapshot

    @staticmethod
    def _task_payload(task: TaskRequest) -> dict[str, Any]:
        return {
            "task_id": task.task_id,
            "task_type": task.task_type.value,
            "instruction": task.instruction,
            "metadata": task.metadata,
        }
