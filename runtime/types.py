from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Optional


class TaskType(str, Enum):
    PATROL = "patrol"
    NAVIGATE_ATOMIC = "navigate_atomic"


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class RuntimeState(str, Enum):
    IDLE = "IDLE"
    PATROL = "PATROL"
    NAV_ACTIVE = "NAV_ACTIVE"
    HUMAN_PAUSE = "HUMAN_PAUSE"
    SAFETY_PAUSE = "SAFETY_PAUSE"
    COMPLETED = "COMPLETED"
    ABORTED = "ABORTED"


class StopReason(str, Enum):
    NONE = "none"
    USER_STOP = "user_stop"
    NAV_COMPLETED = "nav_completed"
    NAV_FAILED = "nav_failed"
    INTERNAL_ERROR = "internal_error"


class RuntimeEventType(str, Enum):
    HUMAN_PAUSE = "human_pause"
    HUMAN_RESUME = "human_resume"
    SAFETY_PAUSE = "safety_pause"
    SAFETY_RESUME = "safety_resume"
    USER_STOP = "user_stop"
    WAVE_DETECTED = "wave_detected"


@dataclass
class RuntimeEvent:
    event_type: RuntimeEventType
    reason: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)


@dataclass
class TaskRequest:
    task_id: str
    task_type: TaskType
    instruction: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)


@dataclass
class NavigationSession:
    session_id: str
    task_id: str
    instruction: str
    status: TaskStatus = TaskStatus.PENDING
    started_at: float = field(default_factory=time.time)
    finished_at: Optional[float] = None
    stop_reason: StopReason = StopReason.NONE
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class RuntimeSnapshot:
    timestamp: float = field(default_factory=time.time)
    runtime_state: RuntimeState = RuntimeState.IDLE
    active_task_id: Optional[str] = None
    active_task_type: Optional[TaskType] = None
    task_status: Optional[TaskStatus] = None
    task_instruction: Optional[str] = None
    session_id: Optional[str] = None
    session_type: Optional[str] = None
    nav_session_id: Optional[str] = None
    patrol_session_id: Optional[str] = None
    nav_state: Optional[str] = None
    obstacle_state: Any = None
    last_event: Optional[str] = None
    last_stop_reason: StopReason = StopReason.NONE
    aggregate_state: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        raw = asdict(self)
        for key in (
            "runtime_state",
            "active_task_type",
            "task_status",
            "last_stop_reason",
        ):
            value = raw.get(key)
            if isinstance(value, Enum):
                raw[key] = value.value
        return raw
