"""
arm_gesture_controller.py — G1 手臂动作控制模块

提供打招呼、招手等手臂动作的封装接口，供导航系统调用。
"""

import time
import atexit
from unitree_sdk2py.g1.arm.g1_arm_action_client import G1ArmActionClient
from unitree_sdk2py.g1.arm.g1_arm_action_client import action_map
from unitree_sdk2py.b2.robot_state.robot_state_client import RobotStateClient

ARM_SERVICE_NAME = "g1_arm_example"


class ArmGestureController:
    """G1 手臂动作控制器"""

    def __init__(self):
        self._service_client = None
        self._arm_client = None
        self._service_started = False
        self._initialized = False

    def init(self):
        """初始化手臂服务和客户端"""
        if self._initialized:
            return True

        try:
            # 初始化服务客户端
            self._service_client = RobotStateClient()
            self._service_client.SetTimeout(5.0)
            self._service_client.Init()

            # 注册退出时关闭服务
            atexit.register(self._close_arm_service)

            # 启动手臂服务
            self._switch_arm_service(True)

            # 初始化手臂动作客户端
            self._arm_client = G1ArmActionClient()
            self._arm_client.SetTimeout(10.0)
            self._arm_client.Init()

            self._initialized = True
            print("[ArmGesture] 手臂控制器初始化成功")
            return True

        except Exception as e:
            print(f"[ArmGesture] 初始化失败: {e}")
            return False

    def _switch_arm_service(self, enabled):
        """启动/停止手臂服务"""
        if self._service_client is None or enabled == self._service_started:
            return

        code = self._service_client.ServiceSwitch(ARM_SERVICE_NAME, enabled)
        action = "start" if enabled else "stop"
        if code != 0:
            raise RuntimeError(
                f"Failed to {action} service '{ARM_SERVICE_NAME}', error code: {code}"
            )

        self._service_started = enabled
        print(f"[ArmGesture] Service '{ARM_SERVICE_NAME}' {'started' if enabled else 'stopped'}.")

    def _close_arm_service(self):
        """关闭手臂服务（退出时自动调用）"""
        try:
            self._switch_arm_service(False)
        except Exception as exc:
            print(f"[ArmGesture] Warning: failed to stop service '{ARM_SERVICE_NAME}': {exc}")

    def _execute_action(self, action_name, hold_time=0.0):
        """
        执行单个动作

        Args:
            action_name: 动作名称（如 "face wave", "high wave"）
            hold_time: 动作保持时间（秒），0 表示不等待

        Returns:
            bool: 执行是否成功
        """
        if not self._initialized or self._arm_client is None:
            print("[ArmGesture] 控制器未初始化")
            return False

        try:
            action_id = action_map.get(action_name)
            if action_id is None:
                print(f"[ArmGesture] 未知动作: {action_name}")
                return False

            result = self._arm_client.ExecuteAction(action_id)
            if result == 0:
                print(f"[ArmGesture] 执行动作: {action_name}")
                if hold_time > 0:
                    time.sleep(hold_time)
                return True
            else:
                print(f"[ArmGesture] 动作执行失败: {action_name}, code={result}")
                return False

        except Exception as e:
            print(f"[ArmGesture] 执行动作异常: {e}")
            return False

    def wave_greeting(self):
        """
        打招呼招手动作序列

        推荐动作：
        - "face wave": 面前招手（持续动作）
        - "high wave": 高举招手（持续动作）
        """
        if not self._initialized:
            print("[ArmGesture] 控制器未初始化，跳过招手动作")
            return False

        print("[ArmGesture] 开始招手打招呼")

        # 执行面前招手动作（持续 2 秒）
        success = self._execute_action("face wave", hold_time=2.0)

        if success:
            # 恢复到放松姿态
            self._execute_action("release arm", hold_time=0.5)

        return success

    def high_wave_greeting(self):
        """高举招手打招呼"""
        if not self._initialized:
            print("[ArmGesture] 控制器未初始化，跳过招手动作")
            return False

        print("[ArmGesture] 开始高举招手")

        success = self._execute_action("high wave", hold_time=3.0)

        if success:
            self._execute_action("release arm", hold_time=0.5)

        return success

    def shake_hand(self):
        """握手动作"""
        if not self._initialized:
            return False

        print("[ArmGesture] 执行握手动作")
        success = self._execute_action("shake hand", hold_time=2.0)
        if success:
            self._execute_action("release arm", hold_time=0.5)
        return success

    def release_arms(self):
        """放松手臂到自然姿态"""
        if not self._initialized:
            return False

        return self._execute_action("release arm", hold_time=0.0)

    def cleanup(self):
        """清理资源"""
        if self._initialized:
            self.release_arms()
            self._close_arm_service()
            self._initialized = False
