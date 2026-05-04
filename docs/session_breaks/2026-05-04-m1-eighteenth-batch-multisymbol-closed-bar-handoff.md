# M1 Eighteenth-Batch Multisymbol Closed-Bar Handoff

Activity Actor: Main Session Codex Lead

Timestamp: 2026-05-04T21:23:39+08:00 / 2026-05-04 21:23:39 CST

Current main after integration: `69eb085` (`Add multi-symbol closed-bar governance`)

## Scope

本阶段完成第十八批 M1 多品种 closed-bar / pseudo-live governance 收口。主 session
只承担总架构、Multica 调度、review、merge、质量门禁、状态流转和归档；具体实现与
验收产物仍由各 Multica agent 在各自 issue 内完成。

## Multica Status

| Issue | Owner | Status | Evidence |
| --- | --- | --- | --- |
| `INN-97` | `ict-architecture-lead` | `done` | 第十八批路线、职责边界、依赖、验收/no-go 已写入 work orders。 |
| `INN-98` | `ict-qa-replay` | `done` | 第十七批真实 setup evidence runbook / acceptance 收口完成。 |
| `INN-99` | `ict-qa-replay` | `done` | ES/YM 原始 M1 数据只读 profile；repo 仅保留最小 sanitized smoke slices。 |
| `INN-100` | `ict-market-structure` | `done` | 多品种 closed-bar detector/snapshot 兼容审查完成；新增 fail-closed continuity config；提交 `CCR-0004`。 |
| `INN-101` | `ict-trading-flow` | `done` | 新增 pseudo-live closed-bar runner contract 与 no-lookahead focused tests。 |

所有 agent 均已在任务开始前确认真实当前时间；未发现跨职责越权实现。

## Integrated Capability

当前主线新增能力：

1. NQ explicit setup evidence datasets 仍可从 `local_historical -> detector snapshot ->
   structured plan -> setup confirmed -> candidate/risk/order/execution/position/review` 跑通。
2. ES/YM 真实历史 M1 文件已完成只读 profile，并新增 explicit opt-in smoke datasets：
   - `m1-user-es-06-26-1m-realdata-smoke-slice`
   - `m1-user-ym-06-26-1m-realdata-smoke-slice`
3. ES/YM smoke datasets 已可进入 `data/snapshot/plan`，并诚实停在
   `[setup] MarketStateSnapshot.structure_map.current_direction is not directional`。
4. `M1BarDrivenRunner` 新增 `M1ClosedBarInput` 与 `run_pseudo_live()`，锁住 closed bar、
   sequence、watermark、as_of、duplicate handling 和 no-lookahead 行为。
5. `M1DetectorStackConfig.require_contiguous_timestamps` 默认仍为 `True`；只有已被
   data/session-calendar boundary 接受的 closed-bar stream 才能显式设为 `False`。

## Main Verification

Main Session Codex Lead 在合并全部 agent 产物后复跑：

```text
.venv/bin/python -m pre_commit run --files <changed-python-files>
ruff passed
ruff-format passed
mypy passed
trim trailing whitespace passed
fix end of files passed
check added large files passed
detect private key passed

PYTHONPATH=src:. python -m pytest tests/unit/replay/test_bar_driven_runner.py tests/unit/replay/test_entry_setup_smoke.py tests/acceptance/test_m1_entry_setup_smoke_gate.py -q
46 passed, 1 existing asyncio_mode warning

PYTHONPATH=src:. python -m pytest tests/unit/market_structure/test_detector_stack.py tests/unit/market_state/test_detector_backed_hydration.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py -q
20 passed, 1 existing asyncio_mode warning

PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_real_historical_setup_validation_gate.py tests/unit/data_pipeline/test_local_historical_source.py -q
28 passed, 1 existing asyncio_mode warning
```

ES/YM CLI smoke：

```text
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-es-06-26-1m-realdata-smoke-slice --snapshot-source detector --plan-source structured --compact
exit 1 as expected; data/snapshot/plan pass; failure_stage=setup

PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-ym-06-26-1m-realdata-smoke-slice --snapshot-source detector --plan-source structured --compact
exit 1 as expected; data/snapshot/plan pass; failure_stage=setup
```

## Feishu Push

Bridge daemon status before push:

```text
Bridge process is running
Bridge status: running
channels: feishu
```

Progress push sent by `scripts/notify_feishu.py`:

```text
message_id=om_x100b50bd901f1f8cb2dabbe1b85f2af
```

## Boundaries

This stage does not provide realtime feed, tick feed, Databento implementation, broker adapter,
TradingView paper broker, Tradovate, live trading, credentials, account permissions or real order
submission.

Tick data is not an M1 blocker for the current target. It should remain a separate intrabar momentum /
orderflow enhancement track after closed-bar pipeline contracts are stable.

## Next Recommended Batch

第十九批建议按以下顺序拆解：

1. `LEAD`: instrument registry + session calendar contract ownership and acceptance gate。
2. `DATA`: closed-bar source adapter interface，定义 replay / pseudo-live / future realtime 的统一输入 envelope。
3. `FLOW`: pseudo-live harness 对 NQ setup evidence slices 逐 bar 持续运行，输出 replay equivalence / no-lookahead evidence。
4. `STRUCTURE`: only if needed，基于 registry/session calendar 消费已验证 gap policy，不读取 raw CSV 或 live source。
5. `QA`: runbook / acceptance gate 收口，明确 MVP 仍是 closed-bar local/pseudo-live，不是 production live。
6. `RESEARCH`: Databento 生产数据源、云上容器化部署、credential/runtime/network boundary 继续作为旁支调研。

Resume from `main@69eb085` plus this archive commit. Keep role boundaries unchanged: main session
coordinates, reviews and decides; agents implement only their scoped issues.
