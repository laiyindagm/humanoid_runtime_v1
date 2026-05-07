"""
interaction_executor.py — 交互执行模块

包装 ArmGestureController，提供打招呼等交互动作的执行接口。
"""
from __future__ import annotations

from typing import Optional

try:
    from interaction import ArmGestureController
    HAS_ARM_CONTROLLER = True
except ImportError:
    HAS_ARM_CONTROLLER = False
    ArmGestureController = None


class InteractionExecutor:
    """交互执行器：执行打招呼、招手等交互动作"""

    def __init__(self):
        if not HAS_ARM_CONTROLLER:
            raise ImportError(
                "ArmGestureController not available. "
                "Install unitree_sdk2py to enable interaction execution."
            )

        self._arm_controller: Optional[ArmGestureController] = None
        self._initialized = False

    def initialize(self) -> bool:
        """
        初始化手臂控制器

        Returns:
            bool: 初始化是否成功
        """
        if self._initialized:
            return True

        try:
            self._arm_controller = ArmGestureController()
            success = self._arm_controller.init()
            if success:
                self._initialized = True
                print("[InteractionExecutor] Initialized")
            else:
                print("[InteractionExecutor] Initialization failed")
            return success
        except Exception as e:
            print(f"[InteractionExecutor] Initialization error: {e}")
            return False

    def shutdown(self) -> None:
        """关闭手臂控制器"""
        if not self._initialized:
            return

        try:
            if self._arm_controller is not None:
                self._arm_controller.cleanup()
            self._initialized = False
            print("[InteractionExecutor] Shutdown")
        except Exception as e:
            print(f"[InteractionExecutor] Shutdown error: {e}")

    def is_initialized(self) -> bool:
        """返回初始化状态"""
        return self._initialized

    def execute_greeting(self) -> bool:
        """
        执行打招呼动作（阻塞调用）

        Returns:
            bool: 执行是否成功
        """
        if not self._initialized or self._arm_controller is None:
            print("[InteractionExecutor] Not initialized, skipping greeting")
            return False

        try:
            print("[InteractionExecutor] Executing greeting...")
            success = self._arm_controller.wave_greeting()
            if success:
                print("[InteractionExecutor] Greeting completed")
            else:
                print("[InteractionExecutor] Greeting failed")
            return success
        except Exception as e:
            print(f"[InteractionExecutor] Greeting error: {e}")
            return False

    def execute_high_wave(self) -> bool:
        """执行高举招手动作"""
        if not self._initialized or self._arm_controller is None:
            return False

        try:
            return self._arm_controller.high_wave_greeting()
        except Exception as e:
            print(f"[InteractionExecutor] High wave error: {e}")
            return False

    def execute_shake_hand(self) -> bool:
        """执行握手动作"""
        if not self._initialized or self._arm_controller is None:
            return False

        try:
            return self._arm_controller.shake_hand()
        except Exception as e:
            print(f"[InteractionExecutor] Shake hand error: {e}")
            return False


class FakeInteractionExecutor:
    """Fake 交互执行器（用于测试）"""

    def __init__(self):
        self._initialized = False
        self.greeting_count = 0

    def initialize(self) -> bool:
        self._initialized = True
        print("[FakeInteractionExecutor] Initialized")
        return True

    def shutdown(self) -> None:
        self._initialized = False
        print("[FakeInteractionExecutor] Shutdown")

    def is_initialized(self) -> bool:
        return self._initialized

    def execute_greeting(self) -> bool:
        if not self._initialized:
            return False
        print("[FakeInteractionExecutor] Executing fake greeting...")
        self.greeting_count += 1
        return True

    def execute_high_wave(self) -> bool:
        return self.execute_greeting()

    def execute_shake_hand(self) -> bool:
        return self.execute_greeting()
