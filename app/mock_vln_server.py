"""
mock_vln_server.py — 本地 VLN Mock 服务器

与真实 zmq_internnav_server.py 有完全相同的 ZMQ 接口，
但无论收到什么图像都只返回"笔直向前"的轨迹。

用于在没有真实 VLN 模型和 GPU 的情况下测试 runtime。

使用方式:
    # 终端 1: 启动 mock 服务器
    python3 app/mock_vln_server.py

    # 终端 2: 启动 runtime CLI
    python3 app/run_atomic_nav.py

协议:
    IMG_PORT (5555): 客户端 PUSH → 服务器 PULL
        - 普通帧: [JSON{"i": frame_id}, JPEG bytes]
        - 客户端命令: [JSON{"client_command": cmd, "params": {...}}, b'']

    CMD_PORT (5557): 服务器 PUSH → 客户端 PULL
        - 推理响应: JSON{"output_type", "discrete_action", "trajectory", ...}
        - 命令确认: JSON{"type": "command_ack", "command": ..., "success": ...}
"""
from __future__ import annotations

import argparse
import json
import time
import threading
from typing import Optional

import zmq

# 动作文本映射（与真实服务器一致）
ACTION_TEXT = {-1: "IDLE", 0: "STOP", 1: "FORWARD", 2: "LEFT", 3: "RIGHT", 5: "LOOK_DOWN"}


class MockVlnServer:
    """Mock VLN 服务器：接收图像帧，返回笔直向前的轨迹"""

    def __init__(
        self,
        img_port: str = "5555",
        cmd_port: str = "5557",
        stop_after: int = 0,
        trajectory_length: int = 4,
        max_linear_x: float = 0.3,
        forward_step_m: float = 0.25,
    ):
        """
        Args:
            img_port: 图像接收端口
            cmd_port: 命令发送端口
            stop_after: N 步后自动发 STOP（0=不自动停止）
            trajectory_length: 每次返回的轨迹点数
            max_linear_x: 最大线速度
            forward_step_m: 轨迹每步前进距离（米）
        """
        self._img_port = img_port
        self._cmd_port = cmd_port
        self._stop_after = stop_after
        self._trajectory_length = trajectory_length
        self._max_linear_x = max_linear_x
        self._forward_step_m = forward_step_m

        self._context: Optional[zmq.Context] = None
        self._img_socket: Optional[zmq.Socket] = None
        self._cmd_socket: Optional[zmq.Socket] = None

        self._is_running = False
        self._instruction: Optional[str] = None
        self._frame_count = 0
        self._step_count = 0
        self._running = True
        self._lock = threading.Lock()

    def start(self) -> None:
        """初始化 ZMQ sockets 并开始主循环"""
        self._context = zmq.Context()
        self._img_socket = self._context.socket(zmq.PULL)
        self._img_socket.bind(f"tcp://*:{self._img_port}")
        self._cmd_socket = self._context.socket(zmq.PUSH)
        self._cmd_socket.bind(f"tcp://*:{self._cmd_port}")

        print(f"[MockVlnServer] Listening on img=:{self._img_port}, cmd=:{self._cmd_port}")
        print(f"[MockVlnServer] stop_after={self._stop_after}, trajectory_length={self._trajectory_length}")
        print(f"[MockVlnServer] max_linear_x={self._max_linear_x}")

        # 启动 CLI 线程
        cli_thread = threading.Thread(target=self._cli_loop, daemon=True, name="mock_server_cli")
        cli_thread.start()

        # 主接收循环
        try:
            while self._running:
                try:
                    parts = self._img_socket.recv_multipart(flags=zmq.NOBLOCK)
                except zmq.Again:
                    time.sleep(0.001)
                    continue
                self._handle_message(parts)
        except KeyboardInterrupt:
            pass
        finally:
            self._cleanup()

    def _handle_message(self, parts: list[bytes]) -> None:
        """处理收到的 multipart 消息"""
        if len(parts) < 1:
            return

        try:
            header = json.loads(parts[0])
        except (json.JSONDecodeError, UnicodeDecodeError):
            print(f"[MockVlnServer] Invalid header, dropping frame")
            return

        # 客户端命令
        if "client_command" in header:
            self._handle_client_command(header)
            return

        # 普通帧
        frame_id = header.get("i", self._frame_count)
        self._frame_count += 1

        if not self._is_running:
            # 未启动，丢弃帧
            return

        # 生成笔直向前的响应
        self._step_count += 1
        response = self._generate_forward_response(frame_id)
        self._send_response(response)

        # 检查是否需要自动停止
        if self._stop_after > 0 and self._step_count >= self._stop_after:
            print(f"[MockVlnServer] Auto-stop after {self._step_count} steps")
            self._send_stop_response(frame_id)
            with self._lock:
                self._is_running = False
                self._step_count = 0

    def _handle_client_command(self, header: dict) -> None:
        """处理客户端命令"""
        cmd = header.get("client_command", "")
        params = header.get("params", {})

        if cmd == "set_instruction":
            instruction = params.get("instruction", "")
            with self._lock:
                self._instruction = instruction
            print(f"[MockVlnServer] Instruction set: '{instruction}'")
            self._send_command_ack(cmd, success=True, message=f"instruction set to '{instruction}'")

        elif cmd == "start":
            with self._lock:
                self._is_running = True
                self._step_count = 0
            print(f"[MockVlnServer] Started")
            self._send_command_ack(cmd, success=True, message="server started")

        elif cmd == "stop":
            # 先发 STOP 推理响应，再发 command_ack
            self._send_stop_response(self._frame_count)
            with self._lock:
                self._is_running = False
            print(f"[MockVlnServer] Stopped")
            self._send_command_ack(cmd, success=True, message="server stopped")

        elif cmd == "reset":
            with self._lock:
                self._step_count = 0
                self._frame_count = 0
            print(f"[MockVlnServer] Reset")
            self._send_command_ack(cmd, success=True, message="server reset")

        elif cmd == "status":
            with self._lock:
                status = {
                    "is_running": self._is_running,
                    "instruction": self._instruction,
                    "frame_count": self._frame_count,
                    "step_count": self._step_count,
                }
            self._send_command_ack(cmd, success=True, message=json.dumps(status))

        else:
            print(f"[MockVlnServer] Unknown command: {cmd}")
            self._send_command_ack(cmd, success=False, message=f"unknown command: {cmd}")

    def _generate_forward_response(self, frame_id: int) -> dict:
        """生成笔直向前的推理响应"""
        # 轨迹：沿 x 轴正方向等距前进
        trajectory = [
            [round((i + 1) * self._forward_step_m, 3), 0.0]
            for i in range(self._trajectory_length)
        ]

        # 像素目标：画面中心偏下方（模拟远处目标）
        pixel_goal = [320, 380]
        pixel_goal_rc = [380, 320]

        # 世界坐标目标：轨迹终点
        world_goal_xy = trajectory[-1] if trajectory else [0.5, 0.0]

        return {
            "output_type": "trajectory",
            "instruction": self._instruction or "",
            "frame_index": frame_id,
            "discrete_action": [1],  # FORWARD
            "action_text": [ACTION_TEXT[1]],
            "trajectory": trajectory,
            "pixel_goal": pixel_goal,
            "pixel_goal_rc": pixel_goal_rc,
            "world_goal_xy": world_goal_xy,
            "control": {
                "linear_x": self._max_linear_x,
                "angular_z": 0.0,
            },
            "inference_time_s": 0.01,
            "timestamp": time.time(),
        }

    def _send_stop_response(self, frame_id: int) -> None:
        """发送 STOP 推理响应"""
        response = {
            "output_type": "discrete",
            "instruction": self._instruction or "",
            "frame_index": frame_id,
            "discrete_action": [0],  # STOP
            "action_text": [ACTION_TEXT[0]],
            "trajectory": None,
            "pixel_goal": None,
            "pixel_goal_rc": None,
            "world_goal_xy": None,
            "control": {"linear_x": 0.0, "angular_z": 0.0},
            "inference_time_s": 0.0,
            "timestamp": time.time(),
        }
        self._send_response(response)
        print(f"[MockVlnServer] Sent STOP response")

    def _send_response(self, response: dict) -> None:
        """发送 JSON 响应到 cmd_socket"""
        try:
            self._cmd_socket.send_json(response)
        except zmq.ZMQError as e:
            print(f"[MockVlnServer] Send error: {e}")

    def _send_command_ack(self, command: str, success: bool, message: str) -> None:
        """发送命令确认"""
        ack = {
            "type": "command_ack",
            "command": command,
            "success": success,
            "message": message,
            "timestamp": time.time(),
        }
        self._send_response(ack)

    def _cli_loop(self) -> None:
        """CLI 交互循环"""
        self._print_help()
        while self._running:
            try:
                line = input("mock_server> ").strip()
            except EOFError:
                self._running = False
                break

            if not line:
                continue

            parts = line.split(maxsplit=1)
            cmd = parts[0].lower()
            arg = parts[1] if len(parts) > 1 else ""

            if cmd == "start":
                with self._lock:
                    self._is_running = True
                    self._step_count = 0
                print("[MockVlnServer] Started")

            elif cmd == "stop":
                self._send_stop_response(self._frame_count)
                with self._lock:
                    self._is_running = False
                print("[MockVlnServer] Stopped")

            elif cmd == "reset":
                with self._lock:
                    self._step_count = 0
                    self._frame_count = 0
                print("[MockVlnServer] Reset")

            elif cmd == "inst" or cmd == "instruction":
                with self._lock:
                    if arg:
                        self._instruction = arg
                        print(f"[MockVlnServer] Instruction set: '{arg}'")
                    else:
                        print(f"[MockVlnServer] Instruction: '{self._instruction}'")

            elif cmd == "status":
                with self._lock:
                    print(f"  is_running: {self._is_running}")
                    print(f"  instruction: '{self._instruction}'")
                    print(f"  frame_count: {self._frame_count}")
                    print(f"  step_count: {self._step_count}")
                    print(f"  stop_after: {self._stop_after}")

            elif cmd == "help":
                self._print_help()

            elif cmd in ("quit", "exit"):
                self._running = False
                print("[MockVlnServer] Shutting down...")

            else:
                print(f"Unknown command: {cmd}")
                self._print_help()

    def _print_help(self) -> None:
        print("Commands: start, stop, reset, inst <text>, status, help, quit")

    def _cleanup(self) -> None:
        """清理 ZMQ 资源"""
        if self._img_socket is not None:
            self._img_socket.close()
        if self._cmd_socket is not None:
            self._cmd_socket.close()
        if self._context is not None:
            self._context.term()
        print("[MockVlnServer] Cleaned up")


def main() -> None:
    parser = argparse.ArgumentParser(description="Mock VLN Server for runtime testing")
    parser.add_argument("--img-port", default="5555", help="Image receive port (default: 5555)")
    parser.add_argument("--cmd-port", default="5557", help="Command send port (default: 5557)")
    parser.add_argument("--stop-after", type=int, default=0,
                        help="Auto-stop after N steps (0=never, default: 0)")
    parser.add_argument("--trajectory-length", type=int, default=4,
                        help="Number of trajectory points per response (default: 4)")
    parser.add_argument("--max-linear-x", type=float, default=0.3,
                        help="Max linear_x in control output (default: 0.3)")
    parser.add_argument("--forward-step-m", type=float, default=0.25,
                        help="Distance per trajectory step in meters (default: 0.25)")
    args = parser.parse_args()

    server = MockVlnServer(
        img_port=args.img_port,
        cmd_port=args.cmd_port,
        stop_after=args.stop_after,
        trajectory_length=args.trajectory_length,
        max_linear_x=args.max_linear_x,
        forward_step_m=args.forward_step_m,
    )
    server.start()


if __name__ == "__main__":
    main()
