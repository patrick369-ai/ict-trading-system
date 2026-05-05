# M2 Architecture Questions — 2026-05-05

- Activity Actor: `Main Session Claude`
- Approved By: User
- Source: User 提出 8 个 M2 架构 / 运行问题，要求形成优先级 + 文档 + 立即转 issue
- Investigation baseline: `676dc6d Define post-fill bar-step SL/TP monitor spec for M2 paper path (#60)`
- Current task time: 2026-05-05 23:55 CST / 2026-05-05T23:55:00+08:00

## 0. 范围说明

本文档不替代 contracts.md / acceptance_scenarios.md / runbook.md；它把 User 一次性抛出的 8 个架构问题：（a）按当前 codex-推进状态做现状回答，（b）按"对 Unicorn + OTE paper-trading 真跑通"反推优先级，（c）标出立即转 issue 的项，标出需要 User 拍板再做的项，标出 deferred 的项。

每个 P0 项都会在本 PR merge 后立即由 Main Session Claude dispatch [M2][LEAD] spec issue（doc-first）。

## 1. 优先级总表

| Q# | 主题 | 当前状态 | 优先级 | 动作 |
|---|---|---|---|---|
| 1 | DeepSeek v4 pro 接入（替换 Anthropic 作 primary） | 现有 Anthropic 主 + 备 + Gemini 链；DeepSeek 未在 chain；Patrick API key ready | **P0** | 立即转 issue (LEAD spec → FLOW impl) |
| 5 | HTF / LTF 多频率调度 | `config/schedule.yaml` 已设计完整 cron 表；`src/ict_trader/scheduler/` **空骨架** | **P0** | 立即转 issue |
| 7 | CLI / API 运行模式 | `src/ict_trader/main.py` 是 placeholder；无 console_scripts；无 click/typer/fastapi 依赖 | **P0** | 立即转 issue (CLI Typer-based) |
| 2 | Real-time data 是否用 historical 模拟 | `local_historical_bar_stream` + `pseudo_live` runner 已能跑历史 slice；缺"按原始时序节奏 replay" | P1 | post-fill batch 完成后转 issue (recorded-live capture adapter) |
| 8 | Business + system logging / metrics | `structlog` import 在 10 文件，实际 log 调用仅 3 处；无 prometheus / metric / trace | P1 | post-fill batch + P0 完成后转 issue |
| 4 | DB / Redis 用途 + 是否必要 | config 配了 redis URL + sqlite path；src 内**无任何实施**；pyproject 有依赖但未用 | P2 | discussion — User 拍板 MVP 是否需要持久化 |
| 6 | 外部数据源 QA（Databento 等） | closed-bar contract §2.7 已 fail-closed 部分；ingestion-time validation 层未做 | P2 | 接外部源前再设计 |
| 3 | 生产部署 | User 已说当前环境运行；新 session 讨论 | P3 | deferred |

---

## 2. 逐题详答

### Q1 (P0) — DeepSeek v4 pro 接入

**Current**：`src/ict_trader/adapters/llm/client.py`：

- Primary: Anthropic（`ANTHROPIC_API_KEY`）
- Fallback chain: `[anthropic_backup (ANTHROPIC_BACKUP_API_KEY), gemini (GEMINI_API_KEY)]`
- Routing per tier (`config/llm.yaml`)：weekly_bias=opus / daily_bias=sonnet / session_bias=sonnet / orderflow=haiku / post_trade_review=sonnet / weekly_review=opus
- Caching: enabled, 240s keep-alive
- max_retries=3 / timeout=30s

**Gap**：DeepSeek 未在 fallback_chain；routing 也没 deepseek tier。

**Recommended approach**：

- DeepSeek 提供 OpenAI-compatible API endpoint `https://api.deepseek.com/v1`。新增 `_call_deepseek(prompt, model)` 用 `openai` SDK（或 `httpx` 直接 POST）实现 transport
- `LLMProviderConfig.primary` 改为 `"deepseek"`；原 `anthropic` / `anthropic_backup` 推到 fallback chain
- `routing` 升级支持 deepseek 模型 ID（`deepseek-chat` / `deepseek-reasoner` / `deepseek-v4-pro`）
- `.env` 新增 `DEEPSEEK_API_KEY`
- Caching / retry 逻辑沿用现状（DeepSeek 不支持 Anthropic 的 `cache_control` ephemeral marker，需要单独 cache layer 或先放弃 caching）

**Issue draft**：
- Title：`[M2][LLM] DeepSeek v4 pro 作为 primary LLM provider 接入`
- Owner: ict-architecture-lead spec → ict-trading-flow impl
- 范围：扩 client.py + 新 deepseek transport + config/llm.yaml provider/routing 更新 + DailyBiasEngine 真实接入测试（用真 key 跑一次 daily bias，断言响应解析正确）
- 不范围：不接 broker / 不动 detector / 不引入 Anthropic-deprecation
- 验收：daily_bias engine 能用 DeepSeek 真出 bias output；fallback 到 Anthropic / Gemini 仍工作；mypy / ruff / 既有 unit 全 pass

### Q2 (P1) — Historical 模拟 vs Real-time

**Current**：

- `src/ict_trader/data_pipeline/source/local_historical_bar_stream.py` 已存在（INN-58 / INN-31 deliverable）
- `M1BarDrivenRunner.run_pseudo_live()` 已能 batch / async 喂 closed bars
- 现有 fixtures：NQ 06-26 sanitized slices + ES / YM smoke slices

**Gap**：

- 没有"按原始 timestamp 间隔 replay"的 replayer（time-acceleration 模式）。当前是 batch 全喂 / iter 一次性遍历
- 没有 recorded-live capture 这一层（即从外部源 capture 真实连续 bar 流到本地 versioned file）

**Recommended approach**：

- **短期（MVP-Paper 启动用）**：现有 pseudo_live runner + 历史 slice 已够做"backtest + acceptance"。**不需要**额外 replayer。**这一项 P1 不阻塞 paper 启动**
- **中期**：写 recorded-live capture adapter（M2 charter Candidate F）。从 broker/vendor 历史 API 一次性 capture 一周/一月 normalized closed bars，存 `tests/fixtures/recorded_live/`，replay 时按原 timestamp 间隔 sleep
- **长期**：接真实 live feed（broker 自带数据 / Databento / IB DTC）

**Issue draft**（post post-fill monitor batch 后做）：
- Title：`[M2][DATA] Recorded-live capture adapter for paper-trading rehearsal`
- 不立即转，先排队

### Q3 (P3 deferred) — 生产部署

User 已确认：当前环境运行，生产部署后续新 session 讨论。

**No action now**。本文档登记后续讨论时机：MVP-Paper 跑稳 ≥ 2 周后。

### Q4 (P2 discussion) — DB / Redis 用途与是否必要

**Current**：

- `config/system.yaml` 配了 redis (`url: !env REDIS_URL`, `key_prefix: "ict_trader:"`) + sqlite (`type: sqlite`, `path: !env SQLITE_PATH`)
- `pyproject.toml` 有 `redis>=5.0` + `types-redis>=4.6` 依赖
- **`src/ict_trader/` 内没有任何实际 redis / sqlite / storage 代码**

**推测设计意图**（codex-pre 时代留下，未实施）：
- Redis: cache LLM responses（与 `config/llm.yaml caching.enabled: true` 呼应）；可能 cross-process pub-sub for scheduler/notification 解耦
- SQLite: 持久化 trade history / daily PnL / PositionState 跨进程重启

**Question for User**：

1. MVP 阶段（单进程 paper 跑）**in-memory 是否够**？
2. 持久化需求是不是只是"重启不丢历史 trade record"？如果是，**jsonl audit log 起步是否更轻**（无运维负担）？
3. Redis 真有必要 vs Python `dict` cache？Daily Bias 一天最多调 1 次 LLM，cache 层意义有限
4. 我倾向：**MVP 阶段 in-memory + jsonl audit log；DB / Redis 等到多进程 / 跨重启需求确实出现再加**

**这一项需要 User 拍板再决定走向**。建议在 dispatch P0 issue 同时回这个问题。

### Q5 (P0) — HTF / LTF 多频率调度

**Current**：

`config/schedule.yaml` 已设计完整 cron 表（基于 `system.yaml` timezone `America/New_York`）：

| Job | Cron | 说明 |
|---|---|---|
| daily_bias | `0 0 * * *` | 每日 00:00 ET |
| session_bias | `0 2 * * *`, `0 7 * * *`, `0 13 * * *` | London / NY AM / NY PM 前 |
| orderflow | `*/15 * * * *` | 每 15 分钟 |
| ny_flatten | `55 15 * * 1-5` | 工作日 NY 15:55 |
| daily_review | `0 16 * * *` | NY 16:00 |
| weekly_review | `0 17 * * 5` | 周五 17:00 |
| health_check | `* * * * *` | 每分钟 |
| cost_report | `0 0 1 * *` | 每月 1 号 00:00 |

**`src/ict_trader/scheduler/` 是空骨架**（只有 `__init__.py`）。`tv_mcp.py` 有自己的 polling interval（1m=15s, HTF=60s）但与 cron 解耦。

**Reality**：当前 `pseudo_live` runner 是**1m bar 全链路重跑** —— 没区分 HTF / LTF / cron 频率。所有 detector / engine 在每根 1m bar 都跑一遍。

**Gap**：paper trading 必须有 scheduler 把不同频率的 engine 分开调度。

**Recommended approach**：

- 实施 scheduler engine 消费 `config/schedule.yaml`
- 技术栈：`asyncio` + `croniter`（pyproject 加依赖）
- 注册的 jobs：DailyBiasEngine / SessionBiasEngine（待 Phase 7 v1）/ OrderflowEngine（Phase 8） / DailyReviewEngine / WeeklyReviewEngine / HealthCheck / NYFlatten
- 1m bar pipeline 仍由 bar-driven runner 跑（不进 cron），由 scheduler 提供"new bar event" channel
- HealthCheck = 每分钟 emit log + check 各 engine 心跳

**Issue draft**：
- Title：`[M2][SCHEDULER] Cron-based scheduler 落地 (consume schedule.yaml)`
- Owner: ict-architecture-lead spec → ict-trading-flow impl
- 范围：`src/ict_trader/scheduler/` 实施；DailyBiasEngine 接 daily_bias job；HealthCheck 接 health_check；NYFlatten 接 ny_flatten；其他 cron 留 placeholder（对应 engine 还没启动）
- 不范围：不接 LLM 真实 call（留 INN-DeepSeek）；不接 broker；不动 1m bar pipeline 主路径
- 验收：`ict-trader scheduler-run` 能按 cron 触发 daily_bias / health_check 等 job；test 用 fake clock 验证 cron 触发顺序

### Q6 (P2 discussion) — 外部数据源 QA（Databento 等）

**Current**：

- `docs/m1/contracts.md` §2.7 Closed Candle Stream 已 fail-closed 部分（non-monotonic timestamps / overlap / gap-without-policy）
- `recorded_external_market_data` boundary 已设计（INN-36 / INN-46）

**Gap when 接 Databento / IB / Tradovate live data**：

- Schema validation（vendor 字段 → 我们 contract 的映射 / 强校验）
- OHLC sanity（open/close ∈ [low, high]，high ≥ low，volume ≥ 0）
- Timestamp continuity + session boundary（无意外 gap，session 切换有 OpeningGap policy）
- tick_size alignment（price 是 instrument tick_size 的整数倍）
- Missing-bar detection（对比 expected bar count）
- Vendor metadata sanitization（PII / token / 内部 ID 不进 contract）

**Recommended approach**：接外部源前讨论 + 设计 ingestion-time validation 层。当前不接外部源，**这一项 P2 deferred 到接 Databento/Tradovate live data 时**。

**No immediate issue**。

### Q7 (P0) — CLI / API 运行模式

**Current**：

- `src/ict_trader/main.py`：
  ```python
  def main() -> None:
      print("ICT Trader — Phase 0 skeleton. Not implemented.")
  ```
- pyproject.toml 没注册 `console_scripts`
- 没 click / typer / fastapi 依赖（pyproject 检查）
- `scripts/` 下都是 ad-hoc 诊断脚本（`notify_feishu.py`, `diag_*.py`, `visualize_*.py` 等），不是系统启动入口

**Reality**：**系统现在没有"启动"方式** —— 只能 pytest 跑测试。无法 paper 真跑。

**Recommended approach**：

- **CLI 优先**（Typer-based，1 trader / 1 process 够用）
- API 后置（监控用，未来加 FastAPI `/metrics` `/positions` `/health`）
- 入口示意：
  ```
  ict-trader paper-run --instrument MNQ --account 50000 --start 2026-05-06 --until 2026-05-07
  ict-trader replay --fixture nq_06_26_unicorn  # 跑历史 slice
  ict-trader status                              # 查 PositionState / 当日 PnL
  ict-trader scheduler-run                       # 启 scheduler daemon (Q5 配套)
  ict-trader bias                                # 手动触发 daily_bias 一次
  ```
- pyproject 注册 `console_scripts`：`ict-trader = ict_trader.cli:app`

**Issue draft**：
- Title：`[M2][CLI] Typer-based entry point 设计 + 实施`
- Owner: ict-architecture-lead spec → ict-trading-flow impl
- 范围：`src/ict_trader/cli.py` 新文件；`pyproject.toml` console_scripts；新 typer 依赖；`paper-run` / `replay` / `status` / `scheduler-run` / `bias` 五个 subcommand 骨架
- 不范围：每个 subcommand 内部业务逻辑只接现有 engine（不重写）；不接 broker / live；不实施 API
- 验收：`pip install -e .` 后 `ict-trader --help` 能跑；每个 subcommand 至少能跑 dry-run；test 用 typer.testing.CliRunner 覆盖各 subcommand

### Q8 (P1) — Business + System logging / metrics

**Current**：

- `structlog` 在 10 文件 import 但实际 log 调用仅 3 处（`grep log\.info\|log\.error` count = 3）
- 没 prometheus / metric / trace 依赖

**Business 日志**（应有，缺）：

- `SetupDecision`: confirmed / rejected + reason / direction / entry_zone
- `TradeCandidate`: created with entry / SL / TP / RR
- `RiskDecision`: approved / rejected + position_size / max_loss_amount / point_value
- `OrderIntent`: ready / submitted / rejected
- `ExecutionReport`: entry filled / exit (sl / tp / eod) + filled_quantity / avg_fill_price
- `PositionState`: open / partial / closed + realized_pnl
- Daily PnL summary

**Business 指标**（应有，缺）：

- 每日：setup confirm count / candidate count / approved count / fill count / win count / total PnL / daily DD
- 持续：max DD / win rate / avg RR / Sharpe(粗略)

**System 日志**（应有，缺）：

- runner heartbeat（每根 bar process 完成）
- LLM call: provider / model / prompt_tokens / completion_tokens / cost / latency
- exec_engine call latency
- error rate by stage（detector / snapshot / plan / setup / risk / order / execution / position / review）

**System 指标**（应有，缺）：

- bar processing latency (ms)
- LLM cost / day（按 provider）
- LLM token usage / day
- memory / cpu (process-level)

**Recommended approach**：

- 一次性把 structlog 完整 wired up（`structlog.configure`，stdlib JSON formatter）
- 每个主链路 stage 加结构化 log，含 contextvars `trade_id` / `position_id` / `bar_ts` / `setup_model`
- Metrics 用 `prometheus_client`（local pull on `/metrics` endpoint，配 P0 Q7 CLI 加 health server）
- 业务指标 emit 到同一 logger，用 separate level / category（`logger.bind(category="business")`）

**Issue draft**（post post-fill batch + P0 后做）：
- Title：`[M2][OBSERVABILITY] Business + system structured logging + Prometheus metrics`
- 不立即转，先排队

---

## 3. 立即转 Issue 计划（P0）

| Order | Issue | Owner (spec) | Owner (impl) | 依赖 |
|---|---|---|---|---|
| 1 | `[M2][LEAD] DeepSeek v4 pro 接入 spec` | ict-architecture-lead | ict-trading-flow | User 提供 `DEEPSEEK_API_KEY` |
| 2 | `[M2][LEAD] Cron-based scheduler spec` | ict-architecture-lead | ict-trading-flow | 无 |
| 3 | `[M2][LEAD] Typer CLI entry-point spec` | ict-architecture-lead | ict-trading-flow | 无 |

每个 P0 走 codex 时代标准模式：**LEAD spec → Main Session review → FLOW impl → QA acceptance → merge**。

并行情况：spec drafting 阶段 Lead 一次只跑一个 task（`max_concurrent_tasks=1`），所以 3 个 spec issue 串行起；impl 阶段如果 ict-trading-flow 已空（INN-122 已 done），可以串行 impl。

## 4. P2 / P3 — 等 User 决议

- **Q4 (DB/Redis)**: User 请回答：MVP 阶段 in-memory + jsonl audit log 是否可接受？还是从一开始就 SQLite 持久化？
- **Q3 (生产部署)**: defer 到新 session
- **Q6 (外部数据源 QA)**: defer 到接 Databento/Tradovate live data 时

## 5. 与 post-fill monitor batch 的关系

INN-121 (spec, merged `676dc6d`) → INN-122 (FLOW impl, in-flight) → INN-EXEC-B (QA, post INN-122) 这个 batch 与本文档列的 P0 三项**写域 disjoint**：

- post-fill batch 写 `src/ict_trader/execution_engine/`, `trade_manager/`, `replay/`
- DeepSeek 写 `src/ict_trader/adapters/llm/`, `config/llm.yaml`
- Scheduler 写 `src/ict_trader/scheduler/`, `pyproject.toml`(+croniter)
- CLI 写 `src/ict_trader/cli.py`(new), `src/ict_trader/main.py`, `pyproject.toml`(+typer)

理论上可并行，但 `ict-trading-flow` agent `max_concurrent_tasks=1`，实际是**串行执行**。Main Session Claude 责任：dispatch 顺序合理，dependency-aware。

## 6. 后续节奏

1. 本文档 merge
2. INN-122 (post-fill flow impl) 完成 → review → merge
3. INN-EXEC-B (post-fill QA) → 完成 → merge → **post-fill batch closed**
4. 本文档 P0 三项依次 LEAD spec → Main Session review → FLOW impl → QA acceptance → merge
5. 同期 User 答 Q4 (DB/Redis) → 决议后并入 P0 / P1
6. P1 两项（Q2 Recorded-live, Q8 Observability）按依赖入队
7. P2 (Q6) / P3 (Q3) 等触发条件
