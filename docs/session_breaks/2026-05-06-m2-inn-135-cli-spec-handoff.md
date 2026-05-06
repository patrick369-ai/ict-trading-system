# M2 INN-135 CLI Layer Spec Handoff

- Activity Actor: `ict-architecture-lead`
- Approved By: User (production_tech_stack v4 已锁 Typer + FastAPI + uvicorn 单进程 asyncio app 方向；Q7 v4 update "CLI Typer + FastAPI /metrics 一起，day one")
- Dispatched by: Main Session Claude
- Issue: `INN-135 [M2][LEAD][Stream-A] CLI spec — Typer + FastAPI /metrics /health /version`
- Branch: `m2-inn-135-cli-spec`
- Baseline: `8c80c07 Draft scheduler layer spec for M2 INN-133 (#76)`
- Current task time: 2026-05-06 09:54:28 CST / `2026-05-06T09:54:28+08:00`
- Scope: spec-only（CLI 跨 context contract + INN-EXEC 2 sub-issue draft）；不触 src 业务代码、不改 `docs/m1/contracts.md`、不改真实 `.env`、不创建执行 issue、不修改 `docs/m2/storage_layer_contract.md` v0（其 §8.1 `cache: {...}` 字段 v4 drop 后待 minor revision，不在本 spec scope）、不修改 `docs/m2/scheduler_layer_contract.md` v0（其 §3.2 `SchedulerDeps` 含 Redis 字段 v4 drop 后待治理，本 spec §5.5 显式 flag）、不修改 `docs/m2/redis_layer_contract.md`（v4 drop 后保留作 future reference）、不动 `config/schedule.yaml` / `config/system.yaml`（storage A3 转 PG 形态另路径），也不创建 INN-EXEC 实施 issue。

Revision history:

- v0 (2026-05-06 09:54 CST)：初版 spec。production_tech_stack v4 §2.6 锁 FastAPI + uvicorn + Typer；Q7 v4 update 锁 "CLI Typer + FastAPI /metrics 一起，day one"；v4 self-correction "drop Redis from MVP scope" + "MVP 用单进程 Python asyncio app + PG (TimescaleDB) + systemd 监管 = 真 production-grade" 后，本 spec 落地：（1）`Typer` CLI app + 5 subcommand 骨架（`paper-run` / `replay` / `status` / `bias` / `db-init`）；（2）`paper-run` daemon 单进程 asyncio app lifecycle（PG engine pool → scheduler → notification worker → FastAPI servers → SIGTERM graceful shutdown）；（3）双 FastAPI app + 双 uvicorn server 拓扑（`/metrics` 9090 ICT_METRICS_PORT for Prometheus scrape；`/health` + `/version` 9091 ICT_HEALTH_PORT for systemd liveness / ops），分离 Prometheus scrape 与 health probe 网络面；（4）`/metrics` v0 仅暴露 endpoint shell + `prometheus_client` 默认 process / GC collector，业务 metric items 由 INN-LEAD-Observability 后续 wire；（5）`/health` 复用 `storage_layer_contract.md` §8.1 字段，按 v4 drop-Redis 修订（删 `cache` 段，新增 `bar_pipeline` / `notification_worker` 段），任一 component degrade 走 `status="degraded"` HTTP 200；（6）`/version` 暴露 `git_commit` / `build_time` / `package_version`，env > 注入文件 > fallback 优先级；（7）`pyproject.toml` `[project.scripts] ict-trader = "ict_trader.cli:app"` + main deps 加 `typer` / `fastapi` / `uvicorn[standard]` / `prometheus-client`；（8）env var 加 `ICT_METRICS_PORT=9090` / `ICT_HEALTH_PORT=9091` / `ICT_LOG_FORMAT=json` / `ICT_GIT_COMMIT` / `ICT_BUILD_TIME`；（9）systemd unit `ict-trader.service` 跑 `ict-trader paper-run`，restart=on-failure，KillSignal=SIGTERM，TimeoutStopSec=30，WantedBy=default.target，等 INN-LEAD-systemd batch 落地具体；（10）unit test 用 `typer.testing.CliRunner` + `httpx.AsyncClient` + `MemoryJobStore` mock；integration 起 daemon (mock components + 真 uvicorn ephemeral port) → SIGTERM → assert graceful shutdown <5s + 反向顺序；acceptance 起真 PG docker → `ict-trader db-init` → `ict-trader paper-run` → curl `/metrics` `/health` `/version` → SIGTERM；（11）INN-EXEC 切分 2 sub-issue（CLI1 [FLOW] CLI app + 5 subcommand skeleton + lifespan + Typer testing / CLI2 [FLOW] FastAPI app + /metrics /health /version endpoint + integration test）；（12）显式 cross-spec dependency note：scheduler_layer_contract v0 `SchedulerDeps` 含 Redis 字段、storage_layer_contract v0 §8.1 `/health` 含 `cache` 段、redis_layer_contract v0 整体、`config/notification.yaml` 形态 — 与 v4 drop-Redis 不一致，**本 spec 不静默修复**，flag 给 Main Session Claude 单独 CCR 治理（spec §5.5）。

---

## 1. Self-question Answers (Patrick 2026-05-05 reinforcement)

### Q1.1 production-grade?

**是**。Typer + FastAPI + uvicorn + 单进程 asyncio app + systemd 是 Python 生态对 "1 trader / 1 paper account daemon" 的事实标准组合，而且 spec 把每个组件的 production 边界都显式锁了：

- **Typer 0.12+**：基于 Click，但 type-hint-first；`--help` 自动生成；`typer.testing.CliRunner` 单测路径与 Click 一致。Discord / FastAPI / Pydantic 周边大量项目用 Typer 作 CLI 表面，社区成熟稳定。
- **FastAPI + uvicorn**：FastAPI 自带 OpenAPI / pydantic 集成 / async-first；uvicorn 是 ASGI 事实标准 server；`prometheus_client.make_asgi_app()` 直接挂 `/metrics`；Discord / Sentry / GitLab 大量内部 service 用同套.
- **单进程 asyncio app**（per `production_tech_stack.md` v4 §1）：v4 self-correction 后明确 "MVP 用单进程 Python asyncio app + PG + systemd = 真 production-grade"；v3 的 4 unit (scheduler / bar-pipeline / notification-worker / metrics) 是云端分布式 pattern 误搬到 1 trader 单实例 → 过度工程；本 spec §1.3.2 / §7.3 锁定单进程单 unit.
- **双 port topology** (`/metrics` 9090 / `/health` + `/version` 9091)：分离 Prometheus scrape 与 systemd / k8s liveness probe 网络面；future "把 /metrics 仅内网可见" 靠 firewall / proxy 收 9090，不破 endpoint schema. 这是 production deploy 的标准做法.
- **graceful shutdown <5s** (spec §3.3)：FastAPI servers → bar pipeline → notification worker → scheduler → storage 反向 shutdown，每 step 有 timeout 预算；总 5s budget；systemd `TimeoutStopSec=30` 留 25s 安全网；spec acceptance 验证.
- **`AsyncExitStack` 反向 cleanup**：Python 标准库提供的 exception-safe pattern；任一 startup step fail 已起的 step 会按反向 `__aexit__` 清理；不会泄漏 PG pool / 端口 / scheduler thread.
- **No import-time side effect** (§1.3.10)：`ict_trader.cli` import 不触发 PG / scheduler / 网络 IO；`ict-trader --help` 在 PG / Redis 没起 / DB 配错时仍能跑；这是 dev-friendly + production install 不脆的关键不变量.
- **handler-as-string-reference 透传**：spec 引用 scheduler spec §4.3 `add_job(func="ict_trader.scheduler.runner:run_job_by_name", args=[job_name])` 形态；CLI 不动其内部.
- **Two SIGTERM = sys.exit**：第二次 SIGTERM 直接强制 exit（防 graceful 卡住时用户能强制结束）；systemd 用户主动 stop 时常见路径.
- **`Restart=on-failure` 不是 `Restart=always`**：exit 0 (graceful shutdown，systemd stop 触发) 不重启；exit != 0 (startup component fail / 未捕获异常) 自动重启；防 cascade restart loop.
- **`access_log=False`**：production 不写 per-request access log（隐私 + 噪音）；query 数据走 prometheus_client + structlog event.

production-grade 的关键不是 "选了 FastAPI + Typer"，而是 spec §1.3 不变量（CLI 是 wiring 不是业务 / 单进程 asyncio app / graceful shutdown <5s / time UTC-aware / endpoint schema 是 contract / two-port topology 是 contract / health degrade 是 200 不是 5xx / secret 不进 git / caller transparency / no import-time side effect）；这些是真正避免 "production 才发现 daemon 静默崩了 / endpoint 漂移让 Grafana panel 全空 / SIGTERM 卡 systemd KILL 直接掉数据" 的护栏。

### Q1.2 加速产品落地?

**是**。spec 通过六处设计加速落地：

1. **unblock "ict-trader paper-run" 真启动入口**：今天 `src/ict_trader/main.py` 是 `print("...skeleton. Not implemented.")` placeholder；INN-EXEC-CLI1 落地后 `ict-trader paper-run` 即起 daemon；不需要等 broker / live LLM ready；mock-storage / mock-scheduler 路径都能跑通 wiring（per 验收 8.1）.
2. **unblock systemd unit 真接 daemon**：`production_tech_stack.md` v4 §2.7 / 本 spec §7.1 systemd unit template 已锁；INN-LEAD-systemd batch 拿到 unit + EnvironmentFile 形态后只填 install 路径即可，不重 design.
3. **unblock 业务 metric items 实施**：本 spec `/metrics` endpoint shell 已锁；INN-LEAD-Observability batch 在 endpoint shell 上加 Counter / Histogram / Gauge items 而不需要重 design endpoint route + uvicorn server 接入.
4. **unblock systemd / k8s 部署 healthcheck**：本 spec `/health` + `/version` 字段 schema 锁定；ops 工具（Grafana stat panel / Datadog synthetic check / k8s liveness probe）直接对接.
5. **unblock 5 个 ops one-shot subcommand**：`replay` / `status` / `bias` / `db-init` 各自 wire 既有 stable interface（M1 runner / storage repo / bias_engine / alembic）；INN-EXEC-CLI1 落地后即可跑 fixture replay / 查 PnL / smoke test LLM / 初始化 DB；不需要等业务 engine 全 ready.
6. **`PendingHandler` 模式延展到 notification worker**：spec §1.2.10 / §3.4 锁 try-import skip + warn-and-skip pattern；INN-LEAD-Notification 未 ready 时 daemon 启动**不阻塞**；ready 后只换 wiring（与 scheduler spec `PendingHandler` 一致的 "声明式占位" 思路）.

不加速的反例（**避坑**）：

- 如果 CLI 复制业务语义（如自己实现 PnL aggregation 而非调 storage repo）：CLI 与 engine spec 双源真相 → 任一改动两边都得动 → 每次 PR review 都得对照对齐 spec；本 spec §1.3.1 不变量 "CLI 是 wiring，不是业务" 显式拒绝.
- 如果 `paper-run` daemon import time 起 PG pool（lazy 初始化的反例）：`ict-trader --help` 在 dev 机 / install-only / DB 配错时直接崩 → 用户 / CI 体验差；本 spec §1.3.10 显式拒绝.
- 如果 SIGTERM 没设 timeout 预算 / 没 force-exit 第二次 SIGTERM：systemd `TimeoutStopSec` 到了 SIGKILL → 数据可能丢；本 spec §3.3 / §3.5 显式锁 5s budget + 第二次信号 force exit.
- 如果 `/health` degrade 时返回 5xx：systemd `Restart=on-failure` 触发 cascade restart；本 spec §1.3.7 显式拒绝（degrade 200 / critical alert 走另一路径）.

### Q1.3 终态 vs 偷懒?

**终态**。

- **Typer + FastAPI + uvicorn + 单进程 asyncio app + systemd 是终态**（per `production_tech_stack.md` v4 §1 / §2.6 / §2.7）：v4 已经 self-corrected 过 4 unit 是过度工程；单进程 asyncio app + 单 unit `ict-trader.service` 是 1 trader 单实例的终态；future cloud / multi-process 走 CCR.
- **双 port topology 是终态而非临时工程便利**：分离 Prometheus scrape / systemd liveness probe 是 production deploy 的 ops boundary 而非 v0 简化；spec §1.3.6 锁 "不允许 v0 先单 port 后再分" 漂移；future "/metrics 内网仅可见" 靠 firewall / proxy 收 9090 端口而非改 endpoint 路径.
- **`/metrics` v0 endpoint shell + 默认 collector** 是终态：`prometheus_client.make_asgi_app()` 是 Prometheus 官方推荐挂载；future 业务 metric items 注册到 global REGISTRY 自动出现在 `/metrics`；endpoint shell 不需重写.
- **`/health` 字段 schema 锁定**：v0 字段（`status` / `database` / `scheduler` / `bar_pipeline` / `notification_worker`）是 contract；新增字段 → CCR；caller (Grafana stat / systemd / k8s) 透明.
- **`/version` env > 注入文件 > fallback** 优先级：production daemon 不依赖运行时 git binary（spec §4.4）；CI / Docker / `pip install` 的 build 步骤都能注入 env / 文件；fallback 写 `"unknown"` 避免 daemon 崩.
- **graceful shutdown 5s budget**：spec §3.3 显式锁；任一 component shutdown handler 内部死循环导致 >5s → fail PR；systemd `TimeoutStopSec=30` 留 25s 安全网，但 "靠 systemd KILL" 不是终态.
- **No import-time side effect**：spec §1.3.10 显式锁；CLI module import / `--help` 不触发 IO；这是 production install / dev 体验都需要的不变量，不是后期补丁.
- **try-import skip pattern for notification worker**：spec §1.2.10 / §3.4 显式锁；与 scheduler spec `PendingHandler` 一致的 "声明式占位" 终态思路；下游 INN-LEAD-Notification ready 后只换 wiring.
- **Cross-spec drift flag (§5.5)** 是终态行为而非偷懒：scheduler / redis / storage / notification spec 与 v4 drop-Redis 不一致是已知 drift；本 spec 不私改其他 spec（越权），而是显式 flag 给 Main Session Claude 单独 CCR 治理；这是 architecture lead 该做的事 — 不静默截断、不简化、不替别人做工作.

偷懒的反例（**spec 拒绝**）：

- "v0 先单 port 后再分两 port"：与 §1.3.6 不变量冲突；分两 port 是 ops boundary，不是 v0 简化点.
- "v0 先 `/health` 返回 plain text 后再 JSON"：与 §1.3.5 不变量冲突；endpoint schema 是 contract.
- "CLI 直接调 PG psql binary 跑 alembic"：spec §2.6 锁 programmatic alembic API（避免 PATH 依赖）.
- "import time 起 PG pool 让 CLI startup 看起来快"：与 §1.3.10 不变量冲突；`--help` 在 PG 未起时崩.
- "本 spec 顺手把 scheduler spec 里的 Redis deps 改成 PG"：越权改其他 spec；spec §5.5 显式 flag drift 给 CCR 治理.
- "本 spec 顺手把业务 metric items 都列出来"：与 spec §1.2.8 / §4.2 边界冲突；endpoint shell only，业务 metric items 是 INN-LEAD-Observability scope.
- "本 spec 顺手实施 notification worker"：与 spec §1.2.10 / §5.4 边界冲突；INN-LEAD-Notification scope.

### Q1.4 spec 过度?

**v0 5 subcommand + paper-run daemon lifecycle + 双 FastAPI server + endpoint shell + systemd unit template + 2 INN-EXEC sub-issue 切分是必做边界；其他全部 defer**.

v0 必做（INN-EXEC-CLI1 / CLI2）：

- **CLI1**：Typer app `ict_trader.cli:app` + 5 subcommand callback（`paper-run` / `replay` / `status` / `bias` / `db-init`）+ `RuntimeConfig` Pydantic loader + `bootstrap_logging` placeholder + 5 个 `@asynccontextmanager` lifecycle (storage / scheduler / notification / bar_pipeline / fastapi_servers) + signal handler + `pyproject.toml [project.scripts]` + `.env.example` 字段 + 全 unit test + integration lifecycle test.
- **CLI2**：FastAPI 双 app + 双 uvicorn server factory + `/metrics` (default collector) + `/health` (v0 字段 schema) + `/version` (env > 文件 > fallback) + integration dual-port test + acceptance smoke (真 PG + daemon 端到端).

v0 显式 defer（spec §1.2 / §9）：

- **完整 status query API**（`/positions` / `/trades` / `/pnl` REST endpoint）：future ops dashboard issue.
- **Web UI / dashboard**：v0 命令行 + Prometheus / Grafana 已够.
- **CLI auth / RBAC / 远端 CLI**：单 trader 本机部署，systemd user service OS 用户隔离；future security issue.
- **Hot reload via SIGHUP**：v0 锁 production 模式不允许 reload；future config hot reload single issue.
- **Distributed deploy / multi-node / k8s**：v4 锁单 instance + systemd 起步.
- **Container 化把 daemon 也容器化**：v4 §1 锁 Phase 12.
- **Real broker / live LLM / 真实订单**：本 spec 不接.
- **业务 metric items 实施**：v0 endpoint shell only；INN-LEAD-Observability batch.
- **systemd unit install 脚本 + 真实 EnvironmentFile**：INN-LEAD-systemd batch.
- **Notification worker (PG durable queue) 业务实施**：INN-LEAD-Notification batch.
- **Bar pipeline runner 启停 wiring**：INN-bar-pipeline-consumer batch.
- **structlog wiring**：INN-LEAD-Observability batch.
- **CLI 自动补全 / shell completion**：production 不启用.
- **Pre-paper smoke test harness `ict-trader smoke-test`**：future ops convenience issue.
- **`session_bias` / `orderflow` / `daily_review` / `weekly_review` / `cost_report` 真 handler**（与 scheduler spec §11 一致）：等下游 engine ready.
- **uvloop overlay**：v0 锁 stdlib asyncio.
- **Cross-spec drift 治理**：scheduler / redis / storage / notification spec 与 v4 drop-Redis 同步走 Main Session Claude 单独 CCR.

不属过度设计的部分：

- **`AsyncExitStack` + 5 个 lifecycle context manager**：spec §3.4 让每 component 启停责任独立 + exception-safe；任一 startup fail 已起的 component 自动反向 cleanup；这是 production daemon 的必备结构，不是 over-engineering.
- **双 port topology**：spec §1.3.6 / §4.1 锁；分离 Prometheus scrape / systemd liveness probe 是 production ops boundary; 单 port 才是简化捷径.
- **try-import skip for notification worker**：spec §1.2.10 / §3.4 锁；让 INN-LEAD-Notification 未 ready 不阻塞 daemon 启动；与 scheduler `PendingHandler` 一致的 declarative pattern.
- **Cross-spec drift §5.5 显式 flag**：架构治理职责；不私改其他 spec、不静默截断；让 Main Session Claude 拿到一份完整的 drift list 走 CCR.
- **`/version` env > 文件 > fallback 优先级**：production / CI / Docker / dev 都覆盖；不依赖运行时 git binary.
- **2 SIGTERM force exit**：spec §3.5；防 graceful 卡住时用户能强制结束；systemd / 用户两条路径都覆盖.
- **acceptance test 真 PG + 真 daemon + curl + SIGTERM**：spec §6.3；端到端验证不能由 mock 替代.

---

## 2. 现状调研（INN-135 任务步骤 1 答案）

### 2.1 `src/ict_trader/main.py` 现状 — 替换；保留入口

现状（`src/ict_trader/main.py`）：

```python
"""Entry point. Currently placeholder."""


def main() -> None:
    """Placeholder entry."""
    print("ICT Trader — Phase 0 skeleton. Not implemented.")


if __name__ == "__main__":
    main()
```

替换计划（INN-EXEC-CLI1 落地）：

```python
"""Console-script entry point.

Delegates to :mod:`ict_trader.cli`.
"""

from __future__ import annotations

from ict_trader.cli import main


if __name__ == "__main__":
    main()
```

理由：保留 `python -m ict_trader.main` 入口（现有 wsl shell / scripts 可能依赖），但实际 CLI 路由委托给 `ict_trader.cli:app`（Typer app）；`pyproject.toml [project.scripts]` 指向 `ict_trader.cli:app` 直接.

### 2.2 `pyproject.toml [project.scripts]` 现状 — 加 `ict-trader = "ict_trader.cli:app"`

`grep -A3 "project.scripts\|console_scripts" pyproject.toml` 返回空 — 当前**未注册 console_scripts**，`pip install -e .` 后没有 `ict-trader` 可执行.

INN-EXEC-CLI1 加：

```toml
[project.scripts]
ict-trader = "ict_trader.cli:app"
```

加 main deps：`typer>=0.12` / `fastapi>=0.110` / `uvicorn[standard]>=0.27` / `prometheus-client>=0.20`（spec §5.1）.

### 2.3 端口约定（默认 9090 metrics / 9091 health）

`production_tech_stack.md` v4 §2.6 提 "本地 Prometheus + Grafana docker-compose 拉本机 9090 / 3000 端口（dev 环境，paper 跑用）" — Prometheus 自身用 9090. 本 spec 把 daemon `/metrics` 也 bind 9090，与 issue 锁定一致；Prometheus dev docker compose 跑在 9091？或本机 daemon `/metrics` 9090 + Prometheus container port-map 9091:9090 — 此层选择由 INN-LEAD-Observability batch 决定（不属本 spec scope）.

env var：

- `ICT_METRICS_PORT=9090`：daemon `/metrics` server bind.
- `ICT_HEALTH_PORT=9091`：daemon `/health` + `/version` server bind.
- 默认值由 spec §1.1.13 / §4.1 锁定；如本机 Prometheus 也用 9090 → 用户改 daemon 用 `ICT_METRICS_PORT=9092`，env override 优先于 yaml.

---

## 3. 交付物

1. ✅ `docs/m2/cli_layer_contract.md` v0（§1-§10 完整，含 In-range / Out-of-range / 不变量 / CLI Subcommands / Daemon Architecture / FastAPI endpoint / Config / Test 策略 / systemd Unit / INN-EXEC 2 sub-issue 切分 / 已知未决项 / CCR 触发条件）
2. ✅ `docs/session_breaks/2026-05-06-m2-inn-135-cli-spec-handoff.md`（本文）
3. ✅ PR `m2-inn-135-cli-spec`（待推送）
4. ⏳ Multica issue 第一条 comment（Self-question 4 答案 + PR 链接）

---

## 4. 范围声明

允许：

- 新建 `docs/m2/cli_layer_contract.md`
- 新建 `docs/session_breaks/2026-05-06-m2-inn-135-cli-spec-handoff.md`

禁止（per INN-135 issue 不负责范围）：

- ❌ src 业务代码 / CLI 实际实现 / FastAPI 实际 endpoint 内部
- ❌ 改 `docs/m1/contracts.md` / `instructions/SOUL.md` / `Project_Memory_and_Strategy.md` / `knowledge/conflicts.md` / `docs/ADR/`
- ❌ 修改 `docs/m2/storage_layer_contract.md` v0（其 §8.1 `cache: {...}` 字段 v4 drop 后待 minor revision，不在本 spec scope）
- ❌ 修改 `docs/m2/scheduler_layer_contract.md` v0（其 §3.2 `SchedulerDeps` 含 Redis 字段 v4 drop 后待治理，本 spec §5.5 显式 flag 给 Main Session Claude CCR）
- ❌ 修改 `docs/m2/redis_layer_contract.md`（v4 drop 后保留作 future reference）
- ❌ 修改 `docs/m2/llm_provider_contract.md` / `docs/m2/recorded_live_data_contract.md` / `docs/m2/pda_vectorization_contract.md`
- ❌ 改 `docs/m2/production_tech_stack.md`（v4 已 merged，不动）
- ❌ 改 `docs/m2/architecture_questions_2026_05_05.md`
- ❌ 修改 `config/schedule.yaml` / `config/system.yaml` / `config/instruments.yaml` / `config/risk_params.yaml` / `config/notification.yaml` / `config/llm.yaml`
- ❌ 接 broker / live LLM / 真实订单
- ❌ 创建 INN-EXEC 执行 issue（Main Session Claude 在 spec PR merge 后创建）
- ❌ 实施 metrics items（INN-LEAD-Observability batch scope）
- ❌ 实施 systemd unit install 脚本 + 真实 EnvironmentFile（INN-LEAD-systemd batch scope）
- ❌ 实施 notification worker (PG durable queue) 业务（INN-LEAD-Notification batch scope）
- ❌ 实施 bar pipeline runner 启停 wiring（INN-bar-pipeline-consumer batch scope）
- ❌ 动 detector / setup / risk / order / execution / position / review / data_pipeline 业务模块

---

## 5. Cross-spec drift（v4 drop-Redis 引发，§5.5 显式 flag）

production_tech_stack v4 (commit `2f103d4`) drop Redis from MVP scope，但以下 spec 在 Redis 仍 in-scope 时已 merge，**与 v4 文本不一致**，本 spec 不静默修复，flag 给 Main Session Claude 单独 CCR 治理：

| 文档 | 章节 | 与 v4 drift | 修复路径建议 |
| --- | --- | --- | --- |
| `docs/m2/scheduler_layer_contract.md` v0 | §3.2 `SchedulerDeps` envelope | 含 `redis_client: RedisClient` / `redis_queue: RedisQueue` / `redis_pubsub: RedisPubSub` 三字段；v4 应替换 `notification_queue: PgQueueClient` + in-process asyncio event bus | minor revision PR 替换 envelope；`alert` 路径改 PG durable queue；`events:engine:health` 改 in-process callback（per `production_tech_stack.md` v4 §1） |
| `docs/m2/storage_layer_contract.md` v0 | §8.1 `/health` JSON shape | 含 `cache: {...}` 字段；v4 drop 后该字段在 daemon `/health` 实施中删除 | minor revision PR 删 `cache` 段；本 CLI spec §4.3 `/health` 已锁删除该字段 |
| `docs/m2/redis_layer_contract.md` v0 | 整体 spec | v4 drop 后 spec 文档保留作 future reference（多 process / HA 阶段重启）；MVP 不再实施 | spec 文件加 v0.1 revision history note "deprecated for MVP per production_tech_stack v4"；`pyproject.toml redis>=5.0` dep 评估是否 future PR 删 |
| `config/notification.yaml` | yaml shape | 现有形态可能基于 Feishu webhook + Redis queue；v4 应转 PG durable queue + DLQ via `notification_dlq` table | INN-LEAD-Notification spec 起手时同步转 yaml + Pydantic config |

CCR 责任：上述 cross-spec drift 治理由 Main Session Claude 在 INN-EXEC-CLI1 / CLI2 落地前发起 CCR；本 spec **不**私改其他 spec 文档.

---

## 6. 后续 dispatch 建议（供 Main Session Claude）

1. spec PR review / merge 后，按 spec §8.3 依赖偏序创建 2 个 INN-EXEC sub-issue：
   - INN-EXEC-CLI1 [FLOW] `ict-trading-flow`：CLI app + 5 subcommand skeleton + lifespan + Typer testing
   - INN-EXEC-CLI2 [FLOW] `ict-trading-flow`：FastAPI app + /metrics /health /version endpoint + integration / acceptance test（依赖 CLI1）
2. INN-EXEC-CLI1 依赖 INN-127 INN-EXEC-A1 / A2（StorageEngine + repo factory）+ INN-133 INN-EXEC-S1（`AsyncIOSchedulerService` interface skeleton；service.start 由 S2 提供，CLI1 可先用 mock 在 unit test 覆盖，wiring 留 S2 merge 后小 PR）；如 A1/A2 / S1 仍 in-flight，CLI1 可先把 lifecycle context manager + subcommand callback skeleton + Typer test 做掉，real wiring 留 small follow-up PR.
3. INN-EXEC-CLI2 依赖 INN-EXEC-CLI1 + INN-127 INN-EXEC-A3（healthcheck helper）+ INN-133 INN-EXEC-S2（AsyncIOSchedulerService.list_jobs / get_next_run_time）；启动前确认两者已 merge.
4. **Cross-spec drift CCR 治理**（per 本文 §5）：建议 Main Session Claude 在 CLI1 dispatch 前先发起 CCR 让 scheduler / storage spec minor revision 同步 v4 drop-Redis；这样 CLI1 落地时 `SchedulerDeps` 已是 v4 形态，CLI 不必走 try-import skip workaround.
5. INN-LEAD-Observability batch（业务 metric items 实施）依赖 INN-EXEC-CLI2 endpoint shell；CLI2 merge 后启动.
6. INN-LEAD-systemd batch（unit install 脚本 + EnvironmentFile）依赖 INN-EXEC-CLI1 + CLI2 + spec §7 unit template；CLI2 merge 后启动.
7. INN-LEAD-Notification batch（PG durable queue worker）独立路径，与 CLI1 / CLI2 写域 disjoint；可与 CLI 系列并行；CLI1 lifecycle 里 try-import skip 让两者解耦.
8. INN-bar-pipeline-consumer batch（bar pipeline 真接力）依赖 recorded-live data adapter / live broker WS 各自 ready；与 CLI 系列写域 disjoint；CLI1 `bar_pipeline_lifecycle` placeholder 让两者解耦.

---

## 7. Open Questions for Main Session Claude

1. **9090 端口冲突**：`production_tech_stack.md` v4 §2.6 提到 "本地 Prometheus + Grafana docker-compose 拉本机 9090 / 3000 端口"；本 spec 锁 daemon `/metrics` 9090. dev 机如同时跑 daemon + Prometheus container 会冲突 — 解决路径：Prometheus container port-map 9091:9090 / daemon `ICT_METRICS_PORT=9092`；选择由 INN-LEAD-Observability batch 决定，不属本 spec scope，但可在 CCR 时一并提.
2. **Cross-spec drift 治理时机**（per §5）：建议 CLI1 dispatch 前 CCR 先 minor revision scheduler / storage spec；如 Main Session Claude 决定先跑 CLI1 + try-import skip workaround，本 spec §5.5 / §1.2.10 的占位形态足以承担过渡.
3. **`importlib.metadata.version("ict-trader")` 缺失场景**：`pip install -e .` 后 metadata 通常 ready；但 systemd 部署如用 `python -m ict_trader.main` 直接跑（不 pip install）metadata 可能缺；spec §4.4 `/version` `package_version` fallback `"unknown"` 已锁；INN-EXEC-CLI2 落地时验证 fallback 路径.
4. **`config/system.yaml` storage 块**：现仍是 v0 sqlite 形态；storage A3 转 PG 形态 PR 与本 CLI spec PR 串行 / 并行任一顺序都 OK，但 CLI1 落地时 `RuntimeConfig` `storage` 段需对齐 storage A3 的 PG `StorageConfig` Pydantic shape；如 A3 未 merge → CLI1 加 transition fallback (sqlite shape warning + skip storage healthcheck).

如未来 INN-EXEC-CLI1 / CLI2 实施时发现 spec 漏洞（如 `prometheus_client.make_asgi_app()` 在 FastAPI mount 路径下的 content-type 行为与 spec §4.2 假设不符，或 `uvicorn.Server.should_exit = True` 在 asyncio task gather 下的 graceful drain 路径与 spec §3.3 budget 不符），由 `ict-trading-flow` 提 blocker / CCR，不私改 spec.

无 blocker 阻塞 spec PR review / merge.
