# M1 Pre-Asyncio Warning Fix Handoff

Activity Actor: Main Session Codex

Time confirmed: 2026-05-05T09:10:34+08:00 / 2026-05-05 09:10:34 CST

Current main baseline: `9f218e0` (`Close twentieth-batch setup evidence QA`)

## Scope

本 session break 记录第二十批闭环后的恢复点，并在修复 pytest `asyncio_mode`
warning 前冻结上下文。后续修复应只处理 test configuration / dependency hygiene，不改变 M1
production semantics。

Main Session Codex 继续作为总架构 / 调度者：负责上下文同步、任务拆解、审查、集成和风险边界；具体
实现仍应交给对应 Multica Agent，除非是主会话必须完成的轻量治理 / 配置修复。

## Current State

- `main@9f218e0` 已包含第二十批 `INN-108` through `INN-113`。
- 工作区 clean。
- 第二十批已证明 NQ / ES / YM explicit setup evidence datasets 可通过 offline closed-bar
  replay 到 `TradeReview`，并覆盖 `batch` / `pseudo_live`。
- old default NQ、ES smoke、YM smoke 仍 fail closed 于
  `[setup] MarketStateSnapshot.structure_map.current_direction is not directional`。
- `CCR-0004` 仍为 `Proposed`；未接受 registry / session calendar / rollover / point-value
  production contract。
- 当前本批无 `in_progress` issue。
- Multica 中仍有一个旧 stale `in_review`：`0051dc6c`
  (`[M1][LEAD] 第十三批真实历史K线 setup validation 规划与反幻觉守卫`)；不要混入后续批次。

## Known Warning To Fix Next

现有 focused regression 都通过，但本地测试输出有既有 warning：

```text
PytestConfigWarning: Unknown config option: asyncio_mode
```

当前 `pyproject.toml` 包含：

```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
```

同时 `pyproject.toml` 的 dev optional dependencies 包含 `pytest-asyncio>=0.23`，而本地当前 pytest
运行输出只加载了 `anyio` / `mock` 插件，说明运行环境没有安装 `pytest-asyncio`，导致该配置项
未被识别。仓库里确实存在 `@pytest.mark.asyncio` unit tests，因此不能简单删除 async support。

## Next Immediate Steps

1. 修复 `asyncio_mode` warning，优先保持 async tests 可运行。
2. 本地运行最小 async-focused tests 与 M1 focused regression，确认 warning 消失且测试通过。
3. 提交修复并更新主线。
4. 基于第二十批 closure 拆解下一阶段任务；若涉及 `CCR-0004` / registry / session calendar，
   应先由 Lead 做 contract / governance 路线，不由 Flow / Data / Structure 自行实现。

## Boundaries

- 不为消除 warning 删除仍被 async tests 依赖的 capability。
- 不接 realtime feed、Databento、broker、credentials、account permission、trading permission 或真实订单。
- 不把 offline closed-bar review reachability 写成 live / production readiness。
- 不修改 detector、setup evaluator、TradingPlan provider、risk、order、position 或 review production
  semantics。
