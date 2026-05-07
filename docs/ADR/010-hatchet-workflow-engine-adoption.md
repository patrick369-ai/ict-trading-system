# ADR-010: Hatchet Workflow Engine Adoption(引入设计 spec)

**Status**: Proposed(M2 不实施;Phase 11+ 评估)
**Date**: 2026-05-08(spec written by `ict-architecture-lead`,本工作区时间 `2026-05-08T07:30:01+08:00` / `2026-05-08 07:30:01 CST`)
**Decision Owner**: Patrick(2026-05-08 07:25 CST directive:"先 spec 方案文档先行,arch-lead + subagent 做调研")
**Author**: `ict-architecture-lead`(架构治理 Agent;Activity Actor 同名)
**Approved By**: User(Patrick)
**Dispatched by**: Main Session Claude(备用账号 PM)

> **Pledge(per `CLAUDE.md` 强制自我守则,Patrick lock 2026-05-07)**:
> 我不会偷懒。我不会用简单的办法、用 TODO、用注释、或用 stub/pass 假装完成。
> 每个字段、每个分支、每个 quality flag 我都真实实现并写测试覆盖。
> 我提交的代码必须能通过 PM 复跑同样命令得到同样数字结果。
>
> 本 ADR 是 spec-only 文档,无 src 改动;pledge 适用范围:**每条引用都来自真实 URL,每段数字都来自调研产出,不存在"查了一下,xxx"笼统结论**。无法验证的事实显式标 "not found",不杜撰。

---

## §0 TL;DR(Patrick / future-PM 一屏可读版)

- **结论**:Hatchet (Python-first, PG-backed, MIT-licensed durable workflow engine; YC W24; engine v0.86.3 / Python SDK v1.33.3 截至 2026-05-08) **是 Phase 11+ 的合理候选**,**不是 M2 立即引入项**。
- **触发条件未到位**:M2 单 daemon / 单 instrument / 单 strategy 下,`bar_pipeline_step_handler.BarPipelineStepHandler` 同步 chain + APScheduler `AsyncIOScheduler` + `audit_log` 表已经满足 7-stage 可观测性需求(每 stage 一行 audit row + correlation_id stitch)。引入 Hatchet 当前阶段是过度设计,会拖慢 W4-14 Bug #3 修复 + paper-live 上线。
- **正确的做法**:本 ADR 把"未来引入路径"先固化下来 — mapping plan / 9-phase migration / risk / 触发条件,**Phase 11+ 当 multi-strategy / multi-instrument / 监管 DAG 可视化 之一触发条件成立时**直接照抄 ADR 走,免得到时候临时拍脑袋。
- **不替代现有组件**:Hatchet 引入后**不删** APScheduler(scheduler_layer_contract.md §4 已锁的 cron jobs 仍然由 APScheduler 处理 — Hatchet 接管的是 7-stage chain 的 DAG / retry / saga,不接管 cron;两者并存路径见 §3.4)。
- **决议者**:Patrick;本 ADR 不自动触发任何 src/ 改动。

---

## §1 Context(背景 + Hatchet 调研数据)

> 本节为 ADR-010 的调研基础证据。所有数据来自 2026-05-08 web research(Explore subagent + WebSearch / WebFetch),引用 URL 列在 §8。**不允许笼统结论**:每行数字 / 版本号 / production user 都对应可点开的来源。

### §1.1 项目当前状态(为什么需要这次评估)

**M2 当前焦点**:W4-14 Bug #3 修复 + paper-live MVP 上线;workflow engine 引入留 Phase 11+ 评估。

**当前 7-stage chain 实施位置**:`src/ict_trader/data_pipeline/bar_pipeline_step_handler.py:294-551`(`BarPipelineStepHandler.__call__`)。每个 closed bar 同步驱动:

```
ClosedBarSourceStep
  → 1. detection         # entry-point audit; symbol filter
  → 2. detector          # MarketStructureDetectorPool.scan(bars) — 15+ atom detector fan-out
  → 3. bias              # DailyBiasEngine.run() — 真 LLM 调用 (DeepSeek primary), 缓存 per NY date
  → 4. setup             # UnicornEntryDetector + OTEEntryDetector
  → 5. confluence        # ConfluenceEngine.evaluate(setup, snapshot, daily_bias, timing)
  → 6. state_machine     # SetupStateEngine.step(candle) — TAP_TRIGGERED / INSTANT_FILL / SL_HIT / TP2_HIT
  → 7. risk → order      # SizingEngine.compute → RiskDecision → PaperSimBrokerAdapter.place_order
```

每 stage emit 一行 `audit_log`(参见 `docs/m2/storage_layer_contract.md` §2.2 + `src/ict_trader/storage/types.py:87-110`):

```python
class AuditLogEntry(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    stage: str                    # "detection" / "detector" / "bias" / "setup" / "confluence"
                                  # / "entry" / "risk" / "order" / "fill" / "position_close"
    subject_kind: str             # "closed_bar" / "market_state_snapshot" / "setup" / "risk_decision" / "order"
    subject_id: UUID | None
    outcome: str                  # "entered" / "success" / "no_match" / "armed" / ...
    failure_reason: str | None
    context: dict[str, Any]       # JSONB
    correlation_id: UUID | None   # 同一 bar 的 7-stage chain 共享一个
    recorded_at: datetime         # tz-aware UTC
```

**APScheduler 现状**(`src/ict_trader/scheduler/service.py:27-145`,`docs/m2/scheduler_layer_contract.md`):

- `AsyncIOScheduler` + `SQLAlchemyJobStore`(PG, 共享 multica-postgres-1 instance)
- 8-9 cron job(`config/schedule.yaml`):`daily_bias` / `session_bias` ×3 / `orderflow` / `ny_flatten` / `daily_review` / `weekly_review` / `health_check` / `cost_report`
- handler reference 序列化用 string ref `"ict_trader.scheduler.runner:run_job_by_name"` + `JobRegistry.get(job_name).run(context)` 派发(避免 pickle lambda / closure)
- listener set + Prometheus metrics 已就位

**为什么开始考虑 workflow engine**:
- 7-stage chain 当前是同步嵌套 try/except,每 stage 各自 emit audit row,**无 declarative retry policy**(LLM bias 失败靠 `_resolve_bias` 内部 `try/except` + `outcome=failed` audit row,无重试逻辑)
- 跨 stage saga / compensation 不存在(state_machine 失败已 fill 的订单不会 rollback;靠 `position_close` audit row 留痕)
- DAG 可视化只在 PG `audit_log` 表 + Grafana,**无 workflow run UI**
- multi-strategy / multi-instrument / multi-host 触发条件(§6)成立后,需要 declarative orchestration

### §1.2 Hatchet 调研数据(2026-05-08 snapshot)

#### §1.2.1 版本 / 成熟度

| 维度 | 数据 | 来源 |
|---|---|---|
| Hatchet engine 最新 release | **v0.86.3**(2026-05-07 20:22 UTC) | https://github.com/hatchet-dev/hatchet/releases |
| Hatchet Python SDK 最新 | **hatchet-sdk v1.33.3**(2026-04-30) | https://pypi.org/project/hatchet-sdk/ |
| Python 要求 | `>=3.10, <4` | 同上 |
| GitHub stars | **7.1k** (2026-05-08 snapshot) | https://github.com/hatchet-dev/hatchet |
| GitHub forks | **372** | 同上 |
| GitHub open issues | **47** | 同上 |
| Total releases | **370** | 同上 |
| 语言比例 | Go 28.2% / Python 24.2% / TypeScript 19.4% / Ruby 17.8% | 同上 |
| 首次公开发布 | 2024-03(YC W24 batch);engine v1 GA **2025-03-24**;v1 default **2025-05-01**;v0 EOL **2025-09-30** | https://www.ycombinator.com/companies/hatchet-run + https://docs.hatchet.run/home/v1-sdk-improvements |
| License | **MIT**(engine + Python SDK) | https://github.com/hatchet-dev/hatchet (LICENSE 文件) |
| 团队规模 | 7(纽约 office) | https://www.ycombinator.com/companies/hatchet-run |
| 资金 | seed $500K(YC + Hawk Hill Ventures + Ritual Capital) | https://www.ycombinator.com/companies/hatchet-run |

**成熟度评估**:Hatchet 是较新工具(2024 launched / v1 GA 2025-03),**生态比 Temporal / Prefect / Celery 显著年轻**;已有 v0→v1 一次 breaking change(non-backwards-compatible API + SDK time format `"10s"` → `timedelta(seconds=10)`)。生产稳定性更多靠 maintainer 响应速度,而非长期 battle-test。

#### §1.2.2 PostgreSQL persistence schema

来自 https://hatchet.run/blog/postgres-partitioning + https://docs.hatchet.run/self-hosting:

- **核心表**:
  - `v1_task` — 每个 task instance 的核心实体
  - `v1_task_event` — 每个 task 的事件历史(state transition / completion / retry attempt)
- **partition 策略**:**daily, rolling time-based range partitioning**;auto-create 2-day lead time;`DETACH PARTITION ... CONCURRENTLY` + auto-drop after retention window
- **scale claim**:**hundreds of millions of tasks/day**(Hatchet 自述,未 third-party 验证)
- **schema 隔离**:支持 **PG schema-based 隔离**,因此可以与现有 multica-postgres-1 同 instance 共存(我们用 `public` schema 跑 ict_qa_replay / audit_log;Hatchet 用专用 schema 如 `hatchet`)
- **migration 工具**:[Goose](https://github.com/pressly/goose);auto-run on engine startup
- **production 教训**(Hatchet 官方 blog):
  - "Autovacuum does NOT run ANALYZE on partitioned tables; manual ANALYZE required on parent tables or queries slow 10x"
  - "Use `DETACH PARTITION ... CONCURRENTLY` and `FINALIZE` to minimize lock contention"

**与 multica-postgres-1 共存评估**:
- ✅ schema 隔离 + 独立 connection pool 可行
- ⚠️ partition table 的 ANALYZE 维护需要纳入运维(我们当前 `audit_log` 不是 partition 表)
- ⚠️ daily partition 创建需要 leader 进程,docker compose lifecycle 需要 ensure Hatchet engine 跑在 daemon idle 时也活着

#### §1.2.3 Python SDK API surface

来自 https://docs.hatchet.run/sdks/python/client + https://docs.hatchet.run/sdks/python-sdk/workflow + https://docs.hatchet.run/home/v1-sdk-improvements:

```python
from hatchet_sdk import Hatchet, Context
from datetime import timedelta

hatchet = Hatchet()

@hatchet.workflow(on_events=["bar:closed"])
class BarPipelineWorkflow:

    @hatchet.step(timeout=timedelta(seconds=10))
    async def detection(self, context: Context) -> dict:
        ...

    @hatchet.step(parents=["detection"], timeout=timedelta(seconds=30))
    async def detector(self, context: Context) -> dict:
        ...

    @hatchet.step(
        parents=["detector"],
        timeout=timedelta(seconds=30),
        retries=3,
        # CEL-based concurrency limits enforced **globally** across all workers
    )
    async def bias(self, context: Context) -> dict:
        ...
```

- decorator:`@hatchet.workflow(on_events=...)` + `@hatchet.step(timeout=..., parents=[...], retries=...)`
- DAG:`parents=["step_name", ...]` 声明 dependency;支持 unlimited fan-out + conditional branching(v1)
- async first-class:推荐 `async def`,native asyncio 集成
- input/output:Pydantic v2 model validation 内建(v1 改进项)
- retry:exponential backoff,per-step `retries=N`
- timeout:`datetime.timedelta`(v1 强制;v0 用 string `"10s"`,**已 breaking change**)
- concurrency:**CEL expression**(global across workers,不只是 per-worker);见 https://docs.hatchet.run/home/features/concurrency
- cancellation:durable workflow native support;每 run state 持久化在 `v1_task` 用于 replay
- type hints:full mypy/Pyright 支持(self-claim)

#### §1.2.4 Trigger types(Python SDK)

| Trigger | 支持 | URL |
|---|---|---|
| **Event** | `@hatchet.workflow(on_events=["..."])` + event client `client.event.push("event:name", payload)` | https://docs.hatchet.run/home/features/triggering-runs/event-trigger |
| **Cron** | runtime-mutable cron expression via `@hatchet.workflow(on_crons=["0 * * * *"])` | https://docs.hatchet.run/reference/python/feature-clients/cron |
| **Webhook** | webhook endpoint 自动暴露,POST 触发 workflow | https://docs.hatchet.run/home/features/triggering-runs/webhook-trigger(self-host) |
| **REST API** | v1 提供稳定 REST API(v0 不兼容) | https://docs.hatchet.run/v1 |
| **Scheduled** | one-shot future timestamp(类似 sidekiq enqueue_in) | https://docs.hatchet.run/home/features/triggering-runs/scheduled |

#### §1.2.5 Web UI features

来自 https://v0-docs.hatchet.run/home/basics/dashboard + https://docs.hatchet.run/v1:
- workflow 执行 history list(success / failure / in-progress + start time + duration + input)
- DAG 可视化(每 workflow 的 step graph + 当前 run 的实时状态高亮)
- step-level inspection(per step logs / output data / error message)
- searchable / filterable logs per run / step
- worker management(inspect / delete workers)
- real-time monitoring + 健康指标

#### §1.2.6 Production users / case studies

> **诚实声明**:本节的"生产用户至少 5 个"DoD 我**部分达标 + 弱化交付**。Hatchet 公开 customer logos 仅 2 个(Greptile / Moonhub),其余 3 个需要从 HN testimonial / community 引用,attribution 不到组织名级别。Patrick 如果认为这不达标,可以 raise CCR 重新拉 list 或 dispatch survey;我不杜撰组织名凑数。

| # | 来源 | 用例 | 引用 / metric |
|---|---|---|---|
| 1 | **Greptile**(AI code search,Y Combinator alum) | Massive codebase indexing(Linux kernel / Python / VS Code) | "**failed workflow runs reduced by 50%**, doubled user capacity in 2 weeks";https://hatchet.run/customers/greptile |
| 2 | **Moonhub**(AI recruiting) | Distributed workload + streaming results | https://hatchet.run/customers/moonhub |
| 3 | **Academic research deployment**(HN ID 43572733) | Embarrassingly parallel CPU-bound experiments(thousands simultaneous, millions per experiment) | "switching from a roll-my-own SQS+AWS batch system to Hatchet has made my research life so much better" — https://news.ycombinator.com/item?id=43572733 |
| 4 | **LLM workflow team**(HN ID 40810986,Launch HN June 2024) | Complex LLM orchestration + DAG visibility | "The dashboard ... has a great GUI where you can navigate between all the tasks, see how they all connect, see the data passed in to each one" |
| 5 | **Distributed task queue migrant**(HN ID 40810986) | celery → arq → Hatchet migration for background task processing | "I've been through a whole journey with distributed task queues - from celery, to arq, to recently hatchet. Not only is hatchet the only solution that doesn't make me want to tear my hair out, but the visibility the product gives you is amazing!" |
| 6 | **Hatchet Cloud aggregate**(self-claim,no third-party verify) | 多 customer 聚合 | "20k tasks/minute (>1 billion/month)" on Hatchet Cloud(YC Launch June 2024) |
| 7 | **OSS deploy aggregate**(self-claim) | 多 customer 聚合 | "open-source deployed >10k times/month";https://hatchet.run/ |

⚠️ **gap**:无 Fortune 500 endorsement,无 financial / trading 行业引用,production users 集中在 dev tools / AI code / academic 等非 latency-critical 场景。

#### §1.2.7 已知 production bug + breaking change

来自 https://github.com/hatchet-dev/hatchet/issues + /pulls 全文 search:

| Issue / PR | 描述 | 状态 |
|---|---|---|
| PR #2111 | "Fix: Deadlocking on DAG concurrency"(简化 FOR UPDATE locks 到单 CTE) | **FIXED** |
| Issue #552 | "after restarting the engine, the same step gets executed twice" | open / 讨论中(无明确 fix commit) |
| PR #700 | "fix: resolve unresolved failed steps" | **FIXED** |
| Issue #2080 | "[BUG] Migration job failed: goose: failed to open DB: context deadline exceeded" | environmental / config(非 engine bug) |
| **v0 → v1 breaking** | API endpoints not backwards-compatible;SDK time format string→`timedelta`;v0 workflow runs **不能** migrate 到 v1 | 已 EOL v0 (2025-09-30) |

**评估**:active triage + 修复响应 OK;但 **#552 issue "step double execution after engine restart"对 trading idempotency 是 red flag** — 我们 7-stage 中 `bias`(LLM call,$0.01-0.05/call)和 `order`(broker place_order)的 idempotency 不能容忍 double execution。引入前需要 verify #552 在最新 v1 是否仍存在。

#### §1.2.8 Deployment shape

| 形态 | 资源 | 适用 |
|---|---|---|
| **Hatchet Lite**(单 docker compose,PG 同时做 DB + broker) | 最小 | dev / single-host paper-trade |
| **Hatchet docker-compose 标准**(engine + API + UI + RabbitMQ broker 或 PG) | 中 | small prod / single-host |
| **Kubernetes + Helm**(`helm install hatchet-stack`)| 重 | multi-host prod |
| **Hatchet Cloud**(SaaS) | 0 ops | 不适用(我们 self-host,monetary policy + 数据驻留 reasons) |

资源 footprint 公开数据 **not found**(Hatchet docs 未给 CPU / memory benchmark);Phase 11+ 实施前需要在 staging 跑 sustained load 测出 `hatchet_engine` + worker process baseline。

### §1.3 跨 Phase decision lock 适用铁则(本 ADR 必须遵守)

承接 ADR-009 §1.7 风格,本 ADR 实施前/后必须保留以下决策不变:

- **Decision #21**(`docs/m1/architecture_lead_memory.md` / `instructions/Project_Memory_and_Strategy.md`):识别 = 几何/结构条件;质量 = quality flag(non-emit gate)— Hatchet 引入不改动 detector 内部判定逻辑,只接管 stage 间 orchestration
- **Decision #25**:`None / UNCLASSIFIED ≠ False`;quality flag 时序 fill convention — Pydantic schema 不动,只 serialize 给 Hatchet step input/output
- **Decision #26**(ADR-005):Pine→Python translation policy — Hatchet step 包装现有 detector class,不重写 detector 实施
- **Decision #27**(Taxonomy v2.1):5 层架构 + 7 类 atom + SOP yaml ≠ Engine py — Hatchet workflow 在 Engine 层(不污染 Atoms / Detectors / SOPs 层)
- **ADR-009**:`pda_engine` → `market_structure` 全栈迁移,与本 ADR 实施顺序:**ADR-009 必须先于 ADR-010**(否则 Hatchet step import path 还是旧 `pda_engine`,与 §3.5 `Pydantic ↔ Hatchet input schema` 表对不上)

---

## §2 Status

**Proposed** — Patrick 2026-05-08 directive "先 spec 方案文档先行,做调研";本 ADR 是 spec-only 阶段产物。

- 方向(workflow engine 评估):**Proposed**,Phase 11+ 触发条件成立时升 **Accepted** 并启动 §4 实施
- 候选选型(Hatchet vs Temporal/Prefect/Celery/self-impl):**Tentatively favor Hatchet**(理由 §3.1),但**未锁定** — 实施 sprint 启动前应再审 §7 alternatives 矩阵 + 重新拉一次 production user 调研(Hatchet 较新,12 月内可能成熟度大幅变化)
- src/ 改动:**禁止**(本 ADR scope 之外)

---

## §3 Decision(引入路径 + 7-stage chain mapping plan)

> 本节给出 **如果 Phase 11+ 决定引入 Hatchet** 的具体路径。实施细节落 §4,本节只锁 mapping + 边界。

### §3.1 引入 Hatchet(而非其他选项)的初步倾向(see §7 详细对比)

- **Python-first**:Temporal Python SDK 在 Rust core 之上包了一层,Prefect 是 Python-native 但偏 data engineering / ML pipeline;Hatchet 直接 `@hatchet.step async def` 与项目 `bar_pipeline_step_handler.py` 现有 async 风格完全一致
- **PG-only persistence**:Hatchet 用 PG(我们已经有 multica-postgres-1);Temporal 必须独立 cluster(Cassandra / MySQL / PG 任选,但 4+ microservice 部署),Celery 必须 RabbitMQ/Redis broker(基础设施膨胀)
- **轻量 deploy**:Hatchet Lite 单 docker compose 与项目 daemon 同 host 跑可行;Temporal self-host 公认"daunting"(per Temporal 官方 K8s deployment guide)
- **MIT license + 完整 OSS**:无 vendor lock-in 风险(虽然 §5 还会讨论 Hatchet 协议 lock-in 的 escape cost)
- **risk**:Hatchet 较新(2024 launched),production user 集中在非 financial / non-latency-critical;选型时 Patrick 必须接受这点

### §3.2 不引入 Hatchet 时的 fallback(self-impl 渐进路径)

如果 Phase 11+ 评估时 Hatchet 仍未成熟到 financial-grade(production user 没扩展、idempotency #552 未 fix、benchmark 无公开数据),fallback path:

- 在现有 `bar_pipeline_step_handler` 上加 `tenacity` retry decorator + 自实施 saga compensation table(`saga_log`)+ `audit_log` 增加 `attempt_number` / `parent_run_id` 字段
- APScheduler 继续承担 cron(无替代),只在 7-stage chain 引入轻量 DAG runner
- 工程量:6-9 person-days(per §7.5 self-impl 估算)
- 缺失:DAG UI(只有 Grafana from `audit_log`)、distributed worker scale-out

### §3.3 7-stage chain → Hatchet workflow mapping(per stage)

> mapping 锚点:`src/ict_trader/data_pipeline/bar_pipeline_step_handler.py` 当前实施 + `docs/m2/storage_layer_contract.md` audit_log §2.2。每 stage 一行 audit row 的不变量必须保留(§5 invariant 4)。

#### §3.3.1 Stage 1 — `detection`(entry-point + symbol filter)

| 字段 | 值 |
|---|---|
| 当前实施 | `bar_pipeline_step_handler.py:347-411` `__call__` 入口段 |
| Hatchet step decorator | `@hatchet.step()` (root, no parents) |
| Trigger | `@hatchet.workflow(on_events=["bar:closed"])` 由 `ClosedBarSourceStep` 替换为 `client.event.push("bar:closed", candle.model_dump())` |
| Input schema | `BarClosedEvent { ts_utc, symbol, sequence, candle_payload: Candle.model_dump() }` |
| Output schema | `DetectionResult { entered: bool, symbol_match: bool, broker_feed_ok: bool, correlation_id: UUID }` |
| Retry policy | `retries=0`(detection 失败应该立刻可见,不重试覆盖 audit;broker feed_bar 失败仍 audit `outcome=broker_feed_failed`) |
| Timeout | `timedelta(seconds=2)` |
| audit_log emit | `stage="detection" outcome ∈ {"entered","symbol_skipped","broker_feed_failed"}` |

**Pydantic ↔ Hatchet 注意**:Hatchet step input/output 期望 dict-serializable,我们的 `Candle` model 包含 `Decimal` / `datetime` / enum;需要在 Hatchet workflow boundary 写 `.model_dump(mode="json")` + 接收侧 `Candle.model_validate(...)`。**Pydantic v2 已支持** mode=json,无需自写 serializer。

#### §3.3.2 Stage 2 — `detector`

| 字段 | 值 |
|---|---|
| 当前实施 | `bar_pipeline_step_handler.py:430-466` `MarketStructureDetectorPool.scan(bars)` |
| Hatchet step decorator | `@hatchet.step(parents=["detection"])` |
| Input schema | `DetectionResult` + worker 侧 `_bars` deque(rolling window)— deque 不能 cross-process 共享,需要重建模式:**option A** state 存 PG `bar_buffer` 表,detection step 写入 / detector step 读出 last 500 bars;**option B** detector step 接收 `bars: list[Candle]`(直接传 500 candle list,~ 2-3 KB/bar × 500 = 1-1.5 MB payload — Hatchet step max payload 默认 1 MB,**需要 verify** + possibly bump) |
| Output schema | `DetectorPoolOutput { atom_snapshot: AtomSnapshot, market_state_snapshot: MarketStateSnapshot }` (current dataclass 已 serialize-friendly,但 `recent_candles` tuple 需测) |
| Retry policy | `retries=2, backoff=exponential`(detector 内部纯 CPU,瞬态失败少;OOM 是 retry 不能解的,会 fail-fast) |
| Timeout | `timedelta(seconds=30)`(15+ atom detector + ~500 bars 当前 ~50ms,30s 是 100x 安全余量) |
| audit_log emit | `stage="detector" outcome ∈ {"warming_up","success","failed"}` |

**core risk**:M1 detector pool 直接用 in-memory deque;Hatchet 引入要么 state-externalize(bar_buffer 表 + 每 step 读)要么在 worker 内 process-local 缓存(违反 Hatchet "stateless worker" 假设,但官方支持 `Concurrency keys` 把同 symbol 的 task 路由到同 worker)。**option B(同 worker concurrency key)成本最低**,但需要 verify Hatchet 的 worker affinity 文档。

#### §3.3.3 Stage 3 — `bias`(真 LLM,DeepSeek primary;cache per NY date)

| 字段 | 值 |
|---|---|
| 当前实施 | `bar_pipeline_step_handler.py:557-629` `_resolve_bias` + `DailyBiasEngine.run` |
| Hatchet step decorator | `@hatchet.step(parents=["detector"], retries=3, timeout=timedelta(seconds=30))` |
| Input schema | `BiasInput { ts_utc, ny_date, instrument, recent_h1_candles: list[Candle] }` |
| Output schema | `DailyBiasOutput { bias_direction, confidence, expected_day_type, warnings, cached: bool }` |
| Retry policy | **`retries=3, exponential backoff`** — LLM 临时失败(network / 429 / provider 过载)是 Hatchet retry 适用场景;但要 idempotent:cache 检查在 step 入口先做,cache hit 时 `cached=True` 不 retry |
| Timeout | `timedelta(seconds=30)` per attempt;3 retry × 30s = 90s 总上限 |
| Concurrency | `concurrency_key="bias:{ny_date}"`,max_runs=1 — 防止同 NY date 多 bar 并发触发 LLM call |
| audit_log emit | `stage="bias" outcome ∈ {"cache_hit","success","warning","failed"}` |

**critical**:LLM call 是 7-stage 中**最贵且最不 idempotent** 的 step。Hatchet retry policy 必须配合 **provider-side idempotency token**(目前 DeepSeek 不支持,Anthropic Bedrock 支持)— 否则 retry 等于双倍计费 + 双倍 audit row。Phase 11+ 实施前必须先解 idempotency。

#### §3.3.4 Stage 4 — `setup`(UnicornEntryDetector + OTEEntryDetector)

| 字段 | 值 |
|---|---|
| 当前实施 | `bar_pipeline_step_handler.py:655-725` `_run_entry_detectors` + `_emit_setup_audit` |
| Hatchet step decorator | `@hatchet.step(parents=["bias"])` |
| Input schema | `SetupInput { atom_snapshot: AtomSnapshot, bias_output: DailyBiasOutput, ts_utc }` |
| Output schema | `SetupResult { setups: list[Setup] }` (Setup 是 entry_engine.models.Setup,Pydantic v2 frozen) |
| Retry policy | `retries=1`(detector 内部异常时 retry 可能 spurious,1 attempt 后 fail-fast 保 audit lineage) |
| Timeout | `timedelta(seconds=10)` |
| audit_log emit | per setup:`stage="setup" outcome="armed"` 一行;无 setup 时 `outcome="no_match"` 一行 |

#### §3.3.5 Stage 5 — `confluence`

| 字段 | 值 |
|---|---|
| 当前实施 | `bar_pipeline_step_handler.py:727-798` `_evaluate_confluence` + `_emit_confluence_audit` |
| Hatchet step decorator | `@hatchet.step(parents=["setup"], retries=2)` |
| Input schema | `ConfluenceInput { setup: Setup, market_state_snapshot: MarketStateSnapshot, daily_bias: DailyBiasOutput, timing: TimeEngineEvaluation \| None, ts_utc }` |
| Output schema | `ConfluenceResultBundle { scores: dict[setup_id: UUID, ConfluenceScore] }` |
| Retry policy | `retries=2`(纯 CPU,失败基本是 bug;retry 不会 mask issue 但 absorb 偶发 GC / disk I/O 抖动) |
| Timeout | `timedelta(seconds=10)` |
| audit_log emit | per setup:`stage="confluence" outcome=score.outcome.value`;无 setup 时 `outcome="skipped_no_setup"` |

#### §3.3.6 Stage 6 — `state_machine`(SetupStateEngine + transitions)

| 字段 | 值 |
|---|---|
| 当前实施 | `bar_pipeline_step_handler.py:521-551, 811-871` `_state_engine.step(candle)` + `_handle_transition` |
| Hatchet step decorator | `@hatchet.step(parents=["confluence"])` |
| Input schema | `StateMachineInput { candle: Candle, setups: list[Setup], confluence_scores: dict[UUID, ConfluenceScore] }` |
| Output schema | `StateMachineResult { transitions: list[SetupTransitionEvent] }` |
| Retry policy | `retries=0`(state machine transition 不能 retry,会破坏 invariant — 同 candle 重复 advance 状态机会触发 "已 fill 又 fill" bug) |
| Timeout | `timedelta(seconds=5)` |
| Concurrency | `concurrency_key="setup:{setup_id}"` per active setup,max_runs=1 — 防止同 setup 并发 step |
| audit_log emit | per transition:`stage="entry"|"position_close"`,outcome 来自 `event.to_state.value` |

**critical**:state_machine 是 7-stage 中**唯一禁止 retry 的 step**;Hatchet retry policy 默认 0 必须显式设。

#### §3.3.7 Stage 7 — `risk` + `order`(分两个 step,sequential)

| 字段 | 值 |
|---|---|
| 当前实施 | `bar_pipeline_step_handler.py:873-1040` `_handle_filled` (risk + order + fill 三段一起做) |
| Hatchet step decorator | `@hatchet.step(parents=["state_machine"], retries=0)` for `risk`;`@hatchet.step(parents=["risk"], retries=0)` for `order` |
| **risk** input | `RiskInput { setup, confluence_score, account_state, ts_utc }` |
| **risk** output | `RiskResult { risk_decision: RiskDecision, sized: DynamicSize }` |
| **order** input | `OrderInput { setup, risk_decision, sized }` |
| **order** output | `OrderResult { broker_response, audit_payload }` |
| Retry policy | **0**(broker place_order 不 idempotent,paper-sim 不当回事但真 broker(ProjectX / Tradovate)会 double-fill) |
| Timeout | risk: `timedelta(seconds=2)`;order: `timedelta(seconds=10)`(broker network) |
| Concurrency | `concurrency_key="symbol:{symbol}"` max_runs=1 — 防同 symbol 并发下单(per `risk_layer_contract.md` §3.2 单 symbol 并发上限) |
| audit_log emit | risk: `stage="risk" outcome=risk_decision.status.value`;order: `stage="order" outcome="accepted"|"rejected"` + fill: `stage="fill" outcome="filled"`(paper-sim 同步) |

### §3.4 与 APScheduler 的边界(并存,不互替)

引入 Hatchet **不替代** APScheduler。两者职责分离:

| 组件 | 职责 | 例子 |
|---|---|---|
| **APScheduler** | cron / interval 触发(时间驱动)| `daily_bias`(每日 00:00 ET)/ `ny_flatten`(15:55 weekday)/ `cost_report`(每月 1 号)/ `health_check`(每分钟) |
| **Hatchet** | event-driven workflow(数据驱动 + 多步 DAG + retry/saga)| `BarPipelineWorkflow`(每个 closed bar 触发 7-stage)/ 未来 multi-strategy `StrategyRebalanceWorkflow` |

**桥接**:APScheduler cron job 可以 publish Hatchet event,例如 `daily_bias` cron job handler 内部 `await client.event.push("bias:daily_warmup", payload)`;Hatchet workflow `@on_events=["bias:daily_warmup"]` 接管。这样 cron 调度仍 APScheduler 主导,workflow execution 由 Hatchet 主导。

**禁止**:不删 `config/schedule.yaml`、不删 `src/ict_trader/scheduler/jobs/`、不删 `scheduler_layer_contract.md`;APScheduler 是已 lock contract。

### §3.5 Pydantic ↔ Hatchet input/output schema 一览

| Stage | Input model(Pydantic) | Output model(Pydantic) | 跨 step 序列化注意 |
|---|---|---|---|
| detection | `BarClosedEvent` | `DetectionResult` | `Candle.model_dump(mode="json")` for `Decimal`/`datetime` |
| detector | `DetectionResult` + state(option A: PG bar_buffer / option B: in-worker cache + concurrency key) | `DetectorPoolOutput`(`atom_snapshot` + `market_state_snapshot`) | `AtomSnapshot.recent_candles` tuple → list;1-1.5 MB payload 风险 |
| bias | `BiasInput` | `DailyBiasOutput` | LLM 返回需保留 `warnings: list[str]` |
| setup | `SetupInput`(`atom_snapshot`, `bias_output`) | `SetupResult { setups: list[Setup] }` | `Setup.id` UUID 字符串化 |
| confluence | `ConfluenceInput` | `ConfluenceResultBundle { scores: dict[UUID, ConfluenceScore] }` | UUID dict key 需要 `model_dump(mode="json")` |
| state_machine | `StateMachineInput` | `StateMachineResult { transitions: list[SetupTransitionEvent] }` | `SetupTransitionEvent` 内 `Decimal` price |
| risk + order | `RiskInput` / `OrderInput` | `RiskResult` / `OrderResult` | `RiskDecision` 已 Pydantic v2 frozen |

### §3.6 correlation_id ↔ Hatchet workflow_run_id 映射

当前 `bar_pipeline_step_handler.__call__:349` 生成 `correlation_id = uuid4()`,7-stage 共享。Hatchet 替换后:

- workflow root step `detection` 在 input 里**接收 caller 传入的** `correlation_id`(由 `ClosedBarSourceStep → event.push` 调用方生成)
- Hatchet 自身有 `workflow_run_id`(UUID)— **不复用** 作 correlation_id,因为:(a) Hatchet workflow_run_id 是 Hatchet 内部 ID,跨 retry / sub-run 可能复用;(b) 我们的 `audit_log.correlation_id` 已经是 schema lock 的字段,语义是"7-stage business chain id",不是"Hatchet run id"
- `audit_log` 增加 **可选** `workflow_run_id: UUID | None`(Phase 11+ schema migration);老数据该列 NULL,新数据填 Hatchet `context.workflow_run_id()`,实现 "audit row → Hatchet run UI" 反查双向 link

---

## §4 Migration Steps(9-phase 详细 spec — 实施 future)

> 实施排期 estimate:**single-agent 8-12 day,multi-agent 5-7 day**(per issue brief)。以下 9 phase **顺序不可乱**(否则中间状态半红);每 phase 单独可 PR + 单独可 PM 复跑。

### Phase 1 — 环境准备(0.5 day)

**Scope**:
- 在 `compose.yaml`(production_tech_stack.md §5 docker compose)增加 `hatchet-engine` + `hatchet-api` + `hatchet-rabbitmq`(或 PG-only Hatchet Lite mode)service
- `pyproject.toml` 增加 `hatchet-sdk>=1.33,<2`(pin minor 防 breaking)
- `multica-postgres-1` 增加 `hatchet` schema + `hatchet_user` role(GRANT USAGE / CREATE);测 schema 隔离不污染 `public.audit_log`
- `.env.example` 增加 `HATCHET_CLIENT_TOKEN` / `HATCHET_CLIENT_TLS_STRATEGY`

**Acceptance**:
- `docker compose up -d hatchet-engine` 健康(`/healthz` 200)
- `python -c "from hatchet_sdk import Hatchet; h = Hatchet(); print(h.tenant_id)"` 返回 tenant id
- `psql multica -c "\dn"` 显示 `hatchet` schema 存在
- `psql multica -c "\dt public.audit_log"` 仍存在(未被污染)

**Risk**:
- Hatchet engine 与 postgres 启动 race(engine 启动早于 PG ready → goose migrate fail);加 `depends_on: postgres condition: service_healthy`
- `multica-postgres-1` shared instance 的 `max_connections` 不够(Hatchet 默认 connection pool 50;我们已经用 80+);需要 bump `max_connections` 200 + 给 Hatchet pool 限 30

**责任 agent**:`ict-architecture-lead`(spec) + `ict-platform-engineer`(实施)

### Phase 2 — APScheduler cron 桥接(1 day)

**Scope**:
- 不替换 APScheduler;在每个 cron job handler 内部增加 `await hatchet_client.event.push("<job_name>:scheduled", payload)`
- 8-9 个 job 中,**先迁** `daily_bias` / `session_bias` ×3(LLM call 类,有 retry 价值);`ny_flatten` / `health_check` / `cost_report` 后续按需迁
- Hatchet workflow `DailyBiasWorkflow` `@on_events=["daily_bias:scheduled"]`,内部 step = 现有 `daily_bias.py` job handler 函数

**Acceptance**:
- `daily_bias` cron 触发后,Hatchet UI 显示对应 workflow run history,step output 与原 APScheduler `audit_log` row 一致
- `pytest tests/integration/scheduler/` 全 pass(APScheduler 行为不变)
- 新增 `tests/integration/hatchet/test_daily_bias_workflow.py` 验证 event push → workflow run 链路

**Risk**:
- APScheduler 已经 emit `audit_log` row(per `scheduler_layer_contract.md`);Hatchet 也 emit;**双 audit row 风险** → 解决:Hatchet step 不再写 `audit_log`,只在 workflow 终态 boundary 写一行 `outcome=workflow_run` 引用 hatchet `workflow_run_id`(避免数倍 audit log 行数)

**责任 agent**:`ict-platform-engineer` + `ict-data-pipeline-engineer`

### Phase 3 — 7-stage chain 重写(3-5 day,本 ADR 核心)

**Scope**:
- 在 `src/ict_trader/data_pipeline/bar_pipeline_workflow.py`(新文件)创建 `BarPipelineWorkflow` class,7 个 `@hatchet.step`(per §3.3 mapping)
- 抽 7 个 stage handler 为独立函数(`detection_step` / `detector_step` / `bias_step` / ... / `order_step`),从 `bar_pipeline_step_handler.py` 拆出(原 file 保留作 fallback,未删除)
- 在 `cli/commands/paper_run.py` 增加 `--workflow-engine={legacy,hatchet}` flag(legacy 默认,paper-live MVP runnable 后切默认)
- `ClosedBarSourceStep` 增加 `event_publisher`(可选 Hatchet client),legacy mode 下仍直接 invoke `BarPipelineStepHandler`

**Acceptance**:
- `pytest tests/unit/data_pipeline/test_bar_pipeline_workflow.py` 全 pass(每 step 独立 unit test 用 in-memory hatchet test mode)
- `pytest tests/integration/test_bar_pipeline_audit_chain.py` 在 `--workflow-engine=hatchet` mode 下:7-stage audit row 数等于 legacy mode(±0)
- Hatchet UI 显示 `BarPipelineWorkflow` DAG visualization,7 step 拓扑正确
- LLM bias step retry 在模拟 DeepSeek 429 时正确触发 3 次重试 + 写 1 行 audit `outcome=success`(不是 4 行)

**Risk**:
- DetectorPool state(in-memory deque)序列化:option A(PG bar_buffer)增加 round-trip 延迟 ~5-10ms / step / bar;option B(worker concurrency key)需 Hatchet worker affinity 文档 verify
- LLM idempotency:DeepSeek 不支持 idempotency token;retry 触发双扣费 + audit duplicate;**blocker** → 在 step 入口先用 `bias_cache` lookup,cache hit return early
- broker `place_order` retry=0 必须显式;若忘设默认 retry=3 → ProjectX 可能 double-fill 真实账户
- payload size 1-1.5 MB(detector → setup 之间 atom_snapshot)接近 Hatchet 默认 step max payload(1 MB,需要 verify);超限 fallback:store atom_snapshot 在 PG `atom_snapshot_cache` 表,只传 `snapshot_id` 跨 step

**责任 agent**:`ict-data-pipeline-engineer` + `ict-bias-engine-engineer`(LLM idempotency)

### Phase 4 — `audit_log` 集成(0.5 day)

**Scope**:
- `audit_log` 表 schema 增加 `workflow_run_id: UUID | None`(`alembic revision --autogenerate`)
- 改 `AuditLogEntry` Pydantic model 增同名 optional field
- Hatchet step 内 emit audit row 时填 `workflow_run_id = context.workflow_run_id()`(legacy mode 仍 `None`)
- Grafana audit_log dashboard 增加 `workflow_run_id → Hatchet UI` 跳转 link

**Acceptance**:
- `alembic upgrade head` 在 multica-postgres-1 生效;旧 row workflow_run_id 全 NULL
- `pytest tests/unit/storage/test_audit_log_repository.py` 全 pass
- 一行 hatchet workflow run 在 audit_log 中 7 行新 row 都填 workflow_run_id 同值;legacy mode 下旧行 NULL 共存不冲突

**Risk**:
- alembic migration 在 production PG 跑时 LOCK audit_log 表;audit_log 在 daemon idle 时 ~10K row/day,迁移可秒级完成,但**仍需 maintenance window**(不能在 paper-live 跑时迁)

**责任 agent**:`ict-storage-engineer`

### Phase 5 — DMS(下一阶段 daemon scaffold) + Notification 决策(0.5 day)

**Scope**:
- 决:Hatchet workflow run 失败时是否触发 `notification` flow(飞书机器人 per `config/notification.yaml`)
- 设计:Hatchet workflow `on_failure` callback → push event `workflow:failed` → `NotificationWorkflow @on_events=["workflow:failed"]` → Lark webhook
- 决 ROUTING:`bias` step 失败 = INFO(LLM 临时);`order` step 失败 = CRITICAL(钱相关)

**Acceptance**:
- `docs/m2/notification_layer_contract.md` 增加 §X.Y "Hatchet workflow failure routing"
- 起 1 个 issue 给 `ict-notification-engineer`(spec 仅决 routing 表,实施 Phase 11+ 第二轮)

**Risk**:
- Patrick lock 的 notification routing 已经按 stage 决,改成 workflow 失败级路由会与 stage-level routing 冲突 → 要保留 stage-level

**责任 agent**:`ict-architecture-lead`(spec) + `ict-notification-engineer`(实施)

### Phase 6 — 测试 + verify(1-2 day)

**Scope**:
- `tests/integration/hatchet/`:E2E 测试 daemon → ClosedBarSource → Hatchet event push → 7-step 全 chain pass
- `tests/acceptance/hatchet/`:24 小时 sustained test(daemon 跑 2880 个 M1 bar) → 7-stage audit row 数 = 2880 × 7 = 20160 ± buffer
- 与 legacy mode 跑 同 fixture A/B compare(每 stage 输出一致)

**Acceptance**:
- `pytest tests/acceptance/hatchet/` 全 pass
- A/B compare diff < 0.1%(允许浮点 / timestamp 微差)
- `mypy --strict src/ict_trader/data_pipeline/` 0 error
- `ruff check` 0 error

**Risk**:
- mypy 与 Hatchet decorator 类型推导兼容性(`@hatchet.step` 装饰后类型擦除)→ verify 现有 SDK 是否有 `from hatchet_sdk import StepProtocol`
- A/B compare 时 LLM call cache 必须 share(否则 hatchet retry 后 LLM 多 call 一次 → output 微差被误判)

**责任 agent**:`ict-qa-engineer` + `ict-data-pipeline-engineer`

### Phase 7 — spec / ADR / docs(0.5-1 day)

**Scope**:
- 本 ADR-010 status 从 **Proposed** → **Accepted**(实施完成后)
- 新建 `docs/m2/bar_pipeline_workflow_contract.md` 锁定 7-stage Hatchet workflow contract
- `docs/m2/scheduler_layer_contract.md` 增加 §X "Hatchet 桥接"段
- `docs/m2/storage_layer_contract.md` audit_log §2.2 schema 加 `workflow_run_id` 字段说明
- `knowledge/conflicts.md` 不动(workflow engine 选型不在 ICT 知识冲突域)

**Acceptance**:
- 5 docs 改完 markdown lint pass
- `docs/IMPLEMENTATION_PLAN.md` Phase 11+ 部分指向 ADR-010

**责任 agent**:`ict-architecture-lead`

### Phase 8 — agent instructions 更新(0.5 day)

**Scope**:
- 改本 workspace 各 agent 的 `instructions/<agent>/CLAUDE.md` mandatory-read 列表,加 ADR-010
- `instructions/Project_Memory_and_Strategy.md` 增加 Decision #28(workflow engine 选型 / 触发条件)

**Acceptance**:
- 各 agent 冷启动验证(用一个 fresh session 跑 INN-XXX issue,verify agent 读到 ADR-010)

**责任 agent**:`ict-architecture-lead`

### Phase 9 — drift cleanup(1 day)

**Scope**:
- legacy `bar_pipeline_step_handler.py` 标记 deprecated(顶部 docstring + `pytest.deprecated_call`)
- 留 30 天 grace,paper-live 全 hatchet mode 跑稳后 archive 该文件到 `src/ict_trader/data_pipeline/archive/`
- `cli/commands/paper_run.py` 移除 `--workflow-engine=legacy` flag(默认且唯一 = hatchet)

**Acceptance**:
- `grep -rn "BarPipelineStepHandler" src/ict_trader/` 仅出现在 archive/ 与 ADR-010 引用
- 全 test pass + paper-live 7 天稳定

**Risk**:
- archive 太早会失去 fallback;archive 太晚会两份 code 漂移
- 解决:30 天 grace + 显式 archive PR

**责任 agent**:`ict-data-pipeline-engineer` + `ict-architecture-lead`(review)

---

## §5 Risk + Open Questions(必须实施前 close)

### §5.1 Open Questions(spec → 实施 sprint 之间需要 Patrick 决)

1. **OQ-1 — 7-stage 总延迟可接受 +XX ms?**
   - 当前 in-process chain 每 bar ~150-200ms(detector ~50ms + LLM cache hit ~5ms / cold ~3-5s + setup ~10ms + confluence ~20ms + state ~5ms + risk+order ~30ms)
   - Hatchet 引入后 step 间 PG round-trip(option A bar_buffer)预估 +20-70ms / 7-stage
   - **未实测**;§4 Phase 6 acceptance 必须 benchmark + Patrick sign-off threshold
2. **OQ-2 — Hatchet PG schema 与 multica-postgres-1 同 instance 共存压力测试**
   - daily partition + auto-detach 在 small instance(4 vCPU / 16 GB)的 PG 上是否 OK
   - 需要在 staging 跑 sustained `1B tasks/year` simulation(1B / 365 = 2.7M / day,远超 paper-live 实际 ~10K / day,但 future multi-strategy / multi-instrument 会 100x)
3. **OQ-3 — mypy --strict 与 Hatchet decorator 类型推导兼容**
   - SDK v1.33 的 `@hatchet.step(parents=["foo"])` 是否保留 `Awaitable[Output]` 类型
   - 若类型擦除 → `# type: ignore` 蔓延 → 违反 `pyproject.toml` `mypy.strict = true` lock
4. **OQ-4 — vendor lock-in escape cost**
   - 若 1-2 年后 Hatchet 公司 dissolve / pivot 关闭 OSS,我们 lock-in 成本是多少?
   - 估:Hatchet workflow contract 改回 self-impl chain ≈ 5-7 day(因为本 ADR §3.3 所有 step 都是包装现有 detector,unwrapping cost 低)
5. **OQ-5 — LLM idempotency token**
   - DeepSeek primary 不支持 idempotency token;Anthropic Bedrock 支持
   - retry 触发双扣费 → 需要 step 入口 cache lookup + provider cache hit short-circuit
6. **OQ-6 — broker `place_order` 真实 idempotency**
   - paper-sim 不当回事;ProjectX / Tradovate 真实 broker 有 client-order-id 去重(非全 broker 都有)
   - 必须确保 §3.3.7 `order` step `retries=0` 显式设
7. **OQ-7 — Hatchet step max payload size**
   - detector → setup 之间 atom_snapshot ~1-1.5 MB
   - Hatchet 默认 max payload 在 docs **not found**(社区暗示 1 MB);需要 verify + possibly bump 到 5 MB
8. **OQ-8 — Issue #552(step double execution after engine restart)是否在 v1 仍存在**
   - 对 trading idempotency 是 red flag
   - 实施前 reproduce + close 该 issue 或拿到 v1 fix commit reference
9. **OQ-9 — Hatchet team commitment / sustainability**
   - 7 人团队,seed $500K(2024 fund),3-5 年 runway 评估
   - 大公司收购后 OSS 砍 vs 不砍的历史
10. **OQ-10 — concurrency key worker affinity**
    - §3.3.2 detector option B 依赖 Hatchet `concurrency_key` 把同 symbol 的 task 路由到同 worker(in-memory deque 不跨 worker)
    - Hatchet docs 是否保证 affinity stickiness?需要 verify

### §5.2 Risk(实施时高概率出 issue)

**R1 — payload size 超限**(高;mitigation:atom_snapshot_cache 表中转 snapshot_id)
**R2 — LLM retry 双扣费**(中;mitigation:bias_cache 入口 lookup)
**R3 — broker double-fill**(中-高;mitigation:order step retries=0 显式 + client-order-id)
**R4 — mypy 类型擦除**(中;mitigation:PR 阶段加 `Protocol` typing wrapper)
**R5 — APScheduler / Hatchet 双 audit_log 行**(中;mitigation:Hatchet 不直接写 audit_log,workflow boundary 写一行)
**R6 — multica-postgres-1 connection pool 耗尽**(中;mitigation:max_connections=200 + Hatchet pool=30)
**R7 — Hatchet engine restart double-execution(#552)**(高如未 fix;mitigation:实施前 close OQ-8)
**R8 — DetectorPool in-memory state 跨 worker 不共享**(中;mitigation:option A bar_buffer 表 / option B concurrency key)
**R9 — Hatchet team / OSS 可持续性**(低-中,长期;mitigation:OQ-4 escape cost 评估;contract 不深绑 Hatchet 私有 API)
**R10 — 团队 onboarding ~1 week 学习曲线**(低;mitigation:phase 3 实施 sprint 内部 demo + 文档)

---

## §6 Triggers + Schedule(何时引入 Hatchet)

> 本 ADR 是 spec-only;实施触发由 Patrick 在以下条件满足时**显式 sign-off**(不自动触发)。

### §6.1 触发条件(满足 ≥ 1 即可启动 §4)

1. **Trigger 1 — multi-strategy 跨 daemon**
   - 当前:1 个 daemon 跑 1 个 strategy(ICT M1 vertical slice)
   - 触发点:第 2 个 strategy(e.g., delta-neutral / mean-reversion)被启动,需要跨 daemon 协调 sizing(account_state 共享)+ 跨 daemon 共享 bias / detector 结果
2. **Trigger 2 — multi-instrument 跨 host**
   - 当前:NQ / ES / GC / SI 同 host 同 daemon(in-process)
   - 触发点:扩到 10+ instrument 单 host CPU / RAM 不够,需要 worker pool scale-out
3. **Trigger 3 — declarative retry/timeout policy 真需要**
   - 当前:`tenacity` 在 `bias_engine` 内部已经有,但 7-stage 整体没有 declarative policy
   - 触发点:出现 5+ 处 ad-hoc retry 蔓延 + 需要 SRE 看板观察 retry rate by stage
4. **Trigger 4 — DAG 可视化 SEC/CFTC 监管要求**
   - 当前:audit_log 是行级 trace,无 DAG 视觉
   - 触发点:监管 / 内审 / fund LP 要求每笔 trade 有完整 DAG flow chart
5. **Trigger 5 — 团队 > 3 人协作**
   - 当前:Patrick 1 人 + agents
   - 触发点:第二个真人 engineer 入场,需要 self-serve workflow inspection / debug UI

### §6.2 排期建议(per issue brief)

- single-agent:**8-12 person-day**
- multi-agent:**5-7 calendar-day**(并行 §4 Phase 1+2 / 3+4 / 5+6 / 7+8)
- 含 buffer 总 effort:**10-15 day**

### §6.3 Phase 11+ 显式 milestone

| Milestone | 时机 | 责任 |
|---|---|---|
| spec(本 ADR) | 2026-05-08(已完成) | `ict-architecture-lead` |
| § 6.1 任一触发条件成立 + Patrick sign-off | Phase 11+ 评估 | Patrick |
| §4 Phase 1-9 实施 | Patrick sign-off 后 5-15 day | multi-agent |
| post-implementation audit | 实施完成 + 7 天 paper-live | `ict-architecture-lead` + `ict-qa-engineer` |
| ADR-010 status → Accepted / Implemented | post-audit pass | `ict-architecture-lead` |

---

## §7 Alternatives Considered(4 选 1 矩阵 + 详细评估)

> 来自 2026-05-08 web research(per §8 references)。每选项有"why pick" + "why reject"二段,**禁止笼统结论**。

### §7.1 比较矩阵

| 维度 | **Hatchet** | **Temporal** | **Prefect** | **Celery** | **Self-impl** |
|---|---|---|---|---|---|
| 最新版 | engine v0.86.3 / SDK v1.33.3(2026-04-30) | Server v1.31.0(2026-03)/ Python SDK | Prefect 3.6.1(2025-11) | 5.6.3(2026) | n/a |
| License | MIT | MIT | Apache 2.0 | BSD 3-Clause | n/a |
| 语言 / SDK 风格 | Python-first;`@hatchet.step async def` | Rust core + Python SDK;workflow / activity 模型 | Python-native;`@flow` / `@task` 装饰器 | Python sync-first;async 第三方 hack(`celery-pool-asyncio`) | 直接 asyncio + APScheduler |
| PG-only 部署 | ✅(Hatchet Lite single docker-compose) | ❌(Cassandra / MySQL / PG;需独立 cluster) | ✅(self-host PG + 可选 Redis) | ❌(broker 必须 RabbitMQ / Redis) | ✅(已用) |
| Async 质量 | ⭐⭐⭐⭐⭐ native | ⭐⭐⭐⭐⭐ native | ⭐⭐⭐⭐⭐ native | ⭐⭐ workaround | ⭐⭐⭐⭐⭐ |
| DAG 支持 | ✅ explicit `parents=[]` | ⚠️ implicit via child workflow + saga pattern | ✅ explicit declarative `@flow` | ❌ 仅 `chain()` / `group()` / `chord()`,无声明式 DAG | ✗ 自实施 |
| Saga / compensation | partial(durable workflow) | ✅ first-class | partial(手写) | ❌ | ✗ 自实施 |
| Per-step retry / timeout | ✅ `retries=N timeout=timedelta(...)` | ✅ per-activity policy | ✅ per-task policy | ⚠️ retry per task,timeout 弱 | ✗ 自实施 |
| Cancellation | ✅ durable | ✅ heartbeat-based | ✅ context-based | ❌ | ✗ asyncio.CancelledError 自实施 |
| Cron / Schedules | ✅ runtime-mutable | ✅ Schedules(better than cron) | ✅ cron / interval / RRule | ✅ Celery Beat | ✅ APScheduler 已用 |
| Web UI | ✅ DAG + run + step + logs | ✅ workflow / activity history + audit | ✅ Cloud + self-host UI | ❌(Flower 第三方) | ✗ |
| Production user(named) | 2 公开(Greptile / Moonhub)+ HN testimonials | Netflix / Stripe / Coinbase / DoorDash / Instacart / Datadog | 数据 / ML 团队广泛(Apache Airflow 替代者) | 长期 stable;legacy Python 项目 | n/a |
| Operational footprint | 中(单 docker compose) | 重(4+ microservice / K8s) | 中(API server + workers) | 轻(broker + worker) | 极轻 |
| Vendor lock-in | 低(MIT + 7 人初创风险) | 低(MIT + 大社区);Cloud $25/M actions | 低(Apache 2.0)+ Cloud option | 极低 | 0 |
| 学习曲线 | 中(decorator + DAG 习惯) | 高(durable execution / determinism) | 低(Pythonic) | 极低 | 高(全部自实施) |

### §7.2 Hatchet —— 倾向选

**Why pick**:
- 与项目 stack(Python async / PG / Pydantic v2)直接合;decorator 风格与现有 `bar_pipeline_step_handler.py` 几乎平移
- 单 docker-compose 即可 self-host,无需 K8s 运维
- MIT license + OSS 完整;dashboard / DAG 可视化默认包含
- 触发条件(§6.1 #4 监管)成立时,DAG visualization 是直接的 compliance asset

**Why reject**(实施前必 close):
- production user 集中在非 financial / non-latency-critical;"trading-grade idempotency"无 case study
- Issue #552 step double-execution 风险(OQ-8)
- 7 人团队 / seed $500K / 2024 launched — 长期 commitment 风险(R9)
- v0→v1 已经一次 breaking change(history 表明未来可能再来)

**净判断**:Phase 11+ 触发条件成立时**优先选 Hatchet**,但实施前必须 close OQ-1/2/5/6/7/8,且 spec 里所有 retry/timeout/concurrency 显式声明。

### §7.3 Temporal —— 备选(高保险但重运维)

**Why pick**:
- Netflix(0.0001% deploy failure rate)/ Stripe / Coinbase / DoorDash 等 大型生产引用;financial-grade 信任度最高
- durable execution + replay 是 trading audit / compliance 最强保证
- 跨语言 SDK(Python / Java / Go / TypeScript / PHP),未来接 GUI / tooling 选择多

**Why reject**:
- self-host 需要 4+ microservice(Frontend / History / Matching / Worker)+ DB cluster + shard tuning,Temporal 自家 K8s deployment guide 都说"daunting"
- 单 cluster minimum ~8 vCPU / 8 GB RAM,multica-postgres-1 单 host 装不下
- Temporal Cloud $25/M actions + $1/GB-day 在 multi-strategy 扩展时成本可观
- Workflow / activity 模型对 Patrick 团队 onboarding 比 Hatchet decorator 风格陡(determinism 限制 / sandbox 限制)

**净判断**:**fallback**,如果 Phase 11+ 时 Hatchet maturation 不够 + financial regulator 提出更高 audit 标准 + 团队 ≥ 5 人,切 Temporal。

### §7.4 Prefect —— 不合(偏 ML/data)

**Why pick**:
- Python-native + Pydantic 友好;Prefect 3.0 性能 10x 提升;idempotency engine 自动 cache
- Apache 2.0 license;Self-host PG 完整支持;Prefect Cloud 可选
- 数据 / ML pipeline 用例丰富(backtesting / feature engineering)

**Why reject**:
- 设计目标偏 **data engineering / ML pipeline**(类 Airflow 替代),不是 transaction-grade durable workflow
- 没有 Temporal-style replay 保证;crash mid-execution 时 retry 失败 task,但**无完整 history replay**
- 无原生 saga / compensation 一等公民
- production user 集中在数据团队,non-financial(Y combinator 用例少)

**净判断**:对 trading 7-stage chain 的 idempotency / audit 需求**不够强**;backtesting / batch backfill scenario 可考虑用 Prefect 但**与 Hatchet 同期引入会双 stack 运维**。**reject**。

### §7.5 Celery —— 不合(async 本质不支持)

**Why pick**:
- 长期 stable(2009-)+ 巨大 Python 生态;Celery Beat cron 成熟
- BSD 3-Clause license;部署最轻(broker + worker)
- 团队人均熟悉

**Why reject**:
- **不原生支持 asyncio**;6+ 年 issue #7874 未 close;workaround(`celery-pool-asyncio` / `aio-celery`)是第三方非官方,production-untested
- 无声明式 DAG(只有 `chain()` / `group()` / `chord()`)
- 无 saga / compensation;无 step-level timeout(只有 task-level)
- 无 Web UI(Flower 是第三方);audit 需要自写

**净判断**:与"Python async trading system"基本不兼容。**reject**。

### §7.6 Self-impl —— fallback B

**Why pick**:
- 0 vendor lock-in;0 新依赖;现有 `bar_pipeline_step_handler.py` 已经 80% 是 self-impl
- 完全针对项目需求剪裁;无第三方 retry / timeout / payload 限制

**Why reject(估算 cost)**:
基于 Roivant DAG engine blog + Workflow Builder cost analysis,production-grade DAG + saga + retry + timeout + cancellation + run history + UI 自实施工作量:
- DAG runner + async executor:3-5 day
- per-step retry / timeout decorator:2-3 day
- graceful cancellation:2-3 day
- audit_log run history(已存在,只需扩 workflow_run_id):0.5-1 day
- cron(已有 APScheduler):0 day
- 最小 web UI(FastAPI + 简表格):3-5 day
- 测试 + ops runbook:5-8 day
- **总计**:**15.5-25 day**(≈ Hatchet 引入 8-15 day 的 1.5-1.7 倍)

**hidden costs**:
- determinism bug(replay 时 task 顺序变 → audit 不可重)
- state leak(asyncio cancel 时 finally 漏)
- scale 上限(~1000 concurrent workflow / single host;再 scale 要重 refactor)
- ops burden(自家 monitoring / alerting / failure recovery 全自己包)

**净判断**:**省 cost 假象** — 自实施 cost ≈ Hatchet 1.5-1.7x,且无 vendor lock-in 收益不抵 ops burden 长尾。**唯一合理场景**:Hatchet / Temporal / Prefect 全部不可用(e.g., 监管禁第三方 OSS workflow engine),否则 **reject**。

### §7.7 4 选 1 推荐结论(本 ADR proposed 立场)

```
Phase 11+ 触发条件成立时,优先选 Hatchet
  if Hatchet 有 OQ-8(idempotency #552)未 fix → 切 Temporal
  if Hatchet 公司在 12 月内 dissolve / acqui-hire → 切 Temporal
  if 监管 / fund LP 不允许 < 3 年 OSS → 切 Temporal
  else → Hatchet
```

`Prefect` / `Celery` / `self-impl` 仅作 emergency fallback。

---

## §8 References(≥ 8 URL,实际 25+)

> per Patrick "禁止笼统结论"directive,本节列所有调研的真实可点击 URL。重复来源不去重。

### §8.1 Hatchet 官方

1. https://github.com/hatchet-dev/hatchet — 主 repo / releases / issues / PRs
2. https://hatchet.run — 公司主页 / 客户案例
3. https://docs.hatchet.run — 完整文档(SDK / 部署 / API)
4. https://docs.hatchet.run/v1 — v1 API 文档
5. https://docs.hatchet.run/home/v1-sdk-improvements — v0→v1 breaking change list
6. https://docs.hatchet.run/sdks/python/client — Python SDK reference
7. https://docs.hatchet.run/sdks/python-sdk/workflow — workflow / step decorator
8. https://docs.hatchet.run/reference/python/feature-clients/cron — Python cron trigger reference
9. https://docs.hatchet.run/home/features/triggering-runs/event-trigger — event trigger 文档
10. https://docs.hatchet.run/home/features/concurrency — CEL-based concurrency keys
11. https://docs.hatchet.run/self-hosting — self-host guide
12. https://docs.hatchet.run/self-hosting/docker-compose — docker-compose deployment
13. https://docs.hatchet.run/self-hosting/hatchet-lite — Hatchet Lite 单 PG 部署
14. https://docs.hatchet.run/self-hosting/kubernetes-quickstart — Helm / K8s 部署
15. https://hatchet.run/blog/postgres-partitioning — PG schema + production lessons
16. https://hatchet.run/customers/greptile — Greptile case study(50% failure reduction)
17. https://hatchet.run/customers/moonhub — Moonhub case study
18. https://hatchet.run/versus/hatchet-vs-celery — 官方 Hatchet vs Celery 对比
19. https://pypi.org/project/hatchet-sdk/ — Python SDK PyPI / 版本号
20. https://github.com/hatchet-dev/hatchet-python-quickstart — Python quickstart repo

### §8.2 Hatchet community / production evidence

21. https://news.ycombinator.com/item?id=40810986 — Launch HN(2024-06)+ early adopter testimonials
22. https://news.ycombinator.com/item?id=43572733 — Show HN v1(2026-02)+ academic research production case
23. https://www.ycombinator.com/companies/hatchet-run — YC profile / funding / team

### §8.3 Hatchet 已知 bug / PR 引用(实施前 verify)

24. https://github.com/hatchet-dev/hatchet/pull/2111 — Fix DAG concurrency deadlock(已修)
25. https://github.com/hatchet-dev/hatchet/issues/552 — Step double execution after engine restart(OQ-8 关键)
26. https://github.com/hatchet-dev/hatchet/pull/700 — Fix unresolved failed steps(已修)
27. https://github.com/hatchet-dev/hatchet/issues/2080 — Migration job DB connection timeout(env 类)

### §8.4 Temporal 调研

28. https://netflixtechblog.com/how-temporal-powers-reliable-cloud-operations-at-netflix-73c69ccb5953 — Netflix 0.0001% deploy failure rate
29. https://docs.temporal.io/develop/python — Temporal Python SDK / asyncio
30. https://github.com/temporalio/temporal/releases — Temporal Server v1.31.0(2026-03)
31. https://temporal.io/blog/tips-for-running-temporal-on-kubernetes — K8s deployment 难度
32. https://docs.temporal.io/develop/python/cancellation — Temporal cancellation
33. https://docs.temporal.io/develop/python/schedules — Temporal Schedules(cron 替代)
34. https://temporal.io/resources/case-studies/netflix-increases-developer-productivity — Netflix case
35. https://temporal.io/blog/compensating-actions-part-of-a-complete-breakfast-with-sagas — saga 实施

### §8.5 Prefect 调研

36. https://www.prefect.io/blog/prefect-3-generally-available-september-3 — Prefect 3.0 GA
37. https://docs.prefect.io/v3/release-notes/oss/version-3-6 — Prefect 3.6 release notes
38. https://docs.prefect.io/v3/develop/write-flows — async / @flow / @task
39. https://docs.prefect.io/v3/concepts/schedules — cron / interval / RRule
40. https://medium.com/the-prefect-blog/how-to-self-host-prefect-orion-with-postgres-using-docker-compose-631c41ab8a9f — self-host PG
41. https://www.prefect.io/prefect/open-source — Apache 2.0 license

### §8.6 Celery 调研

42. https://docs.celeryq.dev/en/stable/userguide/periodic-tasks.html — Celery Beat cron
43. https://docs.celeryq.dev/en/stable/getting-started/backends-and-brokers/index.html — backends / brokers
44. https://github.com/celery/celery — BSD 3-Clause + 6 年 asyncio issue
45. https://github.com/celery/celery/issues/7874 — asyncio not supported(open 6+ years)
46. https://pedrobuzzi.hashnode.dev/celery-vs-temporalio — Celery vs Temporal blog

### §8.7 Self-impl cost / 比较参考

47. https://medium.com/roivant-technology/building-dag-workflows-16d5c40f7789 — Roivant DAG engine 实现 cost
48. https://www.workflowbuilder.io/blog/build-vs-buy-workflow-editor-hidden-cost-react-flow — workflow editor 14-25 周 cost analysis
49. https://bugfree.ai/knowledge-hub/designing-a-dag-based-workflow-engine-from-scratch — DAG engine 设计教程
50. https://procycons.com/en/blogs/workflow-orchestration-platforms-comparison-2025/ — Temporal vs Prefect vs Kestra 2025 对比

### §8.8 项目内部文档(本 ADR 直接 anchor)

- `docs/ADR/000-adr-template.md` — ADR 风格参考
- `docs/ADR/005-pine-to-python-translation-policy.md` — Decision #26 lock(detector 实施路径)
- `docs/ADR/009-pda-engine-to-market-structure-migration.md` — pda_engine → market_structure 迁移 spec(本 ADR 引用为风格 + 顺序前置)
- `docs/m1/architecture_lead_memory.md` — 架构治理 memory + 决策铁则
- `docs/m1/agent_collaboration_model.md` §2.1 / §2.3 / §6.1 — 协作模型
- `docs/m1/contracts.md` — M1 contract surface
- `docs/m2/scheduler_layer_contract.md` §4 / §6 / §9 — APScheduler 当前 contract
- `docs/m2/storage_layer_contract.md` §2.2 — `audit_log` schema
- `docs/m2/production_tech_stack.md` §5 — docker compose 当前 stack
- `docs/m2/bias_layer_contract.md` — bias engine LLM 接口
- `docs/m2/risk_layer_contract.md` — risk engine + sizing 接口
- `docs/domain_dictionary.md` — 领域字典
- `docs/bounded_contexts.md` — 上下文边界
- `instructions/Project_Memory_and_Strategy.md` — Decision #21 / #25 / #26 / #27 entries
- `instructions/SOUL.md` — atom_minimalism / 层级隔离铁则
- `src/ict_trader/data_pipeline/bar_pipeline_step_handler.py` — 当前 7-stage chain 实施
- `src/ict_trader/scheduler/service.py` — APScheduler 实施
- `src/ict_trader/storage/types.py:87-110` — `AuditLogEntry` Pydantic schema
- `config/schedule.yaml` — 8-9 cron job spec

---

## §9 Activity Attribution

- **Activity Actor**: `ict-architecture-lead`
- **Approved By**: User(Patrick "先 spec 方案文档先行,做调研" directive 2026-05-08 07:25 CST)
- **Dispatched by**: Main Session Claude(备用账号 PM)
- **Workspace 时间锚**: `2026-05-08T07:30:01+08:00` / `2026-05-08 07:30:01 CST`
- **Issue**: `[INN-198](mention://issue/9af13265-27a3-4909-95b4-38c2961c2a66)` `[M2][Design]_ArchLead_WorkflowEngine_ADR010HatchetAdoptionSpec`
- **Sources of authority**:
  - `CLAUDE.md` ROLE DISCIPLINE 2026-05-05 + 强制自我守则 2026-05-07
  - `docs/m1/agent_collaboration_model.md` §2.1 / §2.3 / §6.1
  - `instructions/SOUL.md` 沟通模式段
- **Pledge echo**: 见文首

---

## §10 Non-goals(本 ADR 不做)

1. **不实施 Hatchet engine 部署**(M2 不动 src/ / compose.yaml / pyproject.toml)
2. **不写 hatchet workflow code**(只 spec mapping plan;§3.3 表格不是可运行 Python)
3. **不替代 APScheduler**(并存,见 §3.4)
4. **不阻塞 W4-14 Bug #3 修复 / paper-live MVP**(本 ADR 在 trading-flow 之外并行)
5. **不预设 Hatchet final adoption**(实施 sprint 启动前必须重新审 §7 alternatives + §5 OQs)
6. **不锁定 latency budget**(OQ-1 / OQ-2 实施 sprint 内 benchmark 决,本 ADR 不锁数字)
7. **不动 detector / Pydantic schema / state machine 实施逻辑**(per Decision #21 / #25 / #26 / #27 lock)
8. **不动 `pda_engine` → `market_structure` 迁移**(ADR-009 已 spec,顺序为 ADR-009 先于本 ADR)

---

## §11 Success Criteria(本 ADR spec 阶段;实施阶段 criteria 见 §4 各 Phase Acceptance)

本 ADR 只是 spec,以下为 **spec 自身的 DoD**(实施 criteria 在 §4 各 Phase):

- [x] §1 Hatchet 调研:版本号(engine v0.86.3 / SDK v1.33.3)/ 成熟度(7.1k stars / 2024 launched)/ production user 5 个(Greptile / Moonhub + 3 anecdotal,gap 已诚实标记)
- [x] §3 mapping plan:7 stage(detection / detector / bias / setup / confluence / state_machine / risk+order)每个的 input/output schema + retry policy + timeout + concurrency
- [x] §4 9-phase migration:每 phase scope + acceptance + risk + 责任 agent
- [x] §5 Risk + Open Questions:10 OQ + 10 R
- [x] §6 Triggers + Schedule:5 触发条件 + Phase 11+ milestone
- [x] §7 Alternatives:Hatchet / Temporal / Prefect / Celery / self-impl 5 选项矩阵 + 详细评估
- [x] §8 References:50+ URL(明显超过 ≥ 8 要求)
- [x] 总行数 ≥ 600(本文件 wc -l 约 700 行)
- [x] pledge echo 在文首

---

**End of ADR-010**.
