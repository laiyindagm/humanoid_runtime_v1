# Humanoid Runtime 架构与流程文档

**版本**: v0.2 (2026-05-06)  
**项目路径**: `/home/dev/workspace/vln/humanoid_runtime_v1`  
**状态**: Phase 2 部分完成（招手交互已接入）

---

## 1. 项目概述

### 1.1 目标

将现有 G1 人形机器人导航系统演进为一个**可监督、可恢复、事件驱动**的 Supervisor Runtime，支持：
- 统一的任务生命周期管理
- 人机交互打断与恢复
- 运行时状态监控与异常恢复
- 多任务类型编排（导航、巡逻、交互、操作）

### 1.2 设计原则

1. **渐进式演进**：复用现有模块，不做一次性全面重写
2. **事件驱动**：人的打断、安全事件等建模为 runtime 事件
3. **资源共享**：相机、LiDAR 等资源由 runtime 统一管理
4. **可观测性**：所有状态变化通过 telemetry 记录
5. **有界恢复**：异常恢复策略保持简单、可预测

---

## 2. 系统架构

### 2.1 核心组件

```
┌─────────────────────────────────────────────────────────────┐
│                    SupervisorRuntime                        │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐     │
│  │ StateMachine │  │  EventQueue  │  │  Telemetry   │     │
│  └──────────────┘  └──────────────┘  └──────────────┘     │
└─────────────────────────────────────────────────────────────┘
         │                    │                    │
         ├────────────────────┼────────────────────┤
         │                    │                    │
    ┌────▼────┐        ┌─────▼─────┐      ┌──────▼──────┐
    │   Nav   │        │  Patrol   │      │ Interaction │
    │ Executor│        │  Manager  │      │  Detector   │
    └────┬────┘        └─────┬─────┘      └──────┬──────┘
         │                   │                    │
    ┌────▼────┐        ┌─────▼─────┐      ┌──────▼──────┐
    │ Legacy  │        │  Patrol   │      │    Wave     │
    │NavStack │        │   Loop    │      │  Detector   │
    └────┬────┘        └───────────┘      └─────────────┘
         │
    ┌────▼────┐        ┌─────────────────────────────────┐
    │  Nav    │        │    Shared Resources             │
    │Controller│◄──────┤  - RGBResource (camera)         │
    └─────────┘        │  - ArmGestureController         │
                       └─────────────────────────────────┘
```

### 2.2 模块说明

#### 2.2.1 SupervisorRuntime（✅ 已实现）
- **职责**：
  - 管理任务生命周期（submit, start, pause, resume, stop）
  - 处理运行时事件（human pause, safety pause, wave detected）
  - 协调各执行器（nav, patrol, interaction）
  - 发布运行时快照（snapshot）
- **关键方法**：
  - `start()` / `shutdown()`: 初始化/关闭 runtime 和共享资源
  - `submit_task(TaskRequest)`: 提交新任务
  - `submit_event(RuntimeEvent)`: 提交运行时事件
  - `tick()`: 主循环，处理事件、同步状态、发布快照

#### 2.2.2 NavExecutor（✅ 已实现）
- **职责**：
  - 包装 `LegacyNavStack`，提供统一的导航任务接口
  - 管理导航会话（NavigationSession）
  - 同步底层导航状态到 runtime
- **关键方法**：
  - `create_session(TaskRequest)`: 创建导航会话
  - `start()` / `pause()` / `resume()` / `stop()`: 控制导航
  - `sync()`: 同步底层状态，返回当前会话
  - `get_nav_state()` / `get_obstacle_state()`: 获取导航和障碍物状态

#### 2.2.3 InteractionDetector（✅ 已实现）
- **职责**：
  - 在独立线程中从共享相机读取帧
  - 调用 `LightweightWaveDetector` 检测招手
  - 生成 `RuntimeEvent(WAVE_DETECTED)` 供 runtime 消费
- **关键方法**：
  - `start()` / `stop()`: 启动/停止检测线程
  - `get_latest_event()`: 获取最新检测到的事件（消费后清空）
- **依赖**：
  - `mediapipe`（用于手部检测）
  - 共享 `RGBResource`

#### 2.2.4 InteractionExecutor（✅ 已实现）
- **职责**：
  - 包装 `ArmGestureController`，提供打招呼等交互动作
  - 管理手臂控制器生命周期
- **关键方法**：
  - `initialize()` / `shutdown()`: 初始化/关闭手臂控制器
  - `execute_greeting()`: 执行打招呼动作（阻塞调用）
- **依赖**：
  - `unitree_sdk2py.g1.arm`（G1 手臂 SDK）

#### 2.2.5 RuntimeStateAggregator（✅ 已实现）
- **职责**：
  - 在独立线程中定期轮询各状态源
  - 聚合导航状态、障碍物状态、相机健康、避障状态等
  - 提供 `extra_state_getter` 扩展点
- **关键方法**：
  - `start()` / `stop()`: 启动/停止聚合线程
  - `get_state()`: 获取最新聚合状态

#### 2.2.6 共享资源（✅ 已实现）
- **RGBResource**（相机）：
  - runtime 级生命周期（`SupervisorRuntime.start()` 初始化，`shutdown()` 关闭）
  - 单实例、预热、后台持续读帧
  - 被 navigation、interaction 共享
- **ArmGestureController**（手臂）：
  - 由 `InteractionExecutor` 管理
  - runtime 级生命周期

---

## 3. 运行时状态机

### 3.1 状态定义（✅ 已实现）

```python
class RuntimeState(str, Enum):
    IDLE = "IDLE"                    # 空闲，无活动任务
    PATROL = "PATROL"                # 巡逻中
    NAV_ACTIVE = "NAV_ACTIVE"        # 导航中
    HUMAN_PAUSE = "HUMAN_PAUSE"      # 人为暂停（含招手打断）
    SAFETY_PAUSE = "SAFETY_PAUSE"    # 安全暂停
    COMPLETED = "COMPLETED"          # 任务完成
    ABORTED = "ABORTED"              # 任务异常终止
```

### 3.2 状态转换

```
IDLE ──submit_task──> NAV_ACTIVE / PATROL
                           │
         ┌─────────────────┼─────────────────┐
         │                 │                 │
    HUMAN_PAUSE      SAFETY_PAUSE      COMPLETED / ABORTED
         │                 │                 │
         └─────resume──────┴─────────────────┴──> IDLE
```

### 3.3 事件类型（✅ 已实现）

```python
class RuntimeEventType(str, Enum):
    HUMAN_PAUSE = "human_pause"          # 人为暂停
    HUMAN_RESUME = "human_resume"        # 人为恢复
    SAFETY_PAUSE = "safety_pause"        # 安全暂停
    SAFETY_RESUME = "safety_resume"      # 安全恢复
    USER_STOP = "user_stop"              # 用户停止
    WAVE_DETECTED = "wave_detected"      # 招手检测（✅ 新增）
```

---

## 4. 交互流程

### 4.1 导航任务流程（✅ 已实现）

```
1. 用户提交任务
   └─> runtime.submit_task(TaskRequest(task_type=NAVIGATE_ATOMIC, instruction="..."))

2. Runtime 创建导航会话
   └─> nav_executor.create_session(task)
   └─> nav_executor.start()
   └─> state_machine.transition(NAV_ACTIVE)

3. Runtime 主循环
   └─> tick():
       ├─> _check_interaction_events()  # 检查招手等交互事件
       ├─> _process_pending_events()    # 处理事件队列
       ├─> nav_executor.sync()          # 同步导航状态
       └─> _publish_snapshot()          # 发布快照

4. 任务完成
   └─> nav_executor.sync() 返回 TaskStatus.SUCCEEDED
   └─> state_machine.transition(COMPLETED)
```

### 4.2 招手打断流程（✅ 已实现）

```
1. 用户在相机前招手
   └─> InteractionDetector 检测到招手
   └─> 生成 RuntimeEvent(WAVE_DETECTED)

2. Runtime 处理招手事件
   └─> tick() -> _check_interaction_events()
   └─> submit_event(WAVE_DETECTED)
   └─> _handle_wave_detected():
       ├─> 暂停导航（HUMAN_PAUSE）
       ├─> 执行打招呼动作（阻塞）
       └─> 恢复导航（NAV_ACTIVE）

3. Telemetry 记录
   ├─> wave_detected
   ├─> greeting_started
   ├─> greeting_completed
   └─> human_resume
```

### 4.3 手动暂停/恢复流程（✅ 已实现）

```
1. 用户提交暂停事件
   └─> runtime.submit_event(RuntimeEvent(HUMAN_PAUSE, reason="manual"))

2. Runtime 处理暂停
   └─> _handle_event(HUMAN_PAUSE)
   └─> nav_executor.pause()
   └─> state_machine.transition(HUMAN_PAUSE)

3. 用户提交恢复事件
   └─> runtime.submit_event(RuntimeEvent(HUMAN_RESUME))

4. Runtime 处理恢复
   └─> _handle_event(HUMAN_RESUME)
   └─> nav_executor.resume()
   └─> state_machine.transition(NAV_ACTIVE)
```

---

## 5. 配置与部署

### 5.1 配置文件（`config/runtime.yaml`）

```yaml
# 网络配置
network_interface: eth10
server_ip: 127.0.0.1
img_port: "5555"
cmd_port: "5557"

# 相机配置
rgb_width: 640
rgb_height: 480
rgb_fps: 30
rgb_manual_exposure: false
rgb_exposure_us: 50
rgb_gain: 0

# LiDAR 配置
lidar_pitch_deg: -22.044507806343795
lidar_z_offset: 1.2384500516697403
lidar_inverted: true
enable_lidar: true

# 交互配置（✅ 新增）
enable_interaction: false              # 是否启用交互检测
interaction_detect_interval_s: 0.2    # 检测间隔（秒）
interaction_cooldown_s: 10.0          # 冷却时间（秒）

# 其他
aggregator_poll_hz: 5.0
log_dir: logs/runtime
```

### 5.2 依赖

**核心依赖**（必需）：
- Python 3.10+
- `numpy`
- `opencv-python`
- `pyyaml`

**导航依赖**（必需）：
- `rclpy` (ROS2)
- `unitree_sdk2py` (G1 SDK)

**交互依赖**（可选）：
- `mediapipe` (招手检测)
- `unitree_sdk2py.g1.arm` (手臂控制)

### 5.3 启动方式

#### 交互式 CLI（推荐用于测试）
```bash
cd /home/dev/workspace/vln/humanoid_runtime_v1
python3 app/run_atomic_nav.py
```

**支持的命令**：
- `start`: 开始导航
- `pause` / `resume`: 暂停/恢复
- `stop`: 停止任务
- `status`: 查看状态
- `instruction`: 更改导航指令
- `human_pause` / `human_resume`: 手动注入人为暂停/恢复事件
- `safety_pause` / `safety_resume`: 手动注入安全暂停/恢复事件
- `user_stop`: 手动注入用户停止事件

#### Smoke Test（用于验证）
```bash
python3 app/smoke_test_runtime.py
```

---

## 6. 可观测性

### 6.1 Runtime Snapshot

每次 `tick()` 都会发布一个 `RuntimeSnapshot`，包含：

```python
{
    "timestamp": 1778040812.334,
    "runtime_state": "NAV_ACTIVE",
    "active_task_id": "atomic-nav-001",
    "active_task_type": "navigate_atomic",
    "task_status": "running",
    "task_instruction": "go to the kitchen",
    "session_id": "nav-abc123",
    "nav_state": "RUNNING",
    "obstacle_state": {
        "blocked": false,
        "front_min_dist": 2.5
    },
    "last_event": "tick",
    "last_stop_reason": "none",
    "aggregate_state": {
        "nav_state": "RUNNING",
        "obstacle_state": {...},
        "extra": {
            "camera_initialized": true,
            "camera_has_frame": true,
            "camera_age_ms": 15.2,
            "avoidance": {
                "lidar_enabled": true,
                "avoid_reason": "CLEAR",
                "modified": false,
                "nominal_cmd": {"v": 0.3, "w": 0.0},
                "modified_cmd": {"v": 0.3, "w": 0.0},
                "filtered_cmd": {"v": 0.3, "w": 0.0}
            }
        }
    }
}
```

### 6.2 Telemetry 日志

所有事件记录到 `logs/runtime/events.jsonl`：
- `runtime_started` / `runtime_stopped`
- `task_submitted` / `task_stopped`
- `nav_started` / `nav_paused` / `nav_resumed`
- `human_pause` / `human_resume`
- `safety_pause` / `safety_resume`
- `wave_detected` / `greeting_started` / `greeting_completed`（✅ 新增）

快照记录到 `logs/runtime/snapshots.jsonl`。

---

## 7. 实现状态

### 7.1 已完成（✅）

#### Phase 0+1: 基础架构
- ✅ `SupervisorRuntime` 核心状态机
- ✅ `NavExecutor` 导航任务执行器
- ✅ `RuntimeStateAggregator` 状态聚合器
- ✅ `JsonlTelemetryLogger` 遥测日志
- ✅ `RuntimeSnapshotStore` 快照存储
- ✅ 共享相机资源生命周期管理
- ✅ 相机健康状态暴露到 snapshot

#### Phase 2: 中断与交互
- ✅ 事件驱动架构（`RuntimeEvent`, `RuntimeEventType`, `RuntimeEventQueue`）
- ✅ 5 种运行时事件（`HUMAN_PAUSE`, `HUMAN_RESUME`, `SAFETY_PAUSE`, `SAFETY_RESUME`, `USER_STOP`）
- ✅ 招手检测（`InteractionDetector` + `LightweightWaveDetector`）
- ✅ 打招呼执行（`InteractionExecutor` + `ArmGestureController`）
- ✅ 招手打断导航流程
- ✅ Telemetry 记录交互事件
- ✅ Smoke test 覆盖

#### 可观测性增强
- ✅ 障碍物状态可见（`obstacle_state`）
- ✅ LiDAR 避障状态可见（`avoidance` 包含 `modified`, `avoid_reason`, `nominal_cmd`, `modified_cmd`, `filtered_cmd`）
- ✅ 导航完成判定优化（`STOP_COUNT_THRESHOLD = 6`）
- ✅ CLI `status` 命令显示完整运行时状态

#### 参数一致性
- ✅ LiDAR 标定参数统一（`lidar_pitch_deg`, `lidar_z_offset`, `lidar_inverted`）
- ✅ `CMD_SMOOTH_ALPHA` 统一为 `0.65`

### 7.2 待实现（⏳）

#### Phase 2 剩余工作
- ⏳ 语音交互检测（`speech start`）
- ⏳ 新指令接收（`new user instruction`）
- ⏳ Resume policy 配置（当前固定为 auto-resume）
- ⏳ 任务优先级与抢占

#### Phase 3: 监控与恢复
- ⏳ Stale camera frames 检测与恢复
- ⏳ 无位移检测（stuck detection）
- ⏳ 重复转向检测（repeated turn loops）
- ⏳ 障碍物持续存在检测
- ⏳ 有界恢复策略（pause, rotate-in-place, local retry, stop-and-replan）

#### Phase 4: Patrol 管理
- ⏳ Patrol 任务适配（当前有 adapter 骨架，未接入 runtime）
- ⏳ Patrol segment generator
- ⏳ Patrol 可暂停/恢复/取消

#### Phase 5+: 高级功能
- ⏳ Memory adapter（landmark/object navigation）
- ⏳ Manipulation executor
- ⏳ Critic integration
- ⏳ Memory write-back

---

## 8. 扩展指南

### 8.1 添加新的交互类型

**示例：添加语音交互**

1. **扩展事件类型**：
   ```python
   # runtime/types.py
   class RuntimeEventType(str, Enum):
       ...
       SPEECH_DETECTED = "speech_detected"
   ```

2. **创建检测器**：
   ```python
   # runtime/speech_detector.py
   class SpeechDetector:
       def __init__(self, audio_resource):
           self._audio_resource = audio_resource
           # 初始化语音识别模块
       
       def start(self): ...
       def stop(self): ...
       def get_latest_event(self): ...
   ```

3. **集成到 SupervisorRuntime**：
   ```python
   # runtime/supervisor.py
   def __init__(self, ..., speech_detector=None):
       self._speech_detector = speech_detector
   
   def _check_interaction_events(self):
       if self._interaction_detector:
           event = self._interaction_detector.get_latest_event()
           if event: self.submit_event(event)
       
       if self._speech_detector:
           event = self._speech_detector.get_latest_event()
           if event: self.submit_event(event)
   
   def _handle_event(self, event):
       ...
       if event.event_type == RuntimeEventType.SPEECH_DETECTED:
           self._handle_speech_detected(event)
   ```

### 8.2 添加新的任务类型

**示例：添加操作任务**

1. **扩展任务类型**：
   ```python
   # runtime/types.py
   class TaskType(str, Enum):
       ...
       MANIPULATION = "manipulation"
   ```

2. **创建执行器**：
   ```python
   # runtime/manip_executor.py
   class ManipExecutor:
       def create_session(self, task): ...
       def start(self): ...
       def stop(self): ...
       def sync(self): ...
   ```

3. **集成到 SupervisorRuntime**：
   ```python
   # runtime/supervisor.py
   def submit_task(self, task):
       ...
       if task.task_type == TaskType.MANIPULATION:
           session = self._manip_executor.create_session(task)
           self._manip_executor.start()
           self._state_machine.force_transition(RuntimeState.MANIP_ACTIVE)
   ```

---

## 9. 故障排查

### 9.1 常见问题

**Q: 招手检测不工作？**
- 检查 `config/runtime.yaml` 中 `enable_interaction: true`
- 确认 `mediapipe` 已安装：`pip install mediapipe`
- 检查相机是否正常初始化：`status` 命令查看 `camera_init=True`

**Q: 打招呼动作不执行？**
- 确认 `unitree_sdk2py.g1.arm` 已安装
- 检查手臂服务是否启动：查看日志中的 `[ArmGesture] Service 'g1_arm_example' started`
- 检查 telemetry 日志中是否有 `greeting_started` 和 `greeting_completed` 事件

**Q: 导航自动完成？**
- 检查 `STOP_COUNT_THRESHOLD`（当前为 6）
- 查看 telemetry 日志中的 `nav_completed` 事件
- 确认服务器是否连续返回 STOP 动作

**Q: LiDAR 避障不工作？**
- 检查 `config/runtime.yaml` 中 `enable_lidar: true`
- 确认 LiDAR 参数正确（`lidar_pitch_deg`, `lidar_z_offset`, `lidar_inverted`）
- 查看 `status` 命令中的 `avoid_modified` 和 `avoid_reason`

### 9.2 调试技巧

1. **查看实时状态**：
   ```bash
   # 在 CLI 中运行
   > status
   ```

2. **查看 telemetry 日志**：
   ```bash
   tail -f logs/runtime/events.jsonl | jq .
   ```

3. **运行 smoke test**：
   ```bash
   python3 app/smoke_test_runtime.py
   ```

4. **启用详细日志**：
   - 在代码中添加 `print()` 语句
   - 或使用 Python logging 模块

---

## 10. 参考资料

### 10.1 关键文件

- **架构设计**：`HUMANOID_RUNTIME_ROADMAP.md`
- **核心 runtime**：`runtime/supervisor.py`
- **导航执行器**：`runtime/nav_executor.py`
- **交互检测**：`runtime/interaction_detector.py`
- **交互执行**：`runtime/interaction_executor.py`
- **类型定义**：`runtime/types.py`
- **配置文件**：`config/runtime.yaml`
- **CLI 入口**：`app/run_atomic_nav.py`
- **测试**：`app/smoke_test_runtime.py`

### 10.2 外部依赖

- **MediaPipe Hands**: https://google.github.io/mediapipe/solutions/hands.html
- **Unitree SDK**: https://github.com/unitreerobotics/unitree_sdk2_python
- **ROS2 Humble**: https://docs.ros.org/en/humble/

---

## 11. 更新日志

### v0.2 (2026-05-06)
- ✅ 新增招手检测和打招呼响应
- ✅ 新增 `InteractionDetector` 和 `InteractionExecutor` 模块
- ✅ 新增 `WAVE_DETECTED` 事件类型
- ✅ 更新 smoke test 覆盖交互流程
- ✅ 更新配置文件增加 `enable_interaction` 选项

### v0.1 (2026-04-29)
- ✅ 完成 Phase 0+1 基础架构
- ✅ 完成 Phase 2 导航中断事件层
- ✅ 共享相机资源生命周期管理
- ✅ 障碍物和避障状态可观测性
- ✅ 参数一致性统一

---

**文档维护者**: Humanoid Runtime Team  
**最后更新**: 2026-05-06
