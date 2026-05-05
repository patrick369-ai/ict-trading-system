# Multica Workspace Registry

Date: 2026-05-03

## 1. Workspace

Multica workspace:

- Name: `InnerCircleTrader`
- Workspace ID: `2664b714-7d27-40d3-8997-6461279ece3d`

## 2. Project

M1 project:

- Title: `ICT M1 垂直切片`
- Project ID: `0c135ed8-8d2c-459e-a572-a1a4d95344f5`
- Status: `active`

Project purpose:

```text
围绕 Unicorn setup 打通 Market Data -> Market Structure -> Market State -> Narrative/Plan -> Setup -> Entry -> Risk -> Order -> Position -> Review 的最小闭环。
```

## 3. Runtime

当前可用的 M1 执行 runtime：

- Runtime: `Claude (DESKTOP-RPUJLRL)`
- Runtime ID: `b162d63e-d274-4448-8564-0088361eea4a`
- Provider: `claude`
- Mode: `local`
- Status: `online`

历史 runtime（已停用，保留 ID 以便回溯）：

- Runtime: `Codex (DESKTOP-RPUJLRL)`
- Runtime ID: `ec63e8a3-4855-4115-9d72-2ec636f5ddae`
- Provider: `codex`
- Mode: `local`
- Status: `online`（daemon 仍在跑，但 Codex 订阅过期，不再分配新任务）

说明：

- 旧 Agent `Orion` 已归档，不再复用。
- 5 个 M1 Agent（`ict-architecture-lead` / `ict-market-structure` / `ict-trading-flow` / `ict-qa-replay` / `ict-planning`）全部绑定到 `claude` runtime。
- 每个 Agent 的 `max_concurrent_tasks` 设置为 `1`。

## 3.1 Runtime Swap Log

| 时间 | 操作 | 由 | 备注 |
| --- | --- | --- | --- |
| 2026-05-05 17:13 CST / `2026-05-05T09:13:39Z` | 5 个 M1 Agent 的 `runtime_id` 从 `ec63e8a3-4855-4115-9d72-2ec636f5ddae` (Codex) 切到 `b162d63e-d274-4448-8564-0088361eea4a` (Claude) | `Main Session Claude`（接替 `Main Session Codex`，`Approved By: User`） | Codex 订阅过期；Claude runtime 已 online，token 用量 0，做接力。Agent 实例 ID、`instructions`、`description`、`max_concurrent_tasks` 均未改动；备份在 `/tmp/multica_agent_backup_20260505/<agent-id>.json`。本次只切 runtime 绑定，未跑 smoke 任务，第一个执行任务前需先做 read-only 验证。|

## 4. Agents

| Agent | ID | Scope |
| --- | --- | --- |
| `ict-architecture-lead` | `f725f2ba-9c4d-4ba6-bf84-bf156fcc32b5` | 架构治理、领域边界、contract、work order、ADR、CCR、issue 收口记录 |
| `ict-market-structure` | `b4672bd7-20ca-4251-a7ed-b4b60b1dc994` | detector layer、结构事件、PDA/liquidity/MSS/BOS/displacement、snapshot 输入 |
| `ict-trading-flow` | `6a4997d6-d199-4e83-8224-03400c09467d` | setup、entry、trade candidate、risk、order、position 最小闭环 |
| `ict-qa-replay` | `ce66be18-6280-4ff3-bce5-522892381f8e` | fixture、replay 验收、回归测试、失败定位 |

## 5. M1 Issues

| Identifier | Issue ID | Title | Intended Owner |
| --- | --- | --- | --- |
| `INN-16` | `52a0ac75-8768-4083-8ef5-d854ff15fd49` | `[M1][LEAD] 架构 Lead 工作台账与决策同步` | Architecture Lead / `ict-architecture-lead` |
| `INN-15` | `7a21fc17-8472-4130-ad7b-ecb6bbc9663a` | `[M1][CONTRACT] 定义 MarketStructureEvent 与 MarketStateSnapshot` | Architecture Lead + `ict-market-structure` |
| `INN-11` | `76c02658-af76-47bc-a747-368034121b40` | `[M1][STRUCTURE] 用 market_structure 替代 pda_engine 语义` | `ict-market-structure` |
| `INN-14` | `a0b3e618-1964-4777-8a00-acd6e4b7db3b` | `[M1][FLOW] 打通 Unicorn 从 SetupDecision 到 OrderIntent 的交易链路` | `ict-trading-flow` |
| `INN-13` | `0043a5b3-a9a2-426a-bcbb-c1b43695bc60` | `[M1][REPLAY] 创建 Unicorn replay 验收场景` | `ict-qa-replay` |
| `INN-12` | `9acde7ae-3fe9-45dc-9f80-9ab16731a0b0` | `[M1][CCR] 管理 Contract Change Request 队列` | Architecture Lead |
| `INN-17` | `849e30a6-edb1-4d91-833c-a09d4ebc703b` | `[M1][LIFECYCLE] 打通 PositionState 与 TradeReview 最小生命周期` | `ict-trading-flow` |
| `INN-18` | `9a8d9dff-5621-4afe-99c9-c96fb281409c` | `[M1][REPLAY] 增加 PositionState/TradeReview lifecycle replay gate` | `ict-qa-replay` |
| `INN-19` | `c264a03f-aa3c-45f8-9f47-c7d95d2c79d9` | `[M1][CLEANUP] 收口 planning/entry 依赖与 legacy Setup 命名边界` | `ict-trading-flow` |
| `INN-20` | `fa081673-26c5-4d12-85ca-41b49479c816` | `[M1][LEAD] 收口第二批并规划第三批 work orders` | Architecture Lead / `ict-architecture-lead` |
| `INN-21` | `cf501af4-db8d-4637-86e1-9540c99650bc` | `[M1][PLAN] 固化 HTF profile/narrative 到 TradingPlan 输入边界` | Architecture Lead + `ict-trading-flow` |
| `INN-22` | `b41b6e27-01f7-4380-b891-d6b43c051399` | `[M1][OTE] 打通 OTE 第二候选 setup 最小链路` | `ict-trading-flow` |
| `INN-23` | `707fed73-5b71-4da1-8aa2-f347ac3313b1` | `[M1][REPLAY] 增加 OTE replay gate 与 M1 运行手册` | `ict-qa-replay` |
| `INN-24` | `f97d3b39-8bb8-4a62-b2a3-9725d134e5c2` | `[M1][LEAD] 收口第三批并规划第四批 work orders` | Architecture Lead / `ict-architecture-lead` |
| `INN-25` | `1c6e9845-1ac3-4563-9356-981dd5004e9e` | `[M1][DATA] 建立 deterministic replay data source 与 fixture hydration` | `ict-qa-replay` + `ict-market-structure` review |
| `INN-26` | `c11836ae-209d-4b30-bd06-037d83c299b0` | `[M1][CCR] 裁决 ExecutionReport / paper-sim fill contract` | Architecture Lead / `ict-architecture-lead` |
| `INN-27` | `d4e35cb4-e4b9-45e1-87ab-ce049b7d3e53` | `[M1][EXECUTION] 打通 OrderIntent 到 paper-sim ExecutionReport/PositionState` | `ict-trading-flow` |
| `INN-28` | `b8156c84-8c5b-4d25-b371-5c35288b26f6` | `[M1][OBS] 增加 replay observability 与第四批 runbook gate` | `ict-qa-replay` |
| `INN-29` | `5fdd3fdf-8b38-4136-8940-c96dc508348e` | `[M1][LEAD] 收口第四批并规划第五批 work orders` | Architecture Lead / `ict-architecture-lead` |
| `INN-30` | `d540c537-3654-4c49-a039-dcd028d177f9` | `[M1][NARRATIVE] 固化结构化 profile/narrative 到 TradingPlan 生成 gate` | `ict-trading-flow` |
| `INN-31` | `32a6c417-3e98-4ad3-8a3c-f53b0b8529ac` | `[M1][DATA] 定义本地 historical market data ingestion 边界` | `ict-qa-replay` + `ict-market-structure` review |
| `INN-32` | `ab1f01f8-9126-45b0-97b6-eb92b9b79e46` | `[M1][CCR] 裁决 broker adapter 到 ExecutionReport projection 边界` | Architecture Lead / `ict-architecture-lead` |
| `INN-33` | `ec38d98c-a793-4723-b2eb-b59b047a0621` | `[M1][QA] 建立第五批 replay regression matrix 与 readiness runbook` | `ict-qa-replay` |
| `INN-34` | `6b9e123f-b43b-432e-b0b8-279e0a44813b` | `[M1][LEAD] 收口第五批并规划第六批 work orders` | Architecture Lead / `ict-architecture-lead` |
| `INN-35` | `4afce361-786a-428d-bd78-38187735f45f` | `[M1][NARRATIVE] 建立 fake/recorded external LLM response boundary gate` | `ict-trading-flow` |
| `INN-36` | `65bcd5a5-3ef2-4da1-b6dd-638be7a6554a` | `[M1][DATA] 建立 recorded external market data import boundary` | `ict-qa-replay` + `ict-market-structure` review |
| `INN-37` | `9b912870-81a1-4252-abae-9c9368ed8026` | `[M1][EXECUTION] 建立 fake broker adapter evidence projection gate` | `ict-trading-flow` |
| `INN-38` | `bf73bb40-c46e-4130-a931-7093f89d7cdc` | `[M1][QA] 建立第六批 focused regression matrix 与 activation runbook` | `ict-qa-replay` |
| `INN-39` | `2901cdc1-c2a9-49b7-aae5-66afd53bdb84` | `[M1][LEAD] 收口第六批并规划下一批 work orders` | Architecture Lead / `ict-architecture-lead` |
| `INN-40` | `c9aa560c-c4c3-42f6-9fa0-43d995b8d246` | `[M1][NARRATIVE] 扩展 fake/recorded LLM multi-response fixture 与 rejection taxonomy` | `ict-trading-flow` |
| `INN-41` | `11778bca-f26d-4e3d-96ab-dcb7ce707aed` | `[M1][DATA] 扩展 recorded market data multi-symbol/timeframe/session manifest gate` | `ict-qa-replay` |
| `INN-42` | `6e3a12be-fca5-4e61-ac10-c964ead9eaf3` | `[M1][EXECUTION] 扩展 fake broker non-fill lifecycle 与 raw_ref leak guard` | `ict-trading-flow` |
| `INN-43` | `2210d8d5-fea4-4e53-a274-e3aeb3be5919` | `[M1][QA] 建立第七批 focused regression matrix 与 offline activation runbook` | `ict-qa-replay` |
| `INN-44` | `271b90dd-c990-48ce-9376-75b8094207b5` | `[M1][LEAD] 收口第七批并规划第八批离线 work orders` | Architecture Lead / `ict-architecture-lead` |
| `INN-45` | `b545b716-09cd-410d-8e69-6d1c7bbfe0d9` | `[M1][NARRATIVE] 建立 offline LLM prompt / response orchestration harness` | `ict-trading-flow` |
| `INN-46` | `84b605d4-9729-40e8-bc61-2388ca51bc5f` | `[M1][DATA] 强化 recorded vendor payload normalization 与 manifest guard` | `ict-qa-replay` |
| `INN-47` | `7be4be65-65db-4c04-8295-1ccbd05d6836` | `[M1][EXECUTION] 强化 fake broker command lifecycle projection` | `ict-trading-flow` |
| `INN-48` | `88f9ead5-1165-427c-985d-224d0f1628eb` | `[M1][QA] 建立第八批 focused regression matrix 与 offline activation runbook` | `ict-qa-replay` |
| `INN-49` | `dc14f426-f518-49c3-9f63-0304e09b31ce` | `[M1][LEAD] 收口第八批并规划下一批 offline work orders` | Architecture Lead / `ict-architecture-lead` |
| `INN-50` | `1117c774-2085-4228-bd7d-eb020dbd0634` | `[M1][NARRATIVE] 建立 offline LLM provider preflight / redaction gate` | `ict-trading-flow` |
| `INN-51` | `87f9f4fd-f853-4eab-bee2-310a3806af4e` | `[M1][DATA] 扩展 recorded session continuity 与 snapshot hydration gate` | `ict-qa-replay` |
| `INN-52` | `19098b79-afa4-46ec-9187-3f57cb3192df` | `[M1][EXECUTION] 强化 fake broker idempotency / out-of-order command guard` | `ict-trading-flow` |
| `INN-53` | `896f7bd0-0796-4085-9a9d-045a8b67bf5b` | `[M1][QA] 建立第九批 focused regression matrix 与 offline activation runbook` | `ict-qa-replay` |
| `INN-54` | `39aa9b41-ff9a-4009-acba-72594c84e347` | `[M1][DATA] 体检用户提供 NQ 06-26 1M 历史K线并评估 replay 接入` | `ict-qa-replay` |
| `INN-55` | `41c8e196-17a9-464d-919c-f3d482fdbbe5` | `[M1][DATA] 接入用户 NQ 06-26 1M 真实历史数据小型 replay slice` | `ict-qa-replay` |
| `INN-56` | `b22faf42-a732-4cfa-824d-f5230bbdb4b8` | `[M1][QA] 创建 NQ 06-26 real-data slice fixture 并接入 replay gate` | duplicate; do not activate |
| `INN-57` | `ae719afa-cbb6-4242-af00-54f858ad0a10` | `[M1][LEAD] 第十批 Bar-driven replay 架构边界与全员上下文同步` | Architecture Lead / `ict-architecture-lead` |
| `INN-58` | `d8af48ee-5df6-4a4f-972b-7e4166f23f96` | `[M1][DATA] 建立本地历史 K 线 bar-stream replay 输入层` | `ict-qa-replay` |
| `INN-59` | `a5469bbb-fddc-471c-aa2b-13544cfabfe3` | `[M1][FLOW] 建立 M1BarDrivenRunner 薄闭环入口` | `ict-trading-flow` |
| `INN-60` | `0ba0505e-37e9-4019-8014-ab8b9f2f5d6e` | `[M1][STRUCTURE] 审查 bar-driven snapshot / detector 输入边界` | `ict-market-structure` |
| `INN-61` | `280ae9fc-868f-4140-87ec-98aab0c1118e` | `[M1][QA] 第十批 bar-driven replay acceptance 与 regression 收口` | `ict-qa-replay` |
| `INN-62` | `75c5ddc4-8fe4-419a-a094-7a32473489c7` | `[UI][PROTOTYPE] Bloomberg 风格 console read-model 原型` | UI projection-only / `ict-architecture-lead` |
| `INN-63` | `c0ead208-ed9c-4a09-b908-ac856313c500` | `[M1][LEAD] 第十一批 HTF / multi-timeframe bar-driven replay 规划与全员上下文同步` | Architecture Lead / `ict-architecture-lead` |

## 6. Assignment Gate

第一批实现类 issue 已完成并集成到 `main@80450b16256f03724377b7d3c67fdd7c5709a6ef`：

- `INN-15` contract baseline。
- `INN-11` market_structure projection。
- `INN-13` detector / snapshot gate 与 full-flow replay gate。
- `INN-14` Unicorn trading flow 到 `OrderIntent`。
- `INN-12` CCR baseline，无 open CCR。

第二批 issue 已完成并集成到 `main@fef291019dc5f65cf42092b2082b850a1ce2bead`：

- `INN-17` lifecycle。
- `INN-18` lifecycle replay gate。
- `INN-19` planning / entry cleanup。

第三批 issue 已完成并集成到 `main@84d0f2b1111cd93e80bb6ab06b7cbe03fc69fce9`：

- `INN-21` plan input boundary。
- `INN-22` OTE minimal flow。
- `INN-23` OTE replay gate + runbook。

第四批 issue 已完成并集成到 `main@6c9d8a378d1f93d330704e7fa4c4ea95e8e48578`：

- `INN-25` deterministic replay data source 已完成并集成到 `main@4623b5105cc6285bd1e8b000208b2aa8743c085b`。
- `INN-26` ExecutionReport / paper-sim fill contract CCR，`CCR-0002` / ADR-006 已 accepted，并集成到 `main@dba6e46fcd3e859ba500d7d8b53b8982c2bac931`。
- `INN-27` internal deterministic paper-sim execution 已完成并集成到 `main@88f309881fa32f375c83c7166b01909c851d4bb1`。
- `INN-28` replay observability + fourth-batch runbook gate 已完成并集成到 `main@6c9d8a378d1f93d330704e7fa4c4ea95e8e48578`。

第五批进度：

- `INN-30` structured profile / narrative -> `TradingPlan` deterministic gate 已完成验收。
- `INN-31` local historical market data ingestion boundary 已完成验收。
- `INN-32` broker adapter -> `ExecutionReport` projection CCR 已完成验收，`CCR-0003` Accepted。
- `INN-33` replay regression matrix / readiness runbook 已完成验收。
- PR #19 through #22 均已 merged；PR #23 补 fifth-batch completion handoff；PR #24 补 activity attribution rule。当前 `origin/main` 已核对为 `56b86bef4602ebc4335c9b801f113df148c155c4`。

第六批执行状态：

- `INN-34` 已由 `ict-architecture-lead` 完成第六批规划并提交 review。
- `INN-35` fake / recorded external LLM response boundary gate：status `done`，assignee `ict-trading-flow`，PR #26 merged。
- `INN-36` recorded external market data import boundary：status `done`，assignee `ict-qa-replay`，PR #27 merged。
- `INN-37` fake broker adapter evidence projection gate：status `done`，assignee `ict-trading-flow`，PR #28 merged。
- `INN-38` sixth-batch focused regression matrix / activation runbook：status `done` after `ict-qa-replay` delivery and `Main Session Codex` review；default readiness command 146 passed，保留既有 `asyncio_mode` warning。
- 第六批 issues 均归入 M1 project `0c135ed8-8d2c-459e-a572-a1a4d95344f5`；真实 external LLM、live / network market data、TV paper broker、Tradovate、live broker、external API / feed、token、secret、broker account、captcha、交易权限和真实订单仍未授权。

第七批执行状态：

- `INN-39` 已由 `ict-architecture-lead` 完成规划并合入 `main@39ae85efc6774df39827d748191b0ab3d9f06fa2`。
- `INN-40` fake / recorded LLM multi-response fixture 与 rejection taxonomy：status `done`，assignee `ict-trading-flow`，PR #33 merged as `main@e532e06dd3fee65140a12a9366ec1899cee81dff`。
- `INN-41` recorded market data multi-symbol / timeframe / session manifest gate：status `done`，assignee `ict-qa-replay`，PR #34 merged as `main@970c3b0572cb11daf096f2e92a942c36da1f61e7`。
- `INN-42` fake broker non-fill lifecycle 与 `raw_ref` leak guard：status `done`，assignee `ict-trading-flow`，PR #36 merged as `main@e541835e370cfdef401fb3ecb9a8cbe0517e7cb8`。
- `INN-43` seventh-batch focused regression matrix / offline activation runbook：status `done`，assignee `ict-qa-replay`，PR #37 merged as `main@b17cd4cfadc93fced434a72069999dbf7c22c05e`。
- `INN-43` duplicate run `e56756a1-14c8-4d50-b5cf-bb87b57b7f52` 已确认只是重复复核，未作为第二交付合并。
- 第七批 completion handoff 已合入 `main@9f99a5038788339f9966040cd73718fa92debb1e`。
- 主会话 pre-eighth-batch stage archive PR #39 已合入 `main@7a91f78b687b32982bb701f78d39a020c8559ae5`，作为第八批实施前阶段存档。
- 第七批 issues 均归入 M1 project `0c135ed8-8d2c-459e-a572-a1a4d95344f5`；当前 post-merge readiness baseline 为 `171 passed`，保留既有 `asyncio_mode` warning。
- 第七批仍只允许 fake / recorded / local evidence；真实 external LLM、live / network market data、TV paper broker、Tradovate、live broker、external API / feed、token、secret、broker account、captcha、交易权限和真实订单仍未授权。

第八批完成状态：

- `INN-44` 已由 `ict-architecture-lead` 于 2026-05-03 12:58:11 CST 确认最新时间后启动，负责收口第七批完成态并规划第八批 offline candidate work orders；PR #40 merged as `main@b4db3047a255f658c6b99fdcb8d1584245b02f2f`。
- `INN-45` / `INN-46` / `INN-47` / `INN-48` 已由 `Main Session Codex` 于 2026-05-03 13:17:58 CST 创建，并按写域和 agent 空闲情况依次激活。
- `INN-45` offline LLM orchestration harness：status `done`，assignee `ict-trading-flow`，PR #42 merged as `main@a5ee5098761948025687d893807fdc2e7c7f0907`。
- `INN-46` recorded vendor data normalization：status `done`，assignee `ict-qa-replay`，PR #43 merged as `main@61ac636de77f65db1c642f8ebca954d1bae1ec1c`。
- `INN-47` fake broker command lifecycle projection：status `done`，assignee `ict-trading-flow`，PR #44 merged as `main@fd07875de2df7ba9cf79c1190e34c6c8f443407a`。
- `INN-48` eighth-batch focused regression readiness：status `done`，assignee `ict-qa-replay`，PR #46 merged as `main@35fb613bb59170797069bed12c205836e2720773`。
- 主会话 eighth-batch midpoint stage archive PR #45 已合入 `main@d632ea9a568883b6e1c6b78c54db17bfcb352f49`。
- 主会话 eighth-batch completion handoff PR #47 已合入 `main@a8c0485c1627bd2b34fa2daf1beccda73fae479a`；PR #42 through #47 均已核对为 merged。
- 第八批 post-merge readiness baseline：`python -m pytest tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance -q` -> `186 passed, 1 warning`；保留 warning 是既有 `asyncio_mode` warning。
- 当前不需要新增 CCR；若第八批之后需要新增 narrative / plan、data / snapshot、execution / position / review contract 字段或状态语义，必须先提交 CCR。

`INN-49` / 第九批完成状态：

- `INN-49` 由 `ict-architecture-lead` 于 2026-05-03 14:14:19 CST 确认最新时间后启动，只做第八批完成态收口和下一批 offline candidate work orders 规划；PR #48 merged as `main@1f4978643c3633f5bb1b975ec42977a45f64e1e3`，status `done`。
- `INN-50` / `INN-51` / `INN-52` / `INN-53` 已由 `Main Session Codex` 于 2026-05-03 14:27:38 CST 创建。
- `INN-50` offline LLM provider preflight / redaction gate：status `done`，assignee `ict-trading-flow`，branch `m1-inn-50-offline-llm-provider-preflight`，PR #51 merged as `main@95c1611167c1bbb372bf9e4c14edf02f6c40ffda`。
- `INN-51` recorded session continuity / snapshot hydration gate：status `done`，assignee `ict-qa-replay`，branch `m1-inn-51-recorded-session-continuity-gate`，PR #52 merged as `main@20bd29dc71c0b26b257ccbadf468e190cb544c9a`。
- `INN-52` fake broker idempotency / out-of-order command guard：status `done`，assignee `ict-trading-flow`，branch `m1-inn-52-fake-broker-idempotency-guard`，PR #53 merged as `main@88fe8edbc463c4e24596275b93acf1a526d28ca6`。
- `INN-53` ninth-batch regression readiness：status `done`，assignee `ict-qa-replay`，branch `m1-inn-53-ninth-batch-regression-readiness`，PR #54 merged as `main@795a84d2d6397b93fe58b0d19ef9296214f90359`。
- Ninth-batch completion handoff PR #55 merged as `main@167280acdb04bfb945f61e2716284276c433739b`。
- 第九批最终 readiness baseline 为 `204 passed, 1 warning`，保留既有 `asyncio_mode` warning。

Real-data slice / 第十批创建与激活状态：

- `INN-54` 只读体检用户 `/mnt/c/Users/Patrick/Downloads/NQ_06-26_1M.csv`，status `done`，未提交 full raw CSV。
- `INN-55` 接入 `NQ 06-26` 1m real historical small slice，status `done`，latest baseline `main@51a1fb8` includes `docs/session_breaks/2026-05-03-m1-real-data-slice-handoff.md`。
- `INN-56` 是 duplicate backlog issue，保持不激活。
- `INN-57` 由 `ict-architecture-lead` 于 2026-05-03 22:41:08 CST / `2026-05-03T22:41:08+08:00` 启动，负责第十批 `bar-driven replay` 架构边界、agent context、CCR 判断和台账同步。
- `INN-58` local historical bar stream：status `done`，assignee `ict-qa-replay`，branch `m1-inn-58-local-historical-bar-stream`，merged as `main@299fb04`。
- `INN-59` `M1BarDrivenRunner` thin orchestration：status `done`，assignee `ict-trading-flow`，branch `m1-inn-59-m1-bar-driven-runner`，merged as `main@6c15ce0`。
- `INN-60` snapshot / detector input boundary review：status `done`，assignee `ict-market-structure`，branch `m1-inn-60-bar-driven-snapshot-boundary-review`，read-only，no CCR。
- `INN-61` tenth-batch bar-driven regression readiness：status `done`，assignee `ict-qa-replay`，branch `m1-inn-61-tenth-batch-bar-driven-regression-readiness`，merged as `main@ea3a16b`。
- 第十批目标是 `bar-driven replay`，不是 live feed；真实 external LLM、live / network data、MCP realtime、broker feed、TV paper broker、Tradovate、broker / vendor account、token、secret、broker API、交易权限或真实订单仍未授权。
- 第十批 completion baseline：`python -m pytest tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/unit/replay tests/acceptance -q` -> `205 passed, 1 warning`，保留既有 `asyncio_mode` warning。
- 下一阶段上下文：offline / deterministic HTF / multi-timeframe bar-driven readiness。M1-only bars 已足够验证 runner orchestration，但不足以独立覆盖 bias、narrative、orderflow；下一阶段需要显式规划 HTF fixture / aggregation / snapshot hydration policy。

UI read-model / 第十一批 planning 状态：

- `INN-62` 已由 `Main Session Codex` 合入 `main@a7b14d4`，只新增
  `docs/m1/user_interface/bloomberg_console.md`、
  `docs/m1/user_interface/dashboard_state.schema.json`、
  `docs/m1/user_interface/bloomberg_console.html`；该 UI schema 是 projection-only，不改变
  M1 core contracts。
- `INN-63` 已由 `Main Session Codex` 于 2026-05-03 23:26:50 CST /
  `2026-05-03T15:26:50Z` 完成 activation guard 并切到 `todo`。
- `INN-63` branch: `m1-inn-63-htf-multitimeframe-bar-driven-planning`。
- `ict-architecture-lead` 于 2026-05-03 23:28:00 CST /
  `2026-05-03T23:28:00+08:00` 确认当前任务时间并开始 planning。
- `INN-63` 只授权治理规划、agent context、CCR 判断和 work order proposal；不授权
  detector、runner、data ingestion、setup、risk、order、tests、UI projector、broker 或 live path
  实现。
- Proposed eleventh-batch issues only: `INN-64` data / fixture policy (`ict-qa-replay`),
  `INN-65` snapshot boundary review (`ict-market-structure`), `INN-66` runner provider wiring
  (`ict-trading-flow`), `INN-67` regression readiness (`ict-qa-replay`)。这些 candidate issue
  尚未创建或激活，必须由 `Main Session Claude`（自 2026-05-05 起接替 `Main Session Codex`）另行执行 activation guard。

Gate 规则：

- 分配给 Agent 但 status 仍为 backlog 的 issue 不作为启动信号。
- 只有用户批准并由 `Main Session Claude`（自 2026-05-05 起接替 `Main Session Codex`）完成编排确认后，才分配 execution owner 并把对应 issue 切到 todo。
- 切到 todo 前应再次确认 branch name、write scope、forbidden scope 和是否存在 open CCR。
- `INN-32` 治理任务已完成 broker projection CCR 裁决；`INN-33` 已读取 `INN-30` / `INN-31` 交付物和 `INN-32` / `CCR-0003` 结论并完成验收。
- 已完成的 `INN-35` / `INN-36` / `INN-37` / `INN-38` 不再重新激活。
- 已完成的 `INN-39` / `INN-40` / `INN-41` / `INN-42` / `INN-43` 不再重新激活。
- `INN-44` 是治理 / planning issue，不是实现授权；第八批执行 issue 已由 `Main Session Codex` 单独创建、激活、review、merge 并切为 `done`。下一批仍必须单独确认 issue、owner、branch、write scope、forbidden scope 和 activation guard。
- `INN-49` 是治理 / planning issue，不是实现授权；第九批执行 issue 已由 `Main Session Codex` 单独创建、激活、review、merge 并切为 `done`。
- `INN-57` 是治理 / planning issue，不是 runner 实现授权；`INN-58` / `INN-59` / `INN-60` / `INN-61` 已由 `Main Session Codex` 单独创建、激活、review、merge / 收口并切为 `done`。后续第十一批 execution issue 仍必须由主会话显式切状态才作为启动信号。
- `INN-63` 是治理 / planning issue，不是 HTF fixture、snapshot hydration、runner provider
  wiring 或 regression 实现授权；`INN-64` through `INN-67` 目前只是候选 work orders。
- 不通过 issue comment 中的 agent mention 启动下一批，除非用户明确要求并由 `Main Session Claude`（自 2026-05-05 起接替 `Main Session Codex`）执行。

## 6.1 Activity Attribution

Multica activity、issue comment 和仓库 handoff 必须明确创建方：

- `Activity Actor: Main Session Claude` 用于当前主会话（2026-05-05 起接替）编排、review、merge、归档、状态同步和代写 issue/comment。
- `Activity Actor: Main Session Codex` 用于 2026-05-05 之前主会话产出的历史活动（保留以便回溯，不再用于新活动）。
- `Activity Actor: ict-architecture-lead` 用于 Multica 架构 Lead 分身创建的治理台账、work order、CCR、ADR 或 blocker 记录。
- `Activity Actor: ict-market-structure`、`ict-trading-flow`、`ict-qa-replay`、`ict-planning` 用于对应执行 Agent 的交付或状态记录。
- `Approved By: User` 只记录用户批准或业务裁决，不作为自动化活动创建方。

禁止把自动化创建的 issue、comment 或 handoff 写成用户个人名称创建。需要说明来源时，用 `User instruction relayed by Main Session Claude`（历史活动可继续标 `User instruction relayed by Main Session Codex`）。

## 6.2 Branch Rules

当前 M1 不直接在 `main` 开发。每个 issue 使用独立分支：

```text
m1-inn-15-contracts
m1-inn-11-market-structure
m1-inn-14-unicorn-flow
m1-inn-13-replay
m1-inn-12-ccr
m1-inn-17-position-review-lifecycle
m1-inn-18-lifecycle-replay-gate
m1-inn-19-planning-entry-cleanup
m1-inn-20-third-batch-work-orders
m1-inn-21-plan-input-boundary
m1-inn-22-ote-min-flow
m1-inn-23-ote-replay-runbook
m1-inn-24-fourth-batch-work-orders
m1-inn-25-deterministic-replay-data
m1-inn-26-execution-report-ccr
m1-inn-27-paper-sim-execution
m1-inn-28-replay-observability-runbook
m1-inn-29-fifth-batch-planning
m1-inn-30-structured-narrative-profile-gate
m1-inn-31-market-data-ingestion-boundary
m1-inn-32-broker-execution-projection-ccr
m1-inn-33-fifth-batch-regression-readiness
m1-inn-34-sixth-batch-planning
m1-inn-35-fake-llm-narrative-boundary
m1-inn-36-recorded-market-data-import-boundary
m1-inn-37-fake-broker-projection-gate
m1-inn-38-sixth-batch-regression-readiness
m1-inn-39-next-batch-planning
m1-inn-40-llm-multi-response-taxonomy
m1-inn-41-recorded-market-data-matrix
m1-inn-42-fake-broker-lifecycle-guards
m1-inn-43-seventh-batch-regression-readiness
m1-inn-44-eighth-batch-planning
m1-inn-45-offline-llm-orchestration-harness
m1-inn-46-recorded-vendor-data-normalization
m1-inn-47-fake-broker-command-lifecycle
m1-inn-48-eighth-batch-regression-readiness
m1-inn-49-next-batch-planning
m1-inn-50-offline-llm-provider-preflight
m1-inn-51-recorded-session-continuity-gate
m1-inn-52-fake-broker-idempotency-guard
m1-inn-53-ninth-batch-regression-readiness
m1-inn-55-user-nq-realdata-slice
m1-inn-57-tenth-batch-bar-driven-planning
m1-inn-58-local-historical-bar-stream
m1-inn-59-m1-bar-driven-runner
m1-inn-60-bar-driven-snapshot-boundary-review
m1-inn-61-tenth-batch-bar-driven-regression-readiness
m1-inn-63-htf-multitimeframe-bar-driven-planning
```

如果 Git ref namespace 明确支持目录型分支，可使用 `m1/inn-15-contracts` 形式。当前本地执行分支使用 hyphen form，便于 CLI 和 Multica issue ID 对齐。

## 7. Repository Access

当前本地项目路径：

```text
/home/patrick/InnerCircleTrader/ict-trading-system
```

当前状态：

- 项目是本地 git repo。
- 已新建 GitHub private remote：
  - Web URL: `https://github.com/patrick369-ai/ict-trading-system`
  - Git URL: `https://github.com/patrick369-ai/ict-trading-system.git`
- 本地 `main` 已跟踪 `origin/main`。
- Multica workspace 已绑定 repo：
  - URL: `https://github.com/patrick369-ai/ict-trading-system.git`
  - Description: `ICT Trading System repository for M1 vertical slice`
- Multica CLI 当前只暴露 `repo checkout <url>`，未看到 CLI 级 `repo add`。本次通过 workspace API 写入 `repos` 字段完成绑定。

已验证：

- Agent task 内 `multica repo checkout https://github.com/patrick369-ai/ict-trading-system.git` 可以成功创建专用 worktree。

操作规则：

1. 优先让 Multica 使用 remote repo checkout。
2. 不建议让 Agent 长期直接改共享工作区，除非只做探索或只读分析。

## 8. Operational Rule

Multica 是任务和执行平台；仓库文档是领域事实来源。所有重要结论必须回写到 `docs/m1/`，不能只存在于 Multica issue 评论中。

## 9. Communication Language

M1 研发协作默认使用中文：

- Agent 角色说明使用中文。
- issue 描述和评论使用中文。
- 进度、blocker、review 结论使用中文。
- 专业术语、代码类型、文件路径、命令、领域对象名保留英文。

示例：

```text
中文表达：当前 `LiquiditySweep` 缺少 `confirmed_at`，导致 `SetupDecision` 无法区分候选状态和确认状态。
不要表达：I think sweep is good enough for setup.
```
