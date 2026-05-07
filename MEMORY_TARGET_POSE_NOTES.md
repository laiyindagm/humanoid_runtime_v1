# Memory / Target Pose Notes

日期：2026-04-29
状态：讨论记录，尚未定稿

## 背景

当前路线图在 Phase 5 提到 `memory_adapter.py`，并设想 memory 结果至少向 runtime 提供：

- `target_pose`
- `confidence`
- `evidence`

但这里的 `target_pose` 还不能直接按当前理解落地为长期保存的机器人位姿，因为存在两个关键约束：

1. 机器人运行过程中里程计会漂移。
2. 每次机器人重启后，里程计都会以当前自身位置重置为 `0`。

因此，这一块的实现目前**尚未确定**，需要在后续推进到 Phase 5 前，结合更多实验与文献再定。

## 当前倾向的方向

### 1. 不把长期记忆绑定到 `odom`

长期 memory 不应直接存储 `odom` 坐标系下的 pose。

原因：
- `odom` 只适合短时局部连续控制。
- 漂移会累计。
- 重启后归零，无法跨会话复用。

### 2. 长期记忆更适合存稳定参考

如果后续系统具备可靠的全局定位 / 持久地图能力，长期记忆更适合保存：

- `global_pose`（如 `map` / `world` 系）
- `map_id`
- `region_hint`
- `confidence`
- `evidence`
- `last_verified_at`
- `pose_uncertainty`

也就是：长期保存“稳定世界中的位置或区域提示”，而不是“本次启动里的局部 odom 位置”。

### 3. 运行时再生成临时执行位姿

当前会话中真正交给导航器使用的 pose，更适合作为临时派生结果，例如：

- `execution_target_pose`
- 来源于 memory 中的稳定锚点
- 结合当前定位结果投影到本次会话可用的局部坐标

这个临时 pose 不应直接回写成长期 memory 主字段。

### 4. 当全局定位不可靠时需要降级

如果重启后无法完成重定位，或者定位置信度不足，则不应强行相信精确 pose。

更合理的降级方式可能是：

- 只使用 `region_hint`
- 只使用 landmark / semantic hint
- 进入搜索式导航，而不是点对点精确导航

## 当前认为需要区分的几层信息

### A. 长期记忆层
面向跨任务、跨重启复用，关注：
- 地点 / 物体 / 语义关系
- 稳定参考系下的位置或区域
- 时间戳、置信度、证据

### B. 运行时层
面向本次任务执行，关注：
- 当前定位状态
- 当前会话中可执行的目标 pose
- 当前是否只适合区域搜索

### C. 证据层
面向可追溯性，关注：
- 这条 memory 来自哪次 patrol / task / observation
- 对应何种图像、检测、日志或人工确认

## 当前仍未定的问题

1. 项目后续是否会具备足够稳定的 `map/world` 级重定位能力？
2. 若缺少稳定全局地图，长期 memory 是否应优先改成拓扑 / landmark / 语义关系，而不是 metric pose？
3. `target_pose` 最终是否应该拆分为：
   - `global_pose`
   - `region_hint`
   - `execution_target_pose`
4. object memory 对于可移动物体，是否应默认存“上次见到的位置 + 区域偏好”，而不是直接存长期精确点位？
5. write-back 的触发条件，是否必须绑定 critic / completion verification 之后再做？

## 暂定结论

在这部分正式实现前，当前只保留以下设计倾向：

- 长期 memory 不直接绑定 `odom`
- 要显式考虑漂移与重启归零
- 更偏向“稳定参考 + 区域提示 + 证据”的结构
- 运行时执行 pose 应视为派生值，而不是长期真值

## 后续再讨论时建议优先核对

- 项目可用的定位 / 重定位能力
- 现有导航栈实际消费的坐标系与接口
- 是否已经有可复用的 place graph / semantic anchor / landmark 检索能力
- 相关文献中对长期 spatial memory 与 session-local execution pose 的分层做法
