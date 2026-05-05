# M1 Work Orders

Date: 2026-05-05

Status: Draft v35 through `INN-117` twenty-first-batch source-agnostic closed-bar entry closure

本文把 Multica issue 转成可执行 work order。Multica 负责派发和状态跟踪，仓库文档负责事实来源。

Update 2026-05-03:

- 第一批主链路 work orders `INN-15`、`INN-11`、`INN-13`、`INN-14`、`INN-12` 已集成到 `main@80450b16256f03724377b7d3c67fdd7c5709a6ef` 并在 Multica 标记为 done。
- 第二批 work orders `INN-17`、`INN-18`、`INN-19` 已集成到 `main@fef291019dc5f65cf42092b2082b850a1ce2bead` 并在 Multica 标记为 done。
- 第三批 work orders `INN-21`、`INN-22`、`INN-23` 已集成到 `main@84d0f2b1111cd93e80bb6ab06b7cbe03fc69fce9` 并在 Multica 标记为 done。
- 第四批 work orders `INN-25`、`INN-26`、`INN-27`、`INN-28` 已完成并集成到 `main@6c9d8a378d1f93d330704e7fa4c4ea95e8e48578`。PR #14 / #15 / #16 / #17 均已 merged；最终第四批 focused 验证为 `pytest tests/acceptance` 22 passed、`pytest tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager` 57 passed、`python -m compileall src/ict_trader/replay tests/acceptance/test_m1_replay_observability_gate.py` passed，保留既有 `asyncio_mode` warning 和本地缺少 `ruff` / `mypy` / `black` 的环境限制。
- 第五批 `INN-30` structured narrative / profile gate、`INN-31` local historical market data ingestion boundary、`INN-32` broker adapter projection CCR 与 `INN-33` replay regression matrix / readiness runbook 已完成验收。PR #19 / #20 / #21 / #22 均已 merged。
- 后续 PR #23 补第五批 completion session break，PR #24 补 Multica activity attribution rule；`INN-34` 负责收口第五批并规划第六批。
- 第六批 `INN-35` fake / recorded external LLM boundary、`INN-36` recorded external market data import boundary、`INN-37` fake broker adapter evidence projection gate 已完成主会话验收并合入 main；PR #26 / #27 / #28 均已 merged，其中 `INN-37` 合并点为 `main@173128c1760e009c93e5524306918e53094a7ba7`。
- `INN-38` 已由 `ict-qa-replay` 完成第六批 focused regression matrix 与 activation runbook 收口；默认 readiness command 为 `python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance`，结果为 146 passed，保留既有 `asyncio_mode` warning。
- 第六批裁决保持不变：只进入 fake / recorded external LLM boundary、recorded external market data import boundary、fake broker adapter evidence projection gate，以及 QA regression / activation runbook 收口。不接真实 external LLM、live feed、MCP realtime、broker feed、TV paper broker、Tradovate、live broker、external API、token、secret 或真实订单。
- `INN-39` 已由 `ict-architecture-lead` 于 2026-05-03 11:39:56 CST 确认最新时间后启动，核对 PR #26 through #31 均 merged，当前 `origin/main@ad65688d8619c8044498a42e59f4748b986190bd`。
- 第七批 `INN-40` LLM multi-response fixture / rejection taxonomy、`INN-41` recorded market data matrix、`INN-42` fake broker lifecycle guards、`INN-43` seventh-batch regression readiness 已完成并合入 main。第七批 completion handoff 为 `main@9f99a5038788339f9966040cd73718fa92debb1e`；主会话阶段存档 PR #39 后最新 review baseline 为 `main@7a91f78b687b32982bb701f78d39a020c8559ae5`，readiness baseline 为 `171 passed`，保留 1 个既有 `asyncio_mode` warning。
- `INN-44` 由 `ict-architecture-lead` 于 2026-05-03 12:58:11 CST 启动，负责收口第七批完成态并规划第八批 offline candidate work orders。`INN-44` 不创建或启动实现类 issue，只给出建议的 `INN-45` / `INN-46` / `INN-47` / `INN-48` 列表，等待 `Main Session Codex` 后续 review / activation。
- `INN-44` 已由 `Main Session Codex` review / merge as PR #40, `main@b4db3047a255f658c6b99fdcb8d1584245b02f2f`。主会话于 2026-05-03 13:17:58 CST 创建第八批 `INN-45` / `INN-46` / `INN-47` / `INN-48`，并按写域顺序激活、review、merge。
- 第八批 `INN-45` offline LLM orchestration、`INN-46` recorded vendor normalization、`INN-47` fake broker command lifecycle、`INN-48` focused regression readiness 已全部完成并合入；PR #42 through #47 均已核对为 merged。最新主线为 completion handoff `main@a8c0485c1627bd2b34fa2daf1beccda73fae479a`，主线 readiness baseline 为 `186 passed`，保留 1 个既有 `asyncio_mode` warning。
- `INN-49` 由 `ict-architecture-lead` 于 2026-05-03 14:14:19 CST 确认最新时间后启动，只负责收口第八批完成态、复核 readiness、规划下一批 offline / deterministic / fake / recorded / local candidate work orders，并更新治理台账；不创建或启动实现类 issue。
- `INN-49` 已由 `Main Session Codex` review / merge as PR #48, `main@1f4978643c3633f5bb1b975ec42977a45f64e1e3`。主会话于 2026-05-03 14:27:38 CST 创建第九批 `INN-50` / `INN-51` / `INN-52` / `INN-53`，并于 14:29:43 CST 只激活可并行且写域不重叠的 `INN-50` / `INN-51`。
- 第九批 `INN-50` offline LLM provider preflight、`INN-51` recorded session continuity / snapshot hydration、`INN-52` fake broker idempotency / out-of-order guard、`INN-53` focused regression readiness 已全部完成并合入；PR #51 through #54 均已 merged。最新主线为 `main@795a84d2d6397b93fe58b0d19ef9296214f90359`，最终 readiness baseline 为 `204 passed`，保留 1 个既有 `asyncio_mode` warning。
- `INN-54` / `INN-55` 已完成用户提供 `NQ 06-26` 1m 真实历史数据体检与 small slice fixture 接入；第十批 baseline 为 `main@51a1fb8` (`Document M1 real-data slice handoff`)。`INN-56` 是 duplicate backlog，不激活。
- `INN-57` 由 `ict-architecture-lead` 于 2026-05-03 22:41:08 CST / `2026-05-03T22:41:08+08:00` 确认最新时间后启动，负责第十批 `bar-driven replay` 架构边界、agent context、CCR 判断和台账同步，不实现 runner 或生产交易语义。
- `INN-58` / `INN-59` / `INN-60` 已由 `Main Session Codex` 创建、激活、review 并收口：`INN-58` 合入 `main@299fb04`，`INN-59` 合入 `main@6c15ce0`，`INN-60` 是 read-only boundary review 且无需 CCR。
- `INN-61` 已由 `Main Session Codex` 显式激活、review、merge 并标记 done；合入 `main@ea3a16b` (`Add tenth-batch bar-driven replay readiness`)。第十批完成态验证为 `205 passed, 1 warning`，保留既有 `asyncio_mode` warning。
- 下一阶段不放弃当前 bar-driven 链路，而是在 offline / deterministic 边界内补齐 HTF / multi-timeframe context：M1-only 数据足够验证 runner orchestration 和 M1 setup flow，但不足以单独覆盖 bias、narrative、orderflow 等 HTF 语义。
- `INN-63` through `INN-67` 已完成第十一批 HTF / multi-timeframe readiness 收口并合入 `main@94f1e6f` (`Record eleventh-batch completion handoff`)；阶段验证 baseline 为 `95 passed, 1 warning`，保留既有 `asyncio_mode` warning。
- `INN-68` 已完成 Databento 数据源旁支调研。结论：Databento 可作为 future production data source candidate；当前 M1 MVP 不接入 live feed、不处理 token / secret、不引入外部依赖到默认 readiness。
- `INN-69` through `INN-72` 已按第十二批目标完成 Unicorn / OTE entry setup smoke 链路：主会话负责架构编排、review、merge 和归档；Multica agents 分别负责 planning、runner-based smoke CLI、snapshot/fixture boundary review、acceptance/runbook。实现合入 `main@1c603a9`，QA gate 合入 `main@3bb68a0`。该批范围仅限 repo-local offline fixture -> `M1BarDrivenRunner` -> setup/risk/order/paper-sim/review，不接实时行情、Databento、broker、外部 API、LLM、credential 或真实订单。
- `INN-74` through `INN-77` 已完成真实历史 K 线 setup validation：`local_historical` 可读取 sanitized NQ M1 slice 并进入 `entry_setup_smoke`。该阶段旧 baseline 是默认 `[snapshot]` fail closed；后续 `INN-79` 已把 default snapshot source 推进到 detector-backed snapshot。
- `INN-78` 由 `ict-architecture-lead` 于 2026-05-04 08:24:43 CST / `2026-05-04T08:24:43+08:00` 确认当前时间后启动，负责把 `local_historical` / future `recorded-live` / future realtime candle adapter 的 closed candle stream 语义写入 contract，并明确 snapshot、plan、flow、QA 职责与依赖顺序；本 issue 不实现 production code，不接 live / broker / external API。
- `INN-79` / `INN-80` / `INN-81` 已由 Main Session Codex review、merge、push 并标记 done；最新主线为 `e686559` (`Wire structured entry setup plan source`)。当前 default `local_historical` 已使用 detector-backed `MarketStateSnapshot`，`--plan-source structured` 使用 public `ict_trader.planning.DeterministicTradingPlanProvider`，真实 NQ 20-row path 诚实停在 `[plan] MarketNarrative.draw_on_liquidity is required`。
- `INN-82` 由 `ict-qa-replay` 于 2026-05-04 09:42:03 CST / `2026-05-04T09:42:03+08:00` 确认当前时间后启动，负责第十四批真实 K 线最小闭环 QA acceptance / runbook closure；只修改 `tests/acceptance/` 与 `docs/m1/` QA/runbook surfaces，不改 production semantics 或 shared contracts。
- `INN-83` 由 `ict-architecture-lead` 于 2026-05-04 18:40:07 CST / `2026-05-04T18:40:07+08:00` 确认当前时间后启动，负责第十五批真实 K 线 evidence-chain work order、职责边界、依赖顺序、no-go 和验收口径同步；本 issue 不实现 detector、plan provider、flow wiring、QA tests 或 production code。第十五批目标是把当前真实 NQ 20-row `local_historical -> detector-backed MarketStateSnapshot -> structured TradingPlan source -> [plan] MarketNarrative.draw_on_liquidity is required` 推进到 snapshot-visible DOL evidence 与更具体的 setup-stage validation。
- `INN-84` through `INN-87` 已完成第十五批真实 K 线 evidence-chain 收口；最新 QA baseline 为 `origin/main@7650cd9`。当前真实 NQ 20-row path 是 `local_historical -> detector-backed MarketStateSnapshot -> snapshot-visible BSL / SSL DOL evidence -> structured TradingPlan accepted -> [setup] MarketStateSnapshot.structure_map.current_direction is not directional`，下游 candidate / risk / order / execution / position / review 均不产生。
- `INN-88` 由 `ict-architecture-lead` 于 2026-05-04 19:30:55 CST / `2026-05-04T19:30:55+08:00` 确认当前时间后启动，负责第十六批真实 K 线 direction evidence -> setup flow 的 work order、职责边界、依赖顺序、no-go、验收口径和 CCR 判断同步；本 issue 不实现 detector、snapshot hydration、plan provider、flow wiring、QA tests 或 production code。
- `INN-89` / `INN-90` 是第十六批前置并行 issue：`INN-89` 只读 profile 原始 NQ 文件并提交最小 sanitized directional candidate slice；`INN-90` 在 existing public contract 内从 closed candles / detector output hydrate `MarketStateSnapshot.structure_map.current_direction` 或明确 blocker。`INN-91` 等 `INN-89` / `INN-90` review / merge 或 blocker 后串联 Unicorn / OTE real-data smoke；`INN-92` 等 `INN-91` 后收口 acceptance / runbook / regression。
- `INN-89` through `INN-91` 已由 Main Session Codex review / merge；最新执行 baseline 为 `de89691` (`Lock real K-line directional setup boundary`)。第十六批新增显式 dataset `m1-user-nq-06-26-1m-realdata-bearish-mss-slice`，默认 20-row dataset 仍保持 fifteenth-batch known boundary。`INN-92` 收口 acceptance / runbook / regression，当前真实 K 线链路最远 stage 仍是 setup：新 directional dataset 已推进过 `current_direction is not directional`，但 Unicorn 缺 `confirmed bullish/bearish fvg` 与 `confirmed prior liquidity_sweep`，OTE 缺 `confirmed ote_zone` 与 `confirmed fvg or order_block overlapping ote_zone`；下游 candidate / risk / order / execution / position / review 均不产生。
- `INN-93` 由 `ict-architecture-lead` 于 2026-05-04 20:17:13 CST / `2026-05-04T20:17:13+08:00` 确认当前时间后启动，负责第十七批 setup-specific evidence 链路 governance。第十七批已由 Main Session Codex 创建并激活 `INN-94` / `INN-95` / `INN-96`，分别覆盖真实 NQ setup evidence window、snapshot-visible FVG / liquidity_sweep / order_block / OTE evidence、以及 Unicorn / OTE setup evaluator evidence contract 与后续 candidate / risk / order 边界。当前无 open CCR；若需要新增 contract-facing 字段、状态、provider signature 或 overlap 语义，必须先 blocker / CCR。
- `INN-94` through `INN-96` 已完成并由 Main Session Codex review / merge；最新主线为 `origin/main@a696c67` (`Add real K-line setup evidence slices`)。第十七批新增 explicit opt-in NQ real-data setup evidence datasets，Unicorn / OTE 已可经 `local_historical -> detector snapshot -> structured plan -> setup confirmed -> candidate/risk/order/execution/position/review`，但该能力仍是离线 closed M1 historical replay，不代表 realtime / live / broker readiness。
- `INN-97` 由 `ict-architecture-lead` 于 2026-05-04 20:57:29 CST / `2026-05-04T20:57:29+08:00` 确认当前时间后启动，负责第十八批多品种 closed-bar 数据面与 pseudo-live closed-bar runner contract 路线规划。Main Session Codex 已创建第十八批 `INN-98` / `INN-99` / `INN-100` / `INN-101`：先用 `INN-98` 收口第十七批 QA/runbook，再推进 ES/YM sanitized smoke slices、Structure 多品种兼容审查和 Trading Flow pseudo-live closed-bar harness。当前无 open CCR；tick data 暂不作为 M1 blocker，只保留 future ADR / contract 风险点。
- `INN-98` through `INN-101` 已完成第十八批多品种 closed-bar / pseudo-live 收口并由 `Main Session Codex` 合入 `main@b733182` (`Archive M1 eighteenth batch handoff`)。当前真实能力边界：NQ explicit setup evidence datasets 可到 review；ES/YM smoke datasets 可进入 `data/snapshot/plan` 并诚实停在 `[setup] MarketStateSnapshot.structure_map.current_direction is not directional`；`M1BarDrivenRunner.run_pseudo_live()` 已锁住 closed bar、sequence、watermark、as_of、dedupe 和 no-lookahead。
- `INN-100` 提交 `CCR-0004`，说明 instrument registry + session calendar 已成为多品种默认行为的 contract 缺口。`INN-102` 由 `ict-architecture-lead` 于 2026-05-04 21:34:32 CST / `2026-05-04T21:34:32+08:00` 确认当前时间后启动，负责把 `CCR-0004` 推进到可裁决状态，并为第十九批 `INN-103` through `INN-107` 明确 contract 内可执行范围、等待 accepted contract 的范围、依赖顺序、no-go 和 acceptance gate。
- `INN-103` through `INN-107` 已完成第十九批 closed-bar interface / pseudo-live equivalence / QA runbook 收口并合入 `main@09b78a3` (`Close nineteenth-batch QA runbook`)。当前 closed-bar interface 已明确为 `ClosedBarSourceStep` / `ClosedBarSourceStream` -> runner-facing `M1ClosedBarInput`，NQ explicit Unicorn / OTE setup evidence datasets 已证明 direct batch vs pseudo-live final business boundary equivalence；`CCR-0004` 仍保持 `Proposed`，instrument registry / session calendar 只处于 decision-ready，不作为第二十批主路径 blocker。
- `INN-108` 由 `ict-architecture-lead` 于 2026-05-04 22:20:29 CST / `2026-05-04T22:20:29+08:00` 确认当前时间后启动，负责第二十批真实 setup evidence 快速路径治理与依赖排序。主会话已创建 `INN-109` / `INN-110` 并置为 `in_progress`，`INN-111` / `INN-112` / `INN-113` 保持 backlog activation gate；本批目标是 offline closed-bar setup evidence acceleration，不是 realtime / live / broker / production readiness。
- `INN-109` through `INN-113` 已完成第二十批 NQ / ES / YM real setup evidence acceleration closure；当前 main baseline 为 `main@90c553b` (`Archive pre-asyncio warning fix handoff`)。NQ / ES / YM explicit setup evidence datasets 可经 `local_historical -> ClosedBarSourceStream / M1ClosedBarInput -> detector-backed MarketStateSnapshot -> structured TradingPlan -> setup/risk/order/paper-sim/position/review`，并覆盖 `batch` 与 `pseudo_live` runner mode；这仍是 offline closed-bar local historical evidence，不是 realtime / live / broker / production readiness。
- `INN-114` 由 `ict-architecture-lead` 于 2026-05-05 09:16:50 CST / `2026-05-05T09:16:50+08:00` 确认当前时间后启动，负责第二十一批准实时闭合 K 线入口路线与职责守卫。该治理文档已由 Main Session Codex review / merge as `main@feef83a`。
- `INN-115` 已由 `ict-trading-flow` 完成 source-agnostic closed-bar bridge，并由 Main Session Codex review / merge as `main@fe7d8f7`。新增 iterator / async `Candle` feed -> existing `ClosedBarSourceStep` -> `M1ClosedBarInput` -> `M1BarDrivenRunner.run_pseudo_live()` / `run_pseudo_live_async()` 路径；`entry_setup_smoke --runner-mode pseudo_live` 现在穿过 `ClosedBarSourceStream` 边界。该能力仍不是 realtime / live / Databento / broker / production readiness。
- `INN-116` 已由 `ict-qa-replay` 完成只读 local multisymbol M1 inventory 并由 Main Session Codex 标记 done：本机 Downloads 当前只有 NQ / ES / YM `*_06-26_1M.csv`；MNQ / MES / MYM / GC / MGC / SI / SIL / CL / MCL 目标 raw M1 文件缺失。未提交 full raw CSV，未接受 mini / micro equivalence 或 session calendar contract。
- `INN-117` activation 于 2026-05-05 09:33 CST 尝试启动，但 assigned QA agent 在执行前因 Multica runtime usage-limit error 失败。Main Session Codex 只做最小 QA closure：复核 `INN-114` / `INN-115` / `INN-116`，运行 focused regression，更新 runbook / acceptance / work-order 状态。最新主线为 `main@fe7d8f7`；focused regression 为 `123 passed` 且无 `asyncio_mode` warning。`CCR-0004` 仍为 `Proposed`，不接真实 realtime feed、Databento、broker、external API / LLM、credential 或真实订单。

## 1. Branch Rules

当前 M1 不直接在 `main` 开发。每个 issue 使用独立分支，完成后进入 review，再由 `Main Session Codex` 合并；需要业务方向时单独记录 `Approved By: User`。

分支命名：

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
m1-inn-64-offline-htf-multitimeframe-fixtures
m1-inn-65-htf-snapshot-boundary-review
m1-inn-66-bar-driven-mtf-provider-wiring
m1-inn-67-eleventh-batch-mtf-regression-readiness
m1-inn-69-entry-setup-smoke-planning
m1-inn-70-entry-setup-smoke-cli
m1-inn-71-entry-setup-boundary-review
m1-inn-72-entry-setup-smoke-acceptance
m1-inn-74-real-historical-data-profile
m1-inn-75-real-candle-snapshot-boundary
m1-inn-76-real-historical-entry-setup-source
m1-inn-77-real-historical-setup-validation
m1-inn-78-closed-candle-stream-governance
m1-inn-82-real-kline-qa-closure
m1-inn-83-real-kline-evidence-chain-planning
m1-inn-84-real-closed-candle-dol-evidence
m1-inn-85-structured-plan-dol-evidence
m1-inn-86-real-snapshot-plan-setup-smoke
m1-inn-87-real-kline-evidence-acceptance
m1-inn-88-real-kline-direction-chain-planning
m1-inn-89-real-directional-window-profile
m1-inn-90-real-current-direction-evidence
m1-inn-91-real-direction-setup-flow
m1-inn-92-real-direction-setup-acceptance
m1-inn-93-setup-specific-evidence-planning
m1-inn-94-real-setup-evidence-window
m1-inn-95-real-setup-evidence-snapshot
m1-inn-96-setup-evidence-contract
m1-inn-97-multisymbol-pseudolive-planning
m1-inn-98-real-setup-evidence-qa-runbook
m1-inn-99-es-ym-realdata-slices
m1-inn-100-multisymbol-detector-snapshot-review
m1-inn-101-pseudolive-closed-bar-runner
m1-inn-102-ccr0004-closed-bar-interface-route
m1-inn-103-closed-bar-source-envelope
m1-inn-104-pseudolive-equivalence-harness
m1-inn-105-registry-calendar-consumer-boundary
m1-inn-106-planning-instrument-boundary
m1-inn-107-nineteenth-batch-acceptance-runbook
m1-inn-114-quasirealtime-closed-bar-entry-planning
m1-inn-115-closed-bar-source-runner-bridge
m1-inn-116-multisymbol-data-inventory
m1-inn-117-quasirealtime-entry-acceptance-runbook
```

如果远端和本地 Git ref namespace 明确支持目录型分支，也可以使用 `m1/inn-15-contracts` 这种形式。当前本地执行分支使用 hyphen form，便于 CLI 和 Multica issue ID 对齐。

每个分支必须满足：

- 只修改 issue 负责范围内的文件。
- 需要改 contract 时先提交 CCR，不能直接私改。
- 交付时说明测试命令和结果。
- 交付后在对应 Multica issue 留中文摘要，并显式写明 `Activity Actor`。

## 1.1 Activity Attribution Rules

所有新建的 Multica issue、comment、work order、session break 和状态恢复记录必须区分“活动创建方”和“批准者”。

- 主会话编排、review、merge、归档或代写 issue/comment 时使用 `Activity Actor: Main Session Codex`。
- Multica 架构 Lead 分身写治理记录时使用 `Activity Actor: ict-architecture-lead`。
- 执行 Agent 写交付或 blocker 时使用自身 agent 名称，例如 `Activity Actor: ict-trading-flow`。
- 用户明确批准或做业务裁决时使用 `Approved By: User`，不要把用户名称写成自动化活动作者。

## 2. Shared Acceptance

所有 M1 issue 必须满足：

- 领域命名符合 `docs/domain_dictionary.md`。
- 边界符合 `docs/bounded_contexts.md`。
- 跨 context 对象符合 `docs/m1/contracts.md`。
- Agent 协作符合 `docs/m1/agent_collaboration_model.md`。
- 不能新增 detector 直接下单、setup 直接下单或绕过 risk 的路径。

## 3. Work Order INN-16

Title: `[M1][LEAD] 架构 Lead 工作台账与决策同步`

Owner: `Main Session Codex` + `ict-architecture-lead`

Branch: `m1-inn-16-lead-ledger` 或当前治理分支

### 3.1 Goal

维护 M1 架构台账、决策、Multica issue 状态、work order 和 handoff，使用户、主会话和 Multica agents 可以从 Multica 和仓库恢复上下文。

### 3.2 Write Scope

- `docs/m1/`
- `docs/session_breaks/`
- Multica issue comments / status

### 3.3 Forbidden

- 不替执行 Agent 直接改实现代码。
- 不把未裁决想法写成 contract 事实。
- 不记录 token、secret 或验证码。

### 3.4 Acceptance

- 关键决策有仓库文档记录。
- Multica issue 状态与仓库事实不冲突。
- 下一次 session 可以从最新 session break 恢复。

## 4. Work Order INN-15

Title: `[M1][CONTRACT] 定义 MarketStructureEvent 与 MarketStateSnapshot`

Owner: Architecture Lead + `ict-market-structure`

Branch: `m1-inn-15-contracts`

### 4.1 Goal

定义 detector layer 输出契约和 `MarketStateSnapshot` 初版，形成 Trading Flow、QA Replay 和后续实现 Agent 的共同输入。

### 4.2 Inputs

- `docs/domain_dictionary.md`
- `docs/bounded_contexts.md`
- `docs/m1/contracts.md`
- `src/ict_trader/pda_engine/`
- `src/ict_trader/entry_engine/base.py`

### 4.3 Write Scope

- `docs/m1/contracts.md`
- `docs/m1/model_landing_plan.md`
- 代码迁移计划文档
- 必要时新增模型 skeleton，但需要先由 `Main Session Codex` 确认

### 4.4 Forbidden

- 不让 Trading Flow 读取 detector 私有结构。
- 不把旧 `AtomSnapshot` 当作长期 contract 名称。
- 不把 detector event 直接称为 signal 或 order。

### 4.5 Acceptance

- `MarketStructureEvent` 包含 event family、event type、direction、status、时间、价格区域、source refs、quality flags。
- `MarketStateSnapshot` 能承载 Unicorn 所需 FVG、breaker、MSS/BOS、displacement、liquidity sweep、BSL/SSL。
- QA 可以基于 snapshot 写 replay fixture 断言。
- Flow 可以基于 snapshot + plan 生成或拒绝 `SetupDecision`。

## 5. Work Order INN-11

Title: `[M1][STRUCTURE] 用 market_structure 替代 pda_engine 语义`

Owner: `ict-market-structure`

Branch: `m1-inn-11-market-structure`

### 5.1 Goal

建立 `src/ict_trader/market_structure/` layer，用统一事件协议包装或迁移现有 `pda_engine`、`structure_engine`、`liquidity_engine` 和相关 detector 输出。

### 5.2 Inputs

- `docs/m1/contracts.md`
- `src/ict_trader/pda_engine/`
- `src/ict_trader/structure_engine/`
- `src/ict_trader/liquidity_engine/`
- `tests/unit/pda/`

### 5.3 Write Scope

- `src/ict_trader/market_structure/`
- 必要的 compatibility re-export
- `tests/unit/market_structure/`

### 5.4 Forbidden

- 不实现 setup。
- 不生成 `TradeCandidate`。
- 不生成 `OrderIntent`。
- 不调用 LLM。

### 5.5 Acceptance

- 至少能把 M1 required event set 投影成 `MarketStructureEvent`。
- 旧 detector 测试不被破坏。
- 新测试覆盖 FVG、breaker、MSS/BOS、liquidity pool/sweep 的 event projection。
- 文档说明 legacy `pda_engine` 的兼容边界。

## 6. Work Order INN-14

Title: `[M1][FLOW] 打通 Unicorn 从 SetupDecision 到 OrderIntent 的交易链路`

Owner: `ict-trading-flow`

Branch: `m1-inn-14-unicorn-flow`

### 6.1 Goal

基于 `MarketStateSnapshot` 和 `TradingPlan`，确定性生成或拒绝 Unicorn `SetupDecision`，再形成 `TradeCandidate`、`RiskDecision` 和 `OrderIntent`。

### 6.2 Inputs

- `docs/m1/contracts.md`
- `docs/bounded_contexts.md`
- `src/ict_trader/entry_engine/`
- `src/ict_trader/setup_engine/`
- `src/ict_trader/risk_engine/`
- `src/ict_trader/order_engine/`

### 6.3 Write Scope

- `src/ict_trader/setup_engine/`
- `src/ict_trader/entry_engine/` 或未来 `src/ict_trader/setups/`
- `src/ict_trader/risk_engine/`
- `src/ict_trader/order_engine/`
- 对应 tests

### 6.4 Forbidden

- 不直接读取 detector 私有结构。
- 不绕过 `TradingPlan`。
- 不绕过 `RiskDecision` 创建可提交订单。
- 不调用 LLM。

### 6.5 Acceptance

- 给定 fixture snapshot 和 plan，可稳定生成 `SetupDecision`。
- plan 不允许或 bias 为 neutral 时 fail closed。
- 风控拒绝时没有 `ready` / `submitted` `OrderIntent`。
- 输出对象能追溯到 evidence refs。

## 7. Work Order INN-13

Title: `[M1][REPLAY] 创建 Unicorn replay 验收场景`

Owner: `ict-qa-replay`

Branch: `m1-inn-13-replay`

### 7.1 Goal

建立一条 M1 replay acceptance scenario，覆盖 detector event、snapshot、setup、candidate、risk、order、position 和 review skeleton。

### 7.2 Inputs

- `docs/m1/contracts.md`
- `tests/integration/test_e2e_setup_pipeline.py`
- `tests/fixtures/`
- future `market_structure` projections

### 7.3 Write Scope

- `tests/`
- `tests/fixtures/`
- replay acceptance tooling
- `docs/m1/acceptance_scenarios.md`

### 7.4 Forbidden

- 不修改领域命名。
- 不为了通过测试而改变 business semantics。
- 不私改 contract 字段。

### 7.5 Acceptance

- 一条命令可运行 M1 replay acceptance。
- 失败输出能定位到 detector、snapshot、setup、risk、order、position 或 review。
- 至少覆盖 bullish Unicorn happy path 和 neutral no-trade path。

## 8. Work Order INN-12

Title: `[M1][CCR] 管理 Contract Change Request 队列`

Owner: Architecture Lead

Branch: `m1-inn-12-ccr`

### 8.1 Goal

集中管理跨 context contract 变更，避免执行 Agent 私改边界。

### 8.2 Inputs

- `docs/m1/contracts.md`
- `docs/m1/work_orders.md`
- implementation blocker
- replay acceptance failures

### 8.3 Write Scope

- `docs/m1/contract_change_requests.md`
- 相关 ADR
- 接受后同步更新 `contracts.md` 和受影响 issue

### 8.4 Forbidden

- 不接受没有影响范围的字段新增。
- 不接受为了快速通过单个测试而破坏主链路不变量。

### 8.5 Acceptance

- 每个 accepted / rejected / deferred 变更有理由。
- 受影响 work order 和测试有同步说明。
- 没有实现 Agent 直接私改 contract。

## 9. Launch Sequence

第一批已完成：

1. `INN-15` contract baseline。
2. `INN-12` CCR baseline。
3. `docs/m1/model_landing_plan.md`。
4. `INN-11` market_structure projection。
5. `INN-13` detector / snapshot replay gate 与 full-flow replay gate。
6. `INN-14` Unicorn trading flow 到 `OrderIntent`。

第二批已完成：

1. `INN-17` 补齐 `PositionState` / `TradeReview` 最小 lifecycle。
2. `INN-18` 补齐 lifecycle replay gate。
3. `INN-19` 收口 planning / entry dependency 和 legacy `Setup` 兼容边界。

第三批已完成：

1. `INN-21` 先固化 HTF profile / narrative / `TradingPlan` 输入边界。
2. `INN-22` 在 `INN-21` 后接入 OTE 第二候选 setup 最小链路。
3. `INN-23` 在 `INN-22` 后补 OTE replay gate 与 M1 runbook。

第四批已完成：

1. `INN-25` 建立 deterministic replay data source 与 fixture hydration，PR #14 merged，`main@4623b5105cc6285bd1e8b000208b2aa8743c085b`。
2. `INN-26` 裁决 `ExecutionReport` / paper-sim fill contract，`CCR-0002` accepted，PR #15 merged，`main@dba6e46fcd3e859ba500d7d8b53b8982c2bac931`。
3. `INN-27` 实现 internal deterministic paper-sim execution boundary，PR #16 merged，`main@88f309881fa32f375c83c7166b01909c851d4bb1`。
4. `INN-28` 补 replay observability 与第四批 runbook gate，PR #17 merged，`main@6c9d8a378d1f93d330704e7fa4c4ea95e8e48578`。

第五批启动顺序：

1. `INN-30` 先固化 structured profile / narrative 到 `TradingPlan` 的 deterministic builder 和 fail-closed gate，不调用外部 LLM。
2. `INN-31` 在 `INN-30` 后扩展本地 historical market data ingestion 边界，只接版本化本地 JSON / CSV / manifest，不接外部源。
3. `INN-32` 已启动治理工作并接受 `CCR-0003`，裁决 future broker adapter 到 `ExecutionReport` 的 projection boundary；不实现 TV paper broker、Tradovate、live broker 或任何外部 API。
4. `INN-33` 最后启动，依赖 `INN-30` / `INN-31` 并读取 `INN-32` / `CCR-0003` 结论，收口第五批 regression matrix 和 readiness runbook。

本批暂不启动外部 LLM narrative pipeline、TV paper broker、live broker、外部行情源或真实订单。原因是 M1 已有 deterministic data、paper-sim execution 和 observability gate，下一步风险不在于继续接外部依赖，而在于先让 profile / narrative / data ingestion / broker projection 的边界可测试、可审查、可回滚。

第五批完成事实：

- PR #19 merged：`INN-30` -> `main@8d870764369d166fa85586ab2a580333bfca2273`。
- PR #20 merged：`INN-31` -> `main@390757b9530a8da30e0cfb7c899545ec05c8435f`。
- PR #21 merged：`INN-32` -> `main@5e3c7414b999ac12760cc531db857543045159fb`。
- PR #22 merged：`INN-33` -> `main@5866809f3df902876e102f5c553a738dcda39bd5`。
- PR #23 merged：fifth-batch completion session break -> `main@a28664e4f9b4bf200ced70ee9c617a2e8f41bf7c`。
- PR #24 merged：Multica activity attribution rule -> `main@56b86bef4602ebc4335c9b801f113df148c155c4`。
- 第五批最终 readiness command：`python -m pytest tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance` -> 103 passed；保留既有 `asyncio_mode` warning。

第六批完成事实：

1. `INN-34`：由 `ict-architecture-lead` 收口第五批事实、规划第六批 work orders、创建 backlog issues 和 handoff，不改 production code。
2. `INN-35`：由 `ict-trading-flow` 建立 fake / recorded external LLM response boundary gate；PR #26 merged。
3. `INN-36`：由 `ict-qa-replay` 建立 recorded external market data import boundary；PR #27 merged。
4. `INN-37`：由 `ict-trading-flow` 建立 fake broker adapter evidence projection gate；PR #28 merged。
5. `INN-38`：由 `ict-qa-replay` 最后收口第六批 focused regression matrix、activation runbook 和后续 go / no-go gate；readiness command 146 passed。

第六批仍未授权真实 external LLM、live feed、MCP realtime、broker feed、TV paper broker、Tradovate、live broker、external API、token、secret、broker account、captcha、交易权限或真实订单。下一批 issue 仍必须由用户批准并由 `Main Session Codex` 完成编排确认后，才允许从 `backlog` 切到 `todo`。

第七批完成状态：

1. `INN-39`：由 `ict-architecture-lead` 收口第六批事实、规划第七批 work orders、创建 backlog issues 和 handoff，不改 production code。
2. `INN-40`：由 `ict-trading-flow` 完成 fake / recorded LLM multi-response fixture、provider-agnostic envelope 和 rejection taxonomy；PR #33 merged as `main@e532e06dd3fee65140a12a9366ec1899cee81dff`。
3. `INN-41`：由 `ict-qa-replay` 完成 recorded market data multi-symbol / multi-timeframe / session manifest matrix；PR #34 merged as `main@970c3b0572cb11daf096f2e92a942c36da1f61e7`。
4. `INN-42`：由 `ict-trading-flow` 完成 fake broker non-fill lifecycle、single-report partial fill guard 和 `raw_ref` leak guard；PR #36 merged as `main@e541835e370cfdef401fb3ecb9a8cbe0517e7cb8`。
5. `INN-43`：由 `ict-qa-replay` 完成第七批 focused regression matrix、offline activation runbook 和下一阶段 go / no-go；PR #37 merged as `main@b17cd4cfadc93fced434a72069999dbf7c22c05e`。
6. 第七批 completion handoff 已合入 `main@9f99a5038788339f9966040cd73718fa92debb1e`；主会话 pre-eighth-batch stage archive PR #39 已合入 `main@7a91f78b687b32982bb701f78d39a020c8559ae5`。当前 readiness baseline：`python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance -q` -> `171 passed`，保留 1 个既有 `asyncio_mode` warning。

第八批完成状态：

1. `INN-44`：由 `ict-architecture-lead` 收口第七批完成态并规划第八批 offline candidate work orders；PR #40 merged as `main@b4db3047a255f658c6b99fdcb8d1584245b02f2f`。
2. `INN-45`：由 `ict-trading-flow` 完成 offline LLM prompt / response orchestration harness，只使用 fake / recorded local payload，不调用 provider；PR #42 merged as `main@a5ee5098761948025687d893807fdc2e7c7f0907`。
3. `INN-46`：由 `ict-qa-replay` 完成 recorded vendor market data payload normalization / manifest hardening，只使用版本化本地 payload，不接 live / network feed；PR #43 merged as `main@61ac636de77f65db1c642f8ebca954d1bae1ec1c`。
4. `INN-47`：由 `ict-trading-flow` 完成 fake broker command / lifecycle projection hardening，只使用 fake adapter-local evidence，不接 TV paper broker、Tradovate、live broker 或真实订单；PR #44 merged as `main@fd07875de2df7ba9cf79c1190e34c6c8f443407a`。
5. `INN-48`：由 `ict-qa-replay` 完成第八批 focused regression matrix 与 offline activation runbook，最后收口 `INN-45` / `INN-46` / `INN-47` 的本地证据；PR #46 merged as `main@35fb613bb59170797069bed12c205836e2720773`。

第八批 readiness command：

```bash
python -m pytest tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance -q
```

主线 post-merge result：`186 passed, 1 warning`。保留 warning 是既有 `PytestConfigWarning: Unknown config option: asyncio_mode`。

第八批仍未授权真实 external LLM、live / network market data、MCP realtime、broker feed、TV paper broker、Tradovate、live broker、external API / feed、token、secret、broker account、captcha、交易权限或真实订单。当前不需要新增 CCR；若任何下一批 issue 需要新增 `ProfileNarrativeInput`、`MarketNarrative`、`TradingPlan`、`CandleSeries`、`MarketStateSnapshot`、`ExecutionReport`、`PositionState` 或 `TradeReview` 字段，或改变状态语义，必须先提交 CCR。

第八批 issue 状态：

| Issue | Issue ID | Owner | Branch | Current Status |
| --- | --- | --- | --- | --- |
| `INN-45` | `b545b716-09cd-410d-8e69-6d1c7bbfe0d9` | `ict-trading-flow` | `m1-inn-45-offline-llm-orchestration-harness` | `done`; PR #42 merged |
| `INN-46` | `84b605d4-9729-40e8-bc61-2388ca51bc5f` | `ict-qa-replay` | `m1-inn-46-recorded-vendor-data-normalization` | `done`; PR #43 merged |
| `INN-47` | `7be4be65-65db-4c04-8295-1ccbd05d6836` | `ict-trading-flow` | `m1-inn-47-fake-broker-command-lifecycle` | `done`; PR #44 merged |
| `INN-48` | `88f9ead5-1165-427c-985d-224d0f1628eb` | `ict-qa-replay` | `m1-inn-48-eighth-batch-regression-readiness` | `done`; PR #46 merged |

Parallel guard for `INN-45` / `INN-46` was enforced by `Main Session Codex`: `INN-45` owned LLM / planning harness code and focused unit tests only; `INN-46` owned recorded data pipeline / replay fixtures and focused unit tests only. Shared runbook, acceptance matrix, work order and workspace documents were reserved for `INN-48` or main-session ledger updates.

## 10. Work Order INN-17

Title: `[M1][LIFECYCLE] 打通 PositionState 与 TradeReview 最小生命周期`

Owner: `ict-trading-flow`

Issue ID: `849e30a6-edb1-4d91-833c-a09d4ebc703b`

Status: done

Branch: `m1-inn-17-position-review-lifecycle`

### 10.1 Goal

在 M1 Unicorn flow 已能生成 `OrderIntent` 的基础上，补齐最小 `PositionState` 与 `TradeReview` lifecycle，使 replay / paper 环境可以表达从订单意图到持仓状态再到复盘骨架的闭环。

### 10.2 Inputs

- `docs/m1/contracts.md`
- `docs/m1/acceptance_scenarios.md`
- `src/ict_trader/order_engine/`
- `src/ict_trader/trade_manager/`
- `tests/fixtures/m1_unicorn_replay.py`

### 10.3 Write Scope

- `src/ict_trader/trade_manager/`
- 必要的 lifecycle model / factory
- 对应 unit tests

### 10.4 Forbidden

- 不提交真实 broker order。
- 不改变 detector、setup、candidate、risk、order contract。
- 不绕过 `OrderIntent` 或 `RiskDecision` 创建持仓。
- 不实现复杂绩效归因。

### 10.5 Acceptance

- `OrderIntent.ready` 可以进入 planned / submitted / open / closed lifecycle。
- `OrderIntent.rejected` 或 non-approved risk 不得生成 open position。
- `TradeReview` 必须能追溯 `TradingPlan`、`SetupDecision`、`TradeCandidate`、`RiskDecision`、`OrderIntent` 和 `PositionState`。
- 如发现 contract 字段不足，必须先提交 CCR，不得在实现里私加跨 context 字段。

## 11. Work Order INN-18

Title: `[M1][REPLAY] 增加 PositionState/TradeReview lifecycle replay gate`

Owner: `ict-qa-replay`

Issue ID: `9a8d9dff-5621-4afe-99c9-c96fb281409c`

Status: done

Branch: `m1-inn-18-lifecycle-replay-gate`

### 11.1 Goal

在现有 Unicorn full-flow replay gate 基础上，新增 lifecycle replay gate，覆盖 `OrderIntent -> PositionState -> TradeReview`，让 M1 replay 能定位 position / review 阶段失败。

### 11.2 Inputs

- `docs/m1/contracts.md`
- `docs/m1/acceptance_scenarios.md`
- `tests/acceptance/test_m1_unicorn_full_flow_replay_gate.py`
- `tests/fixtures/m1_unicorn_replay.py`
- `INN-17` lifecycle 实现交付物

### 11.3 Write Scope

- `tests/acceptance/`
- `tests/fixtures/`
- `docs/m1/acceptance_scenarios.md`

### 11.4 Forbidden

- 不修改领域命名。
- 不为了通过测试而改变 business semantics。
- 不私改 `PositionState` / `TradeReview` contract。

### 11.5 Acceptance

- 一条命令可以运行 detector / snapshot / setup / risk / order / position / review 的完整 replay gate。
- 断言失败信息必须能区分 `[position]` 与 `[review]` 阶段。
- replay 不读取 legacy detector 私有结构，也不构造 contract 外字段。

## 12. Work Order INN-19

Title: `[M1][CLEANUP] 收口 planning/entry 依赖与 legacy Setup 命名边界`

Owner: `ict-trading-flow`

Issue ID: `c264a03f-aa3c-45f8-9f47-c7d95d2c79d9`

Status: done

Branch: `m1-inn-19-planning-entry-cleanup`

### 12.1 Goal

在第一批 M1 主链路合入后，清理 planning / setup / entry / order 之间的依赖和命名边界，确保新代码继续以 `TradingPlan -> SetupDecision -> TradeCandidate -> RiskDecision -> OrderIntent` 为唯一主链路。

### 12.2 Inputs

- `docs/m1/contracts.md`
- `docs/bounded_contexts.md`
- `docs/m1/model_landing_plan.md`
- `src/ict_trader/planning/`
- `src/ict_trader/setup_engine/`
- `src/ict_trader/entry_engine/`
- `src/ict_trader/order_engine/`
- 现有 unit / acceptance tests

### 12.3 Write Scope

- dependency import audit
- legacy `entry_engine.Setup` compatibility 边界说明或 adapter tests
- planning / entry / setup 相关 unit tests
- 必要的小范围文档更新

### 12.4 Forbidden

- 不改 `MarketStructureEvent` 或 `MarketStateSnapshot` contract。
- 不新增 setup model。
- 不新增 broker execution 能力。
- 不做大目录迁移。

### 12.5 Acceptance

- `entry_engine` 不直接读取 detector 私有模型。
- `entry_engine` 不创建 `ready` / `submitted` `OrderIntent`。
- `setup_engine` 不绕过 `TradingPlan`。
- 现有 M1 replay gates 继续通过。

## 13. Work Order INN-20

Title: `[M1][LEAD] 收口第二批并规划第三批 work orders`

Owner: Architecture Lead

Issue ID: `fa081673-26c5-4d12-85ca-41b49479c816`

Status: done

Branch: `m1-inn-20-third-batch-work-orders`

### 13.1 Goal

更新第二批完成状态，裁决第三批 M1 work orders，并把第三批 issue 保持在 backlog，不自动触发实现 Agent。

### 13.2 Write Scope

- `docs/m1/work_orders.md`
- `docs/m1/multica_workspace.md`
- `docs/m1/architecture_lead_memory.md`
- `docs/m1/model_landing_plan.md`
- `docs/session_breaks/`
- Multica issue comments / status

### 13.3 Forbidden

- 不改生产代码。
- 不直接启动第三批实现 Agent。
- 不私改跨 context contract；如第三批实施中需要 contract 变化，先记录 CCR / ADR。

### 13.4 Acceptance

- `INN-17`、`INN-18`、`INN-19` 在台账中标记 done。
- 第三批 work orders 明确 owner、branch、write scope、forbidden scope、验收标准和启动顺序。
- 如创建第三批 issues，状态保持 backlog。
- 在 `INN-20` 写回中文决策摘要和验证结果。

## 14. Work Order INN-21

Title: `[M1][PLAN] 固化 HTF profile/narrative 到 TradingPlan 输入边界`

Owner: Architecture Lead + `ict-trading-flow`

Issue ID: `cf501af4-db8d-4637-86e1-9540c99650bc`

Status: done

Branch: `m1-inn-21-plan-input-boundary`

### 14.1 Goal

在扩展 OTE 或 paper execution 前，先固化 `WeeklyProfile`、`DailyProfile`、`SessionState`、`MarketRegime`、`MarketNarrative` 到 `TradingPlan` 的输入边界，让 setup flow 只消费可校验的 plan，不直接读取 LLM 文本或 detector 私有状态。

### 14.2 Inputs

- `docs/m1/contracts.md`
- `docs/bounded_contexts.md`
- `docs/domain_dictionary.md`
- `src/ict_trader/planning/`
- `src/ict_trader/market_state/`
- `tests/unit/planning/`
- 现有 Unicorn replay gates

### 14.3 Write Scope

- 明确 profile / narrative / plan 的 contract-facing 字段和 fail-closed 规则。
- 必要的 `planning` model / builder / validation tests。
- 必要的小范围文档更新。

### 14.4 Forbidden

- 不实现完整 LLM narrative pipeline。
- 不调用外部 LLM 或 broker。
- 不新增 setup model。
- 不改变 detector / snapshot contract，除非先提交并接受 CCR。

### 14.5 Acceptance

- `TradingPlan` 可以从结构化 narrative / profile 输入生成或拒绝。
- `draw_on_liquidity` 若为 `EntityRef` 必须能在 snapshot 中解析；无法解析时 fail closed。
- neutral / no-trade / session 不允许时不得进入 setup confirmation。
- 既有 Unicorn lifecycle replay gate 继续通过。

## 15. Work Order INN-22

Title: `[M1][OTE] 打通 OTE 第二候选 setup 最小链路`

Owner: `ict-trading-flow`

Issue ID: `b41b6e27-01f7-4380-b891-d6b43c051399`

Status: done

Branch: `m1-inn-22-ote-min-flow`

### 15.1 Goal

在 `TradingPlan` 输入边界稳定后，把 OTE 作为 M1 第二候选 setup 接入 contract-facing 主链路：

```text
MarketStateSnapshot + TradingPlan
  -> SetupDecision(OTE)
  -> TradeCandidate
  -> RiskDecision
  -> OrderIntent
```

### 15.2 Inputs

- `docs/m1/contracts.md`
- `docs/m1/work_orders.md`
- `src/ict_trader/setup_engine/`
- `src/ict_trader/entry_engine/`
- `src/ict_trader/planning/`
- `src/ict_trader/risk_engine/`
- `src/ict_trader/order_engine/`
- existing legacy `entry_engine.ote` tests

### 15.3 Write Scope

- 新增 contract-facing OTE `SetupDecision` 判定。
- 新增 OTE `TradeCandidate` builder 或最小 adapter。
- 复用现有 `RiskDecision` 与 `OrderIntent` gate。
- 对应 unit tests。

### 15.4 Forbidden

- 不重写 legacy `OTEEntryDetector`。
- 不读取 `pda_engine` / detector 私有模型作为 M1 主链路输入。
- 不提交 paper / live broker order。
- 不改变 Unicorn flow 语义。
- 不改变 `MarketStructureEvent` 或 `MarketStateSnapshot` contract，除非先提交并接受 CCR。

### 15.5 Acceptance

- `TradingPlan.allowed_setups=[OTE]` 且 snapshot 含 `ote_zone`、反应区和目标流动性时，可生成 OTE `SetupDecision.confirmed`。
- 缺 plan、方向不允许、缺 `ote_zone` 或缺目标流动性时 fail closed。
- 风控拒绝时不得生成 `ready` / `submitted` `OrderIntent`。
- legacy `entry_engine.ote` 只能作为 compatibility，不成为可下单信号。
- 既有 Unicorn lifecycle replay gate 继续通过。

## 16. Work Order INN-23

Title: `[M1][REPLAY] 增加 OTE replay gate 与 M1 运行手册`

Owner: `ict-qa-replay`

Issue ID: `707fed73-5b71-4da1-8aa2-f347ac3313b1`

Status: done

Branch: `m1-inn-23-ote-replay-runbook`

### 16.1 Goal

在 OTE contract-facing flow 可运行后，补 OTE replay acceptance gate，并新增 M1 runbook，记录本阶段如何运行 Unicorn / OTE gates、如何判断失败阶段、如何恢复 issue 状态。

第三批在 paper execution / data ingestion / runbook 三者中选择 runbook：paper execution 和数据接入先后置，避免在 OTE 与 plan 输入边界稳定前扩大外部依赖。

### 16.2 Inputs

- `docs/m1/acceptance_scenarios.md`
- `docs/m1/work_orders.md`
- `tests/acceptance/`
- `tests/fixtures/`
- `INN-21` / `INN-22` 交付物

### 16.3 Write Scope

- OTE replay fixture。
- OTE acceptance gate。
- `docs/m1/acceptance_scenarios.md` 更新。
- 新增或更新 M1 runbook 文档。

### 16.4 Forbidden

- 不修改 production flow 语义来迁就测试。
- 不读取 legacy detector 私有结构。
- 不接真实 broker、paper broker 或外部行情源。
- 不新增 data ingestion pipeline。

### 16.5 Acceptance

- 一条命令可以运行 OTE replay gate，覆盖 `snapshot -> plan -> setup -> candidate -> risk -> order -> position -> review`。
- 断言失败信息必须能区分 `[snapshot]`、`[plan]`、`[setup]`、`[risk]`、`[order]`、`[position]`、`[review]`。
- runbook 记录 Unicorn / OTE gates、常用测试命令、issue 启动 gate 和禁止事项。
- 既有 Unicorn lifecycle replay gate 继续通过。

## 17. Work Order INN-24

Title: `[M1][LEAD] 收口第三批并规划第四批 work orders`

Owner: Architecture Lead / `ict-architecture-lead`

Issue ID: `f97d3b39-8bb8-4a62-b2a3-9725d134e5c2`

Status: done

Branch: `m1-inn-24-fourth-batch-work-orders`

### 17.1 Goal

更新第三批完成状态，裁决第四批 M1 work orders，并把第四批 issues 保持为 backlog，不自动触发实现 Agent。

### 17.2 Write Scope

- `docs/m1/work_orders.md`
- `docs/m1/multica_workspace.md`
- `docs/m1/architecture_lead_memory.md`
- `docs/m1/model_landing_plan.md`
- `docs/m1/contract_change_requests.md`
- `docs/session_breaks/`
- Multica issue comments / status

### 17.3 Forbidden

- 不改生产代码。
- 不直接启动第四批实现 Agent。
- 不私改跨 context contract；paper-sim execution 先通过 `CCR-0002` 裁决。
- 不接 live broker、TV paper broker、外部行情源或外部 LLM。

### 17.4 Acceptance

- `INN-21`、`INN-22`、`INN-23` 在台账中标记 done，main 为 `84d0f2b`。
- 第四批 work orders 明确 owner、branch、write scope、forbidden scope、验收标准和启动顺序。
- 第四批 issues 创建后保持 backlog 且未分配执行 Agent。
- 在 `INN-24` 写回中文决策摘要和验证结果。

## 18. Work Order INN-25

Title: `[M1][DATA] 建立 deterministic replay data source 与 fixture hydration`

Owner: `ict-qa-replay`，必要时由 `ict-market-structure` 审查 snapshot / detector 输入边界

Issue ID: `1c6e9845-1ac3-4563-9356-981dd5004e9e`

Status: done

Branch: `m1-inn-25-deterministic-replay-data`

### 18.1 Goal

在进入 paper-sim execution 前，先建立可复现、可版本化的本地 replay data source，让 M1 gates 不依赖 TradingView、live feed、外部 MCP 或手写 snapshot fixture 的隐式假设。

### 18.2 Inputs

- `docs/m1/contracts.md`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`
- `src/ict_trader/data_pipeline/`
- `src/ict_trader/market_structure/`
- `src/ict_trader/market_state/`
- `tests/fixtures/`
- 现有 Unicorn / OTE replay gates

### 18.3 Write Scope

- 定义本地 deterministic replay candle fixture source。
- 将 fixture hydration 明确到 `Candle` / `CandleSeries` / `MarketStructureEvent` / `MarketStateSnapshot` 的可追溯路径。
- 为 Unicorn 和 OTE gates 提供可复现输入来源或 fixture builder。
- 更新 acceptance scenario / runbook 中的数据来源说明。

### 18.4 Forbidden

- 不接 live TradingView、broker feed、MCP 实时源或外部数据库。
- 不改 setup / risk / order / position 业务语义。
- 不新增 paper broker 或 execution contract。
- 不让 replay fixture 读取 legacy detector 私有状态来绕过 `MarketStateSnapshot`。

### 18.5 Acceptance

- 一条命令可以从本地 fixture source hydrate replay 输入，并继续通过 Unicorn / OTE lifecycle gates。
- fixture source 必须可版本化、确定性、无网络依赖。
- snapshot-visible `EntityRef` 仍必须能在 `active_events + recent_events` 解析。
- 失败信息能区分 data hydration、snapshot、plan、setup、risk、order、position、review。

### 18.6 Merge / Verification

- PR #14 merged on 2026-05-01: `[M1][DATA] Add deterministic replay data source`。
- Merge commit: `4623b5105cc6285bd1e8b000208b2aa8743c085b`。
- Verification recorded by `ict-qa-replay`: `python -m pytest tests/acceptance` -> 15 passed；`python -m pytest tests/unit/data_pipeline` -> 14 passed；focused market_state / trading_flow / trade_manager / planning tests -> 38 passed；`git diff --check` passed。保留既有 `asyncio_mode` warning，环境缺少 `black` / `ruff`。

## 19. Work Order INN-26

Title: `[M1][CCR] 裁决 ExecutionReport / paper-sim fill contract`

Owner: Architecture Lead / `ict-architecture-lead`

Issue ID: `c11836ae-209d-4b30-bd06-037d83c299b0`

Status: done

Branch: `m1-inn-26-execution-report-ccr`

### 19.1 Goal

在实现 paper-sim execution 前，先把 `OrderIntent -> ExecutionReport / fill -> PositionState` 的跨 context contract 写成 CCR / ADR，并由用户业务裁决和 `Main Session Codex` 集成确认。

### 19.2 Inputs

- `docs/m1/contracts.md`
- `docs/m1/contract_change_requests.md`
- `docs/m1/work_orders.md`
- `docs/m1/acceptance_scenarios.md`
- `src/ict_trader/order_engine/`
- `src/ict_trader/trade_manager/`
- existing `adapters/broker` compatibility code

### 19.3 Write Scope

- 补全 `CCR-0002`，描述 `ExecutionReport` / fill / paper-sim execution boundary，并提交用户业务裁决和 `Main Session Codex` 集成确认。
- 裁决 `ExecutionReport` 与 `PositionState`、`OrderIntent` 的引用关系。
- 如接受，更新 `contracts.md`、work order、acceptance scenario 和必要 ADR。
- 明确 replay fill 与 future broker fill 的兼容边界。

### 19.4 Forbidden

- 不实现 paper-sim executor。
- 不接 TV paper broker、live broker 或外部 broker API。
- 不修改生产 flow 代码。
- 不绕过用户业务裁决和 `Main Session Codex` 集成确认直接更改 contract。

### 19.5 Acceptance

- `CCR-0002` 有明确 status、impact、compatibility 和 test plan。
- 若 `Accepted`，`contracts.md` 明确 `ExecutionReport` / fill 的最小字段、状态和禁止路径。
- 若 `Deferred` 或 `Rejected`，paper-sim execution issue 必须保持不可启动或调整 scope。
- 不留下 open contract ambiguity 给实现 Agent 自行解释。

### 19.6 Current Decision Package

- `CCR-0002` 已由主架构师于 2026-05-01 裁决为 `Accepted`。
- `docs/m1/contracts.md` 已写入最小 `ExecutionReport` contract。
- `docs/ADR/006-execution-report-paper-sim-boundary.md` 已更新为 `Accepted`。
- `INN-25` 已完成并集成到 `main@4623b5105cc6285bd1e8b000208b2aa8743c085b`。
- PR #15 merged on 2026-05-02: `[M1][CCR] Accept ExecutionReport contract`。
- Merge commit: `dba6e46fcd3e859ba500d7d8b53b8982c2bac931`。
- Verification recorded by Architecture Lead: focused unit 30 passed、Unicorn / OTE lifecycle acceptance 7 passed、`git diff --check` passed，保留既有 `asyncio_mode` warning。

## 20. Work Order INN-27

Title: `[M1][EXECUTION] 打通 OrderIntent 到 paper-sim ExecutionReport/PositionState`

Owner: `ict-trading-flow`

Issue ID: `d4e35cb4-e4b9-45e1-87ab-ce049b7d3e53`

Status: done

Branch: `m1-inn-27-paper-sim-execution`

### 20.1 Goal

在 deterministic replay data source 和 `ExecutionReport` contract 裁决后，实现最小 paper-sim execution boundary，让 M1 可以在无真实 broker、无外部行情依赖的环境中表达：

```text
OrderIntent
  -> ExecutionReport / simulated fill
  -> PositionState
  -> TradeReview
```

### 20.2 Inputs

- `INN-25` deterministic replay data source 交付物
- `INN-26` `ExecutionReport` / fill contract 裁决
- `docs/ADR/006-execution-report-paper-sim-boundary.md`
- `docs/m1/contracts.md`
- `docs/m1/work_orders.md`
- `src/ict_trader/order_engine/`
- `src/ict_trader/trade_manager/`
- `tests/unit/trade_manager/`
- `tests/acceptance/`

### 20.3 Write Scope

- 新增或扩展 internal deterministic paper-sim executor。
- 将 approved `OrderIntent` 转成 contract-visible execution report / simulated fill。
- 通过 accepted contract 驱动 `PositionState` lifecycle，不绕过 `RiskDecision`。
- 覆盖 approved、rejected、cancelled、no-fill / invalidated 路径的 unit tests。

### 20.4 Forbidden

- 不接真实 broker、TV paper broker、Tradovate 或外部 API。
- 不新增 live order submission。
- 不改变 Unicorn / OTE setup 语义。
- 不在 accepted `ExecutionReport` contract 之外私加字段或状态。
- 不把 fill 语义塞进 `OrderIntent` status。

### 20.5 Acceptance

- `RiskDecision.approved` 且 `OrderIntent.ready` 才能进入 simulated execution。
- `RiskDecision.rejected`、`OrderIntent.rejected` 或 contract-invalid intent 不得生成 filled/open position。
- `PositionState.lifecycle_events` / `TradeReview` 能追溯 plan、setup、candidate、risk、order 和 execution report。
- Unicorn / OTE lifecycle replay gates 继续通过；新增 paper-sim gate 能定位 `[execution]`、`[position]`、`[review]`。

### 20.6 Merge / Verification

- PR #16 merged on 2026-05-02: `feat: add deterministic paper sim execution`。
- Merge commit: `88f309881fa32f375c83c7166b01909c851d4bb1`。
- Verification recorded by `ict-trading-flow`: `python -m pytest tests/acceptance` -> 18 passed；focused unit suite for trade_manager / trading_flow / planning / data_pipeline -> 56 passed；paper-sim focused gate -> 9 passed；`git diff --check` passed。保留既有 `asyncio_mode` warning，环境缺少 `ruff` / `black`。

## 21. Work Order INN-28

Title: `[M1][OBS] 增加 replay observability 与第四批 runbook gate`

Owner: `ict-qa-replay`

Issue ID: `b8156c84-8c5b-4d25-b371-5c35288b26f6`

Status: done

Branch: `m1-inn-28-replay-observability-runbook`

### 21.1 Goal

在 deterministic data source 和 paper-sim execution boundary 合入后，加固 M1 replay observability：让每次 replay / paper-sim gate 能输出可审查的阶段摘要、trace ids 和失败归因，方便用户和 `Main Session Codex` 判断是否可以继续推进外部 LLM 或真实 broker adapter。

### 21.2 Inputs

- `INN-25` deterministic replay data source 交付物
- `INN-27` paper-sim execution 交付物
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`
- `tests/acceptance/`
- `tests/fixtures/`

### 21.3 Write Scope

- 为 Unicorn / OTE / paper-sim replay gate 增加统一阶段 trace / audit summary。
- 在 runbook 记录如何读取 `[data]`、`[snapshot]`、`[plan]`、`[setup]`、`[risk]`、`[order]`、`[execution]`、`[position]`、`[review]` 失败。
- 明确 issue 启动 / 恢复 gate，避免错误触发实现 Agent。
- 必要的 acceptance / fixture 辅助断言。

### 21.4 Forbidden

- 不接外部日志平台、metrics backend、broker telemetry 或通知系统。
- 不调用 LLM 生成复盘解释。
- 不改变交易业务语义。
- 不新增 live monitoring。

### 21.5 Acceptance

- 新增或更新的 replay gate 能输出稳定、可断言的阶段摘要或 trace 对象。
- 失败前缀覆盖 `[data]`、`[execution]`，并保持既有阶段前缀兼容。
- runbook 记录第四批 gates、常用测试命令、issue activation gate 和禁止事项。
- 既有 Unicorn / OTE lifecycle gates 继续通过。

### 21.6 Merge / Verification

- PR #17 merged on 2026-05-02: `feat: add replay observability audit summary`。
- Merge commit: `6c9d8a378d1f93d330704e7fa4c4ea95e8e48578`。
- Verification recorded by `ict-qa-replay`: `pytest tests/acceptance` -> 22 passed；`pytest tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager` -> 57 passed；`python -m compileall src/ict_trader/replay tests/acceptance/test_m1_replay_observability_gate.py` -> passed。保留既有 `asyncio_mode` warning，环境缺少 `ruff` / `mypy`。

## 22. Work Order INN-29

Title: `[M1][LEAD] 收口第四批并规划第五批 work orders`

Owner: Architecture Lead / `ict-architecture-lead`

Issue ID: `5fdd3fdf-8b38-4136-8940-c96dc508348e`

Status: done

Branch: `m1-inn-29-fifth-batch-planning`

### 22.1 Goal

更新第四批完成状态，裁决第五批 M1 work orders，并把第五批 issues 保持为 `backlog`，不自动触发实现 Agent。

### 22.2 Write Scope

- `docs/m1/work_orders.md`
- `docs/m1/multica_workspace.md`
- `docs/m1/architecture_lead_memory.md`
- `docs/m1/contract_change_requests.md`
- `docs/m1/model_landing_plan.md`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`
- `docs/session_breaks/`
- Multica issue comments / status

### 22.3 Forbidden

- 不改生产代码。
- 不直接启动第五批实现 Agent。
- 不私改跨 context contract；broker projection 先通过 `INN-32` / `CCR-0003` 裁决。
- 不接 live broker、TV paper broker、外部行情源或外部 LLM。

### 22.4 Acceptance

- `INN-25`、`INN-26`、`INN-27`、`INN-28` 在台账中标记 done，main 为 `6c9d8a3`。
- 第五批 work orders 明确 owner、branch、write scope、forbidden scope、验收标准和启动顺序。
- 第五批 issues 创建后保持 `backlog`，且未通过 mention 或 status 触发实现 Agent。
- 在 `INN-29` 写回中文决策摘要、issue id 列表和验证结果。

## 23. Work Order INN-30

Title: `[M1][NARRATIVE] 固化结构化 profile/narrative 到 TradingPlan 生成 gate`

Owner: `ict-trading-flow`，Architecture Lead review contract boundary

Issue ID: `d540c537-3654-4c49-a039-dcd028d177f9`

Status: done

Branch: `m1-inn-30-structured-narrative-profile-gate`

### 23.1 Goal

把当前 fixture / 人工输入的 `MarketNarrative -> TradingPlan` 收敛为结构化、可校验、可 replay 的 deterministic profile / narrative pipeline。第五批只做本地 builder 和 fail-closed gate，不调用外部 LLM。

### 23.2 Inputs

- `docs/domain_dictionary.md`
- `docs/bounded_contexts.md`
- `docs/m1/contracts.md`
- `docs/m1/acceptance_scenarios.md`
- `src/ict_trader/planning/`
- `src/ict_trader/market_state/`
- `tests/unit/planning/`
- `tests/acceptance/`

### 23.3 Write Scope

- 在 `planning` 边界内补 deterministic profile / narrative builder 或 validator。
- 让 `TradingPlanBuildResult` 明确表达 accepted / rejected 和 rejection reasons。
- 校验 `draw_on_liquidity` 必须引用 snapshot-visible liquidity evidence。
- 为 Unicorn / OTE 构造可复现 narrative -> plan acceptance gate。
- 更新 acceptance scenario / runbook 中的 narrative / plan gate 说明。

### 23.4 Forbidden

- 不调用外部 LLM、LLM API、MCP 或知识库。
- 不写 prompt orchestration，不引入 agentic reasoning。
- 不改变 Unicorn / OTE setup、risk、order、execution 业务语义。
- 不接 broker、paper broker、live feed 或外部行情源。
- 不私改跨 context contract；字段不足时先提交 CCR。

### 23.5 Acceptance

- 给定 deterministic `MarketStateSnapshot` 和 explicit profile inputs，可以生成 valid `MarketNarrative` 与 `TradingPlan`。
- 缺少 direction、DOL 无法在 snapshot 内解析、allowed setup 与 plan 不一致、profile 输入冲突时必须 fail closed，并返回可审查 reasons。
- 新增 focused unit tests 覆盖 accepted / rejected plan build paths。
- 新增或更新 acceptance gate，能从 Unicorn / OTE replay fixture 跑过 narrative / plan builder 后再进入既有 setup / risk / order / execution path。
- 既有 `tests/acceptance` 和 focused planning / trading flow tests 继续通过。

### 23.6 Completion

`INN-30` 已由 `ict-trading-flow` 完成并通过主会话验收：

- 新增 deterministic `ProfileNarrativeInput -> MarketNarrative -> TradingPlanBuildResult -> TradingPlan` builder。
- `TradingPlanBuildResult` 显式表达 `accepted` / `rejected`、`narrative`、`plan` 和 rejection reasons。
- 新增 `M1-RP-008` structured narrative / plan acceptance gate，覆盖 Unicorn / OTE 进入既有 setup、risk、order、paper-sim execution 链路。
- 回归验证：`python -m pytest tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance` -> 86 passed；保留既有 `asyncio_mode` warning。

## 24. Work Order INN-31

Title: `[M1][DATA] 定义本地 historical market data ingestion 边界`

Owner: `ict-qa-replay`，必要时由 `ict-market-structure` review detector / snapshot 输入边界

Issue ID: `32a6c417-3e98-4ad3-8a3c-f53b0b8529ac`

Status: done

Branch: `m1-inn-31-market-data-ingestion-boundary`

### 24.1 Goal

在 `INN-25` deterministic replay fixture source 已稳定后，扩展本地 historical market data ingestion 边界，让 M1 可以从版本化本地 JSON / CSV / manifest 生成 canonical `CandleSeries`，并把数据质量失败明确归因到 `[data]`。

### 24.2 Inputs

- `INN-30` structured narrative / plan gate 交付物
- `docs/m1/contracts.md`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`
- `src/ict_trader/data_pipeline/`
- `src/ict_trader/market_state/`
- `tests/fixtures/replay_data/`
- `tests/unit/data_pipeline/`
- `tests/acceptance/`

### 24.3 Write Scope

- 定义本地 historical candle source / manifest / validation 边界。
- 将本地 JSON / CSV 或等价 fixture source 标准化为 `CandleSeries`。
- 校验 symbol、timeframe、timestamp 单调性、OHLC 合法性、timezone / session metadata 和 data quality errors。
- 更新 Unicorn / OTE replay fixture hydration，使其继续只消费 contract-visible candle / snapshot API。
- 更新 acceptance scenario / runbook 的 data ingestion 命令和失败归因。

### 24.4 Forbidden

- 不接 live TradingView、MCP、broker feed、外部数据库或网络下载。
- 不引入全量 backtest engine。
- 不改变 market structure、setup、risk、order、execution 业务语义。
- 不读取 legacy detector 私有结构绕过 `MarketStateSnapshot`。
- 不私改 `CandleSeries` / `MarketStateSnapshot` contract；字段不足时先提交 CCR。

### 24.5 Acceptance

- 本地 historical data source 可以确定性生成 `CandleSeries`，并能驱动 Unicorn / OTE replay gates。
- 数据质量错误必须 fail closed，并带 `[data]` 阶段说明，不得静默修正成可交易输入。
- 新增 focused unit tests 覆盖 valid source、缺字段、乱序 timestamp、非法 OHLC、symbol/timeframe 不一致等路径。
- 新增或更新 acceptance gate，证明本地 ingestion path 不依赖网络，也不读取 detector 私有状态。
- `tests/acceptance`、`tests/unit/data_pipeline` 和相关 planning / trading flow focused tests 继续通过。

### 24.6 Completion

`INN-31` 已由 `ict-qa-replay` 完成并通过主会话验收：

- 新增 `LocalHistoricalCandleSource` / `LocalHistoricalCandleDataset`，支持 versioned local manifest -> JSON / CSV candle files -> canonical `CandleSeries`。
- 数据质量错误通过 `LocalHistoricalDataError` fail closed，并统一输出 `[data]` 前缀。
- 新增本地 historical manifest、JSON / CSV fixture 和 `M1-RP-009` ingestion acceptance gate，覆盖 Unicorn / OTE replay lifecycle。
- 主会话补充校验：manifest file path 不得逃逸 manifest 目录；`data_watermark` 不得早于最新 candle，也不得晚于 `as_of`。
- 回归验证：`python -m pytest tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance` -> 103 passed；保留既有 `asyncio_mode` warning。

## 25. Work Order INN-32

Title: `[M1][CCR] 裁决 broker adapter 到 ExecutionReport projection 边界`

Owner: Architecture Lead / `ict-architecture-lead`

Issue ID: `ab1f01f8-9126-45b0-97b6-eb92b9b79e46`

Status: done

Branch: `m1-inn-32-broker-execution-projection-ccr`

### 25.1 Goal

在 internal deterministic paper-sim 已合入后，先裁决 future paper broker / external broker adapter 到 accepted `ExecutionReport` 的 projection boundary。第五批只做 CCR / ADR / contract review，不实现 broker adapter，不提交真实订单。

### 25.2 Inputs

- `docs/m1/contracts.md`
- `docs/m1/contract_change_requests.md`
- `docs/ADR/006-execution-report-paper-sim-boundary.md`
- `docs/ADR/001-broker-adapter-choice.md`
- `docs/m1/work_orders.md`
- `src/ict_trader/execution_engine/`
- `src/ict_trader/adapters/broker/`
- `src/ict_trader/trade_manager/`

### 25.3 Write Scope

- 起草 `CCR-0003`：broker adapter projection 到 `ExecutionReport` 的边界、字段映射、raw payload 引用规则、错误状态和兼容策略。
- 判断现有 `ExecutionReport.source="broker"` 是否足够；不足时提出最小 contract change，而不是让实现 Agent 私加字段。
- 如裁决为 Accepted，同步更新 `contracts.md`、work orders、acceptance scenarios、runbook 和必要 ADR。
- 明确后续 broker adapter implementation issue 的 activation gate。

### 25.4 Forbidden

- 不实现 TV paper broker、Tradovate、live broker 或任何外部 API adapter。
- 不处理 token、secret、账号或真实订单权限。
- 不改变 `DeterministicPaperSimExecutor` 的 paper-sim 语义。
- 不把 broker raw response、DOM text、adapter dict 或 broker state machine 放进 `PositionState`。
- 不绕过 `RiskDecision` 或 `OrderIntent.ready/submitted` gate。

### 25.5 Acceptance

- `CCR-0003` 有明确 status、impact、compatibility、test plan 和 deferred questions。
- 若 Accepted，`contracts.md` 只增加最小必要 broker projection contract，不破坏 `source="paper_sim"` 现有 gates。
- 若 Deferred / Rejected，后续 broker adapter issue 必须保持 backlog，并明确 blocker。
- 文档明确 future broker adapter 只能输出 `ExecutionReport` projection，不能让 Trading Flow 依赖 adapter-local broker models。
- 不修改 production broker / execution 代码。

### 25.6 Completion

`INN-32` 已由 `ict-architecture-lead` 完成治理裁决并通过主会话验收：

- 新增 `CCR-0003`，Status = Accepted。
- 裁决当前 `ExecutionReport.source="broker"` 足够，不新增 `ExecutionReport` 字段。
- 明确 future broker adapter 只能将 adapter-local `BrokerOrder` / `OrderResponse` / broker event 投影成 `ExecutionReport(source="broker")` 后进入 M1 core。
- 明确 `source="broker"` 的 `raw_ref` 必须指向 adapter-local sanitized evidence，raw broker payload、DOM text、adapter dict、native broker IDs 和 broker state machine 不得进入 `OrderIntent`、`PositionState` 或 `TradeReview`。
- 新增 ADR-007 记录 broker projection boundary。
- 同步更新 `contracts.md`、`acceptance_scenarios.md` 和 `runbook.md`；未修改 production broker / execution / trade_manager 代码。
- 回归验证：`python -m pytest tests/unit/trade_manager/test_paper_sim_execution.py tests/acceptance/test_m1_paper_sim_execution_gate.py` -> 10 passed；`python -m pytest tests/acceptance` -> 31 passed；保留既有 `asyncio_mode` warning。

## 26. Work Order INN-33

Title: `[M1][QA] 建立第五批 replay regression matrix 与 readiness runbook`

Owner: `ict-qa-replay`

Issue ID: `ec38d98c-a793-4723-b2eb-b59b047a0621`

Status: done

Branch: `m1-inn-33-fifth-batch-regression-readiness`

### 26.1 Goal

在第五批 narrative / local ingestion / broker projection CCR 完成后，建立 M1 replay regression matrix 与 readiness runbook，让用户和 `Main Session Codex` 可以判断何时进入外部 LLM、外部行情源或真实 broker adapter 的下一阶段。

### 26.2 Inputs

- `INN-30` structured narrative / plan gate 交付物
- `INN-31` local historical market data ingestion boundary 交付物
- `INN-32` / `CCR-0003` broker projection CCR 结论
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`
- `tests/acceptance/`
- `tests/unit/planning/`
- `tests/unit/data_pipeline/`
- `tests/unit/trade_manager/`

### 26.3 Write Scope

- 建立第五批 focused regression matrix：data、snapshot、plan/narrative、setup、risk、order、execution、position、review、observability。
- 补 runbook：如何判定外部 LLM / 外部行情源 / broker adapter 是否可以从 backlog 提升到 todo。
- 统一常用测试命令和失败归因说明。
- 必要时补 acceptance helper 或 smoke test，确保 matrix 可被本地稳定运行。

### 26.4 Forbidden

- 不调用外部 LLM。
- 不接 live feed、TradingView live、MCP 实时源、broker feed 或外部数据库。
- 不实现 TV paper broker、live broker 或真实订单提交。
- 不修改 production flow 语义来迁就测试。
- 不私改跨 context contract。

### 26.5 Acceptance

- runbook 记录第五批 gates、focused regression matrix、常用命令、失败阶段和 issue activation guard。
- matrix 至少覆盖 existing M1 acceptance gates，以及第五批新增 narrative / data ingestion gate。
- 读取 `INN-32` / `CCR-0003` 结论，runbook 必须明确 future broker adapter activation gate 与 projection blocker。
- regression command 在本地稳定通过，或明确记录既有环境限制和可接受 warning。
- 不留下需要外部服务才能通过的 M1 readiness gate。

### 26.6 Completion

`INN-33` 已由 `ict-qa-replay` 完成并通过主会话验收：

- `docs/m1/runbook.md` 新增第五批默认 readiness regression command、focused regression matrix 和 external LLM / external market data / broker adapter activation guard。
- `docs/m1/acceptance_scenarios.md` 将 `M1-RP-011` 从占位补齐为可验收的 regression / readiness scenario。
- 明确 `CCR-0003` 已 Accepted，当前 broker adapter blocker 不是 `ExecutionReport.source="broker"` 字段不足，而是尚未创建单独 implementation issue 与 fake / local projection tests。
- 本地验证：`python -m pytest tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance` -> 103 passed；保留既有 `asyncio_mode` warning。

## 27. Work Order INN-34

Title: `[M1][LEAD] 收口第五批并规划第六批 work orders`

Owner: Architecture Lead / `ict-architecture-lead`

Issue ID: `6b9e123f-b43b-432e-b0b8-279e0a44813b`

Status: in_review

Branch: `m1-inn-34-sixth-batch-planning`

### 27.1 Goal

收口第五批完成事实、核对 PR #19 through #24 / current `origin/main`，并规划第六批最小离线 work orders。`INN-34` 是治理任务，不改 production code，不启动执行 Agent。

### 27.2 Inputs

- 当前确认时间：2026-05-03 06:25:16 CST / 2026-05-02T22:25:16Z。
- `docs/session_breaks/2026-05-02-m1-fifth-batch-completion-handoff.md`
- `docs/m1/architecture_lead_memory.md`
- `docs/m1/agent_collaboration_model.md`
- `docs/m1/multica_workspace.md`
- `docs/m1/work_orders.md`
- `docs/m1/contracts.md`
- `docs/m1/contract_change_requests.md`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`
- ADR-006 / ADR-007
- Multica issues `INN-30` through `INN-33`
- GitHub PR #19 through #24 / `origin/main`

### 27.3 Write Scope

- `docs/m1/work_orders.md`
- `docs/m1/multica_workspace.md`
- `docs/m1/runbook.md`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/architecture_lead_memory.md`
- `docs/session_breaks/`
- Multica backlog issues and final issue comment

### 27.4 Forbidden

- 不改 production code。
- 不启动 `ict-market-structure`、`ict-trading-flow` 或 `ict-qa-replay` 做实现。
- 不调用 external LLM、live feed、broker feed、TV paper broker、Tradovate、live broker、external API 或真实订单。
- 不处理 token、secret、账号、验证码或真实交易权限。
- 不私改跨 context contract；如 contract 不足，先提交 CCR。

### 27.5 Acceptance

- 第五批完成事实、PR / commit、Multica 状态和 verification 记录准确。
- 第六批 work orders 清楚记录 owner、branch、write scope、forbidden scope、验收标准、启动顺序和 blocker。
- 新建 issues 保持 `backlog`，不触发执行 Agent。
- 完成后在 `INN-34` 留中文结果评论，并交给 `Main Session Codex` review / merge。

### 27.6 Completion

`INN-34` 已由 `ict-architecture-lead` 完成第六批规划并提交 review：

- 核对 PR #19 through #24 均为 merged，当前 `origin/main@56b86bef4602ebc4335c9b801f113df148c155c4`。
- 创建 `INN-35` / `INN-36` / `INN-37` / `INN-38`，均为 `backlog`，归入 M1 project，未触发执行 Agent。
- 更新 `work_orders`、`multica_workspace`、`runbook`、`acceptance_scenarios`、`architecture_lead_memory` 和 session break。
- 本地验证：`git diff --check` passed；`python -m pytest tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance` -> 103 passed，保留既有 `asyncio_mode` warning。

## 28. Work Order INN-35

Title: `[M1][NARRATIVE] 建立 fake/recorded external LLM response boundary gate`

Owner: `ict-trading-flow`，Architecture Lead review contract boundary

Issue ID: `4afce361-786a-428d-bd78-38187735f45f`

Status: done; activated by `Main Session Codex` on 2026-05-03 06:41:57 CST and merged via PR #26

Branch: `m1-inn-35-fake-llm-narrative-boundary`

### 28.1 Goal

建立 external LLM adapter boundary 的 fake / recorded local response gate。第六批只验证 recorded response 被转换为结构化 profile / narrative input 后，继续通过现有 deterministic builder fail-closed；不得真实调用 LLM。

目标链路：

```text
fake / recorded LLM response
  -> structured response validator
  -> ProfileNarrativeInput
  -> MarketNarrative
  -> TradingPlanBuildResult
  -> TradingPlan
```

### 28.2 Write Scope

- `src/ict_trader/adapters/llm/`
- `src/ict_trader/planning/`
- `tests/unit/planning/`
- `tests/acceptance/`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`

### 28.3 Forbidden

- 不调用 Anthropic、Gemini、OpenAI、MCP、知识库或任何 external LLM API。
- 不处理 token、secret、账号、prompt cache 或 provider fallback。
- 不引入 agentic reasoning 或 prompt orchestration。
- 不改变 `MarketNarrative`、`TradingPlan`、Unicorn / OTE setup、risk、order、execution contract。
- 不把 LLM free-form text 当作可执行交易输入。

### 28.4 Acceptance

- fake / recorded LLM response 只能通过结构化 validator 进入 `ProfileNarrativeInput`。
- validator 覆盖 accepted path 与 fail-closed paths，并返回可审查 rejection reasons。
- `TradingPlanBuildResult.rejected` 时不得产生后续 `SetupDecision`、`TradeCandidate`、`RiskDecision` 或 `OrderIntent`。
- 本地测试不依赖网络、LLM SDK、API key、MCP 或外部知识库。
- 如发现现有 contract 字段不足，提交 CCR，不私改 contract。

## 29. Work Order INN-36

Title: `[M1][DATA] 建立 recorded external market data import boundary`

Owner: `ict-qa-replay`，必要时由 `ict-market-structure` review detector / snapshot 输入边界

Issue ID: `65bcd5a5-3ef2-4da1-b6dd-638be7a6554a`

Status: done; merged via PR #27

Branch: `m1-inn-36-recorded-market-data-import-boundary`

### 29.1 Goal

建立 recorded external market data source import boundary。第六批只处理已落盘、版本化、可复现的外部来源录制样本，将其 normalize 为 canonical `CandleSeries`；不接 live feed、MCP realtime、broker feed、外部数据库或网络下载。

目标链路：

```text
recorded external source fixture
  -> source-specific parser / normalizer
  -> CandleSeries
  -> MarketStateSnapshot / replay gate
```

### 29.2 Write Scope

- `src/ict_trader/data_pipeline/`
- `src/ict_trader/data_pipeline/source/`
- `src/ict_trader/market_state/`
- `tests/fixtures/replay_data/`
- `tests/unit/data_pipeline/`
- `tests/acceptance/`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`

### 29.3 Forbidden

- 不接 live TradingView、MCP realtime、broker feed、外部数据库、外部文件下载或网络 API。
- 不处理账号、token、secret、订阅权限或验证码。
- 不新增 realtime streaming、pagination backfill、Parquet production storage 或全量 backtest engine。
- 不改变 `CandleSeries`、`MarketStateSnapshot`、detector、setup、risk、order、execution 语义。
- 不读取 detector 私有结构绕过 `MarketStateSnapshot`。

### 29.4 Acceptance

- recorded external fixture 可以确定性生成 canonical `CandleSeries` 并驱动现有 Unicorn / OTE replay gate。
- invalid source / malformed bar / timezone mismatch / non-monotonic timestamp / watermark mismatch 均 fail closed，错误前缀包含 `[data]`。
- focused tests 和 acceptance gate 不需要网络、MCP、live feed、broker feed、外部数据库或 credentials。
- 若发现 `CandleSeries` / snapshot contract 不足，提交 CCR，不私改 contract。

Current gate command:

```bash
python -m pytest tests/unit/data_pipeline/test_recorded_external_source.py tests/acceptance/test_m1_recorded_external_market_data_import_gate.py
```

## 30. Work Order INN-37

Title: `[M1][EXECUTION] 建立 fake broker adapter evidence projection gate`

Owner: `ict-trading-flow`，Architecture Lead review `CCR-0003` compliance

Issue ID: `9b912870-81a1-4252-abae-9c9368ed8026`

Status: done; merged via PR #28

Branch: `m1-inn-37-fake-broker-projection-gate`

### 30.1 Goal

建立 fake / local broker adapter evidence projection gate。第六批只验证 adapter-local evidence 可以被投影为 contract-visible `ExecutionReport(source="broker")`，不接 TV paper broker、Tradovate、live broker、external API 或真实订单。

目标链路：

```text
OrderIntent + approved RiskDecision
  -> fake adapter-local broker evidence
  -> ExecutionReport(source="broker", raw_ref=adapter-local evidence ref)
  -> PositionState / TradeReview traceability
```

### 30.2 Write Scope

- `src/ict_trader/execution_engine/`
- `src/ict_trader/adapters/broker/`
- `src/ict_trader/order_engine/`
- `src/ict_trader/trade_manager/`
- `tests/unit/trade_manager/`
- `tests/acceptance/`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`

### 30.3 Forbidden

- 不实现 TV paper broker、Tradovate、live broker、external broker API、account sync、order replace、OCO / bracket lifecycle 或 reconciliation。
- 不处理 token、secret、账号、验证码、broker 权限或真实订单。
- 不修改 `ExecutionReport` contract；字段不足时先提交 CCR。
- 不绕过 `RiskDecision`、`OrderIntent.ready/submitted`、`ExecutionReport` 和 `PositionState` lifecycle gate。
- 不把 broker native status 暴露给 Trading Flow 或让 Trading Flow 解析 adapter-local models。

### 30.4 Acceptance

- fake broker evidence 可以确定性投影为 `ExecutionReport(source="broker")`，且 `raw_ref` 指向 adapter-local sanitized evidence。
- rejected / ambiguous evidence 不得投影为 filled；rejection 必须有 reasons。
- filled / partially_filled report 能驱动 `PositionState` 并保留 `execution_report` traceability。
- focused tests 和 acceptance gate 不需要 TV UI、Tradovate、live broker、external API、credentials 或真实订单。
- `CCR-0003` / ADR-007 的 forbidden data path 有明确测试或文档证据。

## 31. Work Order INN-38

Title: `[M1][QA] 建立第六批 focused regression matrix 与 activation runbook`

Owner: `ict-qa-replay`

Issue ID: `bf73bb40-c46e-4130-a931-7093f89d7cdc`

Status: done; completed by `ict-qa-replay` on 2026-05-03 07:36:57 CST

Branch: `m1-inn-38-sixth-batch-regression-readiness`

### 31.1 Goal

在第六批 fake / recorded LLM boundary、recorded external market data import boundary、fake broker projection gate 完成后，建立第六批 focused regression matrix 与 activation runbook。该 issue 只做 QA / runbook 收口，不扩展交易语义，不接真实外部依赖。

### 31.2 Write Scope

- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`
- `tests/acceptance/`
- `tests/unit/planning/`
- `tests/unit/data_pipeline/`
- `tests/unit/trade_manager/`

### 31.3 Forbidden

- 不调用 external LLM。
- 不接 live feed、MCP realtime、broker feed、外部数据库或网络下载。
- 不实现 TV paper broker、Tradovate、live broker、external API 或真实订单。
- 不处理 token、secret、账号、验证码或交易权限。
- 不修改 production flow 语义来迁就测试，不私改 contract。

### 31.4 Acceptance

- runbook 记录第六批 gates、focused regression matrix、常用命令、失败阶段和 issue activation guard。
- matrix 覆盖 `INN-35` / `INN-36` / `INN-37` 新增 gates，并保留第五批 readiness command 的核心 coverage。
- regression command 在本地稳定通过，或明确记录既有环境限制和可接受 warning。
- 不留下需要 external LLM、live feed、broker feed、外部数据库、broker account、token、secret 或真实订单才能通过的 M1 readiness gate。
- 完成后给出下一批 go / no-go 建议，但不自动启动下一阶段。

## 32. Work Order INN-39

Title: `[M1][LEAD] 收口第六批并规划下一批 work orders`

Owner: `ict-architecture-lead`

Issue ID: `2901cdc1-c2a9-49b7-aae5-66afd53bdb84`

Status: completed locally; backlog issues created and readiness baseline verified on 2026-05-03 11:39:56 CST planning run

Branch: `m1-inn-39-next-batch-planning`

### 32.1 Goal

基于第六批完成事实与 readiness guard，规划第七批最小、安全、可离线验证的 work orders；创建 backlog issues，更新治理文档和 handoff，不改 production code，不启动执行 Agent。

### 32.2 Write Scope

- `docs/m1/work_orders.md`
- `docs/m1/multica_workspace.md`
- `docs/m1/architecture_lead_memory.md`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`
- `docs/m1/contract_change_requests.md`
- `docs/session_breaks/`
- Multica issue descriptions / comments / statuses

### 32.3 Forbidden

- 不改 production code。
- 不直接启动 `ict-market-structure`、`ict-trading-flow` 或 `ict-qa-replay` 做实现。
- 不调用 external LLM、live feed、MCP realtime、broker feed、TV paper broker、Tradovate、live broker、external API 或真实订单。
- 不处理 token、secret、账号、验证码、broker 权限或交易权限。
- 不私改跨 context contract；字段不足先提交 CCR。

### 32.4 Acceptance

- 第六批完成事实、PR #26 through #31、current `origin/main@ad65688d8619c8044498a42e59f4748b986190bd`、Multica 状态和 verification baseline 记录准确。
- 第七批 work orders 的 owner、branch、write scope、forbidden scope、验收标准、启动顺序和 CCR 条件清楚。
- 新建 issues 保持 `backlog`，归入 M1 project，不触发执行 Agent。
- 在 `INN-39` 留中文结果评论，交给 `Main Session Codex` review / merge。

### 32.5 Completion

`INN-39` 已由 `ict-architecture-lead` 完成第七批规划：

- 核对 PR #26 through #31 均为 merged，当前 `origin/main@ad65688d8619c8044498a42e59f4748b986190bd`。
- 创建 `INN-40` / `INN-41` / `INN-42` / `INN-43`，均为 `backlog`，归入 M1 project，未触发执行 Agent。
- 更新 `work_orders`、`multica_workspace`、`runbook`、`acceptance_scenarios`、`architecture_lead_memory`、`contract_change_requests` 和 session handoff。
- 本地验证：`git diff --check` passed；`python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance` -> 146 passed，保留既有 `asyncio_mode` warning。

## 33. Work Order INN-40

Title: `[M1][NARRATIVE] 扩展 fake/recorded LLM multi-response fixture 与 rejection taxonomy`

Owner: `ict-trading-flow`，Architecture Lead review contract boundary

Issue ID: `c9aa560c-c4c3-42f6-9fa0-43d995b8d246`

Status: done; PR #33 merged as `main@e532e06dd3fee65140a12a9366ec1899cee81dff`

Branch: `m1-inn-40-llm-multi-response-taxonomy`

### 33.1 Goal

在 `INN-35` fake / recorded external LLM response boundary gate 稳定后，扩展 provider-agnostic prompt / response envelope、多条 recorded response fixture 和 rejection taxonomy。仍只处理 fake / recorded local response，不调用真实 provider。

目标链路：

```text
provider-agnostic prompt / response envelope fixture
  -> multiple fake / recorded LLM responses
  -> structured response validator
  -> ProfileNarrativeInput
  -> MarketNarrative
  -> TradingPlanBuildResult
  -> TradingPlan or rejected plan
```

### 33.2 Write Scope

- `src/ict_trader/adapters/llm/`
- `src/ict_trader/planning/`
- `tests/unit/adapters/`
- `tests/unit/planning/`
- `tests/acceptance/`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`

### 33.3 Forbidden

- 不调用 Anthropic、Gemini、OpenAI、MCP、知识库或任何 external LLM API。
- 不处理 token、secret、账号、prompt cache、provider retry、provider fallback 或成本控制。
- 不引入 agentic reasoning、prompt orchestration 或真实 provider SDK。
- 不改变 `MarketNarrative`、`TradingPlan`、Unicorn / OTE setup、risk、order、execution contract。
- 不把 LLM free-form text、prompt text 或 raw provider metadata 当作可执行交易输入。

### 33.4 Acceptance

- 多条 fake / recorded response fixture 可以确定性走 accepted / rejected paths。
- rejection taxonomy 对 schema、profile、direction、DOL、setup allow-list、staleness / envelope mismatch 等失败给出可审查 reason。
- `TradingPlanBuildResult.rejected` 时不得产生后续 `SetupDecision`、`TradeCandidate`、`RiskDecision` 或 `OrderIntent`。
- focused tests 和 acceptance gate 不依赖网络、LLM SDK、API key、MCP、外部知识库或 provider availability。
- 当前不需要 CCR；如发现 `ProfileNarrativeInput` / `MarketNarrative` / `TradingPlan` 字段不足，先提交 CCR。

### 33.5 Completion

`INN-40` 已完成并合入 main。该 gate 保持 fake / recorded local LLM boundary，不调用 external LLM provider，不授权 token、secret、provider retry、provider fallback 或 agentic orchestration。

## 34. Work Order INN-41

Title: `[M1][DATA] 扩展 recorded market data multi-symbol/timeframe/session manifest gate`

Owner: `ict-qa-replay`，必要时由 `ict-market-structure` review detector / snapshot 输入边界

Issue ID: `11778bca-f26d-4e3d-96ab-dcb7ce707aed`

Status: done; PR #34 merged as `main@970c3b0572cb11daf096f2e92a942c36da1f61e7`

Branch: `m1-inn-41-recorded-market-data-matrix`

### 34.1 Goal

在 `INN-36` recorded external market data import boundary 稳定后，扩展 multi-symbol、multi-timeframe、session rollover 和 source manifest compatibility。仍只处理本地 recorded payload，不接 live feed、MCP realtime、broker feed、外部数据库或网络下载。

目标链路：

```text
recorded external manifest matrix
  -> source-specific parser / normalizer
  -> canonical CandleSeries per symbol / timeframe
  -> MarketStateSnapshot / replay gate
```

### 34.2 Write Scope

- `src/ict_trader/data_pipeline/`
- `src/ict_trader/data_pipeline/source/`
- `src/ict_trader/market_state/`
- `tests/fixtures/replay_data/`
- `tests/unit/data_pipeline/`
- `tests/acceptance/`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`

### 34.3 Forbidden

- 不接 live TradingView、MCP realtime、broker feed、外部数据库、外部文件下载、network API 或 pagination backfill。
- 不处理账号、token、secret、订阅权限或验证码。
- 不新增 realtime streaming、Parquet production storage、全量 backtest engine 或外部缓存层。
- 不改变 `CandleSeries`、`MarketStateSnapshot`、detector、setup、risk、order、execution 语义。
- 不读取 detector 私有结构绕过 `MarketStateSnapshot`。

### 34.4 Acceptance

- recorded manifest matrix 可以确定性生成 canonical `CandleSeries`，并至少驱动一个现有 Unicorn 或 OTE replay gate。
- multi-symbol / multi-timeframe 数据不会互相污染；symbol / timeframe mismatch 必须 fail closed。
- session rollover、closedness、timezone、watermark、manifest schema 和 malformed bar failures 均带 `[data]` 前缀。
- focused tests 和 acceptance gate 不需要网络、MCP、live feed、broker feed、外部数据库或 credentials。
- 当前不需要 CCR；如发现 `CandleSeries` / session metadata / snapshot candle window contract 不足，先提交 CCR。

### 34.5 Completion

`INN-41` 已完成并合入 main。该 gate 保持 recorded / local market data boundary，不接 live feed、MCP realtime、broker feed、外部数据库、network API 或下载型 backfill。

## 35. Work Order INN-42

Title: `[M1][EXECUTION] 扩展 fake broker non-fill lifecycle 与 raw_ref leak guard`

Owner: `ict-trading-flow`，Architecture Lead review `CCR-0003` / ADR-007 compliance

Issue ID: `6e3a12be-fca5-4e61-ac10-c964ead9eaf3`

Status: done; PR #36 merged as `main@e541835e370cfdef401fb3ecb9a8cbe0517e7cb8`

Branch: `m1-inn-42-fake-broker-lifecycle-guards`

### 35.1 Goal

在 `INN-37` fake broker adapter evidence projection gate 稳定后，使用 fake adapter-local evidence 加强 non-fill lifecycle、single-report partial fill guard、`raw_ref` traceability 和 raw payload leak guard。仍不接 TV paper broker、Tradovate、live broker、external API 或真实订单。

目标链路：

```text
OrderIntent + approved RiskDecision
  -> fake adapter-local lifecycle evidence
  -> ExecutionReport(source="broker")
  -> PositionState / TradeReview traceability
```

### 35.2 Write Scope

- `src/ict_trader/execution_engine/`
- `src/ict_trader/adapters/broker/`
- `src/ict_trader/order_engine/`
- `src/ict_trader/trade_manager/`
- `tests/unit/trade_manager/`
- `tests/acceptance/`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`

### 35.3 Forbidden

- 不实现 TV paper broker、Tradovate、live broker、external broker API、account sync、order replace、OCO / bracket lifecycle、reconciliation 或真实订单。
- 不处理 token、secret、账号、验证码、broker 权限或交易权限。
- 不新增 `unknown` native status、broker native id、multi-fill ledger、replace / OCO / bracket lifecycle 或 account sync 字段；如需要先提交 CCR。
- 不修改 `ExecutionReport` contract，不让 Trading Flow 解析 adapter-local models。
- 不把 broker raw payload、native status、DOM text 或 adapter dict 暴露给 `OrderIntent`、`PositionState` 或 `TradeReview`。

### 35.4 Acceptance

- fake adapter-local lifecycle evidence 可以确定性投影为 `ExecutionReport(source="broker")`，且每个 report 都有 sanitized adapter evidence `raw_ref`。
- `accepted` / `rejected` / `cancelled` / `expired` 不得打开 `PositionState`；`rejected` 必须有 rejection reasons。
- `filled` / single-report `partially_filled` 的 fill fields 符合 `ExecutionReport` validation，并能保留 `execution_report` traceability。
- raw broker payload、native IDs、DOM text、adapter dict 不出现在 M1 core contract-facing objects。
- focused tests 和 acceptance gate 不需要 TV UI、Tradovate、live broker、external API、credentials、broker account 或真实订单。

### 35.5 Completion

`INN-42` 已完成并合入 main。该 gate 保持 fake adapter-local evidence boundary，不实现 TV paper broker、Tradovate、live broker、external API、account sync、order replace、OCO / bracket lifecycle、reconciliation 或真实订单。

## 36. Work Order INN-43

Title: `[M1][QA] 建立第七批 focused regression matrix 与 offline activation runbook`

Owner: `ict-qa-replay`

Issue ID: `2210d8d5-fea4-4e53-a274-e3aeb3be5919`

Status: done; PR #37 merged as `main@b17cd4cfadc93fced434a72069999dbf7c22c05e`

Branch: `m1-inn-43-seventh-batch-regression-readiness`

### 36.1 Goal

在 `INN-40` / `INN-41` / `INN-42` 完成后，建立第七批 focused regression matrix 与 offline activation runbook。只做 QA / runbook 收口，不扩展交易语义，不接真实外部依赖。

### 36.2 Write Scope

- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`
- `tests/acceptance/`
- `tests/unit/adapters/`
- `tests/unit/data_pipeline/`
- `tests/unit/planning/`
- `tests/unit/trading_flow/`
- `tests/unit/trade_manager/`

### 36.3 Forbidden

- 不调用 external LLM。
- 不接 live feed、MCP realtime、broker feed、外部数据库或网络下载。
- 不实现 TV paper broker、Tradovate、live broker、external API 或真实订单。
- 不处理 token、secret、账号、验证码或交易权限。
- 不修改 production flow 语义来迁就测试，不私改 contract。

### 36.4 Acceptance

- runbook 记录第七批 gates、focused regression matrix、常用命令、失败阶段和 issue activation guard。
- matrix 覆盖 `INN-40` / `INN-41` / `INN-42` 新增 gates，并保留第六批 readiness command 的核心 coverage。
- regression command 在本地稳定通过，或明确记录既有环境限制和可接受 warning。
- 不留下需要 external LLM、live feed、broker feed、外部数据库、broker account、token、secret 或真实订单才能通过的 M1 readiness gate。
- 完成后给出下一批 go / no-go 建议，但不自动启动下一阶段。

### 36.5 Completion

`INN-43` 已作为第七批最后一个 QA / runbook issue 完成并合入 main。第七批最终 readiness command：

```bash
python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance -q
```

结果为 `171 passed`，保留 1 个既有 `asyncio_mode` warning。该完成态不授权真实 external LLM、live / network market data、broker feed、paper broker、live broker、credentials 或真实订单。

## 37. Work Order INN-44

Title: `[M1][LEAD] 收口第七批并规划第八批离线 work orders`

Activity Actor: `ict-architecture-lead`

Approved By: User

Owner: `ict-architecture-lead`

Issue ID: `271b90dd-c990-48ce-9376-75b8094207b5`

Status: done; PR #40 merged as `main@b4db3047a255f658c6b99fdcb8d1584245b02f2f`

Branch: `m1-inn-44-eighth-batch-planning`

Current task time confirmed: 2026-05-03 12:58:11 CST / `2026-05-03T12:58:11+08:00`

### 37.1 Goal

收口第七批完成事实，并规划第八批仍保持 offline、deterministic、fake / recorded / local evidence 的候选 work orders。该 issue 只做架构治理、文档和 Multica 台账，不做 production implementation，不接真实外部依赖。

### 37.2 Write Scope

- `docs/m1/work_orders.md`
- `docs/m1/multica_workspace.md`
- `docs/m1/architecture_lead_memory.md`
- `docs/m1/contract_change_requests.md`
- Multica issue comment / status

### 37.3 Forbidden

- 不实现 external LLM provider client。
- 不接 live / network market data、MCP realtime、broker feed 或外部数据库。
- 不实现 TV paper broker、Tradovate、live broker、external API / feed。
- 不处理 token、secret、broker account、captcha、交易权限或真实订单。
- 不改 production flow 语义，不私改 contract。
- 不创建或启动实现类 issue；只给规划建议，等待 `Main Session Codex` review / activation。

### 37.4 Acceptance

- 第七批完成态、planning input `main@9f99a5038788339f9966040cd73718fa92debb1e`、Main Session review baseline `main@7a91f78b687b32982bb701f78d39a020c8559ae5`、readiness `171 passed, 1 known asyncio_mode warning` 已写入 `work_orders`。
- 第八批候选 work orders 均保持 offline、deterministic、fake / recorded / local boundary。
- 每个候选 issue 都写明 owner、branch、write scope、forbidden scope、activation guard、验收标准和失败阶段归因。
- 当前判断第八批无需立即新增 CCR；若后续需要 contract 字段或状态语义变更，必须先提交 CCR。
- 在 `INN-44` 留中文结果评论并切到 review。

## 38. Eighth-Batch Candidate and Completion Work Orders

Activity Actor: `ict-architecture-lead`

Planning status: completed by `INN-44`, then activated and merged by `Main Session Codex`. `INN-44` itself did not create or trigger execution agents; the main session created `INN-45` through `INN-48`, assigned owners, narrowed write scopes and merged PRs after review.

Eighth-batch Multica issue list:

| Issue | Title | Owner | Branch | Result |
| --- | --- | --- | --- | --- |
| `INN-45` | `[M1][NARRATIVE] 建立 offline LLM prompt/response orchestration harness` | `ict-trading-flow` | `m1-inn-45-offline-llm-orchestration-harness` | PR #42, `main@a5ee5098761948025687d893807fdc2e7c7f0907` |
| `INN-46` | `[M1][DATA] 强化 recorded vendor payload normalization 与 manifest guard` | `ict-qa-replay` | `m1-inn-46-recorded-vendor-data-normalization` | PR #43, `main@61ac636de77f65db1c642f8ebca954d1bae1ec1c` |
| `INN-47` | `[M1][EXECUTION] 强化 fake broker command lifecycle projection` | `ict-trading-flow` | `m1-inn-47-fake-broker-command-lifecycle` | PR #44, `main@fd07875de2df7ba9cf79c1190e34c6c8f443407a` |
| `INN-48` | `[M1][QA] 建立第八批 focused regression matrix 与 offline activation runbook` | `ict-qa-replay` | `m1-inn-48-eighth-batch-regression-readiness` | PR #46, `main@35fb613bb59170797069bed12c205836e2720773` |

### 38.1 Suggested Issue INN-45

Title: `[M1][NARRATIVE] 建立 offline LLM prompt/response orchestration harness`

Owner: `ict-trading-flow`，Architecture Lead review narrative / plan contract boundary

Branch: `m1-inn-45-offline-llm-orchestration-harness`

Status: done; PR #42 merged as `main@a5ee5098761948025687d893807fdc2e7c7f0907`

Write Scope:

- `src/ict_trader/adapters/llm/`
- `src/ict_trader/planning/`
- `tests/unit/adapters/`
- `tests/unit/planning/`
- `tests/acceptance/`
- `tests/fixtures/`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`

Forbidden Scope:

- 不调用 Anthropic、Gemini、OpenAI、MCP、知识库或任何 external LLM API。
- 不处理 token、secret、账号、prompt cache、provider retry、provider fallback、成本控制或 provider SDK。
- 不引入 agentic reasoning、真实 prompt orchestration runtime 或网络依赖。
- 不改变 `ProfileNarrativeInput`、`MarketNarrative`、`TradingPlan`、Unicorn / OTE setup、risk、order、execution contract。
- 不把 LLM free-form text、prompt text 或 raw provider metadata 当作可执行交易输入。

Activation Guard:

- 仅在 `INN-44` 被 `Main Session Codex` review 后，由主会话单独创建 / 激活 issue。
- 必须先读取 `INN-40` 交付物、`docs/m1/contracts.md`、`docs/m1/runbook.md` 和 `docs/m1/contract_change_requests.md`。
- 只允许 fake / recorded local prompt / response envelope；即使本地存在 API key，也不得调用 provider。
- 当前不需要 CCR；若要新增 contract-facing prompt metadata、narrative field、plan field 或 rejection status，先提交 CCR。

Acceptance:

- local orchestration harness 可以确定性读取 fake / recorded prompt / response envelope，并投影到既有 `ProfileNarrativeInput` / `MarketNarrative` / `TradingPlanBuildResult`。
- accepted / rejected paths 均有稳定 taxonomy，rejected plan 不得进入 setup、risk、order 或 execution。
- fixtures 不包含 token、secret、account、raw provider credential、不可版本化 prompt cache 或外部网络前置条件。
- focused tests 和 acceptance gate 在无网络、无 provider SDK、无 API key、无 MCP 的环境中通过。

Failure Stage Attribution:

- `[plan]`: prompt / response envelope、schema、taxonomy、profile、direction、DOL、setup allow-list、session / regime 失败。
- `[setup]`: 只有 accepted `TradingPlan` 进入既有 Unicorn / OTE setup 后才归因到 setup。
- 不允许把 provider availability、network、token 或 cost control 作为 M1 readiness failure stage。

### 38.2 Suggested Issue INN-46

Title: `[M1][DATA] 强化 recorded vendor payload normalization 与 manifest guard`

Owner: `ict-qa-replay`，必要时由 `ict-market-structure` review detector / snapshot input boundary

Branch: `m1-inn-46-recorded-vendor-data-normalization`

Status: done; PR #43 merged as `main@61ac636de77f65db1c642f8ebca954d1bae1ec1c`

Write Scope:

- `src/ict_trader/data_pipeline/`
- `src/ict_trader/data_pipeline/source/`
- `src/ict_trader/market_state/`
- `tests/fixtures/replay_data/`
- `tests/unit/data_pipeline/`
- `tests/acceptance/`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`

Forbidden Scope:

- 不接 live TradingView、MCP realtime、broker feed、外部数据库、外部文件下载、network API、pagination backfill 或 realtime streaming。
- 不处理账号、token、secret、订阅权限、captcha 或数据供应商权限。
- 不新增 production storage、外部缓存层、全量 backtest engine 或 live feed scheduler。
- 不改变 `CandleSeries`、`MarketStateSnapshot`、detector、setup、risk、order、execution 语义。
- 不读取 detector 私有结构绕过 `MarketStateSnapshot`。

Activation Guard:

- 仅在 `INN-44` 被 `Main Session Codex` review 后，由主会话单独创建 / 激活 issue。
- 必须先读取 `INN-41` 交付物、`docs/m1/contracts.md`、`docs/m1/runbook.md` 和 `docs/m1/contract_change_requests.md`。
- 所有 source payload 必须是版本化、本地、recorded fixture；不得从网络下载或刷新。
- 当前不需要 CCR；若需要新增 `CandleSeries`、manifest contract、session metadata 或 snapshot candle window 字段，先提交 CCR。

Acceptance:

- recorded vendor payload 可以确定性 normalize 为 canonical `CandleSeries`，并保持 symbol、timeframe、UTC timestamp、OHLC、closedness、session metadata、source tags 和 data watermark。
- unsupported schema、mismatched metadata、non-UTC timestamp、non-monotonic bars、open bar、watermark mismatch 和 malformed bar 均 fail closed。
- 至少一个 normalized dataset 能驱动现有 Unicorn 或 OTE replay gate，不引入 live / network dependency。
- focused tests 和 acceptance gate 不需要网络、MCP、broker feed、外部数据库、credentials 或 vendor account。

Failure Stage Attribution:

- `[data]`: manifest schema、vendor payload parsing、normalization、timezone、watermark、closedness、symbol / timeframe mismatch。
- `[snapshot]`: canonical `CandleSeries` 已成立但无法 hydrate `MarketStateSnapshot`、recent candles 或 snapshot-visible refs。
- `[plan]` / `[setup]` 只在 snapshot 已可用后归因，不允许用上游 data fixture 缺陷伪装成 setup failure。

### 38.3 Suggested Issue INN-47

Title: `[M1][EXECUTION] 强化 fake broker command lifecycle projection`

Owner: `ict-trading-flow`，Architecture Lead review `CCR-0003` / ADR-007 compliance

Branch: `m1-inn-47-fake-broker-command-lifecycle`

Status: done; PR #44 merged as `main@fd07875de2df7ba9cf79c1190e34c6c8f443407a`

Write Scope:

- `src/ict_trader/adapters/broker/`
- `src/ict_trader/execution_engine/`
- `src/ict_trader/order_engine/`
- `src/ict_trader/trade_manager/`
- `tests/unit/trade_manager/`
- `tests/acceptance/`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`

Forbidden Scope:

- 不实现 TV paper broker、Tradovate、live broker、external broker API、account sync、order replace、OCO / bracket lifecycle、reconciliation、multi-fill ledger 或真实订单。
- 不处理 token、secret、账号、验证码、broker 权限、交易权限或 broker session。
- 不新增 native broker id、unknown native status、replace / cancel amend contract、bracket / OCO contract、account sync 字段或 reconciliation 字段。
- 不修改 `ExecutionReport` contract，不让 Trading Flow 解析 adapter-local models。
- 不把 broker raw payload、native status、DOM text、adapter dict 或 account identifier 暴露给 `OrderIntent`、`PositionState` 或 `TradeReview`。

Activation Guard:

- 仅在 `INN-44` 被 `Main Session Codex` review 后，由主会话单独创建 / 激活 issue。
- 必须先读取 `INN-42` 交付物、`CCR-0003`、ADR-007、`docs/m1/contracts.md` 和 `docs/m1/runbook.md`。
- 所有 broker command / lifecycle evidence 必须是 fake adapter-local fixture；不得打开 TV UI、Tradovate、broker API 或真实 account。
- 当前不需要 CCR；若需要 native broker id、command status、multi-fill ledger、replace / OCO / bracket lifecycle、account sync 或 reconciliation 字段，先提交 CCR。

Acceptance:

- fake command request / accepted / rejected / cancelled / expired / filled evidence 能确定性投影为 `ExecutionReport(source="broker")` 或 fail closed。
- 只有 approved `RiskDecision` + `OrderIntent.ready` / `submitted` 才能进入 fake broker projection；rejected risk、draft order 或 cancelled intent 不得产生 filled report。
- non-fill statuses 不打开 `PositionState`；filled / allowed partial path 保留 `execution_report` traceability。
- raw payload、native IDs、DOM text、adapter dict、account identifiers 不出现在 M1 core contract-facing objects。
- focused tests 和 acceptance gate 不需要 TV UI、Tradovate、live broker、external API、credentials、broker account 或真实订单。

Failure Stage Attribution:

- `[order]`: `OrderIntent` 或 `RiskDecision` 不满足进入 fake command projection 的前置条件。
- `[execution]`: fake command evidence、projection、`ExecutionReport` validation、`raw_ref` / leak guard 失败。
- `[position]`: filled / partial report 到 `PositionState` lifecycle 的 open / partial / no-open guard 失败。
- `[review]`: `TradeReview` 无法追溯 order / execution / position chain。

### 38.4 Suggested Issue INN-48

Title: `[M1][QA] 建立第八批 focused regression matrix 与 offline activation runbook`

Owner: `ict-qa-replay`

Branch: `m1-inn-48-eighth-batch-regression-readiness`

Status: done; PR #46 merged as `main@35fb613bb59170797069bed12c205836e2720773`

Write Scope:

- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`
- `tests/acceptance/`
- `tests/unit/adapters/`
- `tests/unit/data_pipeline/`
- `tests/unit/planning/`
- `tests/unit/trading_flow/`
- `tests/unit/trade_manager/`

Forbidden Scope:

- 不调用 external LLM。
- 不接 live feed、MCP realtime、broker feed、外部数据库、network download、TV paper broker、Tradovate、live broker、external API 或真实订单。
- 不处理 token、secret、账号、验证码、订阅权限、broker 权限或交易权限。
- 不修改 production flow 语义来迁就测试，不私改 contract。
- 不把 `INN-45` / `INN-46` / `INN-47` 的 fake / recorded / local gates 写成真实外部依赖已接入。

Activation Guard:

- 第八批最后启动，依赖 `INN-45` / `INN-46` / `INN-47` 完成并进入 review / merged。
- 必须由 `Main Session Codex` 重新确认 branch、write scope、forbidden scope、open CCR 和 latest main commit 后再切到 `todo`。
- 若 `INN-45` / `INN-46` / `INN-47` 任一发现 contract 不足，先处理 CCR，不能用 QA matrix 绕过。

Acceptance:

- runbook 记录第八批 gates、focused regression matrix、常用命令、失败阶段和 issue activation guard。
- matrix 覆盖 offline LLM orchestration harness、recorded vendor data normalization、fake broker command lifecycle projection，并保留第七批 readiness command 的核心 coverage。
- regression command 在本地稳定通过，或明确记录既有环境限制和可接受 warning。
- 不留下需要 external LLM、live feed、broker feed、外部数据库、broker account、token、secret、vendor account 或真实订单才能通过的 M1 readiness gate。
- 完成后给出下一阶段 go / no-go 建议，但不自动启动真实外部依赖。

Failure Stage Attribution:

- `[data]`: recorded vendor payload、manifest、normalization、watermark、session、`CandleSeries`。
- `[snapshot]`: `MarketStateSnapshot` build warnings、recent candles、snapshot-visible refs。
- `[plan]`: offline LLM envelope、taxonomy、`ProfileNarrativeInput`、`MarketNarrative`、`TradingPlanBuildResult`。
- `[setup]`: Unicorn / OTE setup fail-closed or confirmed path。
- `[risk]`: `RiskDecision` approved / rejected path。
- `[order]`: `OrderIntent` ready / rejected guard。
- `[execution]`: fake broker command projection、`ExecutionReport` validation、raw-ref / leak guard。
- `[position]`: filled / partial / non-fill lifecycle guard。
- `[review]`: traceability through plan / setup / candidate / risk / order / execution / position。
- `observability`: replay audit summaries and trace ids。

## 39. Work Order INN-49

Title: `[M1][LEAD] 收口第八批并规划下一批 offline work orders`

Activity Actor: `ict-architecture-lead`

Approved By: User

Owner: `ict-architecture-lead`

Issue ID: `dc14f426-f518-49c3-9f63-0304e09b31ce`

Status: done; PR #48 merged as `main@1f4978643c3633f5bb1b975ec42977a45f64e1e3`

Branch: `m1-inn-49-next-batch-planning`

Current task time confirmed: 2026-05-03 14:14:19 CST / `2026-05-03T14:14:19+08:00`

### 39.1 Goal

收口第八批完成事实，复核 `main@a8c0485c1627bd2b34fa2daf1beccda73fae479a` readiness，并规划下一批仍保持 offline、deterministic、fake / recorded / local evidence 的候选 work orders。该 issue 只做架构治理、文档和 Multica 台账，不做 production implementation，不接真实外部依赖。

### 39.2 Completion Facts Reviewed

- Latest main baseline: `main@a8c0485c1627bd2b34fa2daf1beccda73fae479a` (`Record eighth-batch completion handoff`)。
- PR #42: `INN-45: Add offline LLM orchestration harness`，MERGED，merge commit `a5ee5098761948025687d893807fdc2e7c7f0907`。
- PR #43: `INN-46: Harden recorded vendor data normalization`，MERGED，merge commit `61ac636de77f65db1c642f8ebca954d1bae1ec1c`。
- PR #44: `INN-47: Harden fake broker command lifecycle projection`，MERGED，merge commit `fd07875de2df7ba9cf79c1190e34c6c8f443407a`。
- PR #45: eighth-batch midpoint stage archive，MERGED，merge commit `d632ea9a568883b6e1c6b78c54db17bfcb352f49`。
- PR #46: `Document eighth-batch regression readiness`，MERGED，merge commit `35fb613bb59170797069bed12c205836e2720773`。
- PR #47: `Record eighth-batch completion handoff`，MERGED，merge commit `a8c0485c1627bd2b34fa2daf1beccda73fae479a`。
- Multica `INN-44` / `INN-45` / `INN-46` / `INN-47` / `INN-48` 均已核对为 `done`。
- Current readiness baseline remains: `python -m pytest tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance -q` -> `186 passed, 1 warning`。

### 39.3 Write Scope

- `docs/m1/work_orders.md`
- `docs/m1/multica_workspace.md`
- `docs/m1/architecture_lead_memory.md`
- `docs/m1/contract_change_requests.md`
- optional `docs/session_breaks/` planning handoff
- Multica issue comment / status

### 39.4 Forbidden

- 不调用 external LLM provider。
- 不接 live / network market data、MCP realtime、broker feed 或外部数据库。
- 不实现 TV paper broker、Tradovate、live broker、external broker / market data API 或真实订单。
- 不处理 token、secret、vendor account、broker account、captcha、订阅权限、交易权限。
- 不改 production code，不改 tests，不私改跨 context contract。
- 不创建或启动实现类 issue；只给候选 work orders，等待 `Main Session Codex` review / activation。

### 39.5 Acceptance

- `main@a8c0485`、PR #42 through #47 和 `INN-44` through `INN-48` 完成态写入治理台账。
- 下一批候选 work orders 均写明 owner、branch、write scope、forbidden scope、activation guard、acceptance 和 failure-stage attribution。
- 下一批仍保持 fake / recorded / local boundary，除非用户单独批准真实外部依赖。
- 当前判断无需新增 CCR；若候选实施中需要新增 contract 字段或改变状态语义，必须先提交 CCR。
- 在 `INN-49` 留中文结果评论并切到 review，不自行 merge。

## 40. Ninth-Batch Candidate Work Orders

Activity Actor: `ict-architecture-lead`

Planning status: candidate list reviewed, concrete issues created, activated, reviewed and completed by `Main Session Codex`. `INN-49` did not create, assign, mention-trigger or activate implementation agents; the main session created `INN-50` through `INN-53`, assigned owners, narrowed write scopes, activated them in dependency order and merged PR #51 through #54.

Ninth-batch issue list:

| Issue | Issue ID | Title | Owner | Branch | Current Status |
| --- | --- | --- | --- | --- | --- |
| `INN-50` | `1117c774-2085-4228-bd7d-eb020dbd0634` | `[M1][NARRATIVE] 建立 offline LLM provider preflight / redaction gate` | `ict-trading-flow` | `m1-inn-50-offline-llm-provider-preflight` | `done`; PR #51 merged as `main@95c1611167c1bbb372bf9e4c14edf02f6c40ffda` |
| `INN-51` | `87f9f4fd-f853-4eab-bee2-310a3806af4e` | `[M1][DATA] 扩展 recorded session continuity 与 snapshot hydration gate` | `ict-qa-replay` | `m1-inn-51-recorded-session-continuity-gate` | `done`; PR #52 merged as `main@20bd29dc71c0b26b257ccbadf468e190cb544c9a` |
| `INN-52` | `19098b79-afa4-46ec-9187-3f57cb3192df` | `[M1][EXECUTION] 强化 fake broker idempotency / out-of-order command guard` | `ict-trading-flow` | `m1-inn-52-fake-broker-idempotency-guard` | `done`; PR #53 merged as `main@88fe8edbc463c4e24596275b93acf1a526d28ca6` |
| `INN-53` | `896f7bd0-0796-4085-9a9d-045a8b67bf5b` | `[M1][QA] 建立第九批 focused regression matrix 与 offline activation runbook` | `ict-qa-replay` | `m1-inn-53-ninth-batch-regression-readiness` | `done`; PR #54 merged as `main@795a84d2d6397b93fe58b0d19ef9296214f90359` |

Parallel guard for `INN-50` / `INN-51`: `Main Session Codex` narrowed write scopes during activation. `INN-50` owns LLM / planning preflight code and focused tests only. `INN-51` owns recorded data pipeline / snapshot hydration fixtures and focused tests only. Shared runbook, acceptance matrix, work order and workspace documents are reserved for `INN-53` or main-session ledger updates.

Ninth-batch rule: this batch remains offline、deterministic、fake / recorded / local. It does not authorize real external LLM calls、live / network market data、MCP realtime、broker feed、TV paper broker、Tradovate、live broker、external API / feed、tokens、secrets、vendor account、broker account、captcha、trading permission or real orders.

### 40.1 Suggested Issue INN-50

Title: `[M1][NARRATIVE] 建立 offline LLM provider preflight / redaction gate`

Owner: `ict-trading-flow`，Architecture Lead review narrative / plan contract boundary

Branch: `m1-inn-50-offline-llm-provider-preflight`

Issue ID: `1117c774-2085-4228-bd7d-eb020dbd0634`

Status: `done`; PR #51 merged as `main@95c1611167c1bbb372bf9e4c14edf02f6c40ffda`

Write Scope:

- `src/ict_trader/adapters/llm/`
- `src/ict_trader/planning/`
- `tests/unit/adapters/`
- `tests/unit/planning/`
- LLM / planning dedicated fixture files

Forbidden Scope:

- 不调用 Anthropic、Gemini、OpenAI、MCP、知识库或任何 external LLM API。
- 不处理真实 token、secret、provider account、prompt cache、provider retry、provider fallback、billing、cost control 或 provider SDK。
- 不引入 agentic reasoning、真实 provider orchestration runtime 或网络依赖。
- 不改变 `ProfileNarrativeInput`、`MarketNarrative`、`TradingPlan`、`TradingPlanBuildResult`、Unicorn / OTE setup、risk、order、execution contract。
- 不把 prompt text、raw provider response、provider metadata、redaction diagnostics 或 audit-only fields 写入 M1 core contract。

Activation Guard:

- 仅在 `INN-49` 被 `Main Session Codex` review 后，由主会话单独创建 / 激活 issue。
- 必须先读取 `INN-45` 交付物、`docs/m1/contracts.md`、`docs/m1/runbook.md` 和 `docs/m1/contract_change_requests.md`。
- 所有 provider preflight inputs 必须是 fake / recorded / local fixture；即使本地存在 API key，也不得读取 secret value 或调用 provider。
- 当前不需要 CCR；若要新增 contract-facing prompt metadata、provider status、narrative field、plan field 或 rejection status，先提交 CCR。

Acceptance:

- local preflight 能确定性检查 fake provider request envelope、response fixture ordering、redaction sentinel 和 schema compatibility。
- accepted path 仍只进入 `ProfileNarrativeInput` / `MarketNarrative` / `TradingPlanBuildResult` validation；rejected path 保持 stable `recorded_llm.*` taxonomy，不进入 setup、risk、order 或 execution。
- diagnostic / fixture / error message 不包含 token、secret、provider account、raw credential、unredacted provider payload 或不可版本化 prompt cache。
- focused tests 在无网络、无 provider SDK、无 API key、无 MCP、无外部知识库的环境中通过。

Failure Stage Attribution:

- `[plan]`: provider preflight fixture、prompt / response envelope、redaction sentinel、schema、taxonomy、profile、direction、DOL、setup allow-list、session / regime 失败。
- `[setup]`: 只有 accepted `TradingPlan` 进入既有 Unicorn / OTE setup 后才归因到 setup。
- 不允许把 provider availability、network、token、account、billing 或 cost control 作为 M1 readiness failure stage。

### 40.2 Suggested Issue INN-51

Title: `[M1][DATA] 扩展 recorded session continuity 与 snapshot hydration gate`

Owner: `ict-qa-replay`，必要时由 `ict-market-structure` review snapshot input boundary

Branch: `m1-inn-51-recorded-session-continuity-gate`

Issue ID: `87f9f4fd-f853-4eab-bee2-310a3806af4e`

Status: `done`; PR #52 merged as `main@20bd29dc71c0b26b257ccbadf468e190cb544c9a`

Write Scope:

- `src/ict_trader/data_pipeline/`
- `src/ict_trader/data_pipeline/source/`
- `src/ict_trader/market_state/` 中仅与 canonical `CandleSeries` / `MarketStateSnapshot` hydration 直接相关的边界代码
- `tests/fixtures/replay_data/`
- `tests/unit/data_pipeline/`
- data / snapshot focused acceptance tests

Forbidden Scope:

- 不接 live TradingView、MCP realtime、broker feed、外部数据库、network download、pagination backfill 或 realtime streaming。
- 不处理账号、token、secret、订阅权限、captcha、vendor account 或数据供应商权限。
- 不新增 production storage、外部缓存层、全量 backtest engine、feed scheduler 或 external source adapter。
- 不改变 `CandleSeries`、`MarketStateSnapshot`、detector、setup、risk、order、execution 语义。
- 不读取 detector 私有结构绕过 `MarketStateSnapshot`。

Activation Guard:

- 仅在 `INN-49` 被 `Main Session Codex` review 后，由主会话单独创建 / 激活 issue。
- 必须先读取 `INN-46` 交付物、`docs/m1/contracts.md`、`docs/m1/runbook.md` 和 `docs/m1/contract_change_requests.md`。
- 所有 source payload 必须是版本化、本地、recorded fixture；不得从网络下载或刷新。
- 当前不需要 CCR；若需要新增 `CandleSeries`、session metadata、manifest contract 或 snapshot candle window 字段，先提交 CCR。

Acceptance:

- recorded multi-session / rollover fixture 能确定性 hydrate canonical `CandleSeries`，并保持 symbol、timeframe、UTC timestamp、closedness、session metadata、source tags 和 data watermark。
- duplicate bars、session gap mismatch、non-UTC timestamp、non-monotonic bars、open bar、watermark mismatch 和 malformed bar 均 fail closed at `[data]`。
- 至少一个 multi-session dataset 能通过 `MarketStateSnapshot` hydration 并驱动现有 Unicorn 或 OTE replay data gate，不引入 live / network dependency。
- focused tests 不需要网络、MCP、broker feed、外部数据库、credentials 或 vendor account。

Failure Stage Attribution:

- `[data]`: manifest schema、session continuity、rollover metadata、timezone、watermark、closedness、symbol / timeframe mismatch。
- `[snapshot]`: canonical `CandleSeries` 已成立但无法 hydrate `MarketStateSnapshot`、recent candles 或 snapshot-visible refs。
- `[plan]` / `[setup]` 只在 snapshot 已可用后归因，不允许用上游 data fixture 缺陷伪装成 setup failure。

### 40.3 Suggested Issue INN-52

Title: `[M1][EXECUTION] 强化 fake broker idempotency / out-of-order command guard`

Owner: `ict-trading-flow`，Architecture Lead review `CCR-0003` / ADR-007 compliance

Branch: `m1-inn-52-fake-broker-idempotency-guard`

Issue ID: `19098b79-afa4-46ec-9187-3f57cb3192df`

Status: `done`; PR #53 merged as `main@88fe8edbc463c4e24596275b93acf1a526d28ca6`

Write Scope:

- `src/ict_trader/adapters/broker/`
- `src/ict_trader/execution_engine/`
- `src/ict_trader/order_engine/`
- `src/ict_trader/trade_manager/`
- `tests/unit/trade_manager/`
- execution / position focused acceptance tests

Forbidden Scope:

- 不实现 TV paper broker、Tradovate、live broker、external broker API、account sync、order replace、OCO / bracket lifecycle、reconciliation、multi-fill ledger 或真实订单。
- 不处理 token、secret、账号、验证码、broker 权限、交易权限或 broker session。
- 不新增 native broker id、unknown native status、replace / cancel amend contract、bracket / OCO contract、account sync 字段或 reconciliation 字段。
- 不修改 `ExecutionReport` contract，不让 Trading Flow 解析 adapter-local models。
- 不把 broker raw payload、native status、DOM text、adapter dict 或 account identifier 暴露给 `OrderIntent`、`ExecutionReport` contract fields outside `raw_ref`、`PositionState` 或 `TradeReview`。

Activation Guard:

- 仅在 `INN-49` 被 `Main Session Codex` review 后，由主会话单独创建 / 激活 issue。
- 必须先读取 `INN-47` 交付物、`CCR-0003`、ADR-007、`docs/m1/contracts.md` 和 `docs/m1/runbook.md`。
- 所有 broker command evidence 必须是 fake adapter-local fixture；不得打开 TV UI、Tradovate、broker API 或真实 account。
- 当前不需要 CCR；若需要 unknown state、native broker id、multi-fill ledger、replace / OCO / bracket lifecycle、account sync 或 reconciliation 字段，先提交 CCR。

Acceptance:

- duplicate fake command evidence 不得产生重复 filled `ExecutionReport`，也不得重复打开 / partial `PositionState`。
- out-of-order fake command evidence 必须确定性投影为 accepted status、rejected / expired status 或 fail closed；不得从 cancelled / expired / rejected path 伪造成 filled report。
- 只有 approved `RiskDecision` + `OrderIntent.ready` / `submitted` 才能进入 fake broker projection；rejected risk、draft order 或 cancelled intent 不得产生 filled report。
- filled / allowed partial path 保留 `execution_report` traceability；non-fill statuses 不打开 `PositionState`。
- raw payload、native IDs、DOM text、adapter dict、account identifiers 不出现在 M1 core contract-facing objects。

Failure Stage Attribution:

- `[order]`: `OrderIntent` 或 `RiskDecision` 不满足进入 fake command projection 的前置条件。
- `[execution]`: duplicate / out-of-order fake command evidence、projection、`ExecutionReport` validation、`raw_ref` / leak guard 失败。
- `[position]`: filled / partial report 到 `PositionState` lifecycle 的 idempotent open / partial / no-open guard 失败。
- `[review]`: `TradeReview` 无法追溯 order / execution / position chain。

### 40.4 Suggested Issue INN-53

Title: `[M1][QA] 建立第九批 focused regression matrix 与 offline activation runbook`

Owner: `ict-qa-replay`

Branch: `m1-inn-53-ninth-batch-regression-readiness`

Issue ID: `896f7bd0-0796-4085-9a9d-045a8b67bf5b`

Status: `done`; PR #54 merged as `main@795a84d2d6397b93fe58b0d19ef9296214f90359`

Write Scope:

- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`
- `tests/acceptance/`
- `tests/unit/adapters/`
- `tests/unit/data_pipeline/`
- `tests/unit/planning/`
- `tests/unit/trading_flow/`
- `tests/unit/trade_manager/`

Forbidden Scope:

- 不调用 external LLM。
- 不接 live feed、MCP realtime、broker feed、外部数据库、network download、TV paper broker、Tradovate、live broker、external API 或真实订单。
- 不处理 token、secret、账号、验证码、订阅权限、vendor account、broker 权限或交易权限。
- 不修改 production flow 语义来迁就测试，不私改 contract。
- 不把 `INN-50` / `INN-51` / `INN-52` 的 fake / recorded / local gates 写成真实外部依赖已接入。

Activation Guard:

- 第九批最后启动，依赖 `INN-50` / `INN-51` / `INN-52` 完成并进入 review / merged。
- 必须由 `Main Session Codex` 重新确认 branch、write scope、forbidden scope、open CCR 和 latest main commit 后再切到 `todo`。
- 若 `INN-50` / `INN-51` / `INN-52` 任一发现 contract 不足，先处理 CCR，不能用 QA matrix 绕过。

Acceptance:

- runbook 记录第九批 gates、focused regression matrix、常用命令、失败阶段和 issue activation guard。
- matrix 覆盖 offline LLM preflight / redaction、recorded session continuity / snapshot hydration、fake broker idempotency / out-of-order command guard，并保留第八批 readiness command 的核心 coverage。
- regression command 在本地稳定通过，或明确记录既有环境限制和可接受 warning。
- 不留下需要 external LLM、live feed、broker feed、外部数据库、broker account、token、secret、vendor account 或真实订单才能通过的 M1 readiness gate。
- 完成后给出下一阶段 go / no-go 建议，但不自动启动真实外部依赖。

Failure Stage Attribution:

- `[data]`: recorded session continuity、manifest、normalization、watermark、session、`CandleSeries`。
- `[snapshot]`: `MarketStateSnapshot` build warnings、recent candles、snapshot-visible refs。
- `[plan]`: offline LLM preflight / redaction、envelope、taxonomy、`ProfileNarrativeInput`、`MarketNarrative`、`TradingPlanBuildResult`。
- `[setup]`: Unicorn / OTE setup fail-closed or confirmed path。
- `[risk]`: `RiskDecision` approved / rejected path。
- `[order]`: `OrderIntent` ready / rejected guard。
- `[execution]`: fake broker duplicate / out-of-order command projection、`ExecutionReport` validation、raw-ref / leak guard。
- `[position]`: filled / partial / non-fill idempotency lifecycle guard。
- `[review]`: traceability through plan / setup / candidate / risk / order / execution / position。
- `observability`: replay audit summaries and trace ids。

## 41. Work Order INN-57

Title: `[M1][LEAD] 第十批 Bar-driven replay 架构边界与全员上下文同步`

Activity Actor: `ict-architecture-lead`

Approved By: User

Owner: `ict-architecture-lead`

Issue ID: `ae719afa-cbb6-4242-af00-54f858ad0a10`

Status: done

Branch: `m1-inn-57-tenth-batch-bar-driven-planning`

Current task time confirmed: 2026-05-03 22:41:08 CST / `2026-05-03T22:41:08+08:00`

### 41.1 Shared Tenth-Batch Context

第十批不放弃“把散落 acceptance tests 节点串成统一入口”的原计划，而是把入口形态调整为 `bar-driven replay`。目标链路是：

```text
Local historical Candle stream
  -> M1BarDrivenRunner
  -> existing snapshot / plan / setup / risk / order / execution / position / review chain
  -> ReplayAuditSummary / artifact-friendly output
```

本批输入优先使用已提交的用户 `NQ 06-26` 1m real historical small slice，模拟 closed bar 逐根进入。该路径仍属于 offline / deterministic / local evidence，不代表 live feed、MCP realtime、broker feed、TV paper broker、Tradovate、external API、token、secret、account、captcha、交易权限或真实订单接入。

### 41.2 Baseline Reviewed

- Initial baseline reviewed by `ict-architecture-lead`: `main@51a1fb8` (`Document M1 real-data slice handoff`)。
- Current main after Main Session integration: `main@6c15ce0` (`Add M1 bar-driven replay runner`)。
- `INN-54`: user `NQ 06-26` 1m raw CSV read-only inspection done。
- `INN-55`: small real-data replay slice fixture integrated and verified；full raw CSV / full canonical CSV not committed。
- `INN-56`: duplicate backlog issue；do not activate。
- `INN-58`: local historical bar stream merged as `main@299fb04` (`Add local historical bar stream`)。
- `INN-59`: `M1BarDrivenRunner` merged as `main@6c15ce0` (`Add M1 bar-driven replay runner`)。
- `INN-60`: snapshot / detector boundary review done, read-only, no CCR。
- Existing M1 chain remains: snapshot / plan / setup / risk / order / execution / position / review / observability through accepted contracts。

### 41.3 Role Boundary

| Actor | Responsibility | Explicit Non-Responsibility |
| --- | --- | --- |
| `ict-qa-replay` | local historical bar-stream、fixtures、acceptance、regression matrix、failure-stage attribution | 不实现 `M1BarDrivenRunner`，不改 setup / order / execution / position semantics |
| `ict-trading-flow` | `M1BarDrivenRunner` 薄闭环入口；复用 existing flow / deterministic execution / lifecycle / observability | 不实现 data source、detector、broker 或 contract 字段变更 |
| `ict-market-structure` | snapshot / detector input boundary review；确认 runner 可依赖的 snapshot-facing contracts | 不实现 setup、risk、order、position、runner 或 data stream |
| `Main Session Codex` | 总架构、编排、review、merge、Feishu / session break / final status | 不通过 issue mention 循环触发 agents，不越过用户批准扩大 live / broker scope |

### 41.4 CCR Decision

当前第十批薄闭环不需要 CCR，前提是：

- bar stream 只输出现有 `Candle` / `CandleSeries` contract-visible data。
- `M1BarDrivenRunner` 是 orchestration / replay entry，不新增或改变 `MarketStateSnapshot`、`TradingPlan`、`ExecutionReport`、`PositionState`、`TradeReview` contract 字段或状态语义。
- runner 输出可以使用现有 `ReplayAuditSummary` / stage summaries / trace ids，或 issue-local result envelope；不得把未裁决字段写入跨 context contract。
- snapshot / plan 可以通过 existing fixtures、providers 或 accepted builders 注入；不要求本批从 raw candles 自动生成完整 ICT setup evidence。

CCR 触发条件：

- 需要新增 contract-facing runner output 字段、snapshot candle window 字段、plan status、execution status、position lifecycle state、review trace field 或 failure-stage enum。
- 需要改变 `Candle.is_closed`、`data_watermark`、`recent_candles`、`ReplayAuditSummary` stage status 语义。
- 需要让 detector / snapshot builder 对 raw real-data stream 暴露新的跨 context evidence model。

### 41.5 Forbidden Scope

- 不实现 production live feed、TradingView live、MCP realtime、broker feed、external API、TV paper broker、Tradovate、live broker、real broker adapter 或真实订单。
- 不处理 token、secret、vendor account、broker account、captcha、订阅权限或交易权限。
- 不提交完整 raw user CSV 或完整 canonical CSV。
- 不绕过 `TradingPlan`、`SetupDecision`、`RiskDecision` 或 `OrderIntent` 创建 execution / position。
- 不把 detector result 直接作为 order signal。
- 不把 fake / recorded / local evidence 写成 live capability。

### 41.6 Acceptance

- 第十批共享背景明确写入：目标是 `bar-driven replay`，不是 live feed。
- `INN-58` / `INN-59` / `INN-60` / `INN-61` 的 owner、branch、write scope、forbidden scope、activation guard 和 failure-stage attribution 与各自 issue 描述一致。
- 记录当前无需 CCR；后续 contract-facing 字段或状态语义变更必须先走 CCR。
- 在 `INN-57` 留中文结果评论，由 `Main Session Codex` review / merge / 切 `done`。

## 42. Tenth-Batch Bar-Driven Replay Work Orders

Activity Actor: `ict-architecture-lead`

Planning status: concrete issues were created by `Main Session Codex` with `Approved By: User`.
`INN-58` / `INN-59` / `INN-60` / `INN-61` are done. This section is the governance
ledger and does not itself authorize additional implementation.

Tenth-batch issue list:

| Issue | Issue ID | Title | Owner | Branch | Current Status |
| --- | --- | --- | --- | --- | --- |
| `INN-58` | `d8af48ee-5df6-4a4f-972b-7e4166f23f96` | `[M1][DATA] 建立本地历史 K 线 bar-stream replay 输入层` | `ict-qa-replay` | `m1-inn-58-local-historical-bar-stream` | `done` |
| `INN-59` | `a5469bbb-fddc-471c-aa2b-13544cfabfe3` | `[M1][FLOW] 建立 M1BarDrivenRunner 薄闭环入口` | `ict-trading-flow` | `m1-inn-59-m1-bar-driven-runner` | `done` |
| `INN-60` | `0ba0505e-37e9-4019-8014-ab8b9f2f5d6e` | `[M1][STRUCTURE] 审查 bar-driven snapshot / detector 输入边界` | `ict-market-structure` | `m1-inn-60-bar-driven-snapshot-boundary-review` | `done` |
| `INN-61` | `280ae9fc-868f-4140-87ec-98aab0c1118e` | `[M1][QA] 第十批 bar-driven replay acceptance 与 regression 收口` | `ict-qa-replay` | `m1-inn-61-tenth-batch-bar-driven-regression-readiness` | `done` |

Activation notes:

- `INN-58` owns `[data]` stream input and must not call trading flow runner.
- `INN-59` owns `M1BarDrivenRunner` orchestration and must consume existing / injected snapshot and plan providers; no live feed, detector implementation or broker integration.
- `INN-60` is boundary review and should stay issue-comment or narrow design-note scoped unless a CCR is required.
- `INN-61` was explicitly activated after `Main Session Codex` rechecked latest main, open CCR state,
  write scope and forbidden scope. It was merged as `main@ea3a16b`.

Failure Stage Attribution for this batch:

- `[data]`: local historical stream、closedness、ordering、watermark、source traceability。
- `[snapshot]`: snapshot hydration、recent candles、snapshot-visible refs。
- `[plan]`: structured profile / narrative / `TradingPlan` availability。
- `[setup]`: Unicorn / OTE setup fail-closed or confirmed path。
- `[risk]`: `RiskDecision` approved / rejected path。
- `[order]`: `OrderIntent` ready / rejected guard。
- `[execution]`: paper sim / fake broker projection output only; no live broker。
- `[position]`: `PositionState` lifecycle。
- `[review]`: `TradeReview` / `ReplayAuditSummary` traceability。

## 43. Next-Stage Agent Context

Activity Actor: `Main Session Codex`

Context sync time: `2026-05-03 23:19:29 CST` / `2026-05-03T15:19:29Z`

第十批已经把本地 closed-bar stream 串入 `M1BarDrivenRunner`，并通过 acceptance / regression
收口。下一阶段目标不是 live feed 或 broker，而是在 offline / deterministic 边界内把
HTF / multi-timeframe context 补进 bar-driven replay baseline，使后续 bias、narrative、
orderflow、snapshot hydration 和 setup flow 能在同一个 runner 入口下逐步验证。

Shared starting point:

- Latest main: `ea3a16b Add tenth-batch bar-driven replay readiness`.
- Readiness baseline: `python -m pytest tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/unit/replay tests/acceptance -q` -> `205 passed, 1 warning`.
- Current no-go: live feed、MCP realtime、broker feed、TV paper broker、Tradovate、broker /
  vendor account、token、secret、captcha、trading permission、external API 和真实订单。
- Data reality: user-provided `NQ 06-26` 1m data can support local replay evidence, but M1-only bars
  do not by themselves cover HTF bias / narrative / orderflow. Any HTF coverage must be explicit:
  either aggregate local bars where valid, or use versioned offline fixtures with clear source policy.

Agent boundaries for the next phase:

| Actor | Owns | Must Not Do |
| --- | --- | --- |
| `Main Session Codex` | 总架构、activation guard、review、merge、session break、Feishu progress、final裁决 | 不直接替 agent 扩大实现范围；不授权 live / broker / external scope |
| `ict-architecture-lead` | 下一批 work order、agent context、CCR 判断、multi-timeframe / HTF boundary plan | 不实现 detector、runner、setup、risk、order、data ingestion 或 tests |
| `ict-qa-replay` | local / recorded fixtures、multi-timeframe data policy、bar-driven acceptance / regression | 不修改 trading semantics、detector semantics 或 broker / live path |
| `ict-market-structure` | snapshot / detector / HTF evidence boundary review and contract impact analysis | 不生成 `TradeCandidate`、`RiskDecision`、`OrderIntent` 或 runner orchestration |
| `ict-trading-flow` | existing `M1BarDrivenRunner` integration points, plan/snapshot provider wiring, fail-closed flow behavior | 不做 data ingestion、detector implementation、external LLM、broker 或 real orders |

Every Multica agent must confirm current time at task start with:

```bash
date -Is
TZ=Asia/Shanghai date '+%Y-%m-%d %H:%M:%S %Z'
```

The next concrete step is a lead-owned planning issue for the HTF / multi-timeframe bar-driven
phase. Execution issues should stay backlog until `Main Session Codex` explicitly activates them
after checking latest main, open CCR state, write scope and forbidden scope.

## 44. UI Read-Model Context

Activity Actor: `Main Session Codex`

Related issue: `INN-62`

`INN-62` is a workspace UI task, not part of the M1 execution issue sequence. It was delivered by
`ict-architecture-lead` as an architecture projection and reviewed by `Main Session Codex`.

Integrated files:

- `docs/m1/user_interface/bloomberg_console.md`
- `docs/m1/user_interface/dashboard_state.schema.json`
- `docs/m1/user_interface/bloomberg_console.html`

Boundary:

- This is a UI read-model / prototype deliverable only.
- It does not modify M1 core contracts, production trading semantics, data ingestion, broker
  integration or live capability.
- `M1DashboardState` is a projection contract for the console. If a future implementation needs new
  core fields beyond existing M1 objects, it must go through CCR first.

Recommended follow-up, if activated later by `Main Session Codex`:

```text
[UI][PROJECTION] Build deterministic M1DashboardState projector from replay / paper-sim objects
```

No UI follow-up is currently activated by this ledger entry.

## 45. Work Order INN-63

Title: `[M1][LEAD] 第十一批 HTF / multi-timeframe bar-driven replay 规划与全员上下文同步`

Activity Actor: `ict-architecture-lead`

Approved By: User

Owner: `ict-architecture-lead`

Issue ID: `c0ead208-ed9c-4a09-b908-ac856313c500`

Status: done; reviewed and merged by `Main Session Codex` on 2026-05-03 23:38:42 CST

Branch: `m1-inn-63-htf-multitimeframe-bar-driven-planning`

Current task time confirmed: 2026-05-03 23:28:00 CST / `2026-05-03T23:28:00+08:00`

Main Session review:

- Review time confirmed: 2026-05-03 23:38:42 CST / `2026-05-03T15:38:42Z`.
- Reviewed agent output from run `e41ac9c5-aaba-4b9f-83a4-51ed46fcbbb1`.
- Accepted scope: governance docs and planning handoff only.
- Forbidden scope check: no production code, tests, live feed, broker, external API, external LLM,
  credentials, full raw CSV, full canonical CSV or real orders.
- Validation: agent `git diff --check` passed; main integration diff remains docs-only.

### 45.1 Activation Context

`Main Session Codex` rechecked and approved activation at 2026-05-03 23:26:50 CST /
`2026-05-03T15:26:50Z`. Current integration baseline is `main@a7b14d4`
(`Add Bloomberg console read-model prototype`). The UI read-model from `INN-62` is projection-only
and does not change core M1 contracts. Current open CCR state is none.

This work order is planning / governance only. It does not create, activate or implement execution
issues. Future execution issues must remain backlog until `Main Session Codex` explicitly confirms
latest main, branch, write scope, forbidden scope and open CCR state.

### 45.2 Goal And Non-Goal

第十一批目标是在 offline / deterministic 边界内为 `M1BarDrivenRunner` 补齐 HTF /
multi-timeframe readiness。目标不是替换第十批 closed-bar runner，而是让同一个 runner 入口能
逐步消费显式的 HTF context：

```text
Local / recorded M1 closed bars
  -> explicit HTF aggregation or versioned offline HTF fixtures
  -> MarketStateSnapshot.recent_candles / timeframe_states hydration
  -> TradingPlan provider with HTF profile / narrative evidence
  -> M1BarDrivenRunner fail-closed setup / risk / order / execution / position / review chain
```

Non-goal:

- 不接 live feed、MCP realtime、broker feed、external API、external LLM 或真实 broker。
- 不把 M1-only bars 写成已经覆盖 HTF bias / narrative / H1-H4 orderflow。
- 不新增 core contract 字段或状态语义来绕过 fixture / provider 不足。
- 不创建或激活 execution issue；只提出候选 issue。

### 45.3 M1-Only Coverage And Gap

M1-only closed bars can cover:

- `LocalHistoricalBarStream` closedness、ordering、watermark、source traceability。
- `M1BarDrivenRunner` per-bar orchestration and fail-closed localization。
- injected `MarketStateSnapshot` / `TradingPlan` provider happy path and rejection path。
- Unicorn / OTE setup chain under already-hydrated contract-visible evidence。
- `RiskDecision`、`OrderIntent`、deterministic paper-sim `ExecutionReport`、`PositionState`、
  `TradeReview` and `ReplayAuditSummary` traceability。

M1-only closed bars cannot by themselves cover:

- `WeeklyProfile` / `DailyProfile` / `SessionState` validity。
- H1 / H4 orderflow and HTF liquidity draw context。
- `MarketNarrative.directional_bias` / `draw_on_liquidity` quality。
- snapshot-visible HTF event refs and multi-timeframe `TimeframeState` completeness。
- plan provider behavior when HTF context is missing, stale, ambiguous or contract-incomplete。

Therefore the next execution batch must make HTF source policy explicit before trading-flow wiring is
treated as meaningful readiness.

### 45.4 Boundary Plan

Data / fixture boundary:

- Use only committed local / recorded fixtures. Do not call vendor APIs, TradingView live, MCP
  realtime, external database or broker feed.
- HTF evidence can be produced by deterministic aggregation from local M1 bars only where the target
  timeframe is valid for the fixture window. Existing `aggregate_batch` supports UTC-aligned M5 /
  M15 / H1; H4 / D1 require explicit session / calendar policy and should remain recorded fixture
  evidence until a separate aggregation decision is made.
- Partial HTF buckets must stay non-closed or fail closed; no silent fill, future leakage or
  "complete enough" inference.

Snapshot hydration boundary:

- Reuse existing `MarketStateSnapshot.recent_candles: dict[Timeframe, list[Candle]]` and
  `timeframe_states: dict[Timeframe, TimeframeState]` first.
- Snapshot providers must not expose detector private objects. HTF refs visible to setup / plan must
  still resolve through `active_events + recent_events`.
- `build_warnings` remain fail-closed for runner consumption.

TradingPlan provider boundary:

- `TradingPlan` still comes from structured `MarketNarrative` / profile input, not free text.
- Missing or stale HTF context must produce `None`, neutral / no-trade plan, or plan rejection before
  setup. It must not synthesize executable bias from M1-only bars.
- If `draw_on_liquidity` is a price, it still must trace back to snapshot-visible liquidity or
  key-level evidence before entering an executable plan.

Runner boundary:

- Prefer keeping `SnapshotProvider(candle, closed_candles)` and `PlanProvider(snapshot)` intact.
  Providers can aggregate / hydrate HTF context from the closed history without changing runner
  result contracts.
- Any need to change public runner result fields, failure-stage enum, provider contract, or core M1
  model fields must stop and raise a CCR.

### 45.5 CCR Decision

No CCR is needed for the proposed eleventh-batch plan if execution stays within these assumptions:

- HTF bars are represented as existing `Candle` objects keyed by existing `Timeframe` values.
- Snapshot hydration uses existing `MarketStateSnapshot.recent_candles`, `timeframe_states`,
  `active_events`, `recent_events`, `liquidity_map`, `structure_map` and `build_warnings`.
- `TradingPlan` provider uses existing `MarketNarrative`, `TradingPlan` and fail-closed builder
  semantics.
- `M1BarDrivenRunner` result envelope and `ReplayAuditSummary` contract are not expanded.

CCR trigger:

- Add or change `CandleSeries`, `MarketStateSnapshot`, `TimeframeState`, `MarketNarrative`,
  `TradingPlan`, `M1BarDrivenCandleResult`, `ReplayAuditSummary`, `ExecutionReport`,
  `PositionState` or `TradeReview` contract fields or status semantics.
- Add a new contract-facing timeframe / session calendar model for H4 / D1 aggregation.
- Allow unresolved HTF refs, raw vendor payload, detector private state, free-text narrative or
  provider diagnostics into core contracts.
- Change failure-stage semantics or require runner output to encode new HTF-specific stages.

### 45.6 Forbidden Scope

- No live market data, MCP realtime, broker feed, TV paper broker, Tradovate, live broker, external
  API, external database, external LLM, vendor account, broker account, credentials, captcha,
  subscription permission, trading permission or real orders.
- No full raw user CSV or full canonical CSV commit.
- No detector -> order shortcut; all executable paths still require `MarketStateSnapshot`,
  `TradingPlan`, `SetupDecision`, `TradeCandidate`, `RiskDecision` and `OrderIntent`.
- No production UI projector, broker path, live path or dashboard core field expansion in this batch.

### 45.7 Acceptance

- Candidate execution issues are documented with owner, branch, write scope, dependencies,
  activation guard, forbidden scope and parallel / serial order.
- M1-only coverage and HTF gaps are explicit.
- CCR decision and CCR triggers are explicit.
- `docs/m1/work_orders.md`, `docs/m1/multica_workspace.md`,
  `docs/m1/architecture_lead_memory.md` and a planning handoff under `docs/session_breaks/` are
  updated so another Agent can resume context from repo documents.
- Completion comment on `INN-63` confirms time, changed files, candidate issue list, CCR judgment,
  forbidden-scope status and next-step recommendation.

## 46. Eleventh-Batch Candidate Work Orders

Activity Actor: `ict-architecture-lead`

Planning status: candidate only. These issues are not created or activated by this ledger entry.

Recommended execution sequence:

1. `INN-64` and `INN-65` may run in parallel after `INN-63` is merged.
2. `INN-66` should wait for both `INN-64` data policy and `INN-65` snapshot boundary review.
3. `INN-67` must run last after `INN-64` / `INN-65` / `INN-66` are reviewed and merged.

| Candidate | Proposed Title | Owner | Proposed Branch | Dependency | Parallelism |
| --- | --- | --- | --- | --- | --- |
| `INN-64` | `[M1][DATA] 建立 offline HTF / multi-timeframe fixture 与 aggregation policy gate` | `ict-qa-replay` | `m1-inn-64-offline-htf-multitimeframe-fixtures` | `INN-63` merged | Can run with `INN-65` |
| `INN-65` | `[M1][STRUCTURE] 审查 HTF snapshot hydration / detector evidence contract impact` | `ict-market-structure` | `m1-inn-65-htf-snapshot-boundary-review` | `INN-63` merged | Can run with `INN-64` |
| `INN-66` | `[M1][FLOW] 接入 M1BarDrivenRunner multi-timeframe provider fail-closed wiring` | `ict-trading-flow` | `m1-inn-66-bar-driven-mtf-provider-wiring` | `INN-64` + `INN-65` reviewed | Serial after data / structure |
| `INN-67` | `[M1][QA] 第十一批 HTF / multi-timeframe bar-driven regression readiness` | `ict-qa-replay` | `m1-inn-67-eleventh-batch-mtf-regression-readiness` | `INN-64` + `INN-65` + `INN-66` merged | Last |

### 46.1 Suggested Issue INN-64

Owner: `ict-qa-replay`

Goal:

- Define offline HTF / multi-timeframe fixture policy for bar-driven replay.
- Prove valid M1 -> M5 / M15 / H1 deterministic aggregation where the local fixture window supports
  closed target buckets.
- Keep H4 / D1 as versioned recorded fixture evidence or explicit no-go until session / calendar
  policy is separately accepted.

Write scope:

- `tests/fixtures/replay_data/`
- `tests/fixtures/`
- `tests/unit/data_pipeline/`
- `tests/acceptance/`
- `docs/m1/acceptance_scenarios.md` and `docs/m1/runbook.md` only for gate documentation.

Activation guard:

- `INN-63` merged.
- `Main Session Codex` confirms latest main, open CCR state none, and no live / broker / external
  scope.

Forbidden:

- Do not modify setup, detector, risk, order, execution, position, review or runner semantics.
- Do not submit full raw CSV / full canonical CSV.
- Do not silently fill gaps or mark incomplete HTF buckets closed.

Acceptance:

- Fixture policy states which HTF bars are aggregated, which are recorded, and which are no-go.
- Tests catch mixed symbol / timeframe, partial bucket, ordering, duplicate and future-leakage cases.
- Artifacts remain local / deterministic and source-traceable.

### 46.2 Suggested Issue INN-65

Owner: `ict-market-structure`

Goal:

- Review whether existing `MarketStateSnapshot` / `TimeframeState` / ref-resolution contracts are
  sufficient for HTF / multi-timeframe bar-driven readiness.
- Define snapshot hydration expectations for HTF `recent_candles`, `timeframe_states`,
  `liquidity_map`, `structure_map` and event refs without implementing detectors.

Write scope:

- Read-only code review and issue comment by default.
- If a repository note is explicitly requested by `Main Session Codex`, keep it under
  `docs/m1/work_orders.md` or a future accepted CCR path.

Activation guard:

- `INN-63` merged.
- `Main Session Codex` confirms latest main and whether `INN-64` is running in parallel.

Forbidden:

- Do not implement detectors, setup, runner, data stream, risk, order or tests.
- Do not add contract fields directly. If current contracts are insufficient, raise a CCR blocker.

Acceptance:

- Confirms no-CCR path if existing `recent_candles` / `timeframe_states` / ref-resolution invariants
  are sufficient.
- Otherwise lists the minimal CCR request and blocks `INN-66` until adjudicated.
- Documents failure modes for stale HTF candle, unresolved HTF ref, mismatched symbol / timeframe and
  missing DOL evidence.

### 46.3 Suggested Issue INN-66

Owner: `ict-trading-flow`

Goal:

- Wire `M1BarDrivenRunner` providers so existing runner entry can consume multi-timeframe
  `MarketStateSnapshot` and `TradingPlan` inputs.
- Preserve fail-closed behavior when HTF context is missing, stale, neutral, no-trade or
  contract-incomplete.

Write scope:

- `src/ict_trader/replay/`
- `tests/unit/replay/`
- `tests/fixtures/m1_unicorn_replay.py`
- `tests/fixtures/m1_ote_replay.py`
- Narrow planning/provider helper modules only if they reuse existing contracts.

Activation guard:

- `INN-64` data policy reviewed.
- `INN-65` contract impact review says no CCR is required, or the required CCR has been accepted.
- `Main Session Codex` confirms latest main and forbidden scope.

Forbidden:

- Do not implement data ingestion, detector internals, external LLM, broker, live feed or real
  orders.
- Do not change runner result contract, `ReplayStage`, core M1 contracts or plan semantics without
  accepted CCR.
- Do not synthesize executable `TradingPlan` from M1-only candles.

Acceptance:

- Provider wiring can produce snapshot / plan success path with M1 + HTF context.
- Missing / stale HTF context fails at `[snapshot]` or `[plan]` before setup.
- Neutral / no-trade narrative cannot produce executable setup / order path.
- Existing tenth-batch runner regression remains green.

### 46.4 Suggested Issue INN-67

Owner: `ict-qa-replay`

Goal:

- Add eleventh-batch focused regression / readiness matrix after HTF fixture, snapshot review and
  provider wiring land.
- Record the new default command and go / no-go for future offline HTF bar-driven work.

Write scope:

- `tests/unit/data_pipeline/`
- `tests/unit/replay/`
- `tests/unit/planning/`
- `tests/acceptance/`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`
- `docs/session_breaks/` readiness handoff only if requested.

Activation guard:

- `INN-64` / `INN-65` / `INN-66` merged or explicitly reviewed by `Main Session Codex`.
- Open CCR state none, or any needed CCR accepted and implemented.

Forbidden:

- Do not change production semantics to make regression pass.
- Do not add live / broker / external dependency to readiness.
- Do not relabel fake / recorded / local evidence as live capability.

Acceptance:

- Focused command covers `[data]`, `[snapshot]`, `[plan]`, `[setup]`, `[risk]`, `[order]`,
  `[execution]`, `[position]`, `[review]` and observability surfaces.
- Regression matrix distinguishes M1-only orchestration readiness from true HTF context readiness.
- Final handoff recommends next go / no-go without activating live / broker scope.

## 47. Twelfth-Batch Entry Setup Smoke Work Orders

Activity Actor: Main Session Codex for orchestration / review / merge; Multica agents as listed below.

Approved By: User

Current main before this documentation update: `3bb68a0` (`Add entry setup smoke acceptance gate`)

Goal:

- 快速打通 repo-local Unicorn / OTE entry setup 完整链路，让本地命令可以从 fixture candle data 进入 `M1BarDrivenRunner`，并到达 setup、risk、order、paper-sim execution、position、review summary。
- 保持 offline / deterministic / local fixture 边界，作为 M1 MVP 的 smoke acceptance，不把该能力描述成 live trading。

Issue status:

| Issue | Owner | Responsibility | Status / evidence |
| --- | --- | --- | --- |
| `INN-69` | `ict-architecture-lead` | 第十二批目标拆解、职责边界、no-go guard 和台账同步 | `done`; planning / governance only |
| `INN-70` | `ict-trading-flow` | 通过现有 `M1BarDrivenRunner` 暴露 Unicorn / OTE smoke CLI | `done`; merged as `main@1c603a9` |
| `INN-71` | `ict-market-structure` | read-only review fixture / snapshot / contract 边界 | `done`; no CCR required |
| `INN-72` | `ict-qa-replay` | acceptance gate、runbook 和 scenario 收口 | `done`; merged as `main@3bb68a0` |

Runtime entry:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --compact
```

Editable install alternative:

```bash
python -m pip install -e .
python -m ict_trader.replay.entry_setup_smoke --setup unicorn --compact
python -m ict_trader.replay.entry_setup_smoke --setup ote --compact
```

Focused acceptance:

```bash
python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py
python -m pytest tests/unit/replay/test_entry_setup_smoke.py tests/acceptance/test_m1_entry_setup_smoke_gate.py
```

Current evidence:

- Unicorn smoke and OTE smoke both return one JSON object with `failure_stage: null`, `skip_reason: null`, `setup_decision_status: confirmed`, `risk_status: approved`, `order_status: ready`, `execution_status: filled`, `position_status: open`, and non-empty `review_id`.
- `python -m pytest tests/unit/replay/test_entry_setup_smoke.py tests/unit/replay/test_bar_driven_runner.py tests/unit/trading_flow/test_unicorn_flow.py tests/unit/trading_flow/test_ote_flow.py` -> 44 passed, 1 existing `asyncio_mode` warning.
- `python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py` -> 2 passed, 1 existing `asyncio_mode` warning.
- `python -m pytest tests/unit/replay/test_entry_setup_smoke.py tests/acceptance/test_m1_entry_setup_smoke_gate.py` -> 6 passed, 1 existing `asyncio_mode` warning.
- `python -m compileall src/ict_trader/replay tests/acceptance/test_m1_entry_setup_smoke_gate.py` -> passed.

No-go:

- Do not attach live feed, Databento, broker, external API, external LLM, credentials, secrets, or real orders to this smoke path.
- Do not let setup code bypass risk, order, execution, position, or review stages.
- Do not relabel repo-local fixtures as realtime production input.

Next recommended batch:

- Connect user-provided historical slices into a controlled replay provider where contract-compatible.
- Design a read-only realtime candle ingestion adapter separately, with cloud/container deployment in mind.
- Expand negative / failure-stage fixtures for `[data]`, `[snapshot]`, `[plan]`, `[setup]`, `[risk]`, `[order]`, `[execution]`, `[position]`, and `[review]`.

## 48. Real Historical Setup Validation Work Orders

Activity Actor: Main Session Codex for orchestration / review / merge; Multica agents as listed below.

Approved By: User

Current main before `INN-77` activation: `4d3fdd8` (`Add real historical entry setup smoke source`)

Goal:

- 把用户 NQ 真实历史 M1 K 线的 sanitized repo slice 纳入 controlled local historical setup
  validation acceptance。
- 保持 `local_historical` replay provider、fixture/manual snapshot source、fixture/manual plan
  source 和 detector-generated snapshot / plan 的边界清晰。
- 记录当前真实 K 线 setup validation 只证明 data ingress + fail-closed localization，不证明
  realtime production setup generation。

Issue status:

| Issue | Owner | Responsibility | Status / evidence |
| --- | --- | --- | --- |
| `INN-74` | `ict-qa-replay` | 用户 Windows Downloads 原始文件 read-only profile，repo 内只保留 sanitized real-data slice / manifest | `done`; full raw file not committed |
| `INN-75` | `ict-market-structure` | 审查真实 M1 candles alone 是否可生成 detector-backed `MarketStateSnapshot` / `TradingPlan` | `done`; conditional go, current answer is no |
| `INN-76` | `ict-trading-flow` | `entry_setup_smoke` 支持 `--replay-source local_historical` 并输出 provenance / fail-closed summary | `done`; merged as `main@4d3fdd8` |
| `INN-77` | `ict-qa-replay` | real historical setup validation acceptance gate、runbook 和 scenario 收口 | `done`; agent branch `agent/ict-qa-replay/f110da03`, merged after Main Session review as `main@8225c34` |

Focused acceptance:

```bash
python -m pytest tests/acceptance/test_m1_real_historical_setup_validation_gate.py
python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py
```

Manual CLI probes:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --snapshot-source fixture --plan-source none --compact
```

`INN-77` expected evidence at that baseline, superseded by `INN-82` for current main:

- Repo-local Unicorn / OTE fixture smoke remains happy path and reaches `TradeReview`.
- Default `local_historical` real-data run returns exit code `1` with
  `failure_stage="snapshot"` and `skip_reason="[snapshot] snapshot provider returned None"`.
- Explicit fixture/manual snapshot with no plan returns exit code `1` with
  `failure_stage="plan"` and `skip_reason="[plan] TradingPlan is required"`.
- Summary surfaces `replay_source_kind`, `replay_provider`, `replay_source_id`, `manifest_path`,
  `data_slice_id`, `data_slice_paths`, `snapshot_source` and `plan_source`.
- Current `INN-82` baseline after `INN-79` / `INN-80` / `INN-81` is different: default
  `local_historical` now hydrates detector-backed snapshot and fails at `[plan]` because no plan is
  wired; structured plan source rejects the real NQ slice at `[plan]` because DOL is missing.

No-go:

- Do not describe the current real-data slice as realtime feed, Databento, live market data,
  full backtest, broker readiness or production setup generation.
- Do not use fixture/manual snapshot or plan source as if it were detector-generated.
- Do not implement detector, snapshot generator, setup flow, broker, external API / LLM,
  credentials, account permission or real orders in this batch.
- Do not change `M1BarDrivenRunner`, `MarketStateSnapshot`, `TradingPlan`, `SetupDecision` or
  shared result contract to make acceptance pass. If those contracts are insufficient, submit CCR.

Realtime adapter remaining gap:

- Define candle adapter contract for closedness, sequencing, watermark, reconnect, duplicate,
  gap and session calendar behavior.
- Implement detector-backed snapshot hydration from closed real candles through accepted
  `MarketStateSnapshot` contract.
- Add accepted `TradingPlan` / narrative provider path; raw candles cannot directly create plan.
- Keep broker / execution / account permissions behind separate user approval, issue and guards.

## 49. Work Order INN-78

Title: `[M1][LEAD] 第十四批真实K线最小闭环架构边界与执行计划`

Activity Actor: `ict-architecture-lead`

Approved By: User

Owner: `ict-architecture-lead`

Issue ID: `3f9eb454-d5a8-4503-91f7-5f2243b1bcfc`

Status: done; merged by Main Session Codex after review

Branch: `agent/ict-architecture-lead/44e47758`

Current task time confirmed: 2026-05-04 08:24:43 CST / `2026-05-04T08:24:43+08:00`

Current main at checkout: `b2ec5a9` (`Record real historical setup validation handoff`)

### 49.1 Goal

第十四批不改变 M1 主链路，不实现 detector、plan provider、runner、QA tests 或生产代码。目标是把真实 K 线最小闭环的 next-step 边界收紧：

```text
local_historical / future recorded-live / future realtime adapter
  -> closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> structured MarketNarrative / TradingPlan provider
  -> M1BarDrivenRunner / entry_setup_smoke
  -> setup / risk / order / execution / position / review
```

`INN-78` historical baseline 当时只验证到这里：

- `local_historical` sanitized real-data slice 可以被读取并进入 smoke CLI。
- default real-data run 必须在 `[snapshot]` fail closed，因为当时没有 detector-backed
  `MarketStateSnapshot` provider。
- 即使显式使用 fixture/manual snapshot，没有 `TradingPlan` 时也必须在 `[plan]` fail closed。

Current `INN-82` baseline after `INN-79` / `INN-80` / `INN-81` is different:

- default `local_historical` now uses `snapshot_source="detector"` and hydrates a detector-backed
  `MarketStateSnapshot` through `ict_trader.market_state.build_detector_backed_snapshot`。
- with default `plan_source="none"`, the same real-data path fails closed at `[plan]` with
  `TradingPlan is required`。
- with `--plan-source structured`, the public
  `ict_trader.planning.DeterministicTradingPlanProvider` runs and rejects at `[plan]`
  `MarketNarrative.draw_on_liquidity is required`。
- None of these states proves realtime, live feed, Databento, broker, external API / LLM,
  credentials, account permission, trading permission or real-order readiness。

### 49.2 Closed Candle Stream Boundary

`docs/m1/contracts.md` 的 `Closed Candle Stream` section 是第十四批之后的 data-facing 事实来源：

- `ts_utc` 是 UTC-aware bar open time，不能使用 vendor close/end label 直接进入 core。
- 只有 `is_closed=True` 的 final OHLCV bar 可进入 `CandleSeries`、`M1BarDrivenRunner`、detector
  或 snapshot provider。
- Sequence 必须在 `(source_id, symbol, timeframe)` 内严格递增；timestamp 必须严格递增。
- Per-bar `data_watermark` 表示当前消费者可见的 latest closed candle `ts_utc`，不能暴露同一
  finite dataset 的未来 candle。
- Duplicate、out-of-order、non-UTC、mixed symbol/timeframe、unknown gap、open bar 和 ambiguous
  reconnect state 都归因到 `[data]` 并 fail closed。
- Session gap 只有在 explicit versioned session calendar 能解释时才可接受；未知 calendar 不能由
  snapshot、plan、flow 或 QA 猜测。
- Future `recorded-live` 只能作为 versioned local capture evidence；future realtime adapter 必须是
  read-only candle ingestion path，且未在当前 M1 授权中实现。

### 49.3 Agent Boundaries

| Responsibility | Owner | Must do | Must not do |
| --- | --- | --- | --- |
| Closed candle source / QA evidence | `ict-qa-replay` | 管理 local / recorded fixtures、closedness、sequence、watermark、duplicate / gap acceptance、runbook 和 regression matrix | 不改 detector、plan、setup、risk、order、execution、position 或 production semantics |
| Snapshot hydration | `ict-market-structure` | 从 closed candles 和 detector evidence hydration `MarketStateSnapshot`，保持 refs 可在 `active_events + recent_events` 解析 | 不生成 `TradingPlan`、`TradeCandidate`、`RiskDecision`、`OrderIntent` 或 runner output |
| Structured plan provider | `ict-planning` if later created; otherwise planning sub-scope under `ict-trading-flow` | 只从 structured `MarketNarrative` / profile input、validated DOL 和 snapshot-visible evidence 生成 `TradingPlan` | 不从 raw candles、free text、detector private state 或 fixture shortcuts 直接脑补 executable plan |
| Flow / smoke orchestration | `ict-trading-flow` | 消费 snapshot + plan，维持 `M1BarDrivenRunner` / `entry_setup_smoke` 的 fail-closed stage attribution | 不做 data ingestion、detector implementation、external LLM、broker、live feed 或真实订单 |
| Integration gate | `Main Session Codex` | activation guard、review、merge、session break 和最终 go / no-go | 不越过用户授权扩大 realtime / broker / external scope |

### 49.4 Dependency Order

Recommended execution order for a future implementation batch:

1. Data / QA first: define and test closed candle adapter evidence for `local_historical` and future
   `recorded-live` without network or broker scope.
2. Snapshot second: `ict-market-structure` hydrates detector-backed `MarketStateSnapshot` from the
   closed history and fails closed on missing / stale / unresolved evidence.
3. Plan third: planning provider builds or rejects `TradingPlan` from structured profile / narrative
   input and snapshot-visible DOL; raw candles alone remain insufficient.
4. Flow fourth: `ict-trading-flow` wires only existing runner / smoke inputs after snapshot and plan
   providers are contract-ready.
5. QA last: `ict-qa-replay` expands regression / runbook after data, snapshot, plan and flow behavior
   are reviewed.

### 49.5 CCR Decision

No CCR is needed for `INN-78` because this issue documents the semantics of existing public objects
and boundaries: `Candle`, `CandleSeries`, `LocalHistoricalReplayBar`, `MarketStateSnapshot`,
`TradingPlan`, `M1BarDrivenRunner` and `ReplayAuditSummary`.

Future work must submit a CCR before implementation if it needs any of the following:

- New or changed fields / statuses on `Candle`, `CandleSeries`, `MarketStateSnapshot`,
  `TimeframeState`, `MarketNarrative`, `TradingPlan`, `M1BarDrivenCandleResult`,
  `ReplayAuditSummary`, `ExecutionReport`, `PositionState` or `TradeReview`.
- A contract-facing realtime adapter state model, reconnect state, correction / revision model,
  unknown gap state, sequence checkpoint or session calendar object.
- A new failure-stage enum, runner result field, snapshot provider signature or plan provider
  signature.
- Raw vendor payload, adapter diagnostics, detector private state, free-text narrative or broker
  evidence crossing into core M1 contracts.

### 49.6 No-Go

- 不把 `local_historical` 或 future `recorded-live` 描述成 realtime production readiness。
- 不接 Databento、TradingView realtime、MCP realtime、broker feed、TV paper broker、Tradovate、
  external API、external LLM、credentials、account permission、trading permission 或真实订单。
- 不把真实 M1 candles 直接写成 detector-backed snapshot、bias、DOL、narrative 或 executable
  `TradingPlan`。
- 不通过 fixture/manual snapshot 或 manual plan 绕过 `[snapshot]` / `[plan]` blocker。
- 不修改 production semantics 或 shared contracts 来让 smoke acceptance pass。

## 50. Work Order INN-82

Title: `[M1][QA] 收口第十四批真实K线最小闭环 acceptance 与 runbook`

Activity Actor: `ict-qa-replay`

Approved By: User

Owner: `ict-qa-replay`

Issue ID: `93bcdff0-7885-4ea0-b443-500e6b110f3f`

Status: QA closure authored; pending Main Session Codex review / merge

Branch: `agent/ict-qa-replay/d4fafbf6`

Current task time confirmed: 2026-05-04 09:42:03 CST / `2026-05-04T09:42:03+08:00`

Current main at checkout: `e686559` (`Wire structured entry setup plan source`)

### 50.1 Goal

在 `INN-79` / `INN-80` / `INN-81` 合入后，建立真实 K 线最小验证链的 QA closure：

```text
local_historical NQ 20-row closed candles
  -> detector-backed MarketStateSnapshot
  -> none / structured TradingPlan source
  -> M1BarDrivenRunner
  -> explicit fail-closed stage summary
```

本 work order 只收口 acceptance / runbook / regression matrix，不实现 detector、plan provider、
flow wiring、realtime feed、Databento、broker、external API / LLM、credentials 或真实订单。

### 50.2 Write Scope

- `tests/acceptance/test_m1_real_historical_setup_validation_gate.py`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`
- `docs/m1/work_orders.md`

不修改 production code、shared contracts、detector semantics、snapshot semantics、setup / risk /
order / position / review semantics。

### 50.3 Acceptance Closure

This section records the `INN-82` baseline. Current `INN-87` behavior supersedes the structured
real-data `[plan]` rejection with setup-stage fail-closed behavior; see section 51.6.

Focused command:

```bash
python -m pytest tests/acceptance/test_m1_real_historical_setup_validation_gate.py
```

Focused regression command:

```bash
python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py
```

Covered scenarios:

- Repo-local Unicorn / OTE fixture happy path still reaches `TradeReview` with fixture data,
  fixture snapshot and fixture plan metadata.
- Repo-local Unicorn / OTE fixture + `--plan-source structured` still reaches review through
  `ict_trader.planning.DeterministicTradingPlanProvider`.
- `local_historical` default uses detector-backed snapshot metadata and fails closed at `[plan]`
  because `plan_source="none"`.
- `local_historical --plan-source structured` uses detector snapshot + public structured provider
  and honestly fails closed at `[plan] MarketNarrative.draw_on_liquidity is required`.
- Missing real-data dataset fails closed at `[data]`.
- Explicit `--snapshot-source none` fails closed at `[snapshot]`.
- `[setup]` negative stage is covered through public `M1BarDrivenRunner` contract with a fixture
  plan allowlist mismatch. Current `entry_setup_smoke` CLI does not expose a setup-negative flag.

### 50.4 INN-82 Capability Boundary

`INN-82` true K-line setup validation capability at that baseline:

- Can load the sanitized `NQ 06-26` 1m 20-row local historical slice from the versioned manifest.
- Can hydrate a minimal detector-backed `MarketStateSnapshot` by default.
- Can route the snapshot into the public structured plan provider and surface deterministic
  rejection metadata.
- Can localize fail-closed outcomes at `[data]`, `[snapshot]`, `[plan]` and contract-level
  `[setup]` without claiming realtime / live / broker readiness.

`INN-82` no-go:

- The detector snapshot does not yet provide enough DOL / structure evidence for an accepted
  executable `TradingPlan` from the real NQ slice.
- Raw real candles cannot directly create `TradingPlan`, `SetupDecision`, `TradeCandidate`,
  `RiskDecision`, `OrderIntent`, `ExecutionReport`, `PositionState` or `TradeReview`.
- Fixture/manual snapshot or plan sources must stay explicit and cannot be described as detector
  or production readiness.

### 50.5 Remaining Gaps Before Realtime Candle Adapter / Production Feed

- Define / implement a separate realtime or recorded-live closed candle adapter with sequence,
  watermark, duplicate, reconnect, correction and session calendar policy.
- Strengthen detector-backed `MarketStateSnapshot` hydration so DOL and setup evidence are
  snapshot-visible and resolvable from real closed candles.
- Add an accepted structured narrative / plan provider path that can produce an executable
  `TradingPlan` without inventing evidence from raw candles.
- Add separate live / broker / credentials / account / permission guards before any external feed,
  broker adapter or real order path is considered.

No CCR is required for `INN-82`; it only adds QA assertions and documentation around existing public
CLI / contracts. A future CLI flag or contract field for richer setup-negative scenarios would need
separate review before implementation.

## 51. Work Order INN-83

Title: `[M1][LEAD] 第十五批真实K线证据链路工作拆解与全员上下文同步`

Activity Actor: `ict-architecture-lead`

Approved By: User

Owner: `ict-architecture-lead`

Issue ID: `58a3e518-ceba-481e-892d-29cafd158482`

Status: done; reviewed / merged by Main Session Codex at `main@feef83a`

Branch: `agent/ict-architecture-lead/c4fd4b6e`

Current task time confirmed: 2026-05-04 18:40:07 CST / `2026-05-04T18:40:07+08:00`

Current main at checkout: `bd6a8ab` (`Archive real K-line validation closure`)

### 51.1 Goal

第十五批不改变 M1 主链路，不实现 production code。目标是把当前真实 K 线 local historical
链路从 `[plan] MarketNarrative.draw_on_liquidity is required` 推进到更可审查的 evidence /
setup-stage validation：

```text
local_historical sanitized NQ 06-26 1m 20-row slice
  -> closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> snapshot-visible liquidity / key-level / DOL evidence
  -> structured TradingPlan source
  -> entry_setup_smoke setup-stage summary or more specific fail-closed reason
```

第十五批的真实目标不是把 20-row slice 伪造成可交易信号，而是确认：

- detector 是否能从 closed candles 产生合法、contract-visible、可解析的 DOL evidence；
- structured plan provider 是否只消费 snapshot-visible evidence，而不从 raw candles 脑补 plan；
- flow 是否在 snapshot + plan 均准备好后推进到 `[setup]` 或给出更具体 setup rejection；
- QA 是否能用 acceptance / runbook 固化这些边界。

### 51.2 Execution Issues And Boundaries

| Issue | Owner | Must do | Must not do | Activation / dependency |
| --- | --- | --- | --- | --- |
| `INN-84` | `ict-market-structure` | 从真实 closed candles 和现有 detector output hydration snapshot-visible liquidity / key-level / DOL evidence；refs 必须能通过 existing `MarketStructureEvent` / `MarketStateSnapshot` / `EntityRef` 解析 | 不生成 `TradingPlan`、narrative、setup、risk、order、execution、position、broker 或 runner behavior；不硬编码真实 slice evidence | 可与 `INN-85` 并行；若 20-row slice 不足以生成合法 evidence，必须 blocker / fail closed |
| `INN-85` | `ict-planning` | 让 public structured plan provider 消费 `ProfileNarrativeInput` / `MarketNarrative` 与 snapshot-visible DOL；`EntityRef` 必须在 snapshot 内解析，price DOL 必须可追溯到 liquidity / key-level evidence | 不从 raw candles、detector private state、free text 或 fixture shortcut 脑补 plan；不实现 detector、snapshot、setup、risk、order 或 broker | 可与 `INN-84` 并行；accepted path 依赖 snapshot evidence，缺 evidence 时输出明确 rejection |
| `INN-86` | `ict-trading-flow` | 等 `INN-84` / `INN-85` review / merge 或 blocker 后，串联 `entry_setup_smoke --replay-source local_historical --snapshot-source detector --plan-source structured`；summary 必须准确定位 `[setup]` 或更早 fail stage | 不实现 detector / snapshot hydration / plan provider；不绕过 `MarketStateSnapshot` / `TradingPlan` / `RiskDecision` 直接下单 | 只在 `INN-84` 和 `INN-85` 完成或明确 blocker 后激活 |
| `INN-87` | `ict-qa-replay` | 等 `INN-86` 后收口 acceptance、runbook、regression 和 capability boundary；覆盖 fixture 不退化、local historical metadata、`[data]` / `[snapshot]` / `[plan]` / `[setup]` negative cases | 不为了 acceptance 修改 production semantics；不实现 detector、plan provider、flow wiring、live feed、broker 或 external path | 只在 `INN-86` 完成 review / merge 或明确 blocker 后激活 |

`INN-84` 与 `INN-85` 的依赖关系是 contract coupling，不是职责合并：structure 只提供可解析 evidence；
planning 只验证并消费 evidence；任何一方缺字段或状态语义时先提交 blocker / CCR。

### 51.3 Acceptance口径

第十五批完成后，`INN-87` 至少要能证明：

- repo-local Unicorn / OTE fixture smoke 不能退化，fixture + structured plan provider 仍可 reach
  `TradeReview`；
- local historical default `plan_source="none"` 仍 fail closed at `[plan]`；
- local historical + `snapshot_source="detector"` + `plan_source="structured"` 在有合法 DOL
  evidence 时可以推进到 `[setup]`，或在 evidence / setup 不足时给出更具体、可审查 rejection；
- negative cases 至少覆盖 `[data]`、`[snapshot]`、`[plan]`、`[setup]`；
- summary metadata 必须区分 `local_historical`、detector snapshot、structured plan、fixture /
  manual source，以及 realtime / live / broker no-go。

Target smoke command shape:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --snapshot-source detector --plan-source structured --compact
```

如果真实 20-row slice 仍不足以支持 executable setup，正确交付是 fail-closed summary 和具体
rejection reason，不是伪造 positive path。

### 51.4 CCR Decision

At planning time, no CCR is required if the implementation reuses existing public contracts:
`Candle`, `CandleSeries`, `MarketStructureEvent`, `MarketStateSnapshot`, `EntityRef`,
`MarketNarrative.draw_on_liquidity`, `TradingPlan`, `TradingPlanBuildResult`,
`M1BarDrivenRunner` and `EntrySetupSmokeSummary`。

Submit blocker / CCR before implementation if any issue needs:

- new or changed contract-facing fields / statuses on `MarketStateSnapshot`, `TimeframeState`,
  `MarketNarrative`, `TradingPlan`, `TradingPlanBuildResult`, `M1BarDrivenCandleResult`,
  `EntrySetupSmokeSummary` or `ReplayAuditSummary`;
- new snapshot / plan provider signatures, new failure-stage enum values, new runner output fields
  or new DOL resolution status semantics;
- raw candle data, detector private state, free-text narrative, raw vendor payload, external LLM
  output or broker evidence to cross into core M1 contracts;
- any contract-facing realtime adapter, session calendar, reconnect, correction, gap or watermark
  state beyond the existing closed candle stream boundary.

### 51.5 No-Go

- 不接 realtime feed、Databento implementation、TradingView realtime、MCP realtime、broker feed、
  TV paper broker、Tradovate、live broker、external API / LLM、credentials、account permission、
  trading permission 或真实订单。
- 不读取或提交完整 raw user CSV；只使用 repo-local sanitized fixture / manifest。
- 不把 `local_historical` validation 写成 realtime、full backtest、production readiness 或 broker
  readiness。
- 不从 raw candles 直接生成 `TradingPlan`、`SetupDecision`、`TradeCandidate`、`RiskDecision`、
  `OrderIntent`、`ExecutionReport`、`PositionState` 或 `TradeReview`。
- 不使用 fixture/manual snapshot、manual plan、hard-coded DOL 或 fallback provider 绕过 `[snapshot]`
  / `[plan]` / `[setup]` blocker。

### 51.6 INN-87 QA Closure Baseline

Current main baseline for QA closure: `origin/main@7650cd9`
(`Capture real setup boundary in entry smoke`).

Observed real K-line chain boundary:

```text
local_historical NQ 06-26 1m 20-row slice
  -> closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> snapshot-visible confirmed BSL / SSL DOL evidence
  -> structured TradingPlan provider accepted
  -> setup-stage fail-closed
```

Current Unicorn / OTE structured real-data smoke behavior:

- `[data]`: `pass`, `audit_stage_subject_statuses["data"]="local_historical"`.
- `[snapshot]`: `pass`, provider `ict_trader.market_state.build_detector_backed_snapshot`.
- `[plan]`: `pass`, provider `ict_trader.planning.DeterministicTradingPlanProvider`,
  `plan_build_status="accepted"` and no plan rejection reasons.
- `[setup]`: `audit_stage_statuses["setup"]="pass"` only means object capture;
  business boundary is `failure_stage="setup"`, `setup_decision_status="not_applicable"` and
  `skip_reason="[setup] MarketStateSnapshot.structure_map.current_direction is not directional"`.
- Downstream objects remain absent: `candidate_id`, `risk_status`, `order_status`,
  `execution_status`, `position_status` and `review_id` are all null.

Focused QA commands:

```bash
python -m pytest tests/unit/replay/test_entry_setup_smoke.py -q
python -m pytest tests/unit/replay/test_bar_driven_runner.py tests/unit/replay/test_entry_setup_smoke.py -q
python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py -q
python -m pytest tests/acceptance/test_m1_real_historical_setup_validation_gate.py -q
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --snapshot-source detector --plan-source structured --compact
```

This closure keeps the no-go intact: no realtime feed, Databento, broker, external API / LLM,
credentials, account permission, trading permission or real orders; no production semantics,
detector, plan provider, flow wiring or shared contract changes for acceptance.

## 52. Work Order INN-88

Title: `[M1][LEAD] 第十六批真实K线方向证据链路工作拆解与上下文同步`

Activity Actor: `ict-architecture-lead`

Approved By: User

Owner: `ict-architecture-lead`

Issue ID: `8e1a3ff9-483c-44bb-bbbd-101332d6b089`

Status: governance sync authored; pending Main Session Codex review / merge

Branch: `agent/ict-architecture-lead/53e3c567`

Current task time confirmed: 2026-05-04 19:30:55 CST / `2026-05-04T19:30:55+08:00`

Current main at checkout: `fd951ed` (`Close real K-line setup QA boundary`)

### 52.1 Goal

第十六批不改变 M1 主链路，不实现 production code。目标是在第十五批完成的真实 K 线
evidence-chain 基础上，处理当前真实 NQ 1m local historical 链路的下一处真实 gap：

```text
local_historical sanitized NQ 06-26 1m real-data slice
  -> closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> snapshot-visible BSL / SSL DOL evidence
  -> structured TradingPlan accepted
  -> [setup] MarketStateSnapshot.structure_map.current_direction is not directional
```

第十六批的目标不是把真实 K 线伪造成可交易信号，而是确认：

- 是否存在一个最小真实 NQ sanitized window，可以让 existing detector / public snapshot evidence
  形成可解释 directional structure；
- `structure_map.current_direction` 能否在 existing public contract 内由 closed candles 和
  detector output hydrate 为 `bullish` / `bearish`，或明确当前数据 / detector / contract 不足；
- flow 在 snapshot direction 和 structured plan 都准备好后，是否能推进到 candidate / risk /
  order / paper execution / review，或暴露下一处更具体 fail-closed reason；
- QA 是否能把 current-direction 能力边界、最远 stage 和 no-go 写成 acceptance / runbook /
  regression。

### 52.2 Execution Issues And Boundaries

| Issue | Owner | Must do | Must not do | Activation / dependency |
| --- | --- | --- | --- | --- |
| `INN-89` | `ict-qa-replay` | 只读 profile 用户原始 `NQ_06-26_1M.csv`，寻找可形成 directional public evidence 的最小真实 window；只提交 sanitized 小切片、manifest、fixture / ingestion tests 和必要 data handoff | 不修改 detector、snapshot builder、planning、setup、risk、order、execution、position、broker 或 production code；不提交 full raw CSV；不硬编码方向、DOL、FVG、MSS/BOS 或 liquidity | 可与 `INN-90` 并行；若找不到合法 directional candidate，必须 blocker 并说明需要的数据条件 |
| `INN-90` | `ict-market-structure` | 在 existing public contract 内，从 closed candles / existing detector output hydrate `MarketStateSnapshot.structure_map.current_direction`，或诚实证明当前数据 / detector / contract 不足 | 不生成 `TradingPlan`、narrative、setup、risk、order、execution、position、broker 或 runner；不从 plan、setup 期望、测试名称或 fixture id 倒推方向 | 可先基于现有 slice / tests 分析；若 `INN-89` 交付新 dataset，可复用该 sanitized candidate window |
| `INN-91` | `ict-trading-flow` | 等 `INN-89` / `INN-90` review / merge 或 blocker 后，串联 Unicorn / OTE real-data smoke，判断是否推进到 candidate / risk / order / execution / position / review，或暴露下一处 fail-closed reason | 不实现 detector / snapshot hydration / plan provider；不读取 detector private state；不用 plan direction 覆盖 snapshot direction；不绕过 `RiskDecision` | 只在 `INN-89` / `INN-90` 完成 review / merge 或明确 blocker，且无未裁决 CCR 后激活 |
| `INN-92` | `ict-qa-replay` | 等 `INN-91` 后收口 acceptance、runbook、regression 和 capability boundary；覆盖 fixture 不退化、dataset 区分、negative stages、最远 stage 和 no-go metadata | 不为了 acceptance 修改 production semantics；不实现 detector、plan provider、flow wiring、broker、live feed、Databento、external API / LLM、credentials 或真实订单 | 保持 backlog，直到 `INN-91` review / merge 或 blocker 后由 Main Session Codex 激活 |

`INN-89` 与 `INN-90` 的并行关系是 evidence supply 与 hydration capability 的并行，不是职责合并。
QA 只提供 sanitized candidate data；Market Structure 只判断 public directional evidence 是否能进入
snapshot。任何一方需要新字段、状态或 provider signature 时先提交 blocker / CCR。

### 52.3 Acceptance口径

第十六批完成后，`INN-92` 至少要能证明：

- repo-local Unicorn / OTE fixture smoke 不能退化；
- 第十五批 20-row dataset 的 known boundary 仍可解释，除非 Main Session Codex 明确裁决默认
  dataset 更新；
- 如果 `INN-89` 提供新 directional candidate dataset，summary 必须显式区分 `dataset_id`、
  `data_slice_path`、`snapshot_source`、`plan_source` 和 provider metadata，不能默默切换默认数据源；
- structured plan accepted 后，setup stage 的 pass/fail 语义必须区分 object capture 与 business
  executable outcome；
- negative cases 至少覆盖 `[data]`、`[snapshot]`、`[plan]`、`[setup]`；如果链路推进到
  risk / order / execution / position / review，应补对应缺失 / 失败阶段断言；
- 当前真实历史链路的最远 stage 必须以 `failure_stage`、`skip_reason`、`audit_stage_subject_statuses`
  和下游对象是否存在为准，不能用 audit summary pass 状态替代业务成功；
- summary metadata 不得声称 realtime / live / broker / production readiness。

Target smoke command shape after `INN-89` / `INN-90` review:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --snapshot-source detector --plan-source structured --compact
```

如果 `INN-89` 提供新 dataset，`INN-91` / `INN-92` 必须显式使用 `--dataset-id <new-id>`
或等价配置并记录，不得把默认 dataset 静默替换成新 slice。

### 52.4 CCR Decision

At planning time, no CCR is required if the implementation reuses existing public contracts:
`Candle`, `CandleSeries`, `MarketStructureEvent`, `MarketStateSnapshot`,
`StructureMap.current_direction`, `EntityRef`, `MarketNarrative.draw_on_liquidity`,
`TradingPlan`, `TradingPlanBuildResult`, `M1BarDrivenRunner` and `EntrySetupSmokeSummary`。

Submit blocker / CCR before implementation if any issue needs:

- new or changed contract-facing fields / statuses on `MarketStateSnapshot`, `StructureMap`,
  `TimeframeState`, `MarketNarrative`, `TradingPlan`, `TradingPlanBuildResult`,
  `M1BarDrivenCandleResult`, `EntrySetupSmokeSummary` or `ReplayAuditSummary`;
- new direction taxonomy, confidence / ambiguity semantics, directional evidence status, source ref
  resolution state, provider signature, runner failure-stage enum value or summary field;
- raw candle data, detector private state, free-text narrative, raw vendor payload, external LLM
  output or broker evidence to cross into core M1 contracts;
- any realtime adapter, Databento, session calendar, reconnect, correction, gap, duplicate or
  watermark state beyond existing local closed candle stream semantics.

### 52.5 No-Go

- 不接 realtime feed、Databento implementation、TradingView realtime、MCP realtime、broker feed、
  TV paper broker、Tradovate、live broker、external API / LLM、credentials、account permission、
  trading permission 或真实订单。
- 不读取、移动、改写或提交完整 raw user CSV；只允许只读 profile 原始文件，并提交 repo-local
  sanitized 小切片 / manifest。
- 不把 `local_historical` validation 写成 realtime、full backtest、production readiness 或 broker
  readiness。
- 不从 raw candles、plan direction、setup allow-list、fixture id 或测试名称直接生成
  `current_direction`、`SetupDecision`、`TradeCandidate`、`RiskDecision`、`OrderIntent`、
  `ExecutionReport`、`PositionState` 或 `TradeReview`。
- 不使用 fixture/manual snapshot、manual plan、hard-coded direction、hard-coded DOL 或 fallback
  provider 绕过 `[data]` / `[snapshot]` / `[plan]` / `[setup]` blocker。

## 53. Work Order INN-93

Title: `[M1][LEAD] 第十七批setup-specific evidence链路规划与职责同步`

Activity Actor: `ict-architecture-lead`

Approved By: User

Owner: `ict-architecture-lead`

Issue ID: `9eecdcd4-7f6a-41be-aa78-ce3c245bd9a8`

Status: governance sync authored; pending Main Session Codex review / merge

Branch: `agent/ict-architecture-lead/7fb1b69f`

Current task time confirmed: 2026-05-04 20:17:13 CST / `2026-05-04T20:17:13+08:00`

Current main at checkout: `651f282` (`Close real K-line direction QA boundary`)

### 53.1 Goal

第十七批不改变 M1 主链路，不实现 production code。目标是在第十六批已经证明真实 closed M1
candles 可以生成 bearish MSS + DOL 后，继续处理 setup-specific evidence gap：

```text
explicit local_historical bearish MSS dataset
  -> closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> snapshot-visible DOL + directional MSS evidence
  -> structured TradingPlan accepted
  -> [setup] setup-specific evidence gap
```

Current setup-specific gaps:

- Unicorn: `[setup] confirmed bullish/bearish fvg; confirmed prior liquidity_sweep`
- OTE: `[setup] confirmed ote_zone; confirmed fvg or order_block overlapping ote_zone`

第十七批的目标不是把真实 K 线强行推进到交易，而是确认：

- 用户真实 NQ 历史 M1 数据中是否存在最小、可解释、sanitized 的 Unicorn / OTE
  setup evidence window；
- detector layer / `MarketStateSnapshot` 是否能在 existing public contract 内暴露 FVG、
  `liquidity_sweep`、`order_block`、`ote_zone` 等 setup evidence；
- setup evaluator 需要的 evidence refs、status、direction、price zone overlap 和
  fail-closed reason 是否清晰；
- 只有真实或 sanitized real-data evidence 通过 setup 后，才允许进入 candidate / risk / order
  边界验证。

### 53.2 Execution Issues And Boundaries

| Issue | Owner | Must do | Must not do | Activation / dependency |
| --- | --- | --- | --- | --- |
| `INN-94` (`ba8be9cc-1079-44c4-a1f0-2200f6908cd9`) | `ict-qa-replay` | 在用户提供的真实 `NQ_06-26_1M*` 数据或 repo-local sanitized fixtures 中定位最小 setup evidence window；记录时间范围、行数、timezone 假设、为何满足或不满足 FVG / `liquidity_sweep` / OTE / `order_block` overlap；可提交最小 sanitized slice、manifest 和 focused acceptance | 不修改 detector、snapshot builder、setup engine、TradingPlan、risk、order、position、broker 或 production semantics；不复制完整 raw CSV；不伪造 detector output；不把 fixture-only 合成数据写成真实 evidence | 已由 Main Session Codex 创建并激活；可与 `INN-95` / `INN-96` 并行，但如果需要新 snapshot evidence 字段，必须 blocker / CCR |
| `INN-95` (`a8603cf7-7a50-4fdd-a21f-627d1d1a838e`) | `ict-market-structure` | 审查并补齐 closed-candle detector output 到 `MarketStateSnapshot` 的 public evidence path；确认 FVG、`liquidity_sweep`、`order_block`、`ote_zone` 是否已有 detector 与 snapshot visibility；必要时做 Structure 范围内最小实现和 focused unit tests | 不实现 setup evaluator、TradingPlan provider、risk / order / position、runner 或 QA acceptance；不改变 `audit_stage_statuses["setup"]="pass"` object-capture 语义；不把 swing length 默认值改成测试适配值；不硬编码某 fixture | 可与 `INN-94` 并行；如需要新增 contract-facing field/status/overlap relation/provider signature，先提交 blocker / CCR |
| `INN-96` (`10a1cba6-1536-4336-9725-a888f0adb4a3`) | `ict-trading-flow` | 明确 Unicorn / OTE setup evaluator 消费的 snapshot-visible evidence contract；列出 required refs / fields / statuses；在 evidence 可用时准备最小 setup -> candidate -> risk -> order 边界测试或准确 fail-closed reason | 不实现 detector、fixture profile、TradingPlan provider；不读取 detector private state；不从 raw candles、plan direction、fixture id 或测试名称倒推 setup；不绕过 `RiskDecision` 创建 order | 可先做 read-only contract mapping；真实 evidence 验证必须等 `INN-94` / `INN-95` 交付或 blocker 后再声明 capability |

当前没有独立的第十七批 QA closure issue。若 `INN-94` / `INN-95` / `INN-96` 让真实链路推进过
`[setup]`，Main Session Codex 应单独创建后续 acceptance / runbook closure issue，再裁决是否进入
candidate / risk / order / execution / position / review 的批次收口。

### 53.3 Acceptance口径

第十七批完成判断必须以 setup-specific public evidence 为准：

- Repo-local Unicorn / OTE fixture happy path 不得退化。
- Default fifteenth-batch 20-row dataset 继续保持 known boundary，除非 Main Session Codex
  明确裁决默认 dataset 更新。
- Explicit directional dataset `m1-user-nq-06-26-1m-realdata-bearish-mss-slice` 必须保持可解释：
  它已证明 DOL + bearish MSS，不等于证明 Unicorn / OTE setup evidence。
- Unicorn acceptance 需要 snapshot-visible confirmed direction-compatible `fvg`，以及 setup
  规则可判定的 confirmed prior `liquidity_sweep`；二者必须可通过 `EntityRef` 回溯到
  `MarketStateSnapshot.active_events` / `recent_events` 或等价 public snapshot surface。
- OTE acceptance 需要 snapshot-visible confirmed / active `ote_zone`，以及 confirmed `fvg` 或
  `order_block` 与 OTE zone 的可解释 price-zone overlap；如果 overlap 需要新增 relation 字段或
  状态语义，先提 CCR，不在 setup evaluator 内私加 contract。
- `TradingPlan` accepted 只表示 plan gate 通过；setup business outcome 继续由
  `failure_stage`、`skip_reason`、`flow_rejection_reasons`、
  `audit_stage_subject_statuses["setup"]`、`setup_decision_status` 和下游对象是否存在表达。
- `audit_stage_statuses["setup"]="pass"` 继续只表示 `SetupDecision` object capture，不得作为
  setup 业务成功、candidate readiness 或 order readiness。
- 只有某个 setup 在真实或 sanitized real-data slice 上产生 `SetupDecision.status="confirmed"`，
  才允许验证 `TradeCandidate`、`RiskDecision`、`OrderIntent` 和 paper-sim lifecycle；若只有一个
  setup 通过，只能声明该 setup 的能力边界，不得外推到另一 setup。
- Negative cases 至少继续覆盖 `[data]`、`[snapshot]`、`[plan]`、`[setup]`；若推进到
  candidate / risk / order / execution / position / review，应补对应缺失或失败阶段断言。
- Summary metadata 必须显式记录 `dataset_id`、`data_slice_path`、`snapshot_source`、
  `plan_source`、provider metadata 和 no-go；不得声称 realtime / live / broker / production
  readiness。

Target smoke command shape after evidence delivery:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id <setup-evidence-dataset-id> --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --dataset-id <setup-evidence-dataset-id> --snapshot-source detector --plan-source structured --compact
```

Dataset selection must be explicit. Do not silently replace the default local historical dataset.

### 53.4 CCR Decision

At planning time, no CCR is required if `INN-94` / `INN-95` / `INN-96` reuse existing public
contracts: `Candle`, `CandleSeries`, `MarketStructureEvent`, `MarketStateSnapshot`,
`StructureMap.current_direction`, `EntityRef`, `PriceZone`, `MarketNarrative.draw_on_liquidity`,
`TradingPlan`, `TradingPlanBuildResult`, `SetupDecision`, `TradeCandidate`, `RiskDecision`,
`OrderIntent`, `M1BarDrivenRunner` and `EntrySetupSmokeSummary`.

Submit blocker / CCR before implementation if any issue needs:

- new or changed contract-facing fields / statuses on `MarketStructureEvent`, `MarketStateSnapshot`,
  `StructureMap`, `LiquidityMap`, `TradingPlan`, `SetupDecision`, `TradeCandidate`,
  `M1BarDrivenCandleResult`, `EntrySetupSmokeSummary` or `ReplayAuditSummary`;
- new event family, setup evidence status, overlap relation model, source-ref resolution state,
  failure-stage enum value, runner summary field, provider signature, confidence / ambiguity
  semantics or direction taxonomy;
- raw candle data, detector private state, fixture id, test name, free-text narrative, raw vendor
  payload, external LLM output or broker evidence to cross into core M1 contracts;
- realtime adapter, Databento, session calendar, reconnect, correction, gap, duplicate or watermark
  semantics beyond existing local closed candle stream.

### 53.5 No-Go

- 不接 realtime feed、Databento implementation、TradingView realtime、MCP realtime、broker feed、
  TV paper broker、Tradovate、live broker、external API / LLM、credentials、account permission、
  trading permission 或真实订单。
- 不读取、复制、移动、改写或提交完整 raw user CSV；只允许只读 profile，并提交 repo-local
  sanitized minimal slice / manifest。
- 不把 `local_historical` validation 写成 realtime、full backtest、production readiness 或 broker
  readiness。
- 不从 raw candles、plan direction、setup allow-list、fixture id、dataset id 或测试名称直接生成
  FVG、`liquidity_sweep`、`ote_zone`、`order_block`、`SetupDecision`、`TradeCandidate`、
  `RiskDecision`、`OrderIntent`、`ExecutionReport`、`PositionState` 或 `TradeReview`。
- 不使用 fixture/manual snapshot、manual plan、hard-coded FVG、hard-coded sweep、hard-coded OTE
  zone、hard-coded DOL、hard-coded direction 或 fallback provider 绕过 `[data]` / `[snapshot]` /
  `[plan]` / `[setup]` blocker。

## 54. Work Order INN-97

Title: `[M1][LEAD] 第十八批多品种closed-bar与准实时路线规划`

Activity Actor: `ict-architecture-lead`

Approved By: User

Owner: `ict-architecture-lead`

Issue ID: `12c57d22-2dae-4abc-be11-c67840e1c206`

Status: governance sync authored; pending Main Session Codex review / merge

Branch: `agent/ict-architecture-lead/f4e02466`

Current task time confirmed: 2026-05-04 20:57:29 CST / `2026-05-04T20:57:29+08:00`

Current main at checkout: `a696c67` (`Add real K-line setup evidence slices`)

### 54.1 Goal

第十八批不改变 M1 主链路，不实现 production code。目标是在第十七批真实 NQ setup evidence
已能跑到 review 后，把能力边界从单一 explicit NQ dataset 推进到两个治理方向：

```text
第十七批 QA / runbook closure
  -> 多品种 closed M1 historical data surface
  -> pseudo-live closed-bar runner contract
  -> future tick / realtime / broker ADR backlog only
```

第十八批需要明确：

- 第十七批新增的 NQ Unicorn / OTE setup evidence datasets 仍是 explicit opt-in datasets，不能静默
  替换默认 dataset，也不能写成 realtime / live / broker readiness。
- 初期 universe 需要按 `NQ`, `MNQ`, `ES`, `MES`, `YM`, `MYM`, `GC`, `MGC`, `SI`,
  `SIL`, `CL`, `MCL` 规划，但本批只授权 ES / YM 用户原始 M1 文件的只读 profile 与最小
  sanitized smoke slices；其他 symbols 不通过 ES / YM 结果外推。
- pseudo-live 在本批只表示“按已收盘 1m candle 逐根推进并锁住 lookahead / dedupe / watermark
  语义”，不是 realtime feed，不接 tick，不接 broker，不下单。
- tick data / intrabar momentum / quote / DOM 可作为 future ADR / contract 风险点记录，但不是
  M1 current blocker；任何 tick-facing contract、tick aggregation、instrument tick metadata 或
  broker orderflow 需求都必须单独 issue / CCR。

### 54.2 Execution Issues And Boundaries

| Issue | Owner | Must do | Must not do | Activation / dependency |
| --- | --- | --- | --- | --- |
| `INN-98` (`e42fadbb-8d3e-4f95-8be6-4c2e7e1dab3b`) | `ict-qa-replay` | 收口第十七批 QA / runbook / acceptance；记录 NQ Unicorn / OTE explicit datasets 的运行命令、review reachability、旧 default / bearish MSS negative boundary 和 no-go | 不修改 detector、setup engine、TradingPlan、risk / order / position、broker / live / realtime adapter；不改变 dataset 默认选择；不把 explicit NQ datasets 写成 live readiness | 第十八批 baseline gate；`INN-99` / `INN-100` / `INN-101` 可做 focused work，但第十八批完成态必须引用 `INN-98` review 或 blocker |
| `INN-99` (`c358072e-8405-4b3b-abc4-4bb212c19e67`) | `ict-qa-replay` | 对 `/mnt/c/Users/Patrick/Downloads/ES_06-26_1M.csv` 和 `/mnt/c/Users/Patrick/Downloads/YM_06-26_1M.csv` 做只读 profile；记录 schema、行数、时间范围、timezone / close-label 判断、连续性和数据质量；如可行提交 explicit opt-in 最小 sanitized smoke slices、manifest 与 local_historical ingest / detector-backed snapshot smoke | 不复制完整 raw CSV 入库；不修改 detector、setup、planning、risk / order / position、broker / live feed；不为了 setup 通过伪造 evidence；不把 ES / YM 结果外推到其他 universe symbols | 可与 `INN-100` 并行；如果原始 schema / timezone / session continuity 无法确定，必须 blocker，不做猜测转换 |
| `INN-100` (`98fa4bee-9e5a-4872-b5db-2a33493cfecb`) | `ict-market-structure` | 审查 detector stack / `MarketStateSnapshot` hydration 的 symbol / timeframe / tick size / point value / session 假设；找出 NQ hard-code 或 implicit assumptions；在 Structure 范围内做最小兼容修正和 focused tests，或提交 blocker / CCR | 不实现 data source / fixture、setup evaluator、TradingPlan provider、risk / order / broker / live adapter；不加入 tick 数据逻辑；不硬编码 ES / YM fixture 结果 | 可与 `INN-99` 并行；若需要 instrument registry、session calendar、tick metadata 或 contract-facing fields，先 blocker / CCR |
| `INN-101` (`6d77d8ac-55ce-4491-9005-03f8953d82cb`) | `ict-trading-flow` | 审查 / 最小实现 pseudo-live closed-bar harness：只消费 closed 1m candle，按 bar-by-bar 推进 `M1BarDrivenRunner` / entry setup smoke；锁住 `as_of`、watermark、dedupe、未收盘 bar fail-closed、最终结果与 batch replay 一致或差异可解释 | 不实现 external realtime data provider、Databento、TradingView、broker adapter、tick aggregation、credentials；不读取 detector 私有数据；不为 ES / YM 数据改 detector 或 fixture；不绕过 `RiskDecision` | 依赖现有 closed candle stream contract；若需要新 runner result field、provider signature、watermark model 或 realtime adapter state，先 blocker / CCR |

Issue dependency order:

```text
INN-98 baseline closure
  -> INN-99 data profile / sanitized slices
  -> INN-100 structure compatibility review
  -> INN-101 pseudo-live closed-bar runner contract
  -> optional QA closure issue only after Main Session Codex activation
```

`INN-99` and `INN-100` may run in parallel because QA owns data / fixture facts and Structure owns
detector / snapshot compatibility. `INN-101` can prepare runner guards against existing NQ datasets,
but any ES / YM capability statement must wait for `INN-99` / `INN-100` evidence or blocker.

### 54.3 Acceptance口径

第十八批完成判断以 capability boundary 和 fail-closed contract 为准：

- `INN-98` 必须证明第十七批 NQ Unicorn / OTE explicit datasets 的 runbook / acceptance 已收口，
  且旧 default 20-row dataset 与 bearish MSS dataset 的 negative boundary 仍可解释。
- ES / YM profile 必须写明实际读取路径、header / schema、row count、timestamp range、
  timezone / close-label assumption、OHLCV quality、duplicate / ordering / gap observations；不能把
  未确认 timezone / session calendar 写成事实。
- ES / YM repo-local data 只允许最小 sanitized slices / manifests，dataset id 必须 explicit opt-in；
  完整 raw CSV 不进入 repo，不能被复制、移动、改写或作为 fixture 提交。
- Multi-instrument acceptance 只证明 `local_historical` closed M1 data pipeline 与 detector-backed
  snapshot smoke 可以消费相应 symbol；不要求 ES / YM 找到 setup evidence，更不要求推进到 review。
- Structure acceptance 必须列出真实 symbol / timeframe / tick size / point value / session 依赖；
  NQ-specific assumptions 若属于 Structure 写域可最小修正，否则必须 blocker / CCR。
- Pseudo-live acceptance 至少锁住：未收盘 bar 不进入 core M1；重复 `(symbol, timeframe, ts_utc)`
  不重复推进；per-bar `data_watermark` / `as_of` 不向未来泄漏；最终 boundary 与 batch
  `local_historical` replay 一致，或差异通过 contract-visible summary 解释。
- `TradeCandidate`、`RiskDecision`、`OrderIntent`、`ExecutionReport`、`PositionState` 和
  `TradeReview` 仍只能由 existing setup / risk / paper-sim contract 产生；pseudo-live harness
  不新增下单语义。
- Summary / runbook 不得声称 realtime / live / broker / tick / production / full backtest readiness。

Target command shape after focused deliveries:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id <explicit-dataset-id> --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --dataset-id <explicit-dataset-id> --snapshot-source detector --plan-source structured --compact
```

Any ES / YM smoke command must pass `--dataset-id <explicit-es-or-ym-dataset-id>` or equivalent
explicit config. Dataset selection must not be implicit.

### 54.4 CCR / ADR Decision

At planning time, no CCR is required if `INN-98` through `INN-101` reuse existing public contracts:
`Candle`, `CandleSeries`, closed candle stream semantics, `MarketStructureEvent`,
`MarketStateSnapshot`, `TradingPlan`, `SetupDecision`, `TradeCandidate`, `RiskDecision`,
`OrderIntent`, `ExecutionReport`, `PositionState`, `TradeReview`, `M1BarDrivenRunner`,
`M1BarDrivenCandleResult`, `EntrySetupSmokeSummary` and `ReplayAuditSummary`.

Submit blocker / CCR before implementation if any issue needs:

- new or changed contract-facing fields / statuses on `Candle`, `CandleSeries`,
  `MarketStructureEvent`, `MarketStateSnapshot`, `StructureMap`, `TradingPlan`,
  `M1BarDrivenCandleResult`, `EntrySetupSmokeSummary` or `ReplayAuditSummary`;
- instrument registry, instrument family mapping, mini / micro equivalence, tick size, point value,
  contract month / rollover, session calendar or holiday / maintenance-break semantics as core
  M1 contract rather than local fixture metadata;
- realtime adapter state, recorded-live capture state, reconnect checkpoint, correction / revision
  model, sequence checkpoint, alternate watermark semantics or partial/open bar handling beyond the
  current closed candle stream clarification;
- tick, quote, DOM, intrabar momentum, broker fill, account, portfolio correlation or risk sizing
  evidence to cross into core M1 contracts.

Tick data decision:

- Tick data is not a current M1 blocker for 第十八批。
- If future setup quality, intrabar displacement, liquidity sweep confirmation or pseudo-live latency
  requires tick data, create a separate ADR / contract planning issue first.
- No execution Agent should implement tick ingestion, tick aggregation, tick replay, broker orderflow
  or tick-facing setup evidence in 第十八批。

### 54.5 No-Go

- 不接 realtime feed、Databento implementation、TradingView realtime、MCP realtime、broker feed、
  TV paper broker、Tradovate、live broker、external API / LLM、credentials、account permission、
  trading permission 或真实订单。
- 不接 tick data、quote、DOM、intrabar stream、broker orderflow 或 tick aggregation；tick 只作为 future
  ADR / contract backlog。
- 不读取、复制、移动、改写或提交完整 ES / YM / NQ raw user CSV；只允许只读 profile 原始文件，并提交
  repo-local sanitized minimal slices / manifests。
- 不把 `local_historical` / pseudo-live closed-bar validation 写成 realtime、recorded-live、
  full backtest、production readiness、broker readiness 或 order readiness。
- 不从 raw candles、instrument name、dataset id、fixture id、test name、plan direction 或 setup
  allow-list 直接生成 detector evidence、`TradingPlan`、`SetupDecision`、`TradeCandidate`、
  `RiskDecision`、`OrderIntent`、`ExecutionReport`、`PositionState` 或 `TradeReview`。
- 不默认认为 mini / micro contracts 可互换，不默认任何 point value / tick size / session calendar；
  缺少 instrument registry 或 session policy 时必须 fail closed 或 blocker / CCR。
- 不通过 issue comment 中的 agent mention 启动额外 agent run；后续 closure issue 需要
  Main Session Codex 显式创建 / 激活。

## 55. Work Order INN-102

Title: `[M1][LEAD] 第十九批CCR-0004裁决准备与closed-bar接口路线`

Activity Actor: `ict-architecture-lead`

Approved By: User

Owner: `ict-architecture-lead`

Issue ID: `64a7ecdd-893d-4e1a-94c7-4b9ef21df88d`

Status: governance sync authored; pending Main Session Codex review / merge

Branch: `agent/ict-architecture-lead/a4e07d43`

Current task time confirmed: 2026-05-04 21:34:32 CST / `2026-05-04T21:34:32+08:00`

Current main at checkout: `b733182` (`Archive M1 eighteenth batch handoff`)

### 55.1 Goal

第十九批不改变 M1 主链路，不实现 production data source、instrument registry、session calendar、
detector、setup evaluator、runner、broker / live feed、Databento API、credentials 或真实订单。目标是在
第十八批 `INN-98` through `INN-101` 已完成后，把 `CCR-0004` 从 open `Proposed` 推进到可裁决状态，
并把当前已创建 / 激活的 execution issue 放进清晰依赖和 contract guard：

```text
CCR-0004 decision-ready shape
  -> ClosedBarSource envelope / fail-closed data boundary
  -> NQ setup evidence pseudo-live equivalence
  -> registry/session calendar consumer-side Structure boundary
  -> Planning symbol/session/instrument boundary review
  -> QA acceptance / runbook closure
```

当前事实边界：

- NQ explicit setup evidence datasets 仍可经 `local_historical -> detector snapshot ->
  structured plan -> setup confirmed -> candidate/risk/order/execution/position/review` 跑通。
- ES / YM smoke datasets 只证明 `data/snapshot/plan` 可达，并诚实停在 `[setup]`；不证明 setup、
  review、full backtest、realtime、tick 或 broker readiness。
- `M1BarDrivenRunner.run_pseudo_live()` 已存在；第十九批 Flow 工作是 equivalence / no-lookahead
  evidence，不是 live feed adapter。
- `CCR-0004` 尚未 accepted；任何 authoritative registry / session calendar / rollover / point value
  production implementation 都必须等待裁决。

### 55.2 CCR-0004 Decision Shape

`CCR-0004` 的最小 accepted shape 建议已写入 `docs/m1/contract_change_requests.md`。裁决前置必须覆盖：

- instrument identity: `symbol`, `canonical_symbol`, `root_symbol`, optional `contract_month`。
- pricing metadata: `tick_size` required, `point_value` optional for future Risk / Order，不进入
  Structure detector 计算。
- contract family: `contract_family`, `contract_size_tier` and explicit mini / micro relation；
  micro / mini 不默认互换。
- session calendar: versioned `SessionCalendar` with timezone and valid gap reasons。
- gap classification: explicit `GapClassification` from calendar / registry boundary；Structure、
  Flow、Planning、QA 不猜测 timestamp gap。
- rollover boundary: versioned `RolloverBoundary` only explains contract transition gaps，不授权
  automatic rollover trading 或 broker routing。
- unknown policy: `unknown` 或 active-session missing bar 必须 fail closed at `[data]`，不能 warning-only。

`INN-102` 不把 `CCR-0004` 标记为 accepted。后续只有用户 / `Main Session Codex` 明确裁决后，才能同步
`docs/m1/contracts.md` 并授权 registry / calendar production implementation。

### 55.3 Execution Issues And Boundaries

| Issue | Owner | Current status at INN-102 planning | Can execute under current contract | Must wait for `CCR-0004` accepted / blocker |
| --- | --- | --- | --- | --- |
| `INN-103` (`0de8df4e-14dc-4245-886c-6b2014c62439`) | `ict-qa-replay` | `in_progress` | 审查 `DataSource.subscribe_realtime()`、`LocalHistoricalBarStream`、`M1ClosedBarInput`；在现有 closed candle stream 语义内做 envelope mapping、closed-only、sequence、duplicate、watermark、`as_of` 和 unknown session gap fail-closed tests。 | authoritative instrument registry / session calendar、holiday / maintenance / rollover pass-through、new public source state、new watermark semantics、recorded-live / realtime adapter contract。 |
| `INN-104` (`88b559a7-9a18-49ea-afdd-6ab39a450a0e`) | `ict-trading-flow` | `in_progress` | 基于现有 NQ explicit Unicorn / OTE setup evidence datasets 做 pseudo-live final-boundary equivalence 和 no-lookahead / malformed-step tests；继续消费 public snapshot / plan / setup / risk / execution contracts。 | 新 CLI / summary contract fields、runner provider signature、failure-stage enum、realtime adapter state、instrument/session registry assumptions。 |
| `INN-105` (`de25a306-3175-400f-b3d7-18cddb717231`) | `ict-market-structure` | `in_progress` | 做 Structure consumer-side review：列出现有 symbol/timeframe/tick-size inference/timestamp continuity 依赖；补 fail-closed guard、audit tests 或 local explicit config consumer tests。 | authoritative registry / calendar object、symbol root parsing as contract、exchange calendar logic、holiday / maintenance / rollover acceptance、point value usage。 |
| `INN-106` (`2b49c8a9-2abe-402a-a5aa-ec27bf191c2c`) | `ict-planning` | `in_progress` | 审查 structured `TradingPlan` provider 对 symbol/session/DOL/allowed setup/allowed direction 的依赖；守住 raw candles 不能直接生成 executable plan；可做 Planning 范围内 no-hard-code tests。 | 新 `TradingPlan` / `MarketNarrative` / session / instrument contract fields，或把 registry / calendar facts 写入 Planning contract。 |
| `INN-107` (`1d6e771e-ac83-45d7-839c-3e124ff9bee6`) | `ict-qa-replay` | `backlog` | 等前置 issue in_review / merged 或 blocker 后，收口 acceptance、runbook、regression matrix 和 capability boundary。 | 不得提前激活；若前置 blocker 指向 `CCR-0004`，必须等待裁决或明确 deferred policy。 |

### 55.4 Dependency And Parallel Safety

第十九批执行顺序：

```text
INN-102 CCR/work order decision route
  -> INN-103 data envelope / fail-closed boundary
  -> INN-104 pseudo-live equivalence
  -> INN-105 Structure consumer boundary
  -> INN-106 Planning boundary
  -> INN-107 QA closure
```

Parallel safety:

- `INN-103`, `INN-104`, `INN-105` and `INN-106` are safe to run in parallel after `INN-102`
  because write scopes are disjoint: data / replay envelope, flow runner equivalence, Structure
  consumer boundary and Planning provider review。
- Any of those issues may produce blocker evidence for `CCR-0004`; none may locally accept or
  implement the cross-context registry / calendar contract.
- `INN-107` is intentionally backlog until the upstream branch state is known. It is a closure issue,
  not a production semantics issue。
- No issue should use issue-comment agent mention links to start additional agent loops. Activation
  remains with `Main Session Codex`。

### 55.5 Acceptance Gate

第十九批完成态需要同时满足：

- `CCR-0004` is decision-ready in `contract_change_requests.md`, with explicit minimum accepted
  shape and unknown policy；如果用户 / `Main Session Codex` 未裁决，状态仍保持 `Proposed`。
- `INN-103` proves or blocks a closed-bar source envelope mapping without claiming realtime /
  recorded-live readiness。
- `INN-104` proves pseudo-live NQ explicit setup evidence final boundary matches direct batch replay
  except object ids / deterministic non-business ids, and malformed bar steps fail closed before
  plan / setup。
- `INN-105` proves Structure does not guess unknown gaps, point value, mini / micro equivalence or
  session calendar from symbol / timestamps。
- `INN-106` proves Planning does not infer executable plan facts from raw candles, dataset id,
  instrument name or Structure private state。
- `INN-107` updates runbook / acceptance with closed-bar envelope, pseudo-live equivalence, unknown
  session gap fail-closed, NQ / ES / YM non-regression and no-go metadata。

### 55.6 No-Go

- 不接 realtime feed、recorded-live network capture、Databento implementation、TradingView realtime、
  MCP realtime、broker feed、TV paper broker、Tradovate、live broker、external API / LLM、
  credentials、account permission、trading permission 或真实订单。
- 不实现 tick data、quote、DOM、intrabar stream、broker orderflow、tick aggregation 或 tick-facing setup
  evidence。
- 不复制、移动、改写或提交完整 NQ / ES / YM raw user CSV；只允许 repo-local sanitized minimal
  slices / manifests。
- 不把 ES / YM smoke 写成 setup / review readiness；不把 NQ explicit setup evidence 写成 production
  readiness。
- 不从 raw candles、instrument name、dataset id、fixture id、test name、plan direction 或 setup allow-list
  直接生成 detector evidence、`TradingPlan`、`SetupDecision`、`TradeCandidate`、`RiskDecision`,
  `OrderIntent`, `ExecutionReport`, `PositionState` or `TradeReview`。
- 不默认 mini / micro contracts equivalent；不默认 tick size、point value、session calendar、holiday /
  maintenance / rollover gap 可由任何 consumer 猜测。

## 56. Work Order INN-108

Title: `[M1][LEAD] 第二十批真实setup evidence快速路径治理与依赖排序`

Activity Actor: `ict-architecture-lead`

Approved By: User

Owner: `ict-architecture-lead`

Issue ID: `4aa6f686-0874-4db4-abc5-a2cef1179d0d`

Status: governance sync authored; pending Main Session Codex review / merge

Branch: `agent/ict-architecture-lead/1dd08952`

Current task time confirmed: 2026-05-04 22:20:29 CST / `2026-05-04T22:20:29+08:00`

Current main at checkout: `09b78a3` (`Close nineteenth-batch QA runbook`)

### 56.1 Goal

第二十批不改变 M1 主链路，不接受 `CCR-0004`，不实现 production data source、instrument registry、
session calendar、detector、setup evaluator、TradingPlan provider、broker / live feed、Databento API、
credentials 或真实订单。目标是在第十九批 closed-bar interface 和 NQ explicit setup evidence
pseudo-live equivalence 已收口后，把真实 closed-bar Unicorn / OTE evidence 搜索和回归验证推进到
更快、更清晰的离线路径：

```text
offline closed-bar setup evidence acceleration
  -> Data read-only profile and sanitized candidate slices
  -> reusable Flow pseudo-live regression harness on existing NQ evidence
  -> Structure public snapshot evidence review for new slices
  -> Flow wiring only after Data + Structure evidence
  -> QA runbook / acceptance closure
```

本批目标是 offline closed-bar setup evidence acceleration，不是 realtime feed、recorded-live capture、
production live readiness、broker readiness 或 full backtest readiness。

Current facts:

- `ClosedBarSourceStep` / `ClosedBarSourceStream` -> `M1ClosedBarInput` 已由第十九批收口。
- NQ explicit Unicorn / OTE setup evidence datasets 已可证明 direct batch vs pseudo-live final
  business boundary equivalence。
- ES / YM 既有 smoke datasets 仍只证明 `data/snapshot/plan` 可达，不能写成 setup / review readiness。
- `CCR-0004` 仍为 `Proposed`；instrument registry / session calendar 只保持 decision-ready，不进入
  第二十批主路径实现。

### 56.2 Execution Issues And Boundaries

| Issue | Owner | Current status at INN-108 planning | Can execute under current contract | Must wait / must not do |
| --- | --- | --- | --- | --- |
| `INN-109` (`64cee2b2-7e92-4416-b034-6fdf7e2dc456`) | `ict-qa-replay` / Data | `in_progress` | 只读 profile NQ / ES / YM 用户真实 M1 文件；寻找可解释 Unicorn / OTE candidate windows；提交 repo-local sanitized minimal slices / manifest / candidate evidence inventory，或提交 no-candidate / blocker 结论。 | 不复制、移动、改写或提交完整 raw CSV；不实现 detector、snapshot hydration、setup evaluator、TradingPlan provider、runner harness、risk / order / position / review；不从 raw candles 直接生成 executable plan 或 setup evidence。 |
| `INN-110` (`dff31b08-c093-4185-8916-339fe547fe1a`) | `ict-trading-flow` | `in_progress` | 基于现有 NQ explicit Unicorn / OTE setup evidence datasets，强化 reusable pseudo-live regression harness、helper、parameterized tests 和 malformed-step guards；设计未来 dataset 接入点。 | 不读取 raw CSV，不创建 sanitized slices，不实现 detector evidence，不改 TradingPlan provider / setup evaluator / risk / order business semantics；不依赖 `INN-109` 尚未交付的新 slices；不新增 contract-facing summary 字段，除非先 blocker / CCR。 |
| `INN-111` (`37c710de-5b4e-4f7e-8156-aae79aaa7e12`) | `ict-market-structure` | `backlog` | 等 `INN-109` 提供 candidate slices / inventory 后，审查 detector-backed `MarketStateSnapshot` public evidence 是否足够支持 Unicorn / OTE setup evidence，并可做 Structure 范围内 focused tests 或 blocker。 | 不读取完整 raw CSV，不创建 slices，不实现 plan / setup / runner / risk / order / review；不为了迎合 slice 修改 detector 语义；不从 symbol / timestamp 猜 session calendar、tick size、point value 或 mini / micro equivalence。 |
| `INN-112` (`f14f37b5-05eb-4ac7-95af-14fdde7e28fc`) | `ict-trading-flow` | `backlog` | 仅在 `INN-109` 给出 candidate dataset ids 且 `INN-111` 确认 public snapshot evidence 或明确边界后，把 accepted new slices 接入 existing Unicorn / OTE smoke / pseudo-live path；如果证据不足，保留 fail-closed 并写清 `failure_stage` / missing evidence。 | 不创建 data slices，不读 raw CSV，不实现 detector/snapshot evidence，不改 setup evaluator / plan provider / risk / order / position / review semantics；没有 accepted setup 不得产生 downstream objects。 |
| `INN-113` (`d04e04dc-e0ba-4db9-9e8c-2c94f80ac745`) | `ict-qa-replay` | `backlog` | 等第二十批前置 issue in_review / blocker 后，收口 acceptance scenarios、runbook、session break、regression matrix 和 NQ / ES / YM 最远 stage。 | 不提前激活；不修改 production semantics，不制造 data / detector / flow evidence；不把 negative smoke 或 offline closed-bar validation 写成 setup / live / production readiness。 |

### 56.3 Dependency And Parallel Safety

第二十批执行顺序：

```text
INN-108 governance / dependency route
  -> INN-109 DATA candidate profile / sanitized slices
  -> INN-110 FLOW reusable pseudo-live harness
  -> INN-111 STRUCTURE public snapshot evidence review
  -> INN-112 FLOW-WIRE accepted new slices into smoke path
  -> INN-113 QA closure / runbook / regression matrix
```

Parallel safety:

- `INN-109` and `INN-110` are safe to run in parallel after `INN-108` because write scopes are
  disjoint: Data owns raw-file profile / sanitized slice facts, while Flow owns reusable harness on
  existing NQ evidence only。
- `INN-111` must wait until `INN-109` provides at least one candidate dataset id / time range /
  expected setup family / candidate evidence inventory, or a clear no-candidate blocker。
- `INN-112` must wait for both `INN-109` and `INN-111`; it is integration wiring, not data discovery
  or detector implementation。
- `INN-113` must wait for `INN-108`, `INN-109` and `INN-110`; if `INN-111` / `INN-112` are activated,
  it also waits for their in_review / blocker outcome。
- If `INN-109` finds no usable candidate, `INN-111` / `INN-112` should remain backlog or receive a
  precise blocker, and `INN-113` should close the batch with no-new-evidence / negative boundary
  instead of forcing a setup-ready claim。
- No issue should use issue-comment agent mention links to start additional agent loops. Activation
  remains with `Main Session Codex`。

### 56.4 CCR-0004 And Contract Guard

No new CCR is required at planning time if `INN-109` through `INN-113` reuse existing public contracts:
`Candle`, `CandleSeries`, closed candle stream semantics, `ClosedBarSourceStep`,
`M1ClosedBarInput`, `MarketStructureEvent`, `MarketStateSnapshot`, `TradingPlan`, `SetupDecision`,
`TradeCandidate`, `RiskDecision`, `OrderIntent`, `ExecutionReport`, `PositionState`, `TradeReview`,
`M1BarDrivenRunner`, `M1BarDrivenCandleResult`, `EntrySetupSmokeSummary` and
`ReplayAuditSummary`。

`CCR-0004` remains `Proposed` in this batch. It must not be marked accepted unless the user /
`Main Session Codex` explicitly decides the registry / calendar contract. The batch may continue
because its main path uses explicit offline datasets and existing closed-bar contracts, not
authoritative multi-symbol default registry / session-calendar behavior.

Submit blocker / CCR before implementation if any issue needs:

- new or changed contract-facing fields / statuses on `Candle`, `CandleSeries`,
  `MarketStructureEvent`, `MarketStateSnapshot`, `StructureMap`, `TradingPlan`,
  `SetupDecision`, `M1BarDrivenCandleResult`, `EntrySetupSmokeSummary` or
  `ReplayAuditSummary`;
- authoritative instrument registry, mini / micro equivalence, contract month / rollover,
  session calendar, holiday / maintenance gap classification, tick size default or point value as
  core contract rather than explicit fixture / local config metadata;
- realtime adapter state, recorded-live source state, alternate watermark semantics, tick /
  intrabar evidence, broker fill evidence or account / portfolio risk evidence crossing into core
  M1 contracts;
- raw candle, dataset id, fixture id, symbol name, test name, plan direction or setup allow-list to
  become setup, plan, detector, risk or order evidence.

### 56.5 Acceptance Gate

第二十批完成态需要同时满足：

- `INN-109` records actual raw file path(s), header / schema, row count, timestamp range,
  timezone / close-label conclusion, quality observations and either minimal sanitized candidate
  slices / manifest entries or an explicit no-candidate / blocker result。
- `INN-110` proves existing NQ explicit Unicorn / OTE setup evidence datasets keep direct batch vs
  pseudo-live final business boundary equivalence, with malformed-step / no-lookahead guards intact。
- `INN-111`, if activated, gives a per-candidate conclusion about public `MarketStructureEvent` /
  `MarketStateSnapshot` evidence sufficiency for Unicorn / OTE, or a precise blocker / evidence gap。
- `INN-112`, if activated, wires only accepted new slices into existing smoke / pseudo-live paths and
  either reaches review or fails closed with contract-visible `failure_stage`, `skip_reason` and
  missing evidence; no accepted setup means no candidate / risk / order / execution / position /
  review。
- `INN-113` updates acceptance / runbook / session break with final capability boundaries,
  regression command, NQ / ES / YM farthest-stage facts and `CCR-0004` status。
- Summary metadata must distinguish existing NQ explicit setup evidence, newly accepted candidate
  slices, negative smoke slices and blockers. It must not claim realtime / live / broker /
  production readiness。

### 56.6 No-Go

- 不接 realtime feed、recorded-live network capture、Databento implementation、TradingView realtime、
  MCP realtime、broker feed、TV paper broker、Tradovate、live broker、external API / LLM、
  credentials、account permission、trading permission 或真实订单。
- 不实现 tick data、quote、DOM、intrabar stream、broker orderflow、tick aggregation 或 tick-facing setup
  evidence。
- 不接受 `CCR-0004`，不实现 authoritative instrument registry / session calendar / rollover /
  holiday / maintenance / point value production contract。
- 不读取、复制、移动、改写或提交完整 NQ / ES / YM raw user CSV；只允许只读 profile 和 repo-local
  sanitized minimal slices / manifests。
- 不把 ES / YM smoke 或 negative windows 写成 setup / review readiness；不把 NQ explicit setup
  evidence 写成 production readiness。
- 不从 raw candles、instrument name、dataset id、fixture id、test name、plan direction 或 setup
  allow-list 直接生成 detector evidence、`TradingPlan`、`SetupDecision`、`TradeCandidate`,
  `RiskDecision`, `OrderIntent`, `ExecutionReport`, `PositionState` or `TradeReview`。
- 不默认 mini / micro contracts equivalent；不默认 tick size、point value、session calendar、holiday /
  maintenance / rollover gap 可由任何 consumer 猜测。

## 57. Work Order INN-114

Title: `[M1][LEAD] 第二十一批准实时闭合K线入口路线与职责守卫`

Activity Actor: `ict-architecture-lead`

Approved By: User

Owner: `ict-architecture-lead`

Issue ID: `6d80f2a2-a64e-41fd-93d0-c347a2f863a4`

Status: governance sync authored; pending Main Session Codex review / merge

Branch: `agent/ict-architecture-lead/98f9b3dc`

Current task time confirmed: 2026-05-05 09:16:50 CST / `2026-05-05T09:16:50+08:00`

Current main at checkout: `90c553b` (`Archive pre-asyncio warning fix handoff`)

### 57.1 Goal

第二十一批不改变 M1 主链路，不接受 `CCR-0004`，不实现 production data source、realtime
adapter、Databento API、instrument registry、session calendar、broker feed、credential 或真实订单。
目标是在第二十批 NQ / ES / YM offline closed-bar setup evidence 到 review 的能力之上，建立
“准实时闭合 K 线入口”的工程路线：

```text
fake / recorded / future realtime closed-bar producer
  -> ClosedBarSourceStep / ClosedBarSourceStream
  -> M1ClosedBarInput
  -> M1BarDrivenRunner.run_pseudo_live()
  -> detector-backed MarketStateSnapshot
  -> structured TradingPlan
  -> setup / risk / order / paper-sim / position / review
```

本批只证明 source-agnostic closed-bar entry readiness：只要 future adapter 能产出已关闭的
`Candle` / `ClosedBarSourceStep`，就可以复用现有 runner boundary。它不证明真实 live feed、
recorded-live capture、Databento、broker、full backtest 或 production trading readiness。

Current facts:

- `ClosedBarSourceStep` / `ClosedBarSourceStream` 已是 data-facing envelope。
- `src/ict_trader/replay/closed_bar_adapter.py` 已能把 `ClosedBarSourceStep` 映射为
  runner-facing `M1ClosedBarInput`。
- `M1BarDrivenRunner.run_pseudo_live()` 已校验 closed bar、sequence、watermark、`as_of`、
  duplicate / stale input 和 no-lookahead。
- NQ / ES / YM explicit setup evidence datasets 已可通过 `batch` 与 `pseudo_live` runner mode
  到达 `TradeReview`。
- `CCR-0004` remains `Proposed`; instrument registry / session calendar / rollover / point-value
  production contract 未被接受。

### 57.2 Execution Issues And Boundaries

| Issue | Owner | Current status at INN-114 planning | Can execute under current contract | Must wait / must not do |
| --- | --- | --- | --- | --- |
| `INN-114` (`6d80f2a2-a64e-41fd-93d0-c347a2f863a4`) | `ict-architecture-lead` | done / merged `feef83a` | 更新 `docs/m1/work_orders.md`、`docs/m1/runbook.md`、`docs/m1/acceptance_scenarios.md` 的第 21 批计划、activation order、no-go、go/no-go 和 CCR 判断。 | 不实现 Flow 代码，不改 detector / planning / setup / risk / order / broker 语义；不接受 `CCR-0004`。 |
| `INN-115` (`f120a8f6-a6fb-40e2-8482-a440305a25e1`) | `ict-trading-flow` | done / merged `fe7d8f7` | 在 replay / Trading Flow 边界内，使用 fake / in-memory async generator 或 iterator 型 closed-candle feed，产出既有 `ClosedBarSourceStep` / `M1ClosedBarInput` 并运行现有 `run_pseudo_live()` / smoke path；focused tests 覆盖 sequence、watermark、`as_of`、closed-only、no-lookahead 和至少一个 negative。 | 不接 TradingView / MCP realtime、Databento、broker feed、external API / LLM、credential 或真实订单；不新增 accepted public contract 字段 / enum / provider signature；不改 detector、Planning provider、setup evaluator、risk / order / execution / position / review business semantics。 |
| `INN-116` (`c4b43cd5-d1f3-4206-8f3a-46abbba4f0a6`) | `ict-qa-replay` / Data | done / read-only | 只读检查本地多品种 M1 数据文件存在性与轻量 profile；输出 NQ / MNQ / ES / MES / YM / MYM / GC / MGC / SI / SIL / CL / MCL 数据清单、fixture 候选和 registry/session calendar gap。 | 不提交 full raw CSV，不移动或改写用户文件；不实现 detector、setup evaluator、runtime、registry/session calendar contract；不默认 mini / micro 与 full-size contract 可互换。 |
| `INN-117` (`e8cbcbcc-e238-4670-a825-8e8c4331c285`) | `ict-qa-replay` / Main Session fallback | QA agent failed before work; closure handled by Main Session | 等 `INN-114` Lead、`INN-115` Flow、`INN-116` Data/QA 的 review / merge 或 blocker 后，收口 acceptance / runbook / regression matrix，确认第 21 批 source-agnostic closed-bar entry boundary 和 no-go metadata。 | 不提前激活；不修改 production semantics；不把 fake async / local historical / pseudo-live 写成 realtime production readiness；不接受或实现 `CCR-0004`。 |

### 57.3 Dependency And Activation Order

第二十一批执行顺序：

```text
INN-114 Lead governance / contract guard
  -> INN-115 Flow fake / source-agnostic closed-bar bridge
  -> INN-116 Data/QA local multisymbol inventory
  -> INN-117 QA closure / runbook / regression matrix
```

Activation and parallel safety:

- `INN-115` 与 `INN-116` 在规划时由 Main Session Codex 并行激活，现均已完成；二者可并行的
  原因是 write scopes 分离：Flow 只处理 fake / source-agnostic runner bridge，Data/QA 只做
  本地数据 inventory / candidate boundary。
- `INN-115` 不依赖 `INN-116` 的新数据；它应优先复用现有 repo-local fixture 或 NQ / ES / YM
  explicit setup evidence dataset，避免把数据 discovery 变成 runtime blocker。
- `INN-116` 不授权新增 fixture implementation；如发现新文件可用，只输出候选边界和缺口，是否
  制作新 sanitized slice 由后续 Main Session issue 决定。
- `INN-117` 已按闸门保持 `backlog`，直到 Main Session Codex 确认 `INN-114` 文档路线、
  `INN-115` Flow result、`INN-116` Data/QA result 已 review / merge；之后 activation 在
  agent 执行前因 Multica usage-limit error 失败，本次 closure 由 Main Session Codex 做最小处置。
- Main Session Codex 只负责架构编排、review、merge、归档和风险裁决；各 Agent 不跨界承包
  其他 context 实现或最终 release 裁决。

### 57.4 Contract / CCR Decision

At planning time, no new CCR is required if `INN-115` through `INN-117` reuse existing public
contracts: `Candle`, `CandleSeries`, `ClosedBarSourceStep`, `ClosedBarSourceStream`,
`M1ClosedBarInput`, `M1BarDrivenRunner`, `M1BarDrivenCandleResult`, `EntrySetupSmokeSummary`,
`ReplayAuditSummary`, `MarketStateSnapshot`, `TradingPlan`, `SetupDecision`, `TradeCandidate`,
`RiskDecision`, `OrderIntent`, `ExecutionReport`, `PositionState` and `TradeReview`。

Flow can implement a fake async closed-bar adapter / runtime driver inside the existing contract
when all of the following are true:

- the helper emits existing `ClosedBarSourceStep` or maps directly to existing `M1ClosedBarInput`;
- open / forming bars remain non-contract-visible and fail closed or are explicitly skipped before
  runner history advances;
- sequence, `data_watermark`, `as_of`, duplicate and no-lookahead semantics remain identical to
  the current closed-bar runner contract;
- no public contract field, enum, status, provider signature, failure-stage value or summary field
  is added or redefined.

Submit blocker / CCR before implementation if any issue needs:

- new contract-facing source state, realtime adapter state, reconnect checkpoint, correction /
  revision model, alternate watermark semantics or provider signature;
- new or changed fields / statuses on `ClosedBarSourceStep`, `M1ClosedBarInput`,
  `M1BarDrivenCandleResult`, `EntrySetupSmokeSummary`, `ReplayAuditSummary`, `CandleSeries`,
  `MarketStateSnapshot`, `TradingPlan` or downstream trade objects;
- authoritative instrument registry, mini / micro equivalence, contract month / rollover,
  session calendar, holiday / maintenance gap classification, tick-size default or point value as
  core contract rather than explicit fixture / local config metadata;
- raw adapter diagnostics, live feed payload, broker evidence, raw candles, dataset id, fixture id
  or symbol name to become detector, plan, setup, risk or order evidence.

`CCR-0004` remains `Proposed`; this batch does not accept or implement registry / calendar /
rollover / point-value production contracts.

### 57.5 Acceptance Gate

第二十一批完成态需要同时满足：

- `INN-115` proves a source-agnostic fake / async / iterator closed-bar feed can enter the existing
  `ClosedBarSourceStep` / `M1ClosedBarInput` / `run_pseudo_live()` path without changing business
  semantics, and focused tests cover no-lookahead plus at least one open / duplicate / stale /
  malformed negative。
- `INN-115` preserves direct batch vs pseudo-live final business boundary for at least one current
  fixture or NQ / ES / YM explicit setup evidence dataset, or documents why helper-level unit
  coverage is sufficient and leaves acceptance to `INN-117`。
- `INN-116` records local data inventory, file presence, row counts / time ranges, symbol fields,
  quality observations, current reusable NQ / ES / YM datasets and missing target instruments,
  without committing full raw CSV or accepting registry / session calendar semantics。
- `INN-117` updates runbook / acceptance with final focused regression command, manual probes,
  negative probes, go / no-go, `pytest-asyncio` environment note if needed, and source-agnostic
  closed-bar entry boundary。
- Summary metadata must distinguish `local_historical`, fake / in-memory closed-bar bridge,
  future recorded-live / realtime adapter placeholders and broker / live no-go。
- No issue may claim realtime, live, Databento, broker, full backtest, account or production
  trading readiness。

### 57.6 Go / No-Go Judgment

- Flow go: `INN-115` is inside current contract if it only adapts fake / iterator / async closed
  bars into existing `ClosedBarSourceStep` / `M1ClosedBarInput` and preserves runner guards。
- Flow no-go: any need for new public source state, realtime adapter state, provider signature,
  summary field, failure-stage enum or watermark semantics requires blocker / CCR before code。
- Data/QA go: `INN-116` is inside current contract as read-only inventory / profiling and fixture
  candidate recommendation。
- Data/QA no-go: committing full raw CSV, defaulting mini / micro equivalence, accepting
  session/calendar policy or implementing production registry is out of scope and must wait on
  `CCR-0004` or a new issue。
- QA closure go: `INN-117` can activate only after Main Session confirms upstream outcomes; it
  should close evidence and regression, not make production changes。
- QA closure no-go: if Flow or Data/QA raises a contract blocker, QA should record blocker /
  deferred policy instead of manufacturing readiness。

### 57.7 No-Go

- 不接 realtime feed、recorded-live network capture、Databento implementation、TradingView realtime、
  MCP realtime、broker feed、TV paper broker、Tradovate、live broker、external API / LLM、
  credentials、account permission、trading permission 或真实订单。
- 不实现 authoritative instrument registry、session calendar、rollover、holiday / maintenance gap
  或 point-value production contract；`CCR-0004` 仍保持 `Proposed`。
- 不把 fake async bridge、local historical replay、repo-local fixture 或 pseudo-live runner 写成
  realtime / live / broker / production readiness。
- 不读取、复制、移动、改写或提交完整 NQ / ES / YM / MNQ / MES / MYM / GC / MGC / SI / SIL /
  CL / MCL raw CSV；只允许只读 profile 和 repo-local sanitized fixtures / manifests。
- 不默认 mini / micro contracts equivalent；不默认 tick size、point value、session calendar、
  holiday / maintenance / rollover gap 可由 consumer 猜测。
- 不从 raw candles、adapter diagnostics、instrument name、dataset id、fixture id、test name、
  plan direction 或 setup allow-list 直接生成 detector evidence、`TradingPlan`,
  `SetupDecision`, `TradeCandidate`, `RiskDecision`, `OrderIntent`, `ExecutionReport`,
  `PositionState` or `TradeReview`。

### 57.8 Closure Evidence

Main Session Codex review / merge sequence:

- `INN-114`: `feef83a Plan quasi-realtime closed-bar entry route`
- `INN-115`: `fe7d8f7 Bridge closed-bar feeds into pseudo-live runner`
- `INN-116`: read-only inventory accepted; no repo commit needed.
- `INN-117`: QA agent run `11e8cef2` failed before work with Multica usage-limit error, so Main
  Session Codex performed closure only, without expanding implementation scope.

Verification run by Main Session Codex:

```bash
PYTHONPATH=src:. python -m pytest tests/unit/replay/test_bar_driven_runner.py tests/unit/replay/test_entry_setup_smoke.py tests/unit/data_pipeline/test_local_historical_bar_stream.py -q
PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_real_historical_setup_validation_gate.py::test_real_historical_setup_evidence_dataset_reaches_review tests/acceptance/test_m1_entry_setup_smoke_gate.py -q
PYTHONPATH=src:. python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/replay/test_bar_driven_runner.py tests/unit/replay/test_entry_setup_smoke.py tests/unit/market_structure/test_detector_stack.py tests/unit/market_state/test_detector_backed_hydration.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py -q
```

Results:

- focused replay / smoke / data pipeline: `70 passed`
- acceptance setup evidence + entry setup smoke: `14 passed`
- M1 focused regression matrix: `123 passed`
- `python -m compileall -q src/ict_trader/data_pipeline src/ict_trader/replay tests/unit/replay/test_bar_driven_runner.py`: passed
- pre-commit on `fe7d8f7`: ruff, ruff-format, mypy, whitespace, EOF, large-file and private-key
  hooks passed

Final boundary:

- source-agnostic iterator / async closed-bar entry is ready for fake / local / future adapter
  producers that already emit normalized closed `Candle` values;
- it is not realtime feed, live trading, Databento, broker, full backtest, production account or
  credential readiness;
- `CCR-0004` remains `Proposed`; registry / session calendar / rollover / point-value production
  contract is still not accepted.

## 58. Work Order INN-119: Twenty-Second-Batch Planning

Owner: Architecture Lead / `ict-architecture-lead`
Issue ID: `9aab49c8-3f48-45c4-973d-c19893d242bd`
Status: `in_progress` (planning only; not implementation authorization)
Branch: `m1-inn-119-twenty-second-batch-planning`
Current task time confirmed: 2026-05-05 21:16:58 CST / `2026-05-05T21:16:58+08:00`
Activity Actor: `ict-architecture-lead`
Approved By: User
Dispatched by: `Main Session Claude`
Baseline: `5424d11 Switch M1 agent runtime from Codex to Claude (#56)`

### 58.1 Goal

`INN-119` 是治理 / planning issue，不是实施授权。它要做三件事：

1. 收口第二十一批（`INN-114` ~ `INN-117`）+ Codex→Claude runtime 接管（`INN-118` / PR #56）的事实状态。
2. 列出当前遗留 open loop 与欠账，让 `Main Session Claude` 与 User 在第二十二批激活前看清欠债。
3. 起草 3 ~ 5 个第二十二批候选 work orders（`INN-120` ~ `INN-124`），覆盖 ≥ 3 个写域（治理 / flow / QA），并给出评估矩阵与主推方向。

执行 issue（`INN-120` 等）由 `Main Session Claude` 在 User 业务裁决后单独创建、激活、review、merge；本 issue 不创建任何执行 issue，也不提交 detector / setup / risk / order / execution / position / review 代码。

### 58.2 Twenty-First Batch + Runtime Swap Closure Status

| Issue | Status | Owner | Closure |
| --- | --- | --- | --- |
| `INN-114` | `done` | `ict-architecture-lead` | merged at `feef83a Plan quasi-realtime closed-bar entry route` |
| `INN-115` | `done` | `ict-trading-flow` | merged at `fe7d8f7 Bridge closed-bar feeds into pseudo-live runner` |
| `INN-116` | `done` | `ict-qa-replay` | read-only inventory accepted; no repo commit |
| `INN-117` | `done` | `ict-qa-replay` (Multica usage-limit) → `Main Session Codex` fallback | merged at `955bec5 Close twenty-first-batch closed-bar entry QA` |
| `INN-118` | `done` | `ict-architecture-lead` | runtime swap smoke (read-only, 1m22s, 11 tools) |
| Runtime swap | done | `Main Session Claude`（`Approved By: User`） | PR #56 merged at `5424d11 Switch M1 agent runtime from Codex to Claude` |

新能力：source-agnostic closed-bar entry bridge：

```text
iterator / async Candle feed
  -> ClosedBarSourceStep
  -> M1ClosedBarInput
  -> M1BarDrivenRunner.run_pseudo_live() / run_pseudo_live_async()
  -> existing detector snapshot / structured plan / setup / risk / order / paper-sim / position / review path
```

Readiness baseline 命令（`docs/m1/runbook.md` §2，未变）：

```bash
PYTHONPATH=src:. python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/replay/test_bar_driven_runner.py tests/unit/replay/test_entry_setup_smoke.py tests/unit/market_structure/test_detector_stack.py tests/unit/market_state/test_detector_backed_hydration.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py -q
```

最近一次跑通：`123 passed in 37.14s`（2026-05-05 09:29 CST，post `pytest-asyncio 1.3.0` install），无 `asyncio_mode` 未知配置警告。

接管事实：5 个 M1 Agent（`ict-architecture-lead` / `ict-market-structure` / `ict-trading-flow` / `ict-qa-replay` / `ict-planning`）的 `runtime_id` 由 Codex (`ec63e8a3-...`) 切到 Claude (`b162d63e-...`)；Agent 实例 ID、`instructions`、`description`、`max_concurrent_tasks=1` 全部未改动。`INN-118` read-only smoke 已确认 Claude runtime 模型 `claude-opus-4-7[1m]`、harness `Claude Agent SDK`、`instructions` 与治理身份一致。

### 58.3 Open Loops Carried Into Twenty-Second Batch

planning 视角的 open loop / 欠账：

1. **`docs/m1/multica_workspace.md` §4 Agents 表**缺 `ict-planning` 行（codex 时代遗留欠账；runtime swap session break Known Limitations 已显式登记）。下游影响：新会话读取该表时 agent 数对不上 §3 / §3.1 / §6.1 已写入的 5-agent 事实。
2. **`docs/m1/agent_collaboration_model.md` §2.4 / §3** 仍以 `Main Session Codex` 为唯一主会话 actor，§3 表只列 3 个执行 Agent（缺 `ict-planning`）。下游影响：新 Lead 分身 / 新 Agent 启动 prompt 命中 codex-era 假设。
3. **`docs/m1/architecture_lead_memory.md`** §1 仍写"你的作用是帮助用户和 `Main Session Codex` 维护研发治理"；§7 Runtime 仍标 Codex 为可用 runtime；记忆包整体 frozen 在 `INN-93` (sixteenth batch) 之前，未补 `INN-100` ~ `INN-118` 的 closure 与 Decision history。下游影响：未来重启 Lead 分身会拉到过期身份，需要先回 repo 再校准。
4. **`CCR-0004` (Instrument registry & session calendar)** 仍 `Proposed`。决议 ready shape 由 `INN-102` 起草完毕（见 `docs/m1/contract_change_requests.md` §7），但 User 业务裁决与 `Main Session` 集成确认未完成。下游影响：所有多品种 detector 默认（NQ/MNQ/ES/MES/YM/MYM/GC/MGC/SI/SIL/CL/MCL）、Risk / Order sizing 的 `point_value`、Structure layer 的 `tick_size` 默认、合法 gap classification（session boundary / holiday / maintenance / rollover）继续依赖调用方显式传入或 fail-closed，无法成为多品种默认行为。
5. **多品种 raw M1 数据缺口**（`INN-116` 盘点）：`/mnt/c/Users/Patrick/Downloads/` 仅存在 `NQ` / `ES` / `YM` `*_06-26_1M.csv`；`MNQ` / `MES` / `MYM` / `GC` / `MGC` / `SI` / `SIL` / `CL` / `MCL` 缺失。在 `CCR-0004` 落地前不允许默认 mini / micro 等价；任何 fixture 创建仍需独立 issue。
6. **Recorded-live / realtime adapter contract** 尚未设计。第二十一批的 closed-bar bridge 已为 future capture 准备好接入边界，但 capture 格式、replay determinism、reconnect / correction model、sanitization policy 都没有 contract-facing 描述。

第二十二批激活时必须显式说明各 candidate 与上述 open loop 的依赖关系。

### 58.4 Twenty-Second-Batch Candidate Work Orders

候选编号 `INN-120` ~ `INN-124` 仅是 Lead 提案预留的 identifier；执行 issue 必须由 `Main Session Claude` 在 User 裁决后单独创建并执行 activation guard。本节按 `agent_collaboration_model.md` §7 issue 模板（目标 / 输入 / 负责范围 / 不负责范围 / 交付物 / 验收标准 / 契约变更）落地，并显式标 Intended Owner / Suggested Branch / Predicted Write Scope / Forbidden Scope / Open CCR Dependency。

#### 58.4.A Candidate `INN-120` — `[M1][CCR][CONTRACT] CCR-0004 决议与 InstrumentMetadata / SessionCalendar 最小 contract 落地`

- **Intended Owner**: Architecture Lead / `ict-architecture-lead`
- **Suggested Branch**: `m1-inn-120-ccr-0004-decision-and-accepted-shape`
- **Predicted Write Scope**: `docs/m1/contract_change_requests.md`（CCR-0004 status + Decision rationale）；若 Accepted：`docs/m1/contracts.md` 新增 `2.8 InstrumentMetadata` / `2.9 SessionCalendar` / `2.10 GapClassification` / `2.11 RolloverBoundary` 段；`docs/m1/work_orders.md`（dependency note）；`docs/ADR/008-instrument-registry-and-session-calendar.md`
- **Forbidden Scope**: 不实现 `src/ict_trader/data_pipeline/registry/` 或任何 provider / loader / runtime 代码；不实现 Structure layer 对 registry 的消费；不实现 Planning / Risk / Order 对 `point_value` / `tick_size` 的消费；不接 broker / live feed / Databento / external API / token / secret / 真实订单；不动 `OrderIntent` / `RiskDecision` / `ExecutionReport` / `PositionState` / `TradeReview` 字段
- **Open CCR Dependency**: 本 issue 即 CCR-0004 决议 + accepted-shape 落地；下游所有多品种 detector / Risk / Order sizing / 数据补齐都阻塞在此

##### 目标

把 `CCR-0004 Instrument registry and session calendar for multi-symbol detector defaults` 从 `Proposed` 推进到 `Accepted` / `Rejected` / `Deferred` 三态之一。若 `Accepted`，在 `docs/m1/contracts.md` 落地最小 contract-facing `InstrumentMetadata` / `SessionCalendar` / `GapClassification` / `RolloverBoundary` 字段定义、不变量、消费者边界与 fail-closed 语义；同步起草 ADR-008 与 work_orders.md 后续 dependent issue note。

##### 输入

- `docs/m1/contract_change_requests.md` §7（CCR-0004 现状）
- `docs/m1/contracts.md` §2.7 Closed Candle Stream
- `docs/session_breaks/2026-05-05-m1-twenty-first-batch-closed-bar-entry-closure-handoff.md`（INN-116 数据缺口）
- `docs/m1/architecture_lead_memory.md` §13 ~ §16
- `knowledge/conflicts.md` 锁定决议（特别是 #021 FVG 识别 = 纯几何 + session-break，detector 不从价格形态偏移）
- `instructions/SOUL.md` 使命与唯一判断准则

##### 负责范围

- 起草 CCR-0004 final decision rationale + boundary（Accepted / Rejected / Deferred）。
- 若 Accepted：在 `docs/m1/contracts.md` 新增 `2.8 InstrumentMetadata` / `2.9 SessionCalendar` / `2.10 GapClassification` / `2.11 RolloverBoundary`，明确字段、不变量、消费者边界（Structure 只读、Planning / Risk 在何处消费、QA 如何 fail-closed），并对 mini / micro 关系、`point_value` 默认、unknown gap policy 给出 contract-level 决定。
- 起草 `docs/ADR/008-instrument-registry-and-session-calendar.md` 记录裁决理由与回溯条件。
- 更新 `docs/m1/work_orders.md` 标 CCR-0004 决议状态、列出后续 dependent issue（Structure registry consumer / Planning / Risk `point_value` consumer / 多品种 fixture provider）。

##### 不负责范围

- 不实现 `InstrumentMetadata` / `SessionCalendar` / `GapClassification` / `RolloverBoundary` 的 provider / loader / runtime 代码。
- 不实现 Structure layer 对 registry 的消费、Planning provider 对 `point_value` / `tick_size` 的消费、Risk / Order sizing 对 `point_value` 的消费。
- 不修改 detector / setup / risk / order / execution / position / review 业务语义。
- 不接 broker / live feed / external API / Databento / token / secret / 真实订单。
- 不动 `instructions/SOUL.md` / `Project_Memory_and_Strategy.md` / `knowledge/conflicts.md`。

##### 交付物

- `docs/m1/contract_change_requests.md` CCR-0004 status 不再为 `Proposed`，包含完整 Decision rationale。
- 若 Accepted：`docs/m1/contracts.md` 新增 4 段（InstrumentMetadata / SessionCalendar / GapClassification / RolloverBoundary）。
- `docs/ADR/008-instrument-registry-and-session-calendar.md`（无论 Accepted / Rejected / Deferred 都要存档裁决理由）。
- `docs/m1/work_orders.md` 增补 batch 22 dependency note。
- PR `m1-inn-120-ccr-0004-decision-and-accepted-shape`，Reviewer `Main Session Claude`。

##### 验收标准

- CCR-0004 status 不再是 `Proposed`。
- 若 Accepted：消费者边界与 fail-closed 语义明确，且不引入任何 production runtime / provider 代码；Structure / Planning / Risk / QA 各自在哪里读取、何处 fail-closed 都有契约级答案。
- 若 Rejected / Deferred：明确说明拒绝 / 延期理由，并给出"什么条件下重启"的回溯触发器。
- readiness baseline 命令仍 `123 passed`，无新警告。
- 第二十二批后续 candidate 在 § 58.4.B / 58.4.E 中显式标"是否依赖本 CCR 决议"。

##### 契约变更

本 issue 即 contract 变更裁决 + 落地。不再触发新的 CCR；如果在裁决过程中发现 `InstrumentMetadata` 之外还需要新 contract field，必须在本 issue 内部裁决并写进 ADR-008，不得 spin off 第二个 CCR。

#### 58.4.B Candidate `INN-121` — `[M1][CONTRACT] Recorded-Live Adapter Acceptance Gate Contract 设计`

- **Intended Owner**: Architecture Lead / `ict-architecture-lead`（later QA / Data review）
- **Suggested Branch**: `m1-inn-121-recorded-live-adapter-acceptance-gate-contract`
- **Predicted Write Scope**: `docs/m1/contracts.md`（扩展 `2.7 Closed Candle Stream` future recorded-live 子段，或新增 `2.12 Recorded-Live Capture` 段）；`docs/m1/acceptance_scenarios.md`（新增 placeholder scenario，例 `M1-RP-033 Recorded-Live Adapter Acceptance Gate Stub`）；`docs/m1/work_orders.md`；可能 `docs/ADR/009-recorded-live-adapter-boundary.md`；如发现新字段需要，新增 `CCR-0005`
- **Forbidden Scope**: 不实现 `src/ict_trader/adapters/recorded_live/` 或任何 capture / network / 反序列化代码；不接 TradingView feed / MCP realtime / Databento / broker；不下载或读取真实 capture；不修改 detector / planning / setup / risk / order / execution / position / review 业务语义
- **Open CCR Dependency**: 不依赖；本 issue 可能产出新 `CCR-0005`，但不预先 accept

##### 目标

为 future recorded-live adapter 进入 M1 主链路设计 contract-facing acceptance gate：capture format、replay determinism、sequence / watermark / `as_of` 关系、reconnect / correction 处理、sanitization policy、`raw_ref.context` 命名空间、`source_id` 命名空间、fail-closed cases。本 issue 不实现 adapter；不接受任何真实 capture；不引入 runtime 代码。

##### 输入

- `docs/m1/contracts.md` §2.7 Closed Candle Stream
- `docs/m1/work_orders.md` §57（closed-bar bridge 完成态）
- `docs/session_breaks/2026-05-05-m1-twenty-first-batch-closed-bar-entry-closure-handoff.md`
- `docs/m1/contract_change_requests.md`（CCR-0004 状态；若 INN-120 已落地，再读 ADR-008）
- `docs/m1/acceptance_scenarios.md` `M1-RP-032 Twenty-First-Batch Source-Agnostic Closed-Bar Entry Gate`

##### 负责范围

- 在 `docs/m1/contracts.md` 扩展 future recorded-live capture 的 contract-facing 描述：capture format（normalized closed `Candle`，UTC `ts_utc`，`is_closed=True` only）、sanitization policy（PII / token / vendor symbol / account 不进入 contract）、deterministic replay 要求（同一 capture 多次 replay 输出 100% 一致）、reconnect / correction model（duplicates 必须在 contract-visible stream 之前去重；conflicting closed bars / revised bars / out-of-order / ambiguous reconnect 仍 fail-closed at `[data]` 除非 future CCR 定义 correction semantics）、watermark / `as_of` 关系沿用 §2.7。
- 起草 `acceptance_scenarios.md` placeholder scenario，明确 fail-closed cases、go / no-go boundary、`raw_ref.context` 命名空间（建议 `recorded_live_capture` / `recorded_live_adapter`）、`source_id` 命名空间。
- 若 contract 字段不足（例如 capture metadata、sanitization manifest、reconnect checkpoint），起草 `CCR-0005` 提交决议；本 issue 不预先 accept。

##### 不负责范围

- 不实现 adapter 代码；不接受真实 capture 文件；不写网络 / 反序列化代码；不动 detector / planning / setup / risk / order / execution / position / review 业务语义。
- 不裁决 `CCR-0005`（如有）；本 issue 只起草，决议由 `Main Session Claude` + User 单独执行。
- 不动 `instructions/SOUL.md` / `Project_Memory_and_Strategy.md` / `knowledge/conflicts.md`。

##### 交付物

- `docs/m1/contracts.md` 增段 / 扩段。
- `docs/m1/acceptance_scenarios.md` 新增 placeholder scenario `M1-RP-033`。
- 可能：`docs/m1/contract_change_requests.md` CCR-0005 段（status `Proposed`）。
- 可能：`docs/ADR/009-recorded-live-adapter-boundary.md`。
- PR `m1-inn-121-recorded-live-adapter-acceptance-gate-contract`，Reviewer `Main Session Claude`。

##### 验收标准

- recorded-live capture 进入 M1 主链路的 contract-facing acceptance shape 明确。
- fail-closed cases 完整覆盖（duplicate / out-of-order / revised closed / unknown sanitization / unknown reconnect / mixed symbol / mixed timeframe / non-UTC / open bar leak / future leakage）。
- 不引入 runtime / provider / 反序列化代码。
- readiness baseline 仍 `123 passed`。

##### 契约变更

允许提 `CCR-0005`（recorded-live adapter contract）。若设计完全落在 §2.7 现有 contract 内，则本 issue 不触发新 CCR。

#### 58.4.C Candidate `INN-122` — `[M1][QA] NQ/ES/YM closed-bar pseudo-live setup→review 真实证据覆盖固化`

- **Intended Owner**: `ict-qa-replay`
- **Suggested Branch**: `m1-inn-122-nq-es-ym-pseudo-live-setup-review-coverage`
- **Predicted Write Scope**: `tests/acceptance/`、`tests/unit/replay/`、`docs/m1/runbook.md`、`docs/m1/acceptance_scenarios.md`、可能 `tests/fixtures/replay_data/`（新增 sanitized minimal slices）
- **Forbidden Scope**: 不动 `src/ict_trader/market_structure/`、`src/ict_trader/planning/`、`src/ict_trader/setup_engine/`、`src/ict_trader/entry_engine/`、`src/ict_trader/risk_engine/`、`src/ict_trader/order_engine/`、`src/ict_trader/trade_manager/`、`src/ict_trader/replay/runner.py` 业务语义；不提交 full raw CSV；不动 `docs/m1/contracts.md` / `docs/m1/contract_change_requests.md`；不接 broker / live feed
- **Open CCR Dependency**: 不依赖；可在 CCR-0004 未落地时进行（仅覆盖 NQ / ES / YM 已有 sanitized slices）

##### 目标

把 NQ / ES / YM 现有 explicit setup evidence sanitized slices 在 closed-bar pseudo-live runner 上的 setup→review 完整覆盖固化为 acceptance scenario + regression baseline，明确 ES / YM 在 `pseudo_live` 模式下的 final business 边界（reach review / reach order / reach risk / reach setup / reach plan / reach data / `[setup]` fail-closed reason），不让 `INN-115` 的 helper-level 单测在多品种维度上留盲区。

##### 输入

- `docs/m1/work_orders.md` §57（第二十一批 closure）
- `docs/m1/runbook.md` §2 readiness baseline
- `docs/m1/acceptance_scenarios.md` `M1-RP-032 Twenty-First-Batch Source-Agnostic Closed-Bar Entry Gate`、第二十批 NQ / ES / YM explicit setup evidence baseline
- `tests/acceptance/test_m1_real_historical_setup_validation_gate.py` / `tests/acceptance/test_m1_entry_setup_smoke_gate.py`
- `tests/fixtures/replay_data/` 现有 NQ / ES / YM real-data sanitized slices

##### 负责范围

- 在 `tests/acceptance/` 新增或扩展 acceptance test，使 NQ / ES / YM explicit setup evidence dataset 在 `pseudo_live` 模式下被独立验证 final business boundary（与 direct batch baseline 对比，excluding generated object ids）。
- 在 `docs/m1/acceptance_scenarios.md` 新增 `M1-RP-034 Twenty-Second-Batch Pseudo-Live Setup-To-Review Coverage`，明确每个 dataset 的 reach stage 与 fail-closed reason。
- 在 `docs/m1/runbook.md` §2 加入更新后的 focused regression command（如需要）+ 新 pass count baseline。
- 若现有 sanitized slice 不足以覆盖 reach review 边界，起草 minimal sanitized slice candidate（新增 fixture，read-only 真实 raw CSV 体检 + sanitized minimal subset），不提交 full raw CSV。

##### 不负责范围

- 不修改 detector / snapshot / planning / setup / risk / order / execution / position / review 业务语义。
- 不动 `docs/m1/contracts.md` / `docs/m1/contract_change_requests.md`。
- 不引入 multi-symbol 默认（mini / micro 等价、registry / session calendar / rollover）；这些仍属 CCR-0004 / `INN-120` 范围。
- 不接 broker / live feed / Databento / external API。

##### 交付物

- 新 acceptance / regression test。
- `docs/m1/acceptance_scenarios.md` 新增段。
- `docs/m1/runbook.md` 更新 readiness baseline 命令 + pass count。
- 若新增 fixture：`tests/fixtures/replay_data/` sanitized minimal slice + manifest。
- PR `m1-inn-122-nq-es-ym-pseudo-live-setup-review-coverage`，Reviewer `Main Session Claude`。

##### 验收标准

- 新 acceptance test 在 `pseudo_live` 模式下覆盖 NQ / ES / YM 至少各一个 final boundary（reach review、reach order 或明确 `[setup]` / `[plan]` fail-closed reason）。
- 现有 readiness baseline 不退化；新增 test 写入 readiness command。
- direct batch vs pseudo-live final business boundary 对每个 dataset 都有 explicit assertion（excluding generated object ids）。
- 无 production semantics 变更；任何 contract 不足必须提 blocker / CCR，不能用测试或 runbook 绕过。

##### 契约变更

不允许。任何 contract 不足通过 blocker / CCR 升级到 Lead。

#### 58.4.D Candidate `INN-123` — `[M1][LEAD] 治理文档 Claude-era 同步 chore`

- **Intended Owner**: Architecture Lead / `ict-architecture-lead`
- **Suggested Branch**: `m1-inn-123-governance-docs-claude-sync-chore`
- **Predicted Write Scope**: `docs/m1/multica_workspace.md`（§4 Agents 表加 `ict-planning` 行）；`docs/m1/agent_collaboration_model.md`（§2.4 actor 列表加 `Main Session Claude`、§3 表加 `ict-planning` 行 + `Main Session Claude`）；`docs/m1/architecture_lead_memory.md`（§1 / §7 / §11 同步主会话与 runtime 身份；可选地补 `INN-100` ~ `INN-118` 的 closure 简记）
- **Forbidden Scope**: 不动任何代码 / contract / 业务语义 / replay fixture / acceptance scenario；不重写第二十一批之前的历史叙事；不动 `docs/m1/contracts.md` / `docs/m1/contract_change_requests.md` / `docs/m1/work_orders.md` 已 closure 的 batch；不动 `instructions/SOUL.md` / `Project_Memory_and_Strategy.md` / `knowledge/conflicts.md`
- **Open CCR Dependency**: 不依赖

##### 目标

把 codex-era 治理文档同步到 Claude runtime 当前事实：

- `docs/m1/multica_workspace.md` §4 补 `ict-planning` 行（与 §3 / §3.1 / §6.1 已经写入的 5-agent 事实对齐）。
- `docs/m1/agent_collaboration_model.md` §2.4 actor 列表加 `Main Session Claude`、§3 执行 Agent 表加 `ict-planning` 行；§3 顶部"建议只使用三个执行 Agent"叙事改为反映当前 4 个执行 Agent + Lead 分身的事实，但不删除历史叙事。
- `docs/m1/architecture_lead_memory.md` §1 / §7 同步主会话身份与 runtime；可选地补 `INN-100` ~ `INN-118` 的 closure section 简记，让重启的 Lead 分身能拉到完整 batch 21 收口事实，而不是停在 `INN-93` (sixteenth batch)。

##### 输入

- `docs/session_breaks/2026-05-05-m1-runtime-swap-codex-to-claude-handoff.md` Known Limitations
- `docs/m1/multica_workspace.md` §3 / §3.1 / §6.1
- `docs/m1/agent_collaboration_model.md`
- `docs/m1/architecture_lead_memory.md`
- Multica `multica agent list --output json`（5 agents 实际状态）

##### 负责范围

- 仅文档同步；保留全部历史叙事，只在受影响 section 内更新当前事实部分。
- 显式登记 codex-era 内容已归档为历史，不再用于新活动。

##### 不负责范围

- 不动代码 / contract / 测试 / 业务语义。
- 不重写 `work_orders.md` / `acceptance_scenarios.md` / `runbook.md` 已 closure batch。
- 不修改 `instructions/SOUL.md` / `Project_Memory_and_Strategy.md` / `knowledge/conflicts.md` / 任何 ADR。

##### 交付物

- 三个治理文件的 chore patch。
- PR `m1-inn-123-governance-docs-claude-sync-chore`，Reviewer `Main Session Claude`。

##### 验收标准

- `multica_workspace.md` §4 5 行 agent；`agent_collaboration_model.md` §2.4 / §3 同步；`architecture_lead_memory.md` §1 / §7 反映 Claude runtime；与 Multica 实际 agent list 一致。
- 现有 readiness baseline 不退化（不应被影响，但运行 once 确认）。
- 不引入任何 contract / 代码 / 业务变更。

##### 契约变更

不允许。

#### 58.4.E Candidate `INN-124` — `[M1][PLANNING] Plan provider DOL resolution hardening`

- **Intended Owner**: `ict-planning`
- **Suggested Branch**: `m1-inn-124-plan-provider-dol-resolution-hardening`
- **Predicted Write Scope**: `src/ict_trader/planning/`、`tests/unit/planning/`、可能 `tests/acceptance/` 新增 fail-closed scenario、`docs/m1/runbook.md`（readiness command 更新）
- **Forbidden Scope**: 不动 `src/ict_trader/market_structure/`、`src/ict_trader/data_pipeline/`、`src/ict_trader/setup_engine/`、`src/ict_trader/entry_engine/`、`src/ict_trader/risk_engine/`、`src/ict_trader/order_engine/`、`src/ict_trader/trade_manager/`、`src/ict_trader/replay/`；不读取 detector 私有字段；不引入新 `EntityRef.kind` 不经 CCR；不动 `docs/m1/contracts.md` / `docs/m1/contract_change_requests.md`；不接 broker / live feed / external LLM
- **Open CCR Dependency**: 不依赖；如果发现 contract 字段不足（例如 multi-event tie-break 需要新 `MarketNarrative` 字段）必须先提 CCR，不得绕过

##### 目标

加固 Planning provider 对 `MarketNarrative.draw_on_liquidity` resolution 的 multi-event tie-break / consumed-pool fallback / `EntityRef` trace edge cases，覆盖更多 snapshot-visible event families（`bsl` / `ssl` / `eqh` / `eql` / `pdh` / `pdl`），让真实 detector slice 在 `[plan]` 阶段不再因为 DOL 唯一解析约束被过早拒绝，而是给出明确 fail-closed reason 或 trace 到正确 event。

##### 输入

- `docs/m1/contracts.md` §5 Narrative And Plan Contracts、§3.3 Unicorn / OTE Setup Evidence Requirements、§2.4 PriceZone、§2.3 EntityRef
- `tests/unit/planning/`、`src/ict_trader/planning/` 现有 provider
- `docs/m1/acceptance_scenarios.md` 第十六 / 十七 / 十八 / 十九 / 二十 / 二十一批的 `[plan]` / `[setup]` fail-closed reason
- `knowledge/conflicts.md` #021（FVG 识别 = 纯几何 + session-break）、#040（ARMED passive limit-order）

##### 负责范围

- 在 `src/ict_trader/planning/` 内扩展 plan provider 对 `draw_on_liquidity` 的 resolution policy：当 `MarketNarrative.draw_on_liquidity` 是 `Decimal` 时，回溯到 snapshot-visible event 的算法对 multi-event tie-break（多个 candidate event 同价）、consumed-pool fallback（`EventStatus.consumed` 已 sweep liquidity 是否仍可作为 trace 来源）、跨 family（`bsl` / `ssl` / `eqh` / `eql` / `pdh` / `pdl`）一致性给出明确决策。
- 新 fail-closed cases 在 `tests/unit/planning/` 与 `tests/acceptance/`（如需）覆盖。
- 不修改 contract 字段；不读 detector 私有。
- 若发现 `MarketNarrative.draw_on_liquidity` / `MarketStateSnapshot.liquidity_map` / `EntityRef` 不足以表达必要的 tie-break / status，提交 blocker 升级到 Lead。

##### 不负责范围

- 不实现 detector / snapshot / setup evaluator / risk / order / execution / position / review。
- 不动 contract / contract_change_requests。
- 不接 external LLM / broker / live feed / vendor account。
- 不动 `docs/m1/work_orders.md` 已 closure batch。

##### 交付物

- `src/ict_trader/planning/` patch + `tests/unit/planning/` 新 case。
- 可能 `tests/acceptance/` 新 fail-closed scenario。
- `docs/m1/runbook.md` 更新 readiness command 与 pass count。
- PR `m1-inn-124-plan-provider-dol-resolution-hardening`，Reviewer `Main Session Claude`。

##### 验收标准

- 现有 readiness baseline 不退化。
- 新 multi-event tie-break / consumed-pool fallback / cross-family case 都有 deterministic 决策。
- 任何无法 trace 的 `Decimal` DOL 仍然 fail-closed at `[plan]`，错误信息更具体。
- 不引入 contract 变更。

##### 契约变更

不允许；contract 不足必须先提 CCR。

### 58.5 Evaluation Matrix

每个候选的 Lead 视角评估：

| 候选 | 价值（解锁什么） | 风险（可能踩什么坑） | 工时估算（人天） | 依赖 | 推荐顺序 |
| --- | --- | --- | --- | --- | --- |
| `INN-120`（CCR-0004 决议 + accepted shape） | 解锁多品种 detector 默认；为 Risk / Order sizing 提供 `point_value`；为 Structure 提供 contract-facing `tick_size`；为下游所有 multi-symbol issue 解锁；让 setup / risk / order 不再被 single-symbol slice 卡住 | 决议本身需要 User 业务裁决；若 accepted shape 过大易 scope 爆；若 deferred / rejected 必须给出"什么条件重启"；ADR 与 contracts 同步成本 | 1.5 ~ 2 | 自包含；User 裁决 | **1** |
| `INN-122`（NQ/ES/YM pseudo-live coverage） | 锁定 ES / YM 在 `pseudo_live` 下 setup→review 的 final boundary；regression matrix 加固；不依赖 CCR-0004 即可推进 | acceptance 覆盖 ES / YM 真实证据时可能暴露 contract 不足（需要提 blocker / CCR）；新增 fixture 时需小心 sanitized minimal 边界 | 1.5 ~ 2 | 不依赖 | 2 |
| `INN-123`（治理文档 Claude 同步 chore） | 移除 codex-era 引用；让所有 agent 在新会话里看到一致事实；为重启 Lead 分身提供完整 batch 21 closure 上下文 | 改动多文件，文档冲突可能；不影响代码 | 0.5 ~ 1 | 不依赖 | 3 |
| `INN-121`（recorded-live adapter contract） | 为 future capture / realtime adapter 进入 M1 准备好 contract-facing 接入边界；与 INN-120 一起把 multi-symbol + recorded-live 的契约都收口 | 边界不易刻画；可能 spawn `CCR-0005`；放到 INN-120 之前会被 multi-symbol contract 反复扯回来 | 1.5 | 建议在 INN-120 决议后做 | 4 |
| `INN-124`（plan provider DOL hardening） | 减少 `[plan]` / `[setup]` fail-closed 噪音；提高 setup→review 通过率；为多 entity types 准备好 | 易扩成 contract 变更（必须提 CCR）；需要新 fixture；与 INN-122 写域不冲突但内容相关 | 2 ~ 3 | 不依赖；与 CCR-0004 解耦，但 INN-120 落地后语义更清晰 | 5 |

总计建议工时 7 ~ 9 人天；可并行执行 `INN-120` / `INN-122` / `INN-123`（写域不冲突），第二轮再做 `INN-121` / `INN-124`。

### 58.6 Recommended Lead Direction

**Lead 推 `INN-120`（CCR-0004 决议 + InstrumentMetadata / SessionCalendar / GapClassification / RolloverBoundary 最小 contract 落地）作为第二十二批主推方向。**

理由（援引 SOUL 使命 / Patrick-locked 决策 / 当前 baseline 缺口）：

1. **SOUL 唯一判断准则**："做完这件事，量化系统的入场 / 出场 / 风控判定，是否变得更机械、更可复现、更接近实盘？" — CCR-0004 落地直接解锁 NQ / MNQ / ES / MES / YM / MYM / GC / MGC / SI / SIL / CL / MCL 多品种 detector 默认与 Risk / Order sizing 的 `point_value`，是从单品种 sanitized slice 走向 portfolio-level live trading 的最大门槛。其他候选都不能让 multi-symbol 走通。
2. **SOUL §⓪ 工程能力**："唯一出口链路 `tv_symbol → tv_ohlcv → 算法判定 → tv_place_order`" 要求 instrument metadata 把 symbol 解析成 `tick_size` / `point_value`，否则 `risk_engine` 无法计算 `position_size`、`order_engine` 无法生成 `OrderIntent.quantity`，无法进入真实 live order；当前 multi-symbol 路径只能 fail-closed。CCR-0004 落地是这条出口链路在 contract 层的最小必要前提。
3. **Patrick-locked Decision #21**（FVG 识别 = 纯几何 + session-break，不依赖形态 / displacement / killzone / HTF / 位置）：当前 Structure layer 在多品种默认下只能用 `observed OHLC price increments` 推断 `tick_size`，本质是把价位作为业务特征猜测，与 #21 "纯几何 + session-break" 锁定的 detector 行为相悖。CCR-0004 给 detector 提供 contract-facing `tick_size`，把识别完全解耦于 dataset 价位形态，符合 #21 的 detector 边界 spirit。
4. **当前 baseline 缺口**：`INN-116` 已盘点 MNQ / MES / MYM / GC / MGC / SI / SIL / CL / MCL raw M1 文件缺失；但即使数据补齐，Structure / Planning / Risk 仍被 CCR-0004 卡住。把 CCR-0004 继续 defer 等于让 multi-symbol 工作永远 push 不动；先决议这条契约是 batch 22 最有杠杆的一步。
5. **Decision #26 / #27 / ADR-005 / ADR-007 锁**：Pine→Python 翻译路径与 Taxonomy v2.1 都默认 detector 输出客观、与价位无关；CCR-0004 是把这条原则在 contract 层显式化的工程动作。

`INN-122`（NQ/ES/YM pseudo-live coverage）与 `INN-123`（governance chore）推荐与 `INN-120` 并行执行（写域 disjoint，且不依赖 CCR-0004 决议结果），让 batch 22 同时推动 multi-symbol 解锁、QA 覆盖加固、治理文档同步三条线。

### 58.7 Activation Sequence Notes

`Main Session Claude` review 后，建议激活顺序：

1. `INN-120`（CCR-0004 决议）— 优先；User 业务裁决前不能切 `in_progress`。
2. `INN-122`（QA pseudo-live coverage）— 与 `INN-120` 并行，写域 disjoint。
3. `INN-123`（governance chore）— 与 `INN-120` / `INN-122` 并行；纯文档。
4. `INN-121`（recorded-live adapter contract）— 在 `INN-120` 决议后启动，避免 `contracts.md` 同步冲突。
5. `INN-124`（plan provider DOL hardening）— 在 `INN-120` 决议后启动，避免 `InstrumentMetadata` 字段未定型时反复改 plan provider 输入边界。

`INN-119` 不创建任何执行 issue。每个候选的实际 issue ID、branch、write scope、forbidden scope 与 activation guard 由 `Main Session Claude` 在 User 裁决后单独建立。

### 58.8 Forbidden / No-Go

- `INN-119` 自身不动 detector / setup / risk / order / execution / position / review 业务代码；不动 `docs/m1/contracts.md` / `docs/m1/contract_change_requests.md`；不动 `instructions/SOUL.md` / `Project_Memory_and_Strategy.md` / `knowledge/conflicts.md` / 任何 ADR；不动 Multica agent / runtime / autopilot 配置。
- `INN-119` 不创建执行 issue（`INN-120` / `INN-121` / `INN-122` / `INN-123` / `INN-124` 仅为提案预留 identifier，由 `Main Session Claude` 在 User 裁决后单独创建）。
- 不接 broker / live feed / TradingView realtime / MCP realtime / Databento / external API / token / secret / 真实订单。
- 不在 `INN-119` 内部接受或拒绝 `CCR-0004`（决议留给 `INN-120`）。
- 不把 batch 21 之前的历史叙事覆盖或重写；只在 batch 22 candidate section 内追加。

### 58.9 Closure Evidence

PR `m1-inn-119-twenty-second-batch-planning` 待 `Main Session Claude` review；`Activity Actor: ict-architecture-lead`、`Approved By: User`。本 issue 不引入新 readiness 命令；建议 `Main Session Claude` review 时沿用 `docs/m1/runbook.md` §2 readiness baseline 复跑确认 `123 passed` 不退化。
