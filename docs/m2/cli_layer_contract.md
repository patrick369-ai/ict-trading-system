# M2 CLI Layer Contract

- Activity Actor: `ict-architecture-lead`
- Approved By: User (production_tech_stack v4 已锁 Typer + FastAPI + uvicorn 单进程 asyncio app 方向；Q7 v4 update "CLI Typer + FastAPI /metrics 一起，day one")
- Dispatched by: Main Session Claude
- Source: `docs/m2/production_tech_stack.md` v4 §1 / §2.6 / §3 / §4 / §6 / §7（commit `2f103d4`）；`docs/m2/architecture_questions_2026_05_05.md` §Q7（CLI / API mode）；`docs/m2/storage_layer_contract.md` v0 §3 / §8（PR #78，merged at `62f44f1`）；`docs/m2/scheduler_layer_contract.md` v0 §3 / §9（PR #76，merged at `8c80c07`）；`src/ict_trader/main.py`（placeholder）；`pyproject.toml`（无 `[project.scripts]`）；`config/system.yaml`（v0 sqlite，待 storage A3 迁移）；`config/schedule.yaml`（v0 已 ready，scheduler spec §2.2 mirror）。
- Investigation baseline: `8c80c07 Draft scheduler layer spec for M2 INN-133 (#76)`
- Current task time: 2026-05-06 09:54:28 CST / `2026-05-06T09:54:28+08:00`
- Status: Draft v0 for `INN-135`. spec-only；INN-EXEC 实施由 Main Session Claude 创建并指派 `ict-trading-flow`.

Revision history:

- v0 (2026-05-06 09:54 CST)：初版 spec。production_tech_stack v4 §2.6 锁 FastAPI + uvicorn + Typer；Q7 v4 update 锁 "CLI Typer + FastAPI /metrics 一起，day one"；v4 self-correction "drop Redis from MVP scope" + "MVP 用单进程 Python asyncio app + PG (TimescaleDB) + systemd 监管 = 真 production-grade" 后，本 spec 落地：（1）`Typer` CLI app + 5 subcommand 骨架（`paper-run` / `replay` / `status` / `bias` / `db-init`）；（2）`paper-run` daemon 单进程 asyncio app lifecycle（PG engine pool → scheduler → notification worker → FastAPI servers → SIGTERM graceful shutdown）；（3）双 FastAPI app + 双 uvicorn server 拓扑（`/metrics` 9090 ICT_METRICS_PORT for Prometheus scrape；`/health` + `/version` 9091 ICT_HEALTH_PORT for systemd liveness / ops），分离 Prometheus scrape 与 health probe 网络面；（4）`/metrics` v0 仅暴露 endpoint shell + `prometheus_client` 默认 process / GC collector，业务 metric items 由 INN-LEAD-Observability 后续 wire；（5）`/health` 复用 `storage_layer_contract.md` §8.1 字段（`database` / `cache` / `scheduler`），v4 删 `cache` 段落（drop Redis），新增 `bar_pipeline` / `notification_worker` 段；（6）`/version` 暴露 `git_commit` / `build_time`（build-time 注入或 fallback `importlib.metadata`）；（7）`pyproject.toml` `[project.scripts] ict-trader = "ict_trader.cli:app"` + `dev` extras 加 `typer` / `fastapi` / `uvicorn` / `httpx`；（8）env var 加 `ICT_METRICS_PORT=9090` / `ICT_HEALTH_PORT=9091` / `ICT_LOG_FORMAT=json` / `ICT_GIT_COMMIT` / `ICT_BUILD_TIME`；（9）systemd unit `ict-trader.service` 跑 `ict-trader paper-run`，restart=on-failure，WantedBy=default.target，等 INN-LEAD-systemd batch 落地具体；（10）unit test 用 `typer.testing.CliRunner` + `httpx.AsyncClient` + `MemoryJobStore` mock；integration 起 daemon (mock storage / scheduler) → SIGTERM → assert graceful shutdown <5s；（11）INN-EXEC 切分 2 sub-issue（CLI1 [FLOW] CLI app + 5 subcommand skeleton + lifespan + Typer testing / CLI2 [FLOW] FastAPI app + /metrics /health /version endpoint + integration test）；（12）显式 cross-spec dependency note：scheduler_layer_contract v0 `SchedulerDeps` 含 `redis_client` / `redis_queue` / `redis_pubsub`，与 v4 drop-Redis 不一致，**本 spec 不静默修复**，flag 给 Main Session Claude 单独 CCR 治理（spec §5.5）。

---

本文是 CLI / process-supervision 跨 context contract — 它把 `ict-trader` 二进制定位为单进程 asyncio app 的稳定入口（Typer CLI），并将 paper-trading daemon 的 lifecycle、observability HTTP 端面（FastAPI `/metrics` `/health` `/version`）、systemd unit 形态、env var 约定、graceful shutdown 不变量统一锁定。本 spec 不替代 `docs/m1/contracts.md`（M1 domain contracts），不替代 `docs/m2/storage_layer_contract.md`（DB engine / repo / migration / health 段落），不替代 `docs/m2/scheduler_layer_contract.md`（`AsyncIOSchedulerService` lifecycle / handler / listener / metrics），不替代 `docs/m2/llm_provider_contract.md`（LLM provider chain / cache / cost）；本 spec 引用上述 spec 的 stable interface 进行 wiring，不私改任何 contract。

CLI 是 surface area，**不是业务语义**。本 spec 只锁 subcommand 边界、daemon 启停顺序、HTTP endpoint 形态、systemd unit 模板、env var 命名空间；任何 subcommand 形态变更（新增 / 删除 subcommand、修改 flag 语义、修改 startup / shutdown 顺序、修改 endpoint 字段）必须先走 CCR。任何 subcommand 内部业务实现（如 `paper-run` 真接 broker、`bias` 真接 LLM）由对应 engine spec 控制；本 spec 只锁"CLI 把控制权交给业务模块"的拼装规则。

---

## 1. 范围与不变量

### 1.1 In-range（v0）

1. `typer>=0.12` 单 CLI app `ict_trader.cli:app`；5 个 subcommand 骨架：`paper-run` / `replay` / `status` / `bias` / `db-init`。
2. `pyproject.toml` `[project.scripts]` 加 `ict-trader = "ict_trader.cli:app"`，`pip install -e .` 后 `ict-trader --help` 可用。
3. `paper-run` daemon：单进程 asyncio app；启动顺序 PG engine pool → scheduler → notification worker → 双 FastAPI server；shutdown 反向；SIGTERM / SIGINT graceful shutdown <5s。
4. `replay` one-shot：吃 fixture path，跑 `M1BarDrivenRunner.run_pseudo_live_async`（M1 既有 entry point，本 spec 不动其内部），write-only audit / pnl 走 storage repo（per `storage_layer_contract.md` §3.3），不接 broker / live LLM；run 完 graceful exit。
5. `status` one-shot：从 PG 查最近 N（默认 10）`PositionState` lifecycle event + 当日 PnL 聚合 + open position；`--output text|json` 双格式；不启 scheduler / FastAPI / notification worker。
6. `bias` one-shot：手动触发 `daily_bias` handler 一次（dry-run for LLM smoke test）；hits cache（per LLM provider contract）；`--symbol NQ` flag；不启 scheduler / FastAPI server。
7. `db-init` one-shot：`alembic upgrade head` + verify extensions (`timescaledb` / `vector`) + verify hypertable (`market_data_candles`) + verify alembic head revision；exit code `0` 全绿，`1` 任一缺失。
8. **FastAPI 双 app + 双 uvicorn server** 拓扑：`/metrics` on `ICT_METRICS_PORT` (9090)；`/health` + `/version` on `ICT_HEALTH_PORT` (9091)；分离 scrape / probe 网络面。
9. `/metrics` v0 endpoint shell：`prometheus_client.make_asgi_app()` 暴露 default process collector / GC collector + scheduler / storage / cli 各 spec 已定义的 metric registry（CLI 不创建新 metric items；业务 metric items 由 INN-LEAD-Observability batch 落地）。
10. `/health` v0：复用 `storage_layer_contract.md` §8.1 字段，按 v4 drop-Redis 修订 — `database` 段保留；移除 `cache` 段；新增 `scheduler` / `bar_pipeline` / `notification_worker` 段；`status: healthy|degraded` 任一 down 走 `degraded` HTTP 200（不 fail）。
11. `/version` v0：`{"git_commit": ..., "build_time": ..., "package_version": ...}`；优先级 `ICT_GIT_COMMIT` env > `importlib.metadata.version("ict-trader")` fallback。
12. `pyproject.toml` deps：`typer>=0.12` / `fastapi>=0.110` / `uvicorn[standard]>=0.27` 进 main deps；`httpx>=0.27` 已在 main deps（保留，CLI test + version smoke 复用）；dev extras 不必新增（`pytest` / `pytest-asyncio` 已有）。
13. env vars：新增 `ICT_METRICS_PORT=9090` / `ICT_HEALTH_PORT=9091` / `ICT_LOG_FORMAT=json` / `ICT_GIT_COMMIT` / `ICT_BUILD_TIME`；沿用 `.env` 现有 (`POSTGRES_PASSWORD` / `DATABASE_URL` / `JOBSTORE_DATABASE_URL` / `DEEPSEEK_API_KEY` / `ANTHROPIC_API_KEY` / `GEMINI_API_KEY` / `FEISHU_BOT_WEBHOOK`)。
14. systemd unit template `deployment/systemd/ict-trader.service.template`：`ExecStart=/path/to/venv/bin/ict-trader paper-run`，`Restart=on-failure`，`RestartSec=5`，`KillSignal=SIGTERM`，`TimeoutStopSec=30`，`WantedBy=default.target`，`Environment=` 指向 `EnvironmentFile=/etc/ict-trader.env`。具体 install / 编排留 INN-LEAD-systemd batch。
15. log to stdout (JSON)；systemd / journalctl 自动接管；本 spec 不实施 `structlog.configure`（属 INN-LEAD-Observability batch）但锁定 CLI 启动时调用 `bootstrap_logging(log_format=$ICT_LOG_FORMAT)` placeholder。
16. **Test**：unit 用 `typer.testing.CliRunner` + `httpx.AsyncClient` + `MemoryJobStore` + `pytest-asyncio`；integration 起 daemon（mock `StorageEngine` / `AsyncIOSchedulerService` / notification worker）→ SIGTERM → assert graceful shutdown <5s + endpoint 全绿；acceptance 起真 PG docker → `ict-trader db-init` → `ict-trader paper-run` → curl `/metrics` `/health` `/version` → SIGTERM。
17. INN-EXEC 切分 2 sub-issue：CLI1（CLI app + 5 subcommand skeleton + lifespan + Typer testing）/ CLI2（FastAPI app + /metrics /health /version endpoint + integration test）。

### 1.2 Out-of-range（v0 不做，需要后续 CCR / issue 推进）

1. **完整 status query API**（`/positions` `/trades` `/pnl` REST endpoint）：v0 仅 `/metrics` + `/health` + `/version`；future ops dashboard 单独 issue 引入。
2. **Web UI / dashboard**：v0 命令行 + Prometheus / Grafana 拉 metrics 已够；前端不做。
3. **CLI auth / RBAC**：单 trader 本机部署，systemd user service 已经走 OS 用户隔离；无需 CLI-side auth；多用户 / 远端 CLI 走单独 issue。
4. **Hot reload / `--reload` mode**：production daemon 不允许 hot reload（uvicorn reload 模式只用 dev）；spec 锁定 production 模式 `--reload` 必须为 false；future config hot reload via SIGHUP 单独 issue。
5. **Distributed deploy / multi-node**：单 instance + systemd 起步，per `production_tech_stack.md` v4 §0；多 node 走 cloud hardening 单独 issue。
6. **Container 化 / docker compose 把 daemon 也容器化**：v4 §1 锁定 Docker deferred Phase 12；本 spec 仅 docker compose PG / 未来 Redis（v4 已 drop）；`ict-trader paper-run` 跑在 host venv + systemd。
7. **Real broker / live LLM / 真实订单**：本 spec 不接；`paper-run` flag `--broker paper-sim` 默认（broker adapter Protocol 由对应 engine spec 控制）。
8. **业务 metric items 实施**：v0 endpoint shell only；Counter / Histogram / Gauge 具体 items（`setup_decisions_total` / `trade_candidates_total` / `position_pnl_dollars` / `llm_call_latency_seconds` / `bar_processing_latency_seconds` / `engine_health` 等 per `production_tech_stack.md` §2.6）由 INN-LEAD-Observability batch 落地。
9. **systemd unit install / EnvironmentFile 真实值**：v0 给 template；具体 install 脚本 + EnvironmentFile 编排 + 4 unit batch（per `production_tech_stack.md` v3 §2.7 提到的 4 unit；v4 已合并为单 unit `ict-trader.service`）由 INN-LEAD-systemd batch 落地。
10. **Notification worker (PG durable queue consumer) 业务实施**：v4 §1 锁 PG `notification_queue` table + `SELECT FOR UPDATE SKIP LOCKED` worker pattern 替代 Redis queue；本 spec 仅引用 `notification.worker.PgQueueWorker` stable interface（`async def start() / shutdown()` form），具体 schema / worker logic 由 INN-LEAD-Notification batch 落地，**不属本 spec scope**；CLI lifecycle 通过 `try-except` import-and-skip 包裹（spec §3.4），缺失时 daemon 启动仍可工作（warn log），由 INN-LEAD-Notification ready 后再 wire。
11. **Bar pipeline runner 启停 wiring**：M1 既有 `M1BarDrivenRunner.run_pseudo_live_async` 由 `replay` subcommand 直接调；`paper-run` daemon 模式下 bar pipeline 启停由"data adapter ready 后"的接力 issue 落地，本 spec 仅占位（spec §3.4 component lifecycle 锁顺序）。
12. **Logging structlog 实施**：v0 留 `bootstrap_logging` placeholder；真实 `structlog.configure` + JSON formatter + contextvars 由 INN-LEAD-Observability batch 落地。
13. **CLI subcommand 内部业务实现**：`replay` 内部业务直接调 M1 既有 runner；`status` 内部 query 直接调 storage repo；`bias` 内部直接调 daily_bias handler；`db-init` 直接调 alembic + smoke check shell — 所有内部业务逻辑都是 wiring 现有 stable interface，**本 spec 不复制业务语义**，那是各 engine spec 的事。
14. **Process supervision 升级**（multi-instance / k8s）：v4 锁 systemd user service 起步；future cloud hardening 走 CCR。
15. **CLI 自动补全 / shell completion**：Typer 内建 `--install-completion` 留作 dev tool，v0 不做 production 配置。
16. **Pre-paper smoke test harness**（启动前 sanity check：env / db / scheduler / handler）：v0 由 `db-init` + `health_check` + `bias` 三个 subcommand 串联手动跑；future 单独 issue 引入 `ict-trader smoke-test` 一键。

### 1.3 不变量

1. **CLI 是 wiring，不是业务**：subcommand 实现只调 stable interface（`StorageEngine.from_config` / `AsyncIOSchedulerService.from_config` / `M1BarDrivenRunner.run_pseudo_live_async` / `bias_engine.daily.run_once` / 等），不定义 / 复制业务语义。换 storage / scheduler / engine 实现不应让 CLI subcommand 改。
2. **单进程 asyncio app**：`paper-run` 不 fork / 不起多 process；scheduler executor / notification worker / FastAPI servers 全部跑在同一 event loop（per `production_tech_stack.md` v4 §1 / §2.3）。
3. **Graceful shutdown <5s**：SIGTERM 收到后，CLI 在 5s 内完成 component shutdown 反向序列；超时 (`TimeoutStopSec=30` 留 systemd 安全网) 由 systemd `KILL`。spec 锁 5s 是设计目标，acceptance 验证；handler / worker 内部死循环导致超 5s 必须 fail PR。
4. **Time field 一律 timezone-aware UTC**：CLI 输出 timestamp / status JSON 时间字段全部 `datetime.now(tz=UTC).isoformat()`；CLI 接受用户输入 `--start 2026-05-06` 当 ET 时区解析（per `system.yaml.timezone`），内部转 UTC。
5. **Endpoint 字段 schema 是 contract**：`/metrics` / `/health` / `/version` 字段任何修改必须先走 CCR；`/health` 字段子集对 caller（systemd liveness / Grafana stat panel）透明。
6. **Two-port topology 是 contract**：`/metrics` 与 `/health` 必须分两 port；不允许"v0 先单 port 后再分"漂移 — 那是 ops boundary 而非工程便利。Future "把 /metrics 做内网仅可见" 需要靠 firewall / proxy 配 9090 端口而非改 endpoint 路径。
7. **Health degrade 是 200 而非 5xx**：systemd / k8s 的 liveness probe 看 HTTP status；degrade 不应触发 systemd `Restart=on-failure`（避免 cascade restart）；critical 故障由 alert 路径触发（per `scheduler_layer_contract.md` §7 + 未来 INN-LEAD-Notification）。
8. **Secret 永远不进 git**：env vars 全在 `.env`（gitignored）；CLI 不允许直接接 `--api-key` flag（必须走 env）；`/version` 不暴露任何 env var 全文，只暴露 git_commit + build_time + package_version。
9. **Caller transparency for storage / scheduler interface**：CLI 通过 stable factory `StorageEngine.from_config(...)` / `AsyncIOSchedulerService.from_config(...)` 拿 instance；不感知 SQLAlchemy / asyncpg / APScheduler 内部 SDK；换 driver / 换 jobstore（如未来 APScheduler 4 GA）不应让 CLI 代码改。
10. **No import-time side effects**：`ict_trader.cli` module import（`pip install -e .` + `ict-trader --help`）必须**不**触发 PG 连接 / scheduler 启动 / FastAPI bind / 网络 IO；所有 side effect 必须在 subcommand callback 内 lazy 触发。这是为了让 `--help` 在 PG 没起 / Redis 没起 / DB 配错 时仍能跑（dev-friendly + production install 不脆）。

---

## 2. CLI Subcommands (v0)

### 2.1 入口与帮助

`src/ict_trader/cli/__init__.py`：

```python
import typer

from ict_trader.cli.commands import (
    bias as bias_cmd,
    db_init as db_init_cmd,
    paper_run as paper_run_cmd,
    replay as replay_cmd,
    status as status_cmd,
)

app = typer.Typer(
    name="ict-trader",
    help="ICT Trading System — production paper-trading daemon + ops CLI.",
    no_args_is_help=True,
    add_completion=False,        # 明确关闭 completion install (per §1.2.15)
)

app.command("paper-run")(paper_run_cmd.run)
app.command("replay")(replay_cmd.run)
app.command("status")(status_cmd.run)
app.command("bias")(bias_cmd.run)
app.command("db-init")(db_init_cmd.run)


def main() -> None:
    """Entry point invoked by ``ict-trader`` script."""
    app()
```

`src/ict_trader/main.py` 替换 placeholder：

```python
"""Console-script entry point.

Delegates to :mod:`ict_trader.cli`.
"""

from __future__ import annotations

from ict_trader.cli import main


if __name__ == "__main__":
    main()
```

约束：

- `app` 必须 module-level singleton，便于 `pyproject.toml [project.scripts]` 直接 `ict-trader = "ict_trader.cli:app"` 引用 typer's auto entry。Typer auto-converts `app` 到 callable；亦可走 `main` 显式入口（spec §5.1 锁等价）。
- 任何 subcommand callback **不允许**在 module top level 触发 PG / scheduler / FastAPI / 网络 IO（per §1.3.10）；所有 side-effect 必须在 callback function body 内。

### 2.2 `ict-trader paper-run` (main daemon)

形态：

```
ict-trader paper-run \
    [--instrument NQ] \
    [--mode paper-sim] \
    [--config-dir config/]
```

flag 语义：

- `--instrument`：默认从 `config/instruments.yaml` 解析；MVP 单 NQ 默认。
- `--mode`：`paper-sim` (v0 唯一)；future `tradovate-paper` / `tradovate-live` 由 broker adapter spec 决定。
- `--config-dir`：默认 `config/`；测试 / 多环境用。

行为（spec §3 详）：

- 入口 → load `system.yaml` / `schedule.yaml` / `instruments.yaml` / `risk_params.yaml` / `notification.yaml` / `llm.yaml` → `bootstrap_logging` → 起 PG engine pool → scheduler → notification worker → bar pipeline placeholder → 双 FastAPI server → asyncio main loop hold（`asyncio.Future` await 一个 `shutdown_event`） → SIGTERM / SIGINT triggers `shutdown_event.set()` → 反向 shutdown → exit 0.
- 任一 component 启动 fail → emit critical log + exit 1（不让 systemd 拿到"启动成功但内部破"的状态）。

退出码：

- `0`：graceful shutdown.
- `1`：startup component failure (PG / scheduler / FastAPI bind / config validate fail).
- `137` / `143`：被 systemd / OS SIGKILL（超 `TimeoutStopSec`）；spec 不强行 catch。

### 2.3 `ict-trader replay <fixture>` (one-shot)

形态：

```
ict-trader replay <fixture-path-or-id> \
    [--instrument NQ] \
    [--mode pseudo-live | --mode batch] \
    [--output-dir data/replay_runs/<ts>/]
```

flag 语义：

- `<fixture-path-or-id>`：positional；可以是 `tests/fixtures/...` 真路径或 alias（如 `nq_06_26_unicorn`，alias resolver 由 replay engine 既有逻辑）；spec **不**复制 alias 表。
- `--mode pseudo-live`：用 `M1BarDrivenRunner.run_pseudo_live_async`（默认）；`--mode batch` 用 batch backend (PDA Stream B) — v0 acceptance 仅 pseudo-live，batch 留 placeholder。
- `--output-dir`：replay artifact 落盘目录（fixture replay 报告 + audit log + PnL summary）。

行为：

- 起 storage engine（PG）→ 不启 scheduler / 不启 FastAPI server / 不启 notification worker → 调 M1 既有 runner → 写 audit / pnl 入 PG 通过 storage repo → emit summary stdout（JSON）→ exit。

退出码：

- `0`：replay 跑完，audit / pnl 写入成功。
- `1`：runner 抛异常 / fixture 不存在 / storage write fail。

### 2.4 `ict-trader status` (one-shot)

形态：

```
ict-trader status \
    [--symbol NQ] \
    [--limit 10] \
    [--output text | --output json]
```

行为：

- 起 storage engine（PG）→ 查 `position_lifecycle` 最近 N event + 当日 `trade_history` aggregate（PnL 聚合 query 用 SQLAlchemy 2 select）+ open `PositionState` (status='open'/'partial')；不启 scheduler / FastAPI / notification.
- `--output text` (default)：人类可读 ASCII table；`--output json` 机读。
- exit 0；fetch fail 时 print error + exit 1。

### 2.5 `ict-trader bias` (one-shot LLM smoke)

形态：

```
ict-trader bias \
    [--symbol NQ] \
    [--force-rerun]
```

行为：

- 起 storage engine + LLM client（per `llm_provider_contract.md`）→ 调 `bias_engine.daily.run_once(symbol=..., force_rerun=...)`（既有 stable interface，本 spec 不动其内部）→ print JSON `{ "bias_direction": ..., "rationale": ..., "cache_hit": ..., "provider": ..., "model": ..., "cost_usd": ... }` → exit.
- `--force-rerun`：bypass cache（per LLM provider contract cache invalidate semantics），用于 smoke 验证真实 LLM call 路径；正常 ops 用默认 cache 命中路径。
- 不启 scheduler / FastAPI / notification worker.
- exit `0` LLM call 成功；`1` LLM call fail（fallback chain 全 fail）/ storage fail / config fail。

### 2.6 `ict-trader db-init` (one-shot, idempotent)

形态：

```
ict-trader db-init \
    [--config-dir config/] \
    [--skip-smoke]
```

行为：

1. Load `StorageConfig` from `system.yaml`.
2. Run `alembic upgrade head` (subprocess `alembic upgrade head` 或 `alembic.command.upgrade(config, "head")` programmatic API；spec 推荐 programmatic 避免 PATH 依赖)；fail 时 abort exit 1.
3. Verify extensions: `SELECT extname FROM pg_extension WHERE extname IN ('timescaledb', 'vector')` 返回集必须含两者；缺一 → exit 1.
4. Verify hypertable: `SELECT hypertable_name FROM timescaledb_information.hypertables` 必须含 `market_data_candles`；缺 → exit 1.
5. Verify alembic head: code-side head（`alembic.script.ScriptDirectory(config).get_current_head()`） == DB-side head（`alembic.runtime.migration.MigrationContext` lookup） → 不等 exit 1.
6. `--skip-smoke` 仅跑 step 2，不跑 verify（CI 早期 / 灾备 restore 后 schema check fail-safe；不推荐 production 用）.
7. Exit 0 全绿；输出 JSON line `{"status": "ok", "alembic_head": "<rev>", "extensions": ["timescaledb", "vector"], "hypertables": ["market_data_candles"]}`。

幂等性：

- `alembic upgrade head` 在 head 已是最新时 no-op；
- 验证步骤 read-only；
- 多次跑等价于一次 + read-only check。

---

## 3. Daemon Architecture (`paper-run`)

### 3.1 Component lifecycle 总览

`paper-run` 是单进程 asyncio app；五个 component 在同一 event loop 内 cooperative 运行：

```
1. Config loader        — 同步加载 / 校验 yaml + env  (fast, blocking)
2. Logging bootstrap    — bootstrap_logging(...)         (placeholder, INN-LEAD-Observability)
3. Storage engine pool  — StorageEngine.from_config(...)
4. Scheduler service    — AsyncIOSchedulerService.from_config(...).start()
5. Notification worker  — notification.worker.PgQueueWorker.from_config(...).start()
                          (try-import; missing → warn-and-skip per §1.2.10)
6. Bar pipeline runner  — placeholder (spec §3.4)
7. FastAPI servers      — uvicorn.Server (metrics on 9090, health on 9091)
8. Hold                 — await shutdown_event
```

### 3.2 启动顺序（强制）

```python
async def run_daemon(config_dir: Path) -> int:
    cfg = load_runtime_config(config_dir)                           # 1
    bootstrap_logging(log_format=cfg.log_format)                    # 2
    shutdown_event = asyncio.Event()
    install_signal_handlers(shutdown_event)                         # SIGTERM/SIGINT → set
    async with AsyncExitStack() as stack:
        storage = await stack.enter_async_context(
            storage_lifecycle(cfg.storage)                          # 3
        )
        scheduler = await stack.enter_async_context(
            scheduler_lifecycle(cfg, storage, deps_factory)         # 4
        )
        notif = await stack.enter_async_context(
            notification_lifecycle(cfg, storage, optional=True)     # 5
        )
        bar_pipeline = await stack.enter_async_context(
            bar_pipeline_lifecycle(cfg, storage, scheduler)         # 6 (placeholder per §3.4)
        )
        servers = await stack.enter_async_context(
            fastapi_servers_lifecycle(cfg, deps=...)                # 7
        )
        await shutdown_event.wait()                                 # 8
    return 0
```

`AsyncExitStack` 反向 `__aexit__`：FastAPI servers 先停（拒绝新连接、drain 正在 flight 请求）→ bar pipeline → notification worker → scheduler → storage（最后关 PG pool）。

### 3.3 Shutdown 顺序（反向，强制）

| step | component | shutdown 行为 | timeout (秒) |
| --- | --- | --- | --- |
| 1 | FastAPI servers | `uvicorn.Server.should_exit = True`，等 in-flight request drain | 2 |
| 2 | Bar pipeline runner | placeholder：cancel runner task；future 真接 live 时由 runner spec 锁定 graceful drain | 1 |
| 3 | Notification worker | drain pending message 一个 batch；`await worker.shutdown()` | 1 |
| 4 | Scheduler service | `await scheduler.shutdown(wait=True)`；jobstore connection close | 1 |
| 5 | Storage engine | `await storage.aclose()` (engine.dispose) | 0.5 |

总 budget ≤ 5s；spec acceptance 验证 SIGTERM → exit 在 5s 内完成（spec §6.3）。

任一 step 抛异常：log + 继续下一个 step（防止"早期 step 崩了导致 PG pool 没关"泄漏）；最后总 exit code 仍 0（graceful shutdown 含部分 step exception 是可接受 of resource-cleanup best-effort）。

### 3.4 Async task 监管 / lifecycle context

每个 component 用 async context manager 包裹（per spec §3.2）。具体形态（伪代码）：

```python
@asynccontextmanager
async def storage_lifecycle(storage_cfg) -> AsyncIterator[StorageEngine]:
    engine = StorageEngine.from_config(storage_cfg)
    try:
        ok = await engine.healthcheck()
        if not ok:
            raise StartupError("postgres unreachable")
        yield engine
    finally:
        await engine.aclose()


@asynccontextmanager
async def scheduler_lifecycle(cfg, storage, deps_factory) -> AsyncIterator[AsyncIOSchedulerService]:
    deps = deps_factory(cfg, storage)
    service = AsyncIOSchedulerService.from_config(
        schedule_config=cfg.schedule,
        system_config=cfg.system,
        deps=deps,
        jobstore_url=cfg.jobstore_url,
    )
    await service.start()
    try:
        yield service
    finally:
        await service.shutdown(wait=True)


@asynccontextmanager
async def notification_lifecycle(cfg, storage, *, optional: bool):
    try:
        from ict_trader.notification.worker import PgQueueWorker  # lazy
    except ImportError as exc:
        if optional:
            log.warning("notification_worker_missing", exc=str(exc))
            yield None
            return
        raise
    worker = PgQueueWorker.from_config(cfg.notification, storage=storage)
    await worker.start()
    try:
        yield worker
    finally:
        await worker.shutdown()


@asynccontextmanager
async def bar_pipeline_lifecycle(cfg, storage, scheduler) -> AsyncIterator[None]:
    # v0 placeholder: 真 live broker / recorded-live 接入由对应 spec 决定；
    # 本 spec 锁定 lifecycle hook 形态，runner 真实启停由 INN-bar-pipeline-consumer 落地。
    log.info("bar_pipeline_pending", reason="awaiting INN-bar-pipeline-consumer wiring")
    yield None


@asynccontextmanager
async def fastapi_servers_lifecycle(cfg, *, deps) -> AsyncIterator[ServersHandle]:
    metrics_app = build_metrics_app()
    health_app = build_health_app(deps)
    metrics_server = make_uvicorn_server(metrics_app, host="0.0.0.0", port=cfg.metrics_port)
    health_server = make_uvicorn_server(health_app, host="0.0.0.0", port=cfg.health_port)
    metrics_task = asyncio.create_task(metrics_server.serve(), name="uvicorn_metrics")
    health_task = asyncio.create_task(health_server.serve(), name="uvicorn_health")
    try:
        await wait_for_socket_ready((cfg.metrics_port, cfg.health_port), timeout=5)
        yield ServersHandle(metrics=metrics_server, health=health_server)
    finally:
        metrics_server.should_exit = True
        health_server.should_exit = True
        await asyncio.gather(metrics_task, health_task, return_exceptions=True)
```

### 3.5 信号处理

```python
def install_signal_handlers(shutdown_event: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, lambda s=sig: _on_signal(s, shutdown_event))


def _on_signal(sig: signal.Signals, shutdown_event: asyncio.Event) -> None:
    if not shutdown_event.is_set():
        log.info("shutdown_signal", signal=sig.name)
        shutdown_event.set()
    else:
        log.warning("shutdown_signal_repeated_force_exit", signal=sig.name)
        # 第二次 SIGTERM/SIGINT 直接 sys.exit（systemd 用户主动加压力时）
        sys.exit(143 if sig == signal.SIGTERM else 130)
```

约束：

- 第一次 SIGTERM/SIGINT → 触发 `shutdown_event` → 走 §3.3 反向 shutdown.
- 第二次 SIGTERM/SIGINT → 直接 `sys.exit`（防 graceful 卡住时用户能强制结束）.
- spec 不安装 SIGHUP / SIGUSR1 handler（future config hot reload spec 决定）.

### 3.6 Config loader

`src/ict_trader/cli/config_loader.py`：

```python
class RuntimeConfig(BaseModel):
    """Aggregated runtime configuration loaded once at daemon startup."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    storage: StorageConfig                      # per storage_layer_contract.md §9.1
    schedule: ScheduleConfig                    # per scheduler_layer_contract.md §2
    system: SystemConfig                        # timezone / log / health
    instruments: InstrumentsConfig              # per config/instruments.yaml
    risk: RiskConfig                            # per config/risk_params.yaml
    notification: NotificationConfig            # per config/notification.yaml (待 INN-LEAD-Notification spec)
    llm: LLMProviderConfig                      # per llm_provider_contract.md
    metrics_port: int = Field(default=9090)
    health_port: int = Field(default=9091)
    log_format: Literal["json", "text"] = "json"
    git_commit: str | None = None
    build_time: datetime | None = None
    jobstore_url: str
```

约束：

- env override 优先级：`os.environ` > `.env` > yaml；`!env VAR` yaml 标记仍由 PyYAML loader 解析。
- `metrics_port` / `health_port` from env `ICT_METRICS_PORT` / `ICT_HEALTH_PORT`；缺省 9090 / 9091.
- `git_commit` from env `ICT_GIT_COMMIT`；缺时 `/version` fallback `importlib.metadata.version("ict-trader")`.
- `build_time` from env `ICT_BUILD_TIME`（ISO 8601）；缺时 None.
- `extra="forbid"` 防 yaml 多写无效字段。
- 所有 secret（PG password / API key）通过 `!env` 引用，**不**写明文（与 storage spec §1.3.6 一致）.

---

## 4. FastAPI `/metrics` + `/health` + `/version`

### 4.1 双 port topology

| port | env var | bind | app | endpoints | 用途 |
| --- | --- | --- | --- | --- | --- |
| `9090` | `ICT_METRICS_PORT` | `0.0.0.0` | `metrics_app` | `/metrics` | Prometheus scrape |
| `9091` | `ICT_HEALTH_PORT` | `0.0.0.0` | `health_app` | `/health`, `/version` | systemd / k8s liveness / ops probe |

约束：

- 两 server 必须同时 ready 才标记 daemon 启动成功；任一 bind fail → startup fail (exit 1).
- 两 app 共享同一 process 内的 `prometheus_client.REGISTRY`（不需要 cross-process aggregation；单进程 asyncio app per §1.3.2）.
- spec 不锁定 host bind；默认 `0.0.0.0`；future 安全收窄走 firewall / proxy.
- production 部署强烈建议把 `9090` 仅暴露给内网（Prometheus）；`9091` 给 systemd healthcheck（loopback）.

### 4.2 `/metrics` endpoint shell（v0）

`src/ict_trader/api/metrics_app.py`：

```python
from prometheus_client import make_asgi_app
from fastapi import FastAPI

def build_metrics_app() -> FastAPI:
    app = FastAPI(
        title="ICT Trader Metrics",
        docs_url=None,         # /metrics endpoint 不需 OpenAPI UI
        redoc_url=None,
        openapi_url=None,
    )
    app.mount("/metrics", make_asgi_app())
    return app
```

约束：

- v0 仅暴露 `prometheus_client` 默认的 process / GC collector + `scheduler_layer_contract.md` §8.1 / `storage_layer_contract.md` §8.2 / 未来 INN-LEAD-Observability batch 注册到 global REGISTRY 的 metrics.
- v0 endpoint shell **不**新增 metric items；CLI 不创建新 Counter / Histogram / Gauge.
- text format `Content-Type: text/plain; version=0.0.4`（`prometheus_client` 默认）.
- 请求路径仅 `/metrics`；其他路径返回 404.

### 4.3 `/health` endpoint（v0）

`src/ict_trader/api/health_app.py`：

```jsonc
GET /health
200 OK
{
  "status": "healthy" | "degraded",
  "checked_at": "2026-05-06T01:54:28+00:00",
  "uptime_seconds": 3600,
  "database": {
    "reachable": true,
    "extensions": {"timescaledb": true, "vector": true},
    "alembic_head_match": true,
    "latency_ms": 4
  },
  "scheduler": {
    "running": true,
    "jobs_total": 8,
    "jobs_pending": 5,
    "next_run_times": {
      "daily_bias": "2026-05-07T04:00:00+00:00",
      "health_check": "2026-05-06T01:55:00+00:00"
    }
  },
  "bar_pipeline": {
    "wired": false,
    "last_watermark": null,
    "stale_seconds": null
  },
  "notification_worker": {
    "wired": true,
    "running": true,
    "last_drain_at": "2026-05-06T01:54:00+00:00"
  }
}
```

约束：

- v0 字段 schema 锁定（spec §1.3.5）；任何字段新增 / 删除 / 重命名 / 类型变更 → CCR.
- `database` 段引用 `storage_layer_contract.md` §8.1，复用 `storage.health.healthcheck()` helper（per storage spec §1.1.8 / INN-EXEC-A3 落地）.
- `cache` 段（v3 storage spec §8.1 出现的 `cache: {...}` 字段）**v4 删除** — drop Redis from MVP scope（per `production_tech_stack.md` v4 §1）；spec §5.5 cross-spec dependency note 提示 storage spec 文本需在后续 minor revision 同步删 `cache` 段（不在本 spec scope）.
- `scheduler` 段调 `AsyncIOSchedulerService.list_jobs()` (`scheduler_layer_contract.md` §9.1) + `get_next_run_time(...)`；`jobs_pending` 数 = `JobInfo.is_pending_handler == True` 计数.
- `bar_pipeline` 段：v0 真 wiring 未起 → `wired=false` + 其他字段 None；future runner ready 后 `wired=true`，从 `audit_log` 或 in-process state 拿 `last_watermark`.
- `notification_worker` 段：worker 缺失（per §1.2.10 try-import 失败）→ `wired=false`；wired 时 expose `running` + `last_drain_at`.
- `status="degraded"` 触发条件：任一 component `reachable=false` / `running=false` / extension 缺 / alembic head mismatch / bar pipeline stale > threshold；HTTP status 仍 `200`（per §1.3.7）.
- `status="healthy"` 时所有 v0 ready component 全绿.
- 不调任何 LLM / broker / scheduler trigger（read-only probe），latency budget < 200ms.
- caller 不做认证；future ACL / mTLS 走 firewall / proxy（per §1.2.3）.

### 4.4 `/version` endpoint（v0）

```jsonc
GET /version
200 OK
{
  "package_version": "0.1.0",
  "git_commit": "8c80c07",
  "build_time": "2026-05-06T09:27:17+00:00"
}
```

约束：

- `package_version` from `importlib.metadata.version("ict-trader")`；缺包 metadata 时 fallback `"unknown"`.
- `git_commit` 优先级 `ICT_GIT_COMMIT` env > `Path("VERSION_GIT_SHA").read_text()` (build-time 注入文件) > `"unknown"`；spec 不让 daemon 跑 `git rev-parse`（运行时不依赖 git binary）.
- `build_time` 优先级 `ICT_BUILD_TIME` env > `Path("VERSION_BUILD_TIME").read_text()` > `null`；ISO 8601.
- 字段 schema 锁定（任何新增字段 → CCR）；避免暴露 hostname / pid / env var 全文（per §1.3.8）.
- read-only；不查 DB / scheduler.

### 4.5 Lifespan hook + uvicorn server config

```python
def make_uvicorn_server(
    app: FastAPI, *, host: str, port: int
) -> uvicorn.Server:
    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_config=None,       # 沿用 daemon bootstrap_logging
        access_log=False,      # production: 关 access log，prometheus_client 已统计
        loop="asyncio",
        lifespan="off",        # endpoint 内部不需 startup/shutdown event；component lifecycle 由 daemon 接管
        timeout_graceful_shutdown=2,
    )
    return uvicorn.Server(config)
```

约束：

- `lifespan="off"`：FastAPI app 内 `@app.on_event("startup")` / `@app.on_event("shutdown")` 不允许（component 启停由 daemon level `AsyncExitStack` 接管，避免双重 lifecycle）.
- `access_log=False`：production 不写 per-request access log（隐私 + 噪音）；query 数据走 prometheus / structlog event.
- `loop="asyncio"`：daemon 是 single event loop，禁止 uvloop overlay（per `production_tech_stack.md` v4 §1 后续若启用 uvloop，全 daemon 一套，spec §5.3）.
- `timeout_graceful_shutdown=2`：与 spec §3.3 servers shutdown 2 秒预算一致.

---

## 5. Config

### 5.1 `pyproject.toml` 改动

```toml
[project]
dependencies = [
    "numpy>=1.26",
    "pandas>=2.2",
    "polars>=1.0",
    "pydantic>=2.7",
    "pydantic-settings>=2.2",
    "pyyaml>=6.0",
    "redis>=5.0",                    # v4 已 drop from MVP scope；保留 dep 避免破坏既有 import path（per spec §5.5）
    "anthropic>=0.40",
    "google-genai>=1.0",
    "openai>=1.30",
    "httpx>=0.27",
    "plotly>=5.20",
    "python-dotenv>=1.0",
    "aiosqlite>=0.20",
    "tenacity>=8.2",
    "structlog>=24.1",
    "apscheduler>=3.10",
    "sqlalchemy>=2.0",
    "asyncpg>=0.29",
    "alembic>=1.13",
    "pgvector>=0.2",
    "typer>=0.12",                   # NEW — CLI app
    "fastapi>=0.110",                # NEW — metrics / health / version endpoint
    "uvicorn[standard]>=0.27",       # NEW — ASGI server
    "prometheus-client>=0.20",       # NEW — /metrics endpoint shell
]

[project.scripts]
ict-trader = "ict_trader.cli:app"
```

约束：

- `[project.scripts]` entry point `ict-trader = "ict_trader.cli:app"` — Typer 自动转 `app` 到 callable；`pip install -e .` 后 `ict-trader --help` ready.
- `redis>=5.0` 暂时保留（与 v4 drop-Redis 文本不一致），见 §5.5 cross-spec note；本 spec 不显式删该 dep（避免单 PR 越权改其他模块的 import）.
- `prometheus-client` 是 underscored package name (`prometheus_client`)；`pyproject.toml` 写 hyphen 形态 (PEP 503).

### 5.2 Env vars 新增 / 现有

`.env.example` patch（INN-EXEC-CLI1 落地）：

```env
# CLI / API runtime
ICT_METRICS_PORT=9090
ICT_HEALTH_PORT=9091
ICT_LOG_FORMAT=json
ICT_GIT_COMMIT=
ICT_BUILD_TIME=

# Storage (per storage_layer_contract.md §9.2)
POSTGRES_PASSWORD=
DATABASE_URL=
JOBSTORE_DATABASE_URL=
PG_BACKUP_DIR=

# Existing
DEEPSEEK_API_KEY=
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_BACKUP_API_KEY=
GEMINI_API_KEY=...
TRADINGVIEW_API_ENDPOINT=
TRADINGVIEW_ACCOUNT_ID=
TRADOVATE_API_KEY=
TRADOVATE_ENV=demo
FEISHU_BOT_WEBHOOK=https://open.feishu.cn/open-apis/bot/v2/hook/...
LOG_LEVEL=INFO
SQLITE_PATH=./data/trades.db   # legacy; unit test only (per storage spec §9.2)
REDIS_URL=redis://localhost:6379/0   # legacy; v4 drop, but kept for transition (per §5.5)
```

约束：

- 任何 secret 不进 git（`.env` 在 `.gitignore`）.
- `ICT_*` namespace 仅用于 CLI / API 配置；业务模块（broker / LLM / notification）env var 由对应 spec 锁定.

### 5.3 Logging（placeholder）

`src/ict_trader/cli/logging_bootstrap.py`：

```python
def bootstrap_logging(*, log_format: Literal["json", "text"]) -> None:
    """Placeholder: structlog wiring lands in INN-LEAD-Observability batch."""
    import logging

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    log = logging.getLogger("ict_trader.cli")
    log.info("logging_bootstrap_placeholder", extra={"log_format": log_format})
```

约束：

- v0 placeholder 仅 stdlib logging.basicConfig + JSON-ready info；真 `structlog.configure` + `python-json-logger` formatter + contextvars (`trade_id` / `position_id` / `bar_ts` / `correlation_id`) 由 INN-LEAD-Observability batch 落地.
- spec 锁 `bootstrap_logging` callable signature（`log_format: Literal["json", "text"]`）让 future structlog 实施时不破 CLI startup wiring.

### 5.4 Notification queue（PG durable queue, v4）

v4 §1 锁 PG `notification_queue` table + `SELECT FOR UPDATE SKIP LOCKED` worker pattern 替代 Redis queue.

CLI lifecycle wiring（spec §3.4）：

- import path：`from ict_trader.notification.worker import PgQueueWorker`
- 缺失（INN-LEAD-Notification 未 ready）→ try-except + warn log + skip（spec §1.2.10）.
- ready 后：`PgQueueWorker.from_config(cfg.notification, storage=storage)` + `await worker.start()` / `await worker.shutdown()`.

具体 schema / worker logic / 飞书 webhook integration / DLQ 走 `notification_dlq` table（per `storage_layer_contract.md` §2.2）由 INN-LEAD-Notification batch 落地，**不属本 spec scope**.

### 5.5 Cross-spec dependency notes（v4 drift 显式 flag）

production_tech_stack v4 (commit `2f103d4`) drop Redis from MVP scope，但以下 spec 在 Redis 仍 in-scope 时已 merge，**与 v4 文本不一致**，本 spec 不静默修复，flag 给 Main Session Claude 单独 CCR 治理：

1. **`scheduler_layer_contract.md` v0 §3.2** `SchedulerDeps` envelope 含 `redis_client: RedisClient` / `redis_queue: RedisQueue` / `redis_pubsub: RedisPubSub` 三字段；v4 drop Redis 后这三字段应替换为 `notification_queue: PgQueueClient`（PG durable queue 客户端），事件 pubsub 改为 in-process asyncio callback / event bus（per `production_tech_stack.md` v4 §1）。本 CLI spec `paper-run` daemon 引用 `AsyncIOSchedulerService.from_config(...)` stable interface，**不**自行重定义 `SchedulerDeps`；CLI deps factory 在 INN-EXEC-CLI1 落地时若 scheduler spec 已 revise → 跟随；未 revise → 用 v0 字段（注入 dummy / fail-open Redis client placeholder + warn log）.
2. **`redis_layer_contract.md` v0**：v4 drop 后该 spec 文档保留作 future reference（多 process / HA 阶段重启），不在 MVP `pyproject.toml` 真接入；`redis>=5.0` dep 暂保留（§5.1 注），future PR 评估是否删除.
3. **`storage_layer_contract.md` v0 §8.1** `/health` JSON shape 含 `cache: {...}` 字段；v4 drop 后该字段在 CLI `/health` 实施中直接删除（本 spec §4.3 已锁），但 storage spec 文本待后续 minor revision 同步.
4. **`config/notification.yaml`** 现有形态（基于 Feishu webhook + Redis queue）需 INN-LEAD-Notification spec 转 PG durable queue + DLQ；CLI lifecycle hook 已锁 try-import skip（§1.2.10）让 v4 transition 不阻塞 daemon 启动.

CCR 责任：上述 cross-spec drift 治理由 Main Session Claude 在 INN-EXEC-CLI1 / CLI2 落地前发起 CCR；本 spec **不**私改其他 spec 文档.

---

## 6. Test 策略

### 6.1 Unit test：`typer.testing.CliRunner` + `httpx.AsyncClient` + `MemoryJobStore`

适用范围：

- 5 个 subcommand parse + flag 校验：`typer.testing.CliRunner` 对 `--help` / `--instrument NQ` / `--mode pseudo-live` / `--output json` 等矩阵.
- `RuntimeConfig` Pydantic load / extra="forbid" 校验.
- `bootstrap_logging` 调用 idempotent.
- `install_signal_handlers` 调用注册 handler（mock `loop.add_signal_handler`）.
- `metrics_app` 路径返回 200 / `text/plain; version=0.0.4`（`httpx.AsyncClient(app=...)`）.
- `health_app` shape 返回 v0 字段 schema：`status` / `database` / `scheduler` / `bar_pipeline` / `notification_worker`.
- `version_app` shape 返回 v0 字段 schema.
- daemon lifecycle 顺序：mock `StorageEngine` / `AsyncIOSchedulerService` / `PgQueueWorker` / `uvicorn.Server`，run `paper-run` callback (`asyncio.run`) → 5s 内 trigger `shutdown_event.set()` → assert reverse shutdown order.

测试文件：

- `tests/unit/cli/test_app.py`（Typer app 注册 5 subcommand 矩阵）
- `tests/unit/cli/test_paper_run.py`（lifecycle 顺序 + signal handler）
- `tests/unit/cli/test_replay.py`（mock M1 runner，flag 解析）
- `tests/unit/cli/test_status.py`（mock storage repo，`--output json` JSON shape）
- `tests/unit/cli/test_bias.py`（mock LLM client + bias_engine.daily.run_once，`--force-rerun` 路径）
- `tests/unit/cli/test_db_init.py`（mock alembic + smoke check shell；exit code matrix）
- `tests/unit/cli/test_config_loader.py`（RuntimeConfig load / env override / extra="forbid"）
- `tests/unit/cli/test_logging_bootstrap.py`
- `tests/unit/api/test_metrics_app.py`（`httpx.AsyncClient` GET `/metrics` → 200 + content-type）
- `tests/unit/api/test_health_app.py`（mock deps，全绿 / 任一 degrade 矩阵）
- `tests/unit/api/test_version_app.py`（env var fallback / no git_commit 路径）

### 6.2 Integration test：daemon graceful shutdown

`tests/integration/cli/test_paper_run_lifecycle.py`：

- 起 daemon (mock `StorageEngine` + `AsyncIOSchedulerService` + `PgQueueWorker` + 真 uvicorn server bind ephemeral port)；
- 等 server ready (`httpx` poll `/health` 返回 200)；
- 发 SIGTERM (用 `os.kill(os.getpid(), signal.SIGTERM)`)；
- assert `shutdown_event` set，反向 shutdown 顺序（用 mock spy 记录 each step 调用顺序）；
- assert 总 time-to-exit < 5s.

`@pytest.mark.requires_socket_bind`，按 env var `SOCKET_BIND_AVAILABLE=1` 启用（CI sandbox 可能限制 bind，按 env 跳过）.

### 6.3 Acceptance test：真 PG + 真 daemon

`tests/acceptance/test_cli_smoke.py`：

- 起 docker `timescale/timescaledb-ha:pg16` PG（per `storage_layer_contract.md` §5）；
- `subprocess.run(["ict-trader", "db-init"])` → exit 0 + JSON output + extensions / hypertable verified；
- `subprocess.Popen(["ict-trader", "paper-run"])`：起 daemon （后台）；
- poll `httpx.get("http://localhost:9091/health")` 直到 200 healthy（≤ 30s）；
- `httpx.get("http://localhost:9090/metrics")` 200 + `text/plain` + 含 `process_resident_memory_bytes`（默认 collector 标志）；
- `httpx.get("http://localhost:9091/version")` 200 + `package_version=="0.1.0"`；
- `subprocess.send_signal(SIGTERM)` → assert exit code 0 + 总 time < 5s；
- `subprocess.run(["ict-trader", "status", "--output", "json"])` → exit 0 + JSON shape correct.

`@pytest.mark.requires_postgres` + `@pytest.mark.requires_socket_bind`.

### 6.4 Test 依赖

`pyproject.toml` `dev` extras 现有：`pytest>=8.0` / `pytest-asyncio>=0.23` / `pytest-cov>=4.1` / `pytest-postgresql>=6.0` / `mypy>=1.8` / `ruff>=0.4` / `black>=24.0`；CLI test 不需新增.

`httpx>=0.27` 已在 main deps（spec §5.1），unit / acceptance test 复用.

---

## 7. systemd Unit (template)

### 7.1 `deployment/systemd/ict-trader.service.template`

```ini
[Unit]
Description=ICT Trading System paper-run daemon
After=network-online.target postgresql.service
Wants=network-online.target

[Service]
Type=simple
User=%i
WorkingDirectory=/opt/ict-trader
EnvironmentFile=/etc/ict-trader.env
ExecStart=/opt/ict-trader/.venv/bin/ict-trader paper-run
Restart=on-failure
RestartSec=5
KillSignal=SIGTERM
TimeoutStopSec=30
StandardOutput=journal
StandardError=journal
SyslogIdentifier=ict-trader

[Install]
WantedBy=default.target
```

约束：

- `Type=simple`：daemon 不 fork（per §1.3.2）.
- `User=%i`：systemd template instance（`ict-trader@trader.service`）；user-level service 不需 root.
- `WorkingDirectory` / `EnvironmentFile` / `ExecStart` 路径占位；具体安装 / 编排由 INN-LEAD-systemd batch 决定.
- `Restart=on-failure`：exit code != 0 自动重启；`RestartSec=5` 防 thrash；exit code 0（graceful shutdown，systemd stop 触发）不重启.
- `KillSignal=SIGTERM` + `TimeoutStopSec=30`：systemd 发 SIGTERM → 等 30s graceful；超时 SIGKILL（spec §3.3 5s budget 留 25s 安全网）.
- `StandardOutput=journal` / `StandardError=journal`：JSON log to journalctl，运维用 `journalctl -u ict-trader@trader -f`.
- `WantedBy=default.target`：user-level 不接 system multi-user.target.

### 7.2 install / EnvironmentFile

具体 install 脚本（`scripts/install_systemd_units.sh`）+ `EnvironmentFile=/etc/ict-trader.env` 真实生成（含 `POSTGRES_PASSWORD` / `DEEPSEEK_API_KEY` / `ICT_METRICS_PORT` / 等）由 INN-LEAD-systemd batch 落地，**不属本 spec scope**.

### 7.3 unit 边界（v4 single unit）

`production_tech_stack.md` v3 §2.7 提过 4 unit (scheduler / bar-pipeline / notification-worker / metrics)；v4 改单进程 asyncio app 后**合并为单 unit `ict-trader.service`**：scheduler / notification-worker / FastAPI servers 全跑在同一 daemon 内（per §1.3.2）.

future cloud / multi-process 走 multi-unit 走 CCR（spec §1.2.5 / §10）.

---

## 8. INN-EXEC 切分

`INN-EXEC` 实施 issue 由 Main Session Claude 在本 spec PR merge 后创建，按以下 2 个 sub-issue 切分。**写域 disjoint**，依赖偏序明确。

### 8.1 INN-EXEC-CLI1 [FLOW] CLI app + 5 subcommand skeleton + lifespan + Typer testing

Owner: `ict-trading-flow`

写域：

- `src/ict_trader/cli/__init__.py`（Typer app + main entry）
- `src/ict_trader/cli/commands/__init__.py`
- `src/ict_trader/cli/commands/paper_run.py`（lifecycle wiring per §3）
- `src/ict_trader/cli/commands/replay.py`（wire `M1BarDrivenRunner.run_pseudo_live_async`）
- `src/ict_trader/cli/commands/status.py`（wire storage repos）
- `src/ict_trader/cli/commands/bias.py`（wire `bias_engine.daily.run_once`，缺时 import-skip + clear error）
- `src/ict_trader/cli/commands/db_init.py`（wire alembic programmatic API + smoke check）
- `src/ict_trader/cli/config_loader.py`（`RuntimeConfig` Pydantic + env override）
- `src/ict_trader/cli/logging_bootstrap.py`（v0 placeholder per §5.3）
- `src/ict_trader/cli/lifecycle.py`（5 个 `@asynccontextmanager`：storage / scheduler / notification / bar_pipeline / fastapi_servers per §3.4）
- `src/ict_trader/cli/signals.py`（`install_signal_handlers` per §3.5）
- `src/ict_trader/main.py`（替换 placeholder per §2.1）
- `pyproject.toml`：main deps 加 `typer>=0.12` / `fastapi>=0.110` / `uvicorn[standard]>=0.27` / `prometheus-client>=0.20`；`[project.scripts]` 加 `ict-trader = "ict_trader.cli:app"`
- `.env.example`：加 `ICT_METRICS_PORT=9090` / `ICT_HEALTH_PORT=9091` / `ICT_LOG_FORMAT=json` / `ICT_GIT_COMMIT=` / `ICT_BUILD_TIME=`
- `tests/unit/cli/__init__.py`（新建）
- `tests/unit/cli/test_app.py`
- `tests/unit/cli/test_paper_run.py`
- `tests/unit/cli/test_replay.py`
- `tests/unit/cli/test_status.py`
- `tests/unit/cli/test_bias.py`
- `tests/unit/cli/test_db_init.py`
- `tests/unit/cli/test_config_loader.py`
- `tests/unit/cli/test_logging_bootstrap.py`
- `tests/integration/cli/__init__.py`（新建）
- `tests/integration/cli/test_paper_run_lifecycle.py`（mock components + 真 uvicorn ephemeral port）

不动：

- `src/ict_trader/api/`（CLI2 写）
- `src/ict_trader/storage/` / `src/ict_trader/scheduler/` / `src/ict_trader/notification/` / `src/ict_trader/bias_engine/` / `src/ict_trader/replay/`（业务模块；CLI 只 import）
- `docs/m1/contracts.md` / `docs/m2/storage_layer_contract.md` / `docs/m2/scheduler_layer_contract.md` / `docs/m2/redis_layer_contract.md` / `docs/m2/llm_provider_contract.md` / `instructions/SOUL.md` / `Project_Memory_and_Strategy.md` / `knowledge/conflicts.md` / `docs/ADR/`
- `config/schedule.yaml` / `config/system.yaml`（v4 transition 若 storage spec A3 已 merge，CLI1 引用其 PG 形态；未 merge 时 CLI1 仍可加载 sqlite shape 为 fallback warning，转 storage A3 merge 后小 PR 收口）
- 真实 `.env`

依赖：本 spec PR merge 后启动；并行依赖 INN-127 INN-EXEC-A1 / A2（StorageEngine / TradeHistoryRepo / PositionLifecycleRepo）+ INN-133 INN-EXEC-S1（`AsyncIOSchedulerService` interface skeleton；service.start 由 S2 提供，CLI1 可先用 mock 在 unit test 覆盖，wiring 留 S2 merge 后小 PR）.

验收：

- `pip install -e .` 后 `ict-trader --help` 列出 5 subcommand.
- `ict-trader paper-run --help` / `replay --help` / `status --help` / `bias --help` / `db-init --help` 各自显示 flag.
- `pytest tests/unit/cli/` 全 pass.
- `pytest tests/integration/cli/test_paper_run_lifecycle.py` 在 `SOCKET_BIND_AVAILABLE=1` 下 pass：mock components + 真 uvicorn ephemeral bind → SIGTERM → 反向 shutdown 顺序 + 总 < 5s.
- `ict-trader replay <fixture>` 跑既有 fixture 不抛异常（mock storage repo 时也能跑通 wiring）.
- `ict-trader status --output json` 在 mock storage 下输出 v0 JSON shape.
- `ict-trader bias --symbol NQ` 在 mock LLM client + mock cache 下输出 v0 JSON shape.
- `ict-trader db-init` 在 mock alembic 下走 step 1-5 + exit code 矩阵.
- `mypy --strict src/ict_trader/cli/` 通过.
- 无 src 业务模块改动（dispatcher / engine / repo / handler 不动）.

### 8.2 INN-EXEC-CLI2 [FLOW] FastAPI app + /metrics /health /version endpoint + integration test

Owner: `ict-trading-flow`

写域：

- `src/ict_trader/api/__init__.py`（新建）
- `src/ict_trader/api/metrics_app.py`（`build_metrics_app` per §4.2）
- `src/ict_trader/api/health_app.py`（`build_health_app(deps)` per §4.3）
- `src/ict_trader/api/version_app.py`（`build_version_app()` per §4.4）
- `src/ict_trader/api/server_factory.py`（`make_uvicorn_server` per §4.5）
- `src/ict_trader/api/health_deps.py`（DI envelope：`HealthDeps` Pydantic envelope，含 `storage` / `scheduler` / `notification_worker` / `bar_pipeline_state` 各自 `getter`）
- `tests/unit/api/__init__.py`（新建）
- `tests/unit/api/test_metrics_app.py`
- `tests/unit/api/test_health_app.py`（全绿 / 各 component degrade 矩阵 / cache 段已删 invariant）
- `tests/unit/api/test_version_app.py`
- `tests/integration/api/__init__.py`（新建）
- `tests/integration/api/test_dual_port_topology.py`（真 uvicorn 两 ephemeral port 同时 bind + 各自 endpoint reachable + cross-port `/metrics` 不响应 `/health` 路径）
- `tests/acceptance/test_cli_smoke.py`（per §6.3，真 PG + 真 daemon 端到端）

不动：

- CLI1 写域以外的 cli 文件（CLI1 完成后 CLI2 才启动；CLI2 仅 import CLI1 提供的 `make_uvicorn_server` 调用 path）
- 业务模块
- contract 文档
- `pyproject.toml`（CLI1 已加 `fastapi` / `uvicorn` / `prometheus-client`）
- `.env.example`

依赖：CLI1 review/merge 后启动。

验收：

- `pytest tests/unit/api/` 全 pass.
- `pytest tests/integration/api/test_dual_port_topology.py` 在 `SOCKET_BIND_AVAILABLE=1` 下 pass：两 ephemeral port 同时 bind / `/metrics` 9090 reachable + `text/plain; version=0.0.4` content-type / `/health` 9091 reachable + v0 JSON shape / `/version` 9091 reachable + v0 JSON shape / cross-port 路径不响应（`/health` on 9090 → 404；`/metrics` on 9091 → 404）.
- `pytest tests/acceptance/test_cli_smoke.py` 在 `requires_postgres` + `requires_socket_bind` 下 pass：真 PG + `ict-trader db-init` + `ict-trader paper-run` + curl `/metrics` `/health` `/version` + SIGTERM + 总 exit time < 5s.
- `/metrics` 暴露至少 default `process_*` collector + `python_*` collector（不需新增 metric items per §4.2）.
- `/health` 字段 schema 锁 §4.3 定义；任一 component degrade → `status="degraded"` HTTP 200.
- `/version` 字段 schema 锁 §4.4 定义；env override path / fallback path 双覆盖.
- `mypy --strict src/ict_trader/api/` 通过.
- 无 CLI1 写域 / 业务模块改动.

### 8.3 依赖偏序总览

```
INN-EXEC-CLI1 (CLI app + 5 subcommand skeleton + lifespan + signal handler + Typer test)
      ↓
INN-EXEC-CLI2 (FastAPI app + /metrics /health /version endpoint + integration / acceptance test)
```

CLI1 单独串行；CLI2 必须先于"INN-LEAD-Observability batch 业务 metric items 实施"和"INN-LEAD-systemd batch real install"，因为它们都依赖 CLI2 的 endpoint shell 和 server factory.

---

## 9. 已知未决项（out-of-scope, defer to future issue / CCR）

1. **业务 metric items 实施**（Counter / Histogram / Gauge per `production_tech_stack.md` v4 §2.6）：INN-LEAD-Observability batch.
2. **structlog wiring**（contextvars + JSON formatter + ship to Loki / Datadog 占位）：INN-LEAD-Observability batch.
3. **systemd unit install 脚本 + 真实 EnvironmentFile**：INN-LEAD-systemd batch.
4. **Notification worker (PG durable queue) 业务实施**：INN-LEAD-Notification batch.
5. **Bar pipeline runner 启停 wiring**（live broker / recorded-live runner 接力）：INN-bar-pipeline-consumer batch.
6. **完整 status query API**（`/positions` `/trades` `/pnl` REST endpoint）：future ops dashboard issue.
7. **CLI auth / RBAC / 远端 CLI**：future security issue.
8. **Hot reload of `schedule.yaml` via SIGHUP**：future config hot reload issue.
9. **Container 化 / docker compose 把 daemon 也容器化**：v4 §1 锁 Phase 12.
10. **Multi-instance / k8s 部署**：future cloud hardening issue.
11. **CLI 自动补全 / shell completion**：production not enabled (per §1.2.15).
12. **Pre-paper smoke test harness (`ict-trader smoke-test` 一键)**：future ops convenience issue.
13. **Real broker / live LLM / 真实订单**：本 spec 不接；broker adapter spec / live data spec 各自治理.
14. **Cross-spec drift 治理**（per §5.5）：scheduler / redis / storage / notification spec 文本与 v4 drop-Redis 同步走 Main Session Claude 单独 CCR.
15. **uvloop overlay**：v0 锁 stdlib asyncio；future 全 daemon 切 uvloop 走 CCR.
16. **`/version` 字段扩展**（如 `os` / `arch` / `python_version`）：CCR 触发条件之一.
17. **`/health` 字段扩展**（如 `broker_connectivity` / `llm_provider_chain_state`）：CCR 触发条件之一.

---

## 10. CCR 触发条件

- 任何修改 5 个 v0 subcommand 集合（新增 / 删除 / 重命名 subcommand）.
- 任何修改 subcommand flag 语义（含默认值 / required / type 变化）.
- 任何修改 `/metrics` / `/health` / `/version` 字段 schema（新增 / 删除 / 重命名 / 类型变化）.
- 切换两 port topology 到单 port / 三 port.
- 修改 daemon 启动 / shutdown 顺序（spec §3.2 / §3.3）.
- 修改 graceful shutdown budget（>5s）.
- 引入新 signal handler（SIGHUP / SIGUSR1 / 等）.
- 引入新 env var namespace（非 `ICT_*` 前缀的 CLI / API config）.
- 把 daemon 改成 multi-process / fork / asyncio.subprocess child（与 §1.3.2 不变量冲突）.
- 把 `paper-run` 改成 `--reload` 模式（与 §1.2.4 不变量冲突）.
- 在 `ict_trader.cli` module top level 引入 import-time side effect（与 §1.3.10 不变量冲突）.
- 引入新 `[project.scripts]` entry（如 `ict-trader-worker`）走 spec 升级 + CCR.
- 修改 systemd unit `Type` / `Restart` / `KillSignal` / `TimeoutStopSec` 关键字段.
- 引入 CLI auth / RBAC.
- 修改 `/health` HTTP status code 在 degrade 时变 5xx（与 §1.3.7 不变量冲突）.
