"""
interaction_detector.py — 交互检测模块

包装 LightweightWaveDetector，在独立线程中检测招手动作，
生成 RuntimeEvent(WAVE_DETECTED) 供 SupervisorRuntime 消费。
"""
from __future__ import annotations

import threading
import time
from typing import Optional

from runtime.types import RuntimeEvent, RuntimeEventType

try:
    from interaction import LightweightWaveDetector
    HAS_WAVE_DETECTOR = True
except ImportError:
    HAS_WAVE_DETECTOR = False
    LightweightWaveDetector = None


class InteractionDetector:
    """交互检测器：从共享相机读取帧，检测招手等交互事件"""

    def __init__(
        self,
        camera_resource,
        detect_interval_s: float = 0.2,
        cooldown_s: float = 10.0,
    ):
        """
        Args:
            camera_resource: 共享相机资源（需提供 get_latest_frame_rgb() 方法）
            detect_interval_s: 检测间隔（秒）
            cooldown_s: 冷却时间（秒），防止重复触发
        """
        if not HAS_WAVE_DETECTOR:
            raise ImportError(
                "LightweightWaveDetector not available. "
                "Install mediapipe to enable interaction detection."
            )

        self._camera_resource = camera_resource
        self._detect_interval_s = detect_interval_s
        self._cooldown_s = cooldown_s

        self._wave_detector = LightweightWaveDetector()
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._latest_event: Optional[RuntimeEvent] = None
        self._event_lock = threading.Lock()
        self._last_wave_time = 0.0

    def start(self) -> None:
        """启动检测线程"""
        if self._running:
            return

        self._running = True
        self._thread = threading.Thread(
            target=self._detection_loop,
            daemon=True,
            name="interaction_detector"
        )
        self._thread.start()
        print("[InteractionDetector] Started")

    def stop(self) -> None:
        """停止检测线程"""
        if not self._running:
            return

        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        print("[InteractionDetector] Stopped")

    def get_latest_event(self) -> Optional[RuntimeEvent]:
        """
        获取最新检测到的事件（消费后清空）

        Returns:
            RuntimeEvent 或 None
        """
        with self._event_lock:
            event = self._latest_event
            self._latest_event = None
            return event

    def _detection_loop(self) -> None:
        """检测循环（在独立线程中运行）"""
        while self._running:
            # 冷却时间检查
            now = time.time()
            if now - self._last_wave_time < self._cooldown_s:
                time.sleep(self._detect_interval_s)
                continue

            # 获取最新帧
            try:
                frame = self._camera_resource.get_latest_frame_rgb()
            except Exception as e:
                print(f"[InteractionDetector] Failed to get frame: {e}")
                time.sleep(self._detect_interval_s)
                continue

            if frame is None:
                time.sleep(self._detect_interval_s)
                continue

            # 检测招手
            try:
                waving_hands = self._wave_detector.detect_wave(frame)
                if waving_hands:
                    print(f"[InteractionDetector] Wave detected: {waving_hands}")
                    self._last_wave_time = now
                    with self._event_lock:
                        self._latest_event = RuntimeEvent(
                            event_type=RuntimeEventType.WAVE_DETECTED,
                            reason="wave_detected",
                            metadata={"hand_ids": waving_hands}
                        )
            except Exception as e:
                print(f"[InteractionDetector] Detection error: {e}")

            time.sleep(self._detect_interval_s)


class FakeInteractionDetector:
    """Fake 交互检测器（用于测试）"""

    def __init__(self, camera_resource=None, **kwargs):
        self._latest_event: Optional[RuntimeEvent] = None
        self._event_lock = threading.Lock()

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def get_latest_event(self) -> Optional[RuntimeEvent]:
        with self._event_lock:
            event = self._latest_event
            self._latest_event = None
            return event

    def trigger_wave(self) -> None:
        """手动触发招手事件（测试用）"""
        with self._event_lock:
            self._latest_event = RuntimeEvent(
                event_type=RuntimeEventType.WAVE_DETECTED,
                reason="fake_wave_detected",
                metadata={"hand_ids": [0]}
            )
