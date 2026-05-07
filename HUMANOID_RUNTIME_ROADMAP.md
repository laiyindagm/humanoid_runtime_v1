# Humanoid Runtime Roadmap

## 目标

当前 `/home/dev/workspace/vln` 项目应当基于现有 G1 导航 / planner 基线，**逐步演进**为一个单人形机器人 Supervisor Runtime，而不是一开始就做一次性全面重写。

## 为什么采用分阶段路线

现有代码已经包含可复用的导航、patrol、LiDAR 安全和简单状态机能力，但还缺少：
- 统一的任务生命周期管理
- 可监督的 VLN 执行机制
- 恢复策略
- 交互与打断编排

采用分阶段路线的目的，是：
- 降低回归风险
- 让每一轮实验结果可解释
- 先复用已有能力，再逐步引入新的 runtime 控制层

## 实施原则

- 尽量复用现有模块，不直接重写整个系统。
- 优先引入新的 runtime 层，而不是直接修改 legacy 逻辑。
- 每一阶段都要有明确 deliverables 和 exit criteria。
- 在进入下一阶段前，要先完成低风险验证。

## 分阶段路线图

### Phase 0 — Baseline freeze and observability shell

**目标**：在不改变现有行为的前提下，让当前导航 / patrol 行为变得可观测、可测量。

**优先复用模块**：
- `high_level_planner/navigation_controller.py`
- `high_level_planner/state_machine.py`
- `high_level_planner/planner.py`
- `vlm_patrol/patrol_loop.py`
- `g1_internnav_client_v3_lidar.py`

**导航避障基线**：
- 导航避障逻辑采用 `g1_internnav_client_v3_lidar.py` 的方案。
- 具体采用 ROS2 LiDAR + `modify_cmd` 的速度层避障思路。
- 不以其他版本客户端作为当前 runtime 的避障基线。

**工作内容**：
- 在变更行为之前，先加入只读 runtime snapshot 与 telemetry 导出。
- 建立对当前行为的基本观测壳层。

**Deliverables**：
- nav runtime snapshot API
- segment logs
- failure counters
- experiment checklist

**Exit criterion**：
能够稳定复现并标注主要失败类型：
- stall
- repeated turning
- stale frames
- obstacle deadlock
- server timeout

---

### Phase 1 — Minimal Supervisor Runtime wrapping existing navigation

**目标**：引入最小可用的 Supervisor Runtime，由它统一管理 active task / session 状态。

**初始模块建议**：
- `types.py`
- `state_machine.py`
- `state_aggregator.py`
- `nav_executor.py`
- `supervisor.py`

**工作内容**：
- 新增 runtime layer，而不是直接重写 legacy code。
- `nav_executor` 包装 `NavigationController`。
- runtime 负责共享相机资源生命周期（单实例、启动预热、持续读帧），而不是由单个任务私有持有或随 task start/stop 反复创建销毁。
- 对外暴露面向 session 的生命周期方法：
  - start
  - pause
  - resume
  - stop

**Deliverables**：
- `Patrol` 任务支持
- `NavigateAtomic` 任务支持
- unified runtime state
- active session metadata
- shared camera resource ownership
- camera health surfaced in runtime snapshot

**Exit criterion**：
导航能够通过 Supervisor 完成：
- start
- pause
- resume
- stop
- status report

而不是依赖零散的 ad hoc loops。

---

### Phase 2 — Interrupts and safe task preemption

**目标**：把人的打断建模为 runtime 事件，而不是写死在导航客户端中的特殊逻辑。

**工作内容**：
- ✅ 增加 human event model（`RuntimeEventType`）
- ✅ 增加 event queue（`RuntimeEventQueue`）
- ✅ 实现 wave detection + greeting response（`InteractionDetector`, `InteractionExecutor`）

**第一批一等事件**：
- ✅ wave（已实现）
- ⏳ speech start（待实现）
- ⏳ new user instruction（待实现）
- ✅ safety stop（已实现为 `SAFETY_PAUSE`）

**需要实现的策略**：
- ✅ pause patrol / navigation
- ✅ 执行 greeting（通过 `WAVE_DETECTED` 事件触发）
- ⏳ 结束后决定 resume 还是 replace 当前任务（当前默认 resume）

**Deliverables**：
- ✅ event queue
- ✅ pause reasons
- ⏳ resume policy（当前固定为 auto-resume）
- ✅ greeting path

**当前实现状态**：
- ✅ 招手检测和打招呼响应已接入 runtime
- ✅ 作为"中断响应动作"而非独立任务实现
- ✅ 复用现有 `HUMAN_PAUSE` / `HUMAN_RESUME` 机制
- ✅ Telemetry 记录 `wave_detected` 和 `greeting_completed` 事件
- ✅ Smoke test 覆盖 wave detection 流程

**Exit criterion**：
patrol 或 atomic navigation 可以被安全打断，并在之后：
- ✅ 恢复执行（已验证）
- ⏳ 被更高优先级任务替换（待实现）

---

### Current implementation archive — shared camera ownership before Phase 3

**归档定位**：这项改动的**架构归属属于 Phase 1 基础设施补强**，但**实施时机放在当前 Phase 2 checkpoint 之后、Phase 3 之前**。

**原因**：
- 相机管道是单实例、需要预热、且会被 navigation / patrol / interaction / 后续 critic 与 manipulation 共享。
- 因此它不应继续挂在某个 task 的生命周期上，而应由 runtime 统一持有与保活。
- 这一步解决的是“资源归属与生命周期管理”，不是“异常检测与恢复策略”。

**与 Phase 3 的边界**：
- Phase 1 / 当前归档：负责 shared camera pipeline ownership、warmup、持续读帧、基础健康状态暴露。
- Phase 3：继续负责 stale camera frames 的监控、分类与有界恢复。

---

### Phase 3 — Navigation monitoring and bounded recovery

**目标**：把 VLN 从“fire-and-forget 执行”变成“可监督执行”。

**工作内容**：
- 增加 `nav_monitor.py`
- 增加小型 recovery policy module

**检测项**：
- active session 下无位移
- repeated turn loops
- stale camera frames
- stale server responses
- obstacle 持续存在且无净进展

**恢复原语必须保持有界**：
- pause
- rotate-in-place
- local retry
- stop-and-replan-segment

**Deliverables**：
- anomaly detectors
- recovery budget
- stop reasons
- recovery outcome logs

**Exit criterion**：
系统能够：
- 识别并分类常见 runtime failure
- 对其中一部分 failure 自动恢复，而无需人工介入

---

### Phase 4 — Patrol manager as a recoverable task producer

**目标**：将 patrol 从“自持有的阻塞主循环”改造成“由 Supervisor 控制的可恢复任务生产器”。

**工作内容**：
- 将 patrol 从 top-level blocking loop 改为 segment generator
- 复用 `vlm_patrol/patrol_loop.py` 中的 decision / render / execute 结构
- 但由 Supervisor 拥有循环与抢占控制权

**Deliverables**：
- patrol segment planning API
- patrol task state
- patrol result logging

**Exit criterion**：
patrol 可以：
- pause
- resume
- cancel
- 被更高优先级任务打断并切换出去

---

### Phase 5 — Memory adapter and landmark/object navigation (L2/L3/L4)

**目标**：把系统从 atomic instruction following 扩展到基于地点 / 物体 / 语义的导航。

**工作内容**：
- 引入 `memory_adapter.py`
- 对接 SpatialMemory 风格服务的 place / object / semantic 查询
- 先做 read/query integration
- write-back 延后，等导航 handoff 稳定后再做

**原则**：
- memory hit 应作为 `target_hint` 或区域收缩线索
- 不能当作绝对 ground truth

**Deliverables**：
- 标准化 memory result 结构：
  - `target_pose`
  - `confidence`
  - `evidence`
- place / object navigation task types
- confidence thresholds

**Exit criterion**：
能够运行 landmark-directed navigation，并具备明确的：
- hit / miss handling
- fallback behavior

---

### Phase 6 — Near-target verification and manipulation session executor

**目标**：让操作任务像导航一样，也具备可恢复性。

**工作内容**：
- 增加 `manip_executor.py`
- 增加 near-target verification state

**原则**：
- 不要一上来运行长时间黑盒 manipulation episode
- 要拆成短 action chunk
- 每个 chunk 之间重新观察

**Deliverables**：
- verify-adjust-act-observe loop
- short action budget
- simple success / failure policy

**Exit criterion**：
机器人到达目标区域后，可以完成一个短操作任务，并至少具备一条 retry 路径。

---

### Phase 7 — Critic integration and memory write-back

**目标**：提升任务完成判断质量，并把 patrol / task 执行结果沉淀为可复用记忆。

**工作内容**：
- 增加 `critic_adapter.py`
- 在观察结果或任务成功后，推进 semantic / object / place write-back
- 对难以靠手写规则判断完成度的场景，引入 critic 做 progress / completion judgment

**Deliverables**：
- critic-based completion checks
- memory ingestion triggers
- evidence capture

**Exit criterion**：
patrol 和 task run 能够：
- 产出可复用 memory
- 使用基于图像的完成度监督

---

### Phase 8 — Stabilization and contract cleanup

**目标**：统一接口与契约，降低后续迭代成本。

**工作内容**：
- 统一 task / result schemas
- 统一 telemetry fields
- 统一 stop reasons
- 统一 recovery reason enums
- 清理 legacy planner / patrol entrypoints 与新 Supervisor path 间的重复逻辑

**Deliverables**：
- clean interfaces
- migration notes
- verification scripts
- reduced duplication

**Exit criterion**：
Supervisor path 成为后续新能力实验的默认路径。

## 每轮实验必须记录的四件事

在进入下一阶段之前，每轮实验都必须记录：

1. 改了什么
2. 哪些行为改善了，哪些退化了
3. 哪些原有假设被证伪了
4. 哪些内容应该延后到后续阶段
