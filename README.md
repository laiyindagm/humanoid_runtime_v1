# humanoid_runtime_v1

Isolated Phase 0 + Phase 1 supervisor runtime scaffold for the G1 humanoid project.

## Rules
- Do not edit the original `/home/dev/workspace/vln` baseline for this runtime effort.
- Reuse happens through `legacy_copy/`.
- All new runtime code lives under this project folder.

## Layout
- `legacy_copy/high_level_planner/`: copied navigation baseline
- `legacy_copy/vlm_patrol/`: copied patrol baseline
- `legacy_copy/g1_nav/`: copied low-level client references
- `runtime/`: new supervisor runtime shell
- `adapters/`: bridges from runtime to copied baseline modules
- `app/`: runnable entrypoints for small experiments
- `config/`: runtime and patrol configs
- `logs/`: jsonl telemetry outputs

## Phase 0 implemented here
- runtime snapshot store
- jsonl telemetry logger
- polling state aggregator for nav state and obstacle state
- isolated copied baseline modules

## Phase 1 implemented here
- supervisor state machine
- task/runtime types
- navigation session executor around copied `NavigationController`
- patrol session manager around copied `PatrolLoop.run_one_segment()`
- supervisor runtime for submit/pause/resume/stop/tick

## Entry points
- `python app/run_atomic_nav.py`
- `python app/run_patrol_segment.py`
- `python app/smoke_test_runtime.py`

`run_atomic_nav.py` expects the copied legacy navigation dependencies and hardware stack to be available.

`run_patrol_segment.py` now wires the isolated patrol runtime to:
- `adapters/g1_robot_adapter.py`
- `adapters/internnav_adapter.py`

Those adapters are grounded in the existing G1 odom/motion/camera wrappers and the existing `zmq_internnav_server.py` agent construction path. They still assume the real model/runtime dependencies are present.

`smoke_test_runtime.py` is hardware-free and only validates supervisor init, snapshot publication, telemetry logging, and short navigation task submission.
