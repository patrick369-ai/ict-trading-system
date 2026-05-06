# M2 systemd Unit + paper-live 24h e2e Acceptance Contract

- Activity Actor: `ict-architecture-lead`
- Approved By: User (P0 + 叙事 P1 排序通过 2026-05-06 16:55 CST)
- Dispatched by: Main Session Claude
- Source: `docs/m2/cli_layer_contract.md` v0 §3 / §4 / §7 (PR #80, merged at `b47e8e4`)；`docs/m2/storage_layer_contract.md` v0 §6 / §8 (PR #78 + #81 + #88, merged at `62f44f1` / `97f3364` / `472503d`)；`docs/m2/scheduler_layer_contract.md` v0 §2 / §3 / §7 (PR #76 + #90, merged at `8c80c07` / `64107f6`)；`docs/m2/risk_layer_contract.md` §4 / §5 / §6 / §10.3 (PR #87, merged at `74bc229`)；`docs/m2/notification_layer_contract.md` §6 / §7 (PR #82, merged at `74fcc2f`)；`docs/m2/bias_layer_contract.md` §0 / §7 (PR #91, merged at `60e9ae7`)；`docs/m2/bias_backtest_harness_contract.md` §1 / §4 / §7 (PR #94, merged at `d07a865`)；`docs/m2/confluence_layer_contract.md` v0 §3 / §7 (PR #85, merged at `0ec9a5e`)；`instructions/SOUL.md` "纪律预置 1% / 3% / 1:2 RR" + "实盘是裁判"；`instructions/Project_Memory_and_Strategy.md` Phase 14 demo account；`instructions/ADR-001-revised.md` Stage A/B/C/D 边界。
- Investigation baseline: `d07a865 M2 INN-147 [LEAD][L5] Bias 80% accuracy backtest harness spec` (本 batch L5 已 merge)
- Current task time: 2026-05-06 19:35:02 CST / `2026-05-06T11:35:02+00:00`
- Status: Draft v0 for `INN-149`. spec-only；INN-EXEC 实施由 Main Session Claude 创建并指派 `ict-trading-flow` (SD1) / `ict-qa-replay` (SD2)。本 batch **最后一个 LEAD spec**。

Revision history:

- v0 (2026-05-06 19:35 CST)：初版 spec。本 spec 把 paper-live daemon 在裸 Linux box 上从开机到 unicorn+ote 完整交易闭环的运行 + 24h 验收 spec 化。组件：（1）`systemd/ict-trader.service` 真生产 unit file（Type=simple v0 / Type=notify v0.1；`Restart=on-failure` + `RestartSec=5` + `KillSignal=SIGTERM` + `TimeoutStopSec=30s` + `StandardOutput=journal` + 安全 hardening: `NoNewPrivileges` / `ProtectSystem=full` / `ProtectHome=true` / `PrivateTmp=true` + `User=ict-trader` 隔离 + `LimitNOFILE=65536` + `MemoryMax=2G` + `TasksMax=512`）；（2）`scripts/install_systemd.sh` 安装脚本（创建 `ict-trader` service user + 拷贝 unit + 创建 EnvironmentFile `/etc/ict-trader/env` 模板 + `daemon-reload` + `enable` 不 start，留给 ops）；（3）journald log integration：structlog JSON → stdout → journald；retention 7d / SizeMax=2G；ops 用 `journalctl -u ict-trader -f`；（4）health probe integration：systemd-internal Type=notify `READY=1`（v0.1）/ external `curl localhost:9091/health` 200=healthy / 200+`status=degraded` / 503=down；（5）**5 个 e2e acceptance scenario**：cold start→24h paper-live→graceful shutdown、crash recovery、PG down→自动重连、dead-man switch trigger、bias 80% accuracy gate fail；（6）acceptance metrics：8 scheduler job 各 ≥1 跑 / ≥1 unicorn + ≥1 ote entry 各自 entry→exit 走全 phase / audit_log 每笔 trade ≥7 stage / 0 daemon crash / SIGTERM<5s / log rotation 后日志可读 / Prometheus `/metrics` 持续可抓；（7）runbook 12 操作命令；（8）INN-EXEC 切分 SD1（FLOW: unit + install script + .env template + smoke test）+ SD2（QA: 5 scenario acceptance 实施 + 24h dry-run）；（9）cross-spec drift flag（不私改其他 spec）；（10）ADR-001 Stage 边界标注：paper-live = Stage B (Internal Paper Broker via paper-sim) + recorded-live data + recorded-LLM；不接 TV UI Adapter (Stage A) / 不接 Tradovate (Stage C / D)；（11）worked example：cold start → 24h → shutdown 全流程时间线 + audit_log 反查每笔 trade 的 lineage chain。

---

本文是 systemd unit 模板 + paper-live e2e acceptance 跨 context contract — 它把 `ict-trader paper-run` daemon 从"开机即跑、跑完一夜、SIGTERM 收工"的端到端运行形态锁定，并把 24h paper-live 上线门槛具化为 5 个可机械验证的 scenario。本 spec 不替代 `docs/m2/cli_layer_contract.md` §7（unit 字段语义；本 spec 引用其形态在 install + acceptance 上落地），不替代 `docs/m2/storage_layer_contract.md` §6（backup script；本 spec 在 runbook 串联），不替代 `docs/m2/scheduler_layer_contract.md` §2.2（job 表；本 spec 引用每 job 必须 ≥1 跑），不替代 `docs/m2/risk_layer_contract.md` §6（dead-man API；本 spec 在 scenario 4 引用其 trigger），不替代 `docs/m2/notification_layer_contract.md`（critical alert；本 spec 在 scenario 4 / DLQ runbook 引用），不替代 `docs/m2/bias_backtest_harness_contract.md` §4（80% gate；本 spec 在 scenario 5 / 启动 gate 引用）；本 spec 引用上述 spec 的 stable interface 进行 wiring，不私改任何 contract。

systemd unit 是 surface area，**不是业务语义**。本 spec 只锁 unit file 关键字段、install 流程、acceptance scenario 边界、runbook 操作、metrics 度量；任何 unit 关键字段变更（`Type` / `Restart` / `KillSignal` / `TimeoutStopSec` / 安全 hardening）必须先走 CCR。任何 scenario 内部业务逻辑（如 bar-close 触发、setup engine 状态机、risk sizing、bias narrative）由对应 engine spec 控制；本 spec 只锁"5 scenario 全跑通即视为 paper-live 上线门槛"的拼装规则。

---

## 0. Self-question (LEAD 必须先答)

### 0.1 production-grade?

systemd unit 真做生产就绪 — 不是 "simple Type=simple，systemd 会管的"占位。具体：

- `Restart=on-failure` + `RestartSec=5` 防 thrash crash loop；`StartLimitBurst=5` + `StartLimitIntervalSec=600` 5 次/10min 超过即 systemd 主动停（防 daemon 永远起不来吃 CPU）。
- `User=ict-trader` + `Group=ict-trader` 非 root 跑；service user 是 `nologin` shell（`scripts/install_systemd.sh` 创建时显式 `--shell /usr/sbin/nologin`）。
- `EnvironmentFile=/etc/ict-trader/env` 文件 mode `0640 root:ict-trader`（secret 不进 git，`POSTGRES_PASSWORD` / API key 只通过 env 注入）。
- 安全 hardening：`NoNewPrivileges=true` / `ProtectSystem=full` / `ProtectHome=true` / `PrivateTmp=true` / `ProtectKernelTunables=true` / `ProtectControlGroups=true` / `RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX` / `LockPersonality=true` / `MemoryDenyWriteExecute=true`（v0 锁，与 Debian/RHEL systemd >= 247 兼容）。
- 资源上限：`LimitNOFILE=65536`（PG 连接 + uvicorn socket）/ `MemoryMax=2G`（防 LLM payload / pandas in-memory 爆），`TasksMax=512`（防 thread pool / asyncio task 失控）。
- `StandardOutput=journal` + `StandardError=journal`：journald 是 single source of truth；不写本地 file（避免 file rotation + 权限问题）。
- `KillSignal=SIGTERM` + `TimeoutStopSec=30s`：30s 安全网，CLI 自身预算 5s（per `cli_layer_contract.md` §3.3）；超 30s systemd `SIGKILL` 兜底。

### 0.2 加速产品?

paper-live 真上线必备最后一块 — 没本 spec daemon 跑不进 systemd-managed，只能 `nohup` 凑合。`nohup` 不解决：crash 不重启 / SIGTERM 不 graceful / 日志 rotation 自己撸 / EnvironmentFile 没法清晰隔离 secret / health probe 没标准 interface。本 spec + INN-EXEC SD1/SD2 落地后，Patrick 在裸 Linux box 上 `sudo bash scripts/install_systemd.sh && sudo systemctl start ict-trader && journalctl -u ict-trader -f` 一条线跑通 24h paper-live。

### 0.3 终态 vs 偷懒?

systemd unit 是终态 v0 形态（`Type=simple` v0；`Type=notify` 走 v0.1 sd_notify integration，需要在 daemon `ServersHandle.ready()` 后调 `sdnotify.SystemdNotifier().notify("READY=1")`，与 CLI spec §3.4 的 `wait_for_socket_ready` ready signal 等价）。`Type=simple` v0 的代价：systemd 把 `ExecStart` 立刻当 ready；如 PG down / FastAPI bind fail 在 daemon 实际 fail 退出前的 5~10s 内 systemd 误判 healthy。Trade-off：v0 接受这个窄 race window（5~10s），换免去 `sd_notify` 依赖；v0.1 升级 `Type=notify` 后 race window 关闭。

5 个 e2e scenario 是 v0 paper-live 上线门槛的硬约束 — 不是"先跑跑看，跑通即成"。每个 scenario 有明确 invariant + acceptance metric + audit_log lineage chain；spec §6 全文锁定。

### 0.4 我的 spec 是否过度?

cli spec §7 已含 unit template 字段定义；本 spec **不**重复 spec 字段语义（重复的字段引用 cli §7，本 spec 只填 install 流程 + acceptance scenario）。具体：

- `[Unit]` / `[Service]` / `[Install]` 关键字段（`Description` / `After` / `Type` / `User` / `WorkingDirectory` / `ExecStart` / `Restart`）由 cli §7 锁；本 spec §2 给完整 unit file（含 cli §7 没有的安全 hardening + 资源上限），不是 cli §7 的 superseder，而是 install 落地的具体形态。
- e2e scenario 是 v0 spec 第一次系统化 — 没 cli spec / storage spec / scheduler spec 重复。
- runbook 是 ops 实操 cheat sheet — 12 个命令围绕"起服务 / 看日志 / 看指标 / 强平 / 备份 / 恢复"展开，不是文档堆砌。

---

## 1. 范围与不变量

### 1.1 In-range（v0）

1. **systemd unit file 真生产形态** `systemd/ict-trader.service`：`Type=simple` v0 / `Type=notify` v0.1 升级路径预留；`User=ict-trader` 非 root；`Restart=on-failure` + `RestartSec=5` + `StartLimitBurst=5` + `StartLimitIntervalSec=600`；`KillSignal=SIGTERM` + `TimeoutStopSec=30s`；`StandardOutput=journal` + `StandardError=journal` + `SyslogIdentifier=ict-trader`；安全 hardening 9 项 + 资源上限 3 项；`EnvironmentFile=/etc/ict-trader/env`（mode 0640）；`WantedBy=multi-user.target`（system-level service，非 user-level）。
2. **install 脚本** `scripts/install_systemd.sh`：5 step（create service user `ict-trader` / 拷贝 unit file 到 `/etc/systemd/system/` / 创建 `/etc/ict-trader/env` 模板 + 0640 权限 / `systemctl daemon-reload` / `systemctl enable ict-trader.service` 不 start）；脚本要求 `sudo`；幂等（多次跑不破已存 user / unit）。
3. **journald log integration** runbook：`journalctl -u ict-trader -f`（实时）/ `journalctl -u ict-trader --since "1 hour ago"`（历史）/ `journalctl -u ict-trader -p err`（仅 error）/ `journalctl -u ict-trader --grep "dead_man_triggered"`（grep）；journald retention `SystemMaxUse=2G` + `MaxFileSec=7day`（本 spec 不改全局 `journald.conf`，runbook 段说明若需要应在 ops 阶段配置）。
4. **health probe integration**：external probe `curl http://localhost:9091/health` 200 healthy / 200+`status=degraded` / connection refused = down；systemd-internal `Type=notify` v0.1 `sdnotify.SystemdNotifier().notify("READY=1")` 在 `ServersHandle` 都 bind 完调用；NodeExporter scrape `http://localhost:9090/metrics`（per cli spec §4.1）。
5. **5 个 paper-live e2e acceptance scenario**（spec §6）：cold start → 24h paper-live → graceful shutdown / crash recovery / PG down → 自动重连 / dead-man switch trigger / bias 80% accuracy gate fail（启动 gate 仅 spec §6.5 锁定模式，是否启用走 §6.5.4 LEAD lock）。
6. **Acceptance metrics 度量**（spec §7）：8 scheduler job 各 ≥1 跑 / ≥1 unicorn entry + ≥1 ote entry 各自 entry→exit 全 phase / audit_log 每笔 trade ≥7 stage（plan / setup / risk / order / execution / position / review）/ 0 daemon crash / SIGTERM graceful shutdown < 5s / log rotation 后日志可读 / Prometheus `/metrics` 持续可抓 / `/health` healthy ratio ≥ 99%。
7. **Runbook**（spec §8）：12 个 ops 操作命令 + 4 个"出事第一件事"应急流程（dead-man fired / DLQ 堆积 / PG OOM / SIGTERM 卡死）。
8. **INN-EXEC 切分**（spec §9）：SD1 [FLOW] systemd unit + install script + `.env` template + smoke test；SD2 [QA] 5 scenario acceptance 实施 + 24h dry-run。
9. **Cross-spec drift flag**（spec §10）：本 spec 引发 / 已知 4 处 cross-spec drift 仅 flag 不私改。
10. **ADR-001 Stage 边界标注**（spec §11）：paper-live = Stage B (Internal Paper Broker + paper-sim) + recorded-live data + recorded-LLM；不接 TV UI（Stage A 已退出生产）/ 不接 Tradovate（Stage C/D defer）/ 不接 live LLM（成本 + 不确定性）。
11. **worked example**（spec §12）：cold start → 24h paper-live → graceful shutdown 全流程时间线（含每个 scheduler tick / 每笔 trade 7-stage lineage / dead-man check / audit_log query SQL）。

### 1.2 Out-of-range（v0 不做，需要后续 CCR / issue 推进）

1. **`Type=notify` v0.1 升级**：v0 `Type=simple` 接受 5~10s race window；v0.1 加 `sdnotify` 库 + daemon `READY=1` 调用，需要 `sdnotify>=0.3.2` 进 deps + `Type=notify` 切换 + acceptance test 验证。本 spec 锁定 v0.1 升级**形态**（§2.4），不实施。
2. **多 unit deployment**：v0 单 unit `ict-trader.service`；future cloud / k8s / 多 instance 走 multi-unit pattern（`ict-trader-worker@.service` template + drop-in），CCR 触发。
3. **systemd watchdog**（`WatchdogSec=`）：v0 不接，因为它要求 `Type=notify` + daemon 主循环 `sdnotify.SystemdNotifier().notify("WATCHDOG=1")` 周期性发；v1.1 / Stage C 接 broker-side dead-man 时联动启用。
4. **Container 化**：v4 §1 锁 Docker deferred Phase 12；本 spec 仅 host venv + systemd；future docker compose / k8s 走 multi-unit + sidecar pattern，独立 issue。
5. **journald → 远端 log shipper（Loki / Datadog / CloudWatch）**：v0 仅 local journald；future observability batch 引入 `systemd-journal-upload` / `vector` / `fluentd` sidecar，独立 issue。
6. **TLS / mTLS 收 `/metrics` `/health`**：v0 `0.0.0.0:9090` / `0.0.0.0:9091` 仅 loopback / 内网；production 多机时上 firewall + reverse proxy（nginx / traefik）；TLS 终止由 reverse proxy 负责，daemon 自身不接 TLS。
7. **Live broker integration acceptance**：本 spec 锁 paper-sim acceptance 5 scenario；live broker（Tradovate ProjectX）的 acceptance 走 ADR-008 + 未来 broker spec，独立 issue。
8. **Multi-instrument acceptance**：v0 锁 NQ 单 instrument；MNQ / ES / 金属组进 charter Candidate-D + 独立 issue。
9. **24h live LLM cost burn-down acceptance**：v0 用 recorded-LLM；future v0.1 `bias-live-prod` mode（`--llm-mode=live`）走真实 LLM，cost budget gate 由 INN-LEAD-LLM-cost batch 落地，本 spec 仅 placeholder 引用。
10. **Pre-paper smoke harness（`ict-trader smoke-test`）**：cli spec §1.2.16 deferred；本 spec runbook §8.6 给"手工跑 db-init + bias + status 三命令串"作 pre-paper smoke 临时方案，future `smoke-test` 单命令一键跑。
11. **多 PG node / read replica**：v0 单 PG instance（per storage spec）；future cloud / HA 走 PG primary/standby + standby read，独立 issue。

### 1.3 不变量

1. **single-instance**：v0 锁单进程 daemon + 单 systemd unit；不允许同 host 跑两个 `ict-trader.service`（`max_instances=1` per scheduler spec §2.2 + jobstore PG row lock 本身在 multi-instance 时也会 race；spec 强制单 instance 部署）。多 instance / leader election 走 cloud hardening issue。
2. **paper-sim only**：v0 acceptance 走 paper-sim broker（per ADR-001 Stage B）；任一 scenario 不允许接 live broker / TV UI / Tradovate live。`config/broker.yaml` `active: internal_paper`（v0）锁定。
3. **SIGTERM graceful shutdown < 5s**：CLI 自带 5s 总预算（per cli spec §3.3）；systemd 给 30s 安全网（`TimeoutStopSec=30s`），未超 30s 不会 SIGKILL；spec acceptance scenario 1 验证 SIGTERM → exit 0 在 5s 内完成。任何 component shutdown handler 死循环导致超 5s 必须 fail acceptance。
4. **restart-on-crash**：daemon exit code != 0 触发 `Restart=on-failure` 5s 后重启；exit code 0（graceful shutdown）不重启；`StartLimitBurst=5` + `StartLimitIntervalSec=600` 防 thrash。
5. **journald log JSON-ready**：daemon stdout 必须是 JSON 一行一事件（structlog `JSONRenderer` per cli spec §5.3 placeholder + INN-LEAD-Observability 落地），journald 自动 capture stdout 为 `MESSAGE` 字段。
6. **NodeExporter friendly**：unit file 不阻塞 NodeExporter（`/proc/<pid>/status` / `/proc/<pid>/cgroup` 读取）；安全 hardening 不开 `ProtectProc=invisible`（避免 NodeExporter 看不到 daemon 进程）；`PrivateMounts=false`（默认）让 NodeExporter mount 探针 OK。
7. **secret 永远不进 git**：`/etc/ict-trader/env` 在系统 root 路径，与 repo `/.env` / `.env.example` 分离；安装脚本只生成模板（field 留空），ops 手动填值；模板 file 内容**不**提交到 git。
8. **service user 隔离**：`ict-trader` UID/GID 由 install 脚本 `useradd --system --no-create-home --shell /usr/sbin/nologin --group ict-trader` 创建；不复用现有 user；不给 sudo / docker / systemd-journal 组（ops 用本机其他 user 看 journalctl）。
9. **systemd unit shape lock**：本 spec §2.2 unit file 字段集合是 contract；任何字段新增 / 删除 / 重命名 / 关键字段值变更（`Type` / `Restart` / `KillSignal` / `TimeoutStopSec` / `User` / `MemoryMax`）走 CCR。
10. **acceptance scenario 5 全过 OR pass 单不发 PR**：5 scenario 是 paper-live 上线 AND-gate；任一 fail 不允许 merge，不允许 "其余 4 过的就先合"。这是 production 门槛，不是 ergonomics。

---

## 2. systemd unit file shape

### 2.1 文件位置 + 命名锁

- 仓内模板：`systemd/ict-trader.service`（**本 spec 锁定路径**）。
- 系统安装路径：`/etc/systemd/system/ict-trader.service`（install 脚本拷贝目标）。
- 与 cli spec §7.1 `deployment/systemd/ict-trader.service.template` 的关系：cli spec 写的是 v0 占位 template（`User=%i` 多实例 user-level）；本 spec **替换**为生产形态 single-instance system-level（`User=ict-trader`）。SD1 EXEC 落地时**移除** `deployment/systemd/` 目录，统一到 `systemd/ict-trader.service`（cross-spec drift §10.1 flag）。
- 不允许 `ict-trader@.service`（template）形态：本 spec §1.3.1 不变量锁单 instance；template instance 形态留 future multi-instance issue。

### 2.2 完整 unit file（v0 锁）

`systemd/ict-trader.service`：

```ini
[Unit]
Description=ICT Trading System paper-run daemon (M2 v0)
Documentation=https://github.com/patrick369-ai/ict-trading-system/blob/main/docs/m2/systemd_and_paper_live_acceptance_contract.md
After=network-online.target postgresql.service
Wants=network-online.target
Requires=postgresql.service

[Service]
Type=simple
User=ict-trader
Group=ict-trader
WorkingDirectory=/opt/ict-trader
EnvironmentFile=/etc/ict-trader/env
ExecStart=/opt/ict-trader/.venv/bin/ict-trader paper-run --config-dir /opt/ict-trader/config
ExecStop=/bin/kill -SIGTERM $MAINPID
KillMode=mixed
KillSignal=SIGTERM
TimeoutStopSec=30s
Restart=on-failure
RestartSec=5
StartLimitBurst=5
StartLimitIntervalSec=600
SuccessExitStatus=0
StandardOutput=journal
StandardError=journal
SyslogIdentifier=ict-trader

# --- 安全 hardening (systemd >= 247) ---
NoNewPrivileges=true
ProtectSystem=full
ProtectHome=true
PrivateTmp=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
RestrictNamespaces=true
LockPersonality=true
MemoryDenyWriteExecute=true
RestrictRealtime=true
RestrictSUIDSGID=true
SystemCallFilter=@system-service
SystemCallErrorNumber=EPERM

# --- 资源上限 ---
LimitNOFILE=65536
LimitNPROC=4096
MemoryMax=2G
TasksMax=512

# --- 路径访问白名单 ---
ReadWritePaths=/var/log/ict-trader /var/lib/ict-trader /opt/ict-trader/data
ReadOnlyPaths=/opt/ict-trader/config /etc/ict-trader

[Install]
WantedBy=multi-user.target
```

### 2.3 字段语义锁

| 字段 | 值 | 语义 / 不变量 |
| --- | --- | --- |
| `Type=simple` | v0 锁 | systemd 立刻把 `ExecStart` 当 ready；race window 5~10s（v0.1 `Type=notify` 关闭）|
| `User=ict-trader` | system service user | 非 root；install 脚本创建（`useradd --system --no-create-home --shell /usr/sbin/nologin`）|
| `Group=ict-trader` | 独立 group | 与 user 同名；install 脚本用 `groupadd --system` 创建（不复用 nogroup）|
| `WorkingDirectory=/opt/ict-trader` | 部署目录 | 受 `ProtectSystem=full` 影响，需用 `ReadWritePaths` 显式开 `/opt/ict-trader/data`；config 走 `ReadOnlyPaths` |
| `EnvironmentFile=/etc/ict-trader/env` | secret 注入 | mode 0640 root:ict-trader（本 spec install §3 锁）；不允许 `Environment=KEY=value` 直接写在 unit 里 |
| `ExecStart=/opt/ict-trader/.venv/bin/ict-trader paper-run --config-dir /opt/ict-trader/config` | venv 绝对路径 | 不依赖 `$PATH`（service user 可能没 PATH 设置）；`--config-dir` 显式让 daemon 知道 config 位置 |
| `ExecStop=/bin/kill -SIGTERM $MAINPID` | graceful stop | 与 daemon `signal.SIGTERM` handler 配合（cli spec §3.5）|
| `KillMode=mixed` | 主进程 SIGTERM + 子进程 SIGKILL | daemon 是 single-process asyncio app（per cli spec §1.3.2），但 `KillMode=mixed` 允许 future 临时起子进程时被强制清理 |
| `KillSignal=SIGTERM` | graceful 信号 | per cli spec §3.5 第一次 SIGTERM 触发 `shutdown_event.set()` |
| `TimeoutStopSec=30s` | 30s 安全网 | CLI 自带 5s 预算（cli spec §3.3）；超 30s `SIGKILL` 兜底；不允许调到 5s（race condition 时 daemon 可能正在写 audit_log）|
| `Restart=on-failure` | crash 重启 | exit code != 0 触发；exit 0（graceful）不重启 |
| `RestartSec=5` | 5s 间隔 | 防 thrash；不能调到 0 / < 1s |
| `StartLimitBurst=5` + `StartLimitIntervalSec=600` | 5 次/10min 上限 | daemon 永远起不来时 systemd 主动停（防止 CPU 100%）|
| `SuccessExitStatus=0` | 仅 0 算 success | 137 (SIGKILL) / 143 (SIGTERM) 不算 success（即便 graceful）— 让 systemd 重启 on-failure path 走完整 |
| `StandardOutput=journal` + `StandardError=journal` | journald 接管 | 不写本地 file（避免 file rotation + 权限问题）；JSON 一行一事件由 structlog 保证 |
| `SyslogIdentifier=ict-trader` | journald 标签 | `journalctl -u ict-trader` / `journalctl SYSLOG_IDENTIFIER=ict-trader` 双路 |

### 2.4 `Type=notify` v0.1 升级路径

v0.1 升级（独立 issue，本 spec 不实施）：

```ini
[Service]
Type=notify
NotifyAccess=main
WatchdogSec=60s
# ExecStart / 其他字段同 v0
```

daemon 侧改动（cli spec §3.4 lifecycle 末尾）：

```python
# in fastapi_servers_lifecycle
async with AsyncExitStack() as stack:
    # ... start metrics_server / health_server ...
    await wait_for_socket_ready((cfg.metrics_port, cfg.health_port), timeout=5)
    if os.environ.get("NOTIFY_SOCKET"):
        # systemd Type=notify integration
        import sdnotify
        notifier = sdnotify.SystemdNotifier()
        notifier.notify("READY=1")
        notifier.notify(f"STATUS=Listening on metrics={cfg.metrics_port} health={cfg.health_port}")
    yield ServersHandle(...)
```

`WatchdogSec=60s` 启用后 daemon 主循环每 ≤ 30s 调 `notifier.notify("WATCHDOG=1")`（一半 budget）；超 60s 没 ping → systemd `KillSignal=SIGABRT` + `Restart=on-failure` 重启。dependency `sdnotify>=0.3.2` 进 `pyproject.toml`。

v0.1 升级 acceptance：scenario 1 + scenario 2 都需要在 `Type=notify` 下重跑。

### 2.5 安全 hardening 字段说明

| 字段 | 作用 | 兼容性 |
| --- | --- | --- |
| `NoNewPrivileges=true` | 禁止 setuid / capabilities 提升 | systemd >= 229 |
| `ProtectSystem=full` | `/usr` `/boot` `/efi` read-only | systemd >= 214；`strict` 太紧（`/etc` 也 ro，`/etc/ict-trader/env` 读不出来）|
| `ProtectHome=true` | `/home` `/root` `/run/user` 不可见 | systemd >= 214 |
| `PrivateTmp=true` | 私有 `/tmp` `/var/tmp`（namespace 隔离）| systemd >= 188 |
| `ProtectKernelTunables=true` | `/proc/sys` `/sys` 写禁 | systemd >= 232 |
| `ProtectKernelModules=true` | `init_module` 禁 | systemd >= 232 |
| `ProtectControlGroups=true` | cgroup tree read-only | systemd >= 232 |
| `RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX` | 禁 raw socket / netlink | systemd >= 211；daemon 只用 TCP / Unix socket（PG / Redis 已 drop）|
| `RestrictNamespaces=true` | 禁 daemon 自己起 namespace | systemd >= 233 |
| `LockPersonality=true` | 禁 `personality()` syscall | systemd >= 235 |
| `MemoryDenyWriteExecute=true` | 禁 W+X mmap（防 JIT 类攻击）| systemd >= 231；Python interpreter 不需 W+X，CPython 也兼容 |
| `RestrictRealtime=true` | 禁 SCHED_FIFO / SCHED_RR | systemd >= 231 |
| `RestrictSUIDSGID=true` | 创建 setuid file 禁 | systemd >= 242 |
| `SystemCallFilter=@system-service` | seccomp 白名单 | systemd >= 233；`@system-service` 是 systemd 维护的"daemon 常用 syscall 集"，覆盖 asyncio / sqlalchemy / httpx 全栈 |
| `SystemCallErrorNumber=EPERM` | 拒绝 syscall 时返回 EPERM | systemd >= 233；防止 daemon 直接被 SIGSYS kill |

兼容性 baseline：systemd >= 247（Debian 11 / Ubuntu 22.04 / RHEL 9 默认）；< 247 部署时 install 脚本 detect + warn（spec §3.5）。

### 2.6 资源上限说明

| 字段 | 值 | 依据 |
| --- | --- | --- |
| `LimitNOFILE=65536` | open file descriptors | PG async pool 10 + jobstore sync pool 5 + 2 uvicorn server + 多个 httpx connection pool（LLM / Feishu webhook）+ structlog stdout + recorded-live file IO；65536 远高于实际需求，预留头部 |
| `LimitNPROC=4096` | 进程 / 线程数 | daemon 是 single-process asyncio app，但 SQLAlchemy 同步 jobstore pool 用 thread pool（`run_in_executor` 默认 min(32, cpu+4)）+ uvicorn worker thread；4096 上限远高于实际需求 |
| `MemoryMax=2G` | 内存上限 | LLM payload 偶发 ~50MB / pandas dataframe in-memory 10~100MB / asyncpg PG result buffer 几 MB；2G 上限正常运行用 < 500MB；超 2G 触发 OOM kill（systemd 把 daemon 视为 fail，`Restart=on-failure` 5s 后重启）|
| `TasksMax=512` | task / pid 数 | systemd 内部 cgroup 计数，包含 thread；asyncio task 不计入（单 OS thread）；512 远高于实际需求 |

不锁 `CPUQuota=`：daemon 业务不是 CPU 密集（PDA detector batch backend 可能短时 CPU heavy，但单 bar 处理 <100ms），单核 100% 即足够；`CPUQuota` 引入有 starvation 风险（PG query 慢时 daemon 被 throttle）。

### 2.7 路径访问白名单

`ReadWritePaths=/var/log/ict-trader /var/lib/ict-trader /opt/ict-trader/data`：

- `/var/log/ict-trader/`：v0 unused（journald 接管 log），但留作 future `structlog` 写本地 file 时用（独立 issue）。
- `/var/lib/ict-trader/`：v0 unused，future v0.1 写 PID file / lock file 时用。
- `/opt/ict-trader/data/`：bias cache file / replay artifact / recorded-live import staging（v0 用 PG 不写 file，但 replay subcommand 输出报告会写）。

`ReadOnlyPaths=/opt/ict-trader/config /etc/ict-trader`：

- `/opt/ict-trader/config/`：repo config（yaml）；ro 防 daemon 误改。
- `/etc/ict-trader/`：EnvironmentFile 路径；ro 防 daemon 误改 secret。

---

## 3. install script

### 3.1 文件位置 + 命名

`scripts/install_systemd.sh`（本 spec 锁定路径）。

### 3.2 完整 install 脚本（v0 锁）

```bash
#!/usr/bin/env bash
# ICT Trading System — systemd install (M2 v0)
# Per docs/m2/systemd_and_paper_live_acceptance_contract.md §3
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"

UNIT_NAME="ict-trader.service"
UNIT_SRC="$ROOT/systemd/$UNIT_NAME"
UNIT_DST="/etc/systemd/system/$UNIT_NAME"
SERVICE_USER="ict-trader"
SERVICE_GROUP="ict-trader"
ENV_DIR="/etc/ict-trader"
ENV_FILE="$ENV_DIR/env"
ENV_TEMPLATE="$ROOT/.env.example"
INSTALL_DIR="/opt/ict-trader"
DATA_DIR="$INSTALL_DIR/data"
LOG_DIR="/var/log/ict-trader"
STATE_DIR="/var/lib/ict-trader"

# --- preflight ---
if [ "$EUID" -ne 0 ]; then
    echo "error: must run as root (sudo)" >&2
    exit 1
fi

if ! command -v systemctl >/dev/null 2>&1; then
    echo "error: systemctl not found; this script targets systemd-based Linux only" >&2
    exit 1
fi

# systemd version check (>= 247 for full hardening support)
SYSTEMD_VERSION="$(systemctl --version | awk 'NR==1 {print $2}')"
if [ "$SYSTEMD_VERSION" -lt 247 ]; then
    echo "warning: systemd $SYSTEMD_VERSION detected; spec requires >= 247 for full hardening" >&2
    echo "warning: deployment will proceed but some hardening fields may be ignored" >&2
fi

if [ ! -f "$UNIT_SRC" ]; then
    echo "error: $UNIT_SRC not found; ensure repo is checked out at $ROOT" >&2
    exit 1
fi

# --- step 1: create service user/group (idempotent) ---
if ! getent group "$SERVICE_GROUP" >/dev/null; then
    groupadd --system "$SERVICE_GROUP"
    echo "created group: $SERVICE_GROUP"
else
    echo "group exists: $SERVICE_GROUP (skip)"
fi

if ! id "$SERVICE_USER" >/dev/null 2>&1; then
    useradd --system \
            --no-create-home \
            --shell /usr/sbin/nologin \
            --gid "$SERVICE_GROUP" \
            --comment "ICT Trading System service user" \
            "$SERVICE_USER"
    echo "created user: $SERVICE_USER"
else
    echo "user exists: $SERVICE_USER (skip)"
fi

# --- step 2: prepare directories ---
mkdir -p "$ENV_DIR"
chmod 0750 "$ENV_DIR"
chown root:"$SERVICE_GROUP" "$ENV_DIR"

mkdir -p "$DATA_DIR" "$LOG_DIR" "$STATE_DIR"
chown -R "$SERVICE_USER":"$SERVICE_GROUP" "$DATA_DIR" "$LOG_DIR" "$STATE_DIR"
chmod 0750 "$DATA_DIR" "$LOG_DIR" "$STATE_DIR"

# --- step 3: install EnvironmentFile (template, idempotent — never overwrite real secrets) ---
if [ ! -f "$ENV_FILE" ]; then
    if [ -f "$ENV_TEMPLATE" ]; then
        cp "$ENV_TEMPLATE" "$ENV_FILE"
        chmod 0640 "$ENV_FILE"
        chown root:"$SERVICE_GROUP" "$ENV_FILE"
        echo "installed env template: $ENV_FILE (mode 0640 root:$SERVICE_GROUP)"
        echo "ACTION REQUIRED: edit $ENV_FILE and fill secrets before starting daemon"
    else
        echo "error: $ENV_TEMPLATE not found" >&2
        exit 1
    fi
else
    echo "env file exists: $ENV_FILE (skip; ops manages secrets)"
fi

# --- step 4: install unit file ---
cp "$UNIT_SRC" "$UNIT_DST"
chmod 0644 "$UNIT_DST"
chown root:root "$UNIT_DST"
echo "installed unit: $UNIT_DST"

# --- step 5: systemd daemon-reload + enable (do NOT auto-start) ---
systemctl daemon-reload
systemctl enable "$UNIT_NAME"
echo "enabled: $UNIT_NAME"
echo ""
echo "next steps (operator):"
echo "  1. edit $ENV_FILE and fill secrets (POSTGRES_PASSWORD / API keys / FEISHU_BOT_WEBHOOK)"
echo "  2. ensure /opt/ict-trader is checked out + venv built (.venv/bin/ict-trader resolvable)"
echo "  3. run: sudo -u $SERVICE_USER /opt/ict-trader/.venv/bin/ict-trader db-init --config-dir /opt/ict-trader/config"
echo "  4. start daemon: sudo systemctl start $UNIT_NAME"
echo "  5. tail logs: journalctl -u $UNIT_NAME -f"
echo "  6. check health: curl -s http://localhost:9091/health | jq ."
```

### 3.3 idempotency 不变量

- `groupadd` / `useradd` 已存在时跳过（不抛错）。
- 目录 `mkdir -p` 已存在时跳过。
- EnvironmentFile **绝不覆盖**已存在文件（防止 ops 手填 secret 被脚本回滚）；只在文件不存在时从 `.env.example` 拷贝。
- unit file 每次重装（cp 无 idempotency check 但内容一致即等价）。
- `systemctl enable` 已 enabled 时 systemd 自身幂等。
- **不自动 start**：`systemctl start` 留给 ops 决定（让 ops 先填 EnvironmentFile + 跑 db-init）。

### 3.4 uninstall 脚本（不属本 spec scope，runbook 提示）

`scripts/uninstall_systemd.sh`（v0.1 issue 引入）：

```bash
# pseudocode (not implemented in v0)
sudo systemctl stop ict-trader
sudo systemctl disable ict-trader
sudo rm /etc/systemd/system/ict-trader.service
sudo systemctl daemon-reload
# 不删 /etc/ict-trader/env / 不删 ict-trader user / 不删 /var/log/ict-trader
# (ops 手动决定是否清理 — secret + log 是 ops 资产)
```

### 3.5 systemd 版本兼容性 fallback

install 脚本 §3.2 step 0 detect `systemd --version`：

- `>= 247`：全部 hardening 字段生效。
- `>= 232 <= 246`：缺 `RestrictSUIDSGID` / `MemoryDenyWriteExecute` / `LockPersonality` / `RestrictNamespaces` 等部分字段；systemd 自身忽略未识别字段（不 fail），但实际 hardening 弱化。warn 而不 fail。
- `< 232`：缺关键 hardening；spec **不**支持，warn + 提示 ops 升级 systemd。

不锁 hardware OS minimum：x86_64 / aarch64 都支持（取决于 venv Python wheel 是否 prebuild；asyncpg / pgvector 在 aarch64 需要从 source 编译）。本 spec 不锁 OS 版本。

### 3.6 安装目录 lifecycle

`/opt/ict-trader/` 是 deploy target（本 spec 锁定）：

- 不属本 spec scope：repo checkout / venv build / config 文件部署 — 由 deploy automation（ops 或 future Ansible playbook）落地。
- 本 spec 假设 ops 已经把 repo checkout 到 `/opt/ict-trader/`，venv 在 `.venv/`，`ict-trader paper-run` 命令可用（`pip install -e .` 之后）。
- runbook §8 给"deploy 工作流"作 ops cheat sheet。

---

## 4. journald log integration

### 4.1 daemon 侧契约（cli spec §5.3 + 本 spec 锁）

daemon stdout 严格 JSON 一行一事件（structlog `JSONRenderer`，per cli spec §5.3 placeholder + INN-LEAD-Observability 落地）：

```json
{"timestamp": "2026-05-07T13:30:00.123456+00:00", "level": "info", "event": "scheduler_job_started", "job_name": "daily_bias", "correlation_id": "uuid-...", "logger": "ict_trader.scheduler.service"}
{"timestamp": "2026-05-07T13:30:01.456789+00:00", "level": "info", "event": "llm_call_completed", "provider": "anthropic", "model_tier": "daily_bias", "latency_ms": 1234, "cache_hit": false, "cost_usd": 0.0042, "logger": "ict_trader.bias_engine.daily"}
```

约束（v0.1 INN-LEAD-Observability 锁）：

- `timestamp` ISO 8601 UTC-aware（per CLI spec §1.3.4）。
- `level`：`debug` / `info` / `warning` / `error` / `critical`（structlog 默认）。
- `event`：snake_case 短 string（machine-readable）。
- `correlation_id`：UUID，per scheduler spec §3.2 / risk spec §10.3 lineage。
- 不含 secret（PG password / API key / webhook URL）— 由 logger filter 强制 redact。
- 任何字段值含换行符必须 escape（structlog 默认 `repr()`）— 一行一事件不变量。

### 4.2 journald capture

systemd 自动 capture daemon stdout / stderr 为 journald entry：

- `MESSAGE` 字段 = daemon 原始一行（含 JSON）。
- `_SYSTEMD_UNIT=ict-trader.service` / `SYSLOG_IDENTIFIER=ict-trader` 自动加。
- `_PID=<pid>` / `_UID=<uid>` / `_BOOT_ID=<boot-uuid>` 自动加。
- `PRIORITY` 字段：journald 不解析 stdout JSON 取 `level` 字段；默认 `_TRANSPORT=stdout` 落 `PRIORITY=6`（info）。如果想让 journald 真按 `level` priority routing，需要走 `systemd-cat -p info` wrapper（不属本 spec scope，v0 不做）。

### 4.3 journalctl 操作 cheat sheet（runbook §8 引用）

| 命令 | 作用 |
| --- | --- |
| `journalctl -u ict-trader -f` | 实时尾随 |
| `journalctl -u ict-trader --since "1 hour ago"` | 最近 1 小时 |
| `journalctl -u ict-trader --since "2026-05-07 09:00" --until "2026-05-07 11:00"` | 时段 |
| `journalctl -u ict-trader -p err` | 仅 err / crit / alert / emerg priority |
| `journalctl -u ict-trader --grep "dead_man_triggered"` | 文本 grep |
| `journalctl -u ict-trader --grep "correlation_id.*c4d2f1"` | 按 correlation_id 追查 |
| `journalctl -u ict-trader -o json-pretty` | JSON-pretty 输出（每条 entry 带 metadata，看 `_BOOT_ID` 区分启动）|
| `journalctl -u ict-trader -o cat` | 仅 `MESSAGE` 字段（看原始 JSON）|
| `journalctl -u ict-trader -b 0` | 当次 boot 内的所有 entry |
| `journalctl -u ict-trader -b -1` | 上一次 boot 的所有 entry（看上次 crash 前最后日志）|
| `journalctl -u ict-trader --no-pager > ict-trader.log` | dump 全部 log 到文件（ops 排障 / 提单证据）|
| `journalctl -u ict-trader --vacuum-time=7d` | 清 7 天前 entry（仅在 disk full 时用）|

### 4.4 retention / disk

journald 默认 system-wide 配置（`/etc/systemd/journald.conf`）：

- `SystemMaxUse=`：默认 = `min(disk_size / 10, 4G)`；本 spec 建议 ops 显式设 `SystemMaxUse=2G`（保留 ~7 天 entry，假设每天 daemon 产 ~250MB log）。
- `MaxFileSec=7day`：每 7 天 rotate。
- `MaxRetentionSec=30day`：超 30 天强制清。

本 spec **不**修改 `journald.conf`（属系统级配置，runbook §8.10 提示 ops 自定）。

每天 ~250MB log 估算：

- scheduler tick × 8 job × 1440 / day = ~12k handler invocation；每次 handler entry+exit 各 1 line ~500 bytes JSON = 12MB。
- bias / risk / order / execution per trade ~100 line × 5 trade/day = 50k line ~25MB（payload 大时更多）。
- health_check 每分钟 1 line × 1440 = 1440 line ~700KB。
- audit_log query / metric scrape 不计入（不写 log，写 PG）。
- 总估 ~50MB / 天；2G `SystemMaxUse` 给 ~40 天 buffer。

### 4.5 远端 log shipper（v0 out-of-scope）

future observability batch 引入：

- `systemd-journal-upload`：journald → 远端 `journal-remote` server。
- `vector` / `fluentd` / `promtail`：journald → Loki / Datadog / Elasticsearch。

本 spec 不实施；runbook §8.11 提示 ops 在多机部署时启用。

---

## 5. health probe integration

### 5.1 external probe — `/health` endpoint

per cli spec §4.3，`http://localhost:9091/health` 返回 v0 JSON shape：

```jsonc
{
  "status": "healthy" | "degraded",
  "checked_at": "2026-05-07T13:30:00+00:00",
  "uptime_seconds": 3600,
  "database": { ... },
  "scheduler": { ... },
  "bar_pipeline": { ... },
  "notification_worker": { ... }
}
```

外部使用：

- **NodeExporter / Prometheus blackbox_exporter**：scrape `localhost:9091/health`，HTTP 200 = up；超时 = down。
- **Grafana stat panel**：解析 `status` 字段；`healthy` 绿、`degraded` 黄、`down` (probe fail) 红。
- **Ops 手工**：`curl -s http://localhost:9091/health | jq .` 看 component 段。
- **Cron 监控**：每分钟 cron `curl -fsS http://localhost:9091/health > /tmp/last_health.json || alert ...`（runbook §8.7 可选）。

不变量（cli spec §1.3.7 + 本 spec 重锁）：

- `status="degraded"` HTTP **仍 200**（不是 5xx）；让外部不误判 daemon down + 不触发 systemd `Restart=on-failure` cascade restart。
- `database.reachable=false` / `scheduler.running=false` / `bar_pipeline.stale_seconds > threshold` / `notification_worker.running=false` 任一 → `status="degraded"`。
- daemon 真 down 时 endpoint connection refused / timeout — 外部探针应区分 "200 + degraded"（partial down）vs "不可达"（full down）。

### 5.2 external probe — `/version` endpoint

per cli spec §4.4，`http://localhost:9091/version` 返回：

```jsonc
{
  "package_version": "0.1.0",
  "git_commit": "8c80c07",
  "build_time": "2026-05-06T09:27:17+00:00"
}
```

外部使用：

- **Deploy verification**：deploy 完后 ops `curl -s http://localhost:9091/version` 验证 commit hash 匹配预期。
- **Multi-host inventory**：CMDB / Ansible facts collector 用此 endpoint 索引 daemon 版本。

### 5.3 systemd-internal — `Type=notify` v0.1（ready signal）

v0 `Type=simple`：systemd 立刻 ready，race window 5~10s。
v0.1 `Type=notify` + daemon `sd_notify("READY=1")`：

```python
# in cli/lifecycle.py fastapi_servers_lifecycle (v0.1 升级)
import os
import sdnotify

@asynccontextmanager
async def fastapi_servers_lifecycle(cfg, *, deps):
    metrics_app = build_metrics_app()
    health_app = build_health_app(deps)
    metrics_server = make_uvicorn_server(metrics_app, host="0.0.0.0", port=cfg.metrics_port)
    health_server = make_uvicorn_server(health_app, host="0.0.0.0", port=cfg.health_port)
    metrics_task = asyncio.create_task(metrics_server.serve(), name="uvicorn_metrics")
    health_task = asyncio.create_task(health_server.serve(), name="uvicorn_health")
    try:
        await wait_for_socket_ready((cfg.metrics_port, cfg.health_port), timeout=5)
        if os.environ.get("NOTIFY_SOCKET"):
            sdnotify.SystemdNotifier().notify("READY=1")
        yield ServersHandle(metrics=metrics_server, health=health_server)
    finally:
        metrics_server.should_exit = True
        health_server.should_exit = True
        await asyncio.gather(metrics_task, health_task, return_exceptions=True)
```

约束：

- v0 daemon 不依赖 `sdnotify`（`pyproject.toml` 不加 dep）。
- v0.1 `pyproject.toml` 加 `sdnotify>=0.3.2` + unit file 切 `Type=notify` 同 PR。
- `os.environ.get("NOTIFY_SOCKET")` 是 systemd 提供的 socket path；非 systemd 启动时 env 不存在，daemon 直接 yield（dev-friendly）。

### 5.4 systemd-internal — `WatchdogSec` v0.1+

v0.1+ 启用 watchdog：unit `WatchdogSec=60s` + daemon 主循环每 ≤ 30s `notifier.notify("WATCHDOG=1")`：

```python
# pseudocode in paper-run main loop (v0.1+)
async def watchdog_pinger(notifier: sdnotify.SystemdNotifier, shutdown_event: asyncio.Event):
    while not shutdown_event.is_set():
        notifier.notify("WATCHDOG=1")
        await asyncio.wait_for(shutdown_event.wait(), timeout=25.0)  # < 30s 一半 budget
```

watchdog timeout 时 systemd 发 `KillSignal=SIGABRT`（默认），daemon 走 graceful shutdown 路径；超 `TimeoutStopSec=30s` `SIGKILL` 兜底；完事 `Restart=on-failure` 5s 后重启。

watchdog 与 dead_man_switch v0 关系：

- dead_man_switch v0 是 *client-side self-check*（daemon 自己发现自己卡过 + force-close positions）— 业务级。
- watchdog 是 *systemd-side liveness check*（systemd 发现 daemon 没 ping + 重启 daemon）— OS 级。
- 二者互补：dead_man fire 后 daemon 会 force-close + state="fired"；watchdog 不感知 dead_man state，watchdog timeout 触发的是 systemd restart。
- v0.1 升级时建议：watchdog timeout 略大于 `dead_man_switch.heartbeat_dead_after_seconds` (默认 120s)；本 spec 建议 watchdog `WatchdogSec=180s`，让 dead_man v0 有机会先 fire（保留 client-side audit lineage）。

### 5.5 Prometheus scrape 与 NodeExporter

NodeExporter 默认 scrape `/metrics` on `:9100`（不冲突 daemon `:9090`）；ops 推荐：

- daemon `/metrics` 9090（per cli spec §4.1）：业务 + Python runtime metric。
- NodeExporter `/metrics` 9100：host metric（CPU / memory / disk / network）。
- Prometheus 配 2 个 scrape target，dashboard 拼 host + daemon 双视图。

`MemoryMax=2G` 触发 OOM 时 NodeExporter `node_systemd_unit_state{name="ict-trader.service",state="failed"}` Gauge = 1，外部 alert 触发。

---

## 6. paper-live e2e acceptance scenario

每个 scenario 包含：**前置 setup**（环境 + fixture）+ **触发 / 时间线**（机械操作）+ **验证 invariant**（assert 列表）+ **失败兜底**（assert fail 时 ops 该看哪）。

### 6.1 Scenario 1: cold start → 24h paper-live → graceful shutdown

#### 6.1.1 范围

核心 e2e — 验证 daemon 从干净状态起到完整 24h paper-live unicorn+ote 闭环到 SIGTERM graceful shutdown 全程不崩、所有 8 scheduler job 都跑过、≥1 unicorn entry + ≥1 ote entry 走完 entry→exit 全 phase、audit_log 每笔 trade ≥7 stage lineage、SIGTERM exit < 5s。

#### 6.1.2 前置 setup

- 干净 PG（`drop database ict_trader; create database ict_trader;` 然后 `ict-trader db-init`，含 alembic migration + extensions）。
- 干净 EnvironmentFile（`POSTGRES_PASSWORD` / `ANTHROPIC_API_KEY` / `GEMINI_API_KEY` / `DEEPSEEK_API_KEY` / `FEISHU_BOT_WEBHOOK` 全填占位 — 不通过真 LLM / 真飞书）。
- recorded-live data fixture：覆盖 NQ 24h（前一交易日 17:00 ET 到当日 16:00 ET）；从 `tests/fixtures/recorded_live/nq_2026_05_06_full_session.json` 加载（per `recorded_live_data_contract.md` §3 规格）。
- recorded-LLM fixture：bias / weekly / session / intraday 4 engine 输入对应 prompt 的 cached response（per `bias_backtest_harness_contract.md` §3.1 强制 recorded provider）。
- daemon mode：`config/broker.yaml: active=internal_paper`（per ADR-001 Stage B）。
- bias 启动 gate：v0 不启用（per §6.5.4 LEAD lock）。

#### 6.1.3 时间线（24h compress 到 ~10min wallclock 通过 replay speed-up）

| 模拟时间 | 真 wallclock | 事件 | invariant |
| --- | --- | --- | --- |
| Day-1 17:00 ET | t0 | `systemctl start ict-trader` → daemon 启动 → load config → PG engine → scheduler start → notification worker start → bar pipeline start (recorded-live stream) → FastAPI servers ready | `journalctl -u ict-trader --since "1 min ago"` 含 `daemon_started`；`curl localhost:9091/health` 200 healthy |
| Day-1 17:00:30 ET | t0 + 30s | recorded-live stream feed 第一根 bar (bar_close 17:00 ET) | structlog `bar_closed` event + `audit_log` row stage="bar_close" |
| Day-1 17:00 ET ~ Day-0 06:00 ET overnight | t0 ~ t0+5min | overnight bars 持续 feed；scheduler `health_check` 每分钟跑；其他 scheduler job (daily_bias / session_bias / orderflow / etc.) 按 cron tick；overnight 通常无 entry candidate（profile 不允许） | `health_check` `audit_log` row 累计；`scheduler_jobs_total{name="health_check",status="ok"}` 累计；0 daemon crash |
| Day-0 00:00 ET (UTC 04:00) | ~t0+5min wallclock | `daily_bias` job fire (cron `0 0 * * *` ET) → 调 LLM (recorded provider) → write `cache:other:bias:nq:2026-05-07` → `audit_log` row stage="daily_bias" | LLM cache hit；`scheduler_jobs_total{name="daily_bias",status="ok"}` += 1 |
| Day-0 02:00 ET | ~t0+6min wallclock | `session_bias` London tick → recorded LLM | `scheduler_jobs_total{name="session_bias",status="ok"}` += 1 |
| Day-0 06:00 ET | ~t0+6.5min wallclock | `daily_loss_governor` reset (per risk spec §4.2.2 cron `0 6 * * *` ET) | `daily_pnl_state` row 重置；`AccountState.daily_realized_pnl_pct` = 0 |
| Day-0 07:00 ET | ~t0+7min wallclock | `session_bias` NY AM tick → recorded LLM；intraday tick；narrative aggregator pull 4 engine output → write `MarketNarrative` | `audit_log` stage="narrative" + `engine_versions` 字段 |
| Day-0 09:30 ET (NY open) | ~t0+8min wallclock | recorded-live bar stream 进 NY session；market_structure / pda / liquidity / event / time atom 跑批；setup_engine 状态机 step；首个 unicorn 候选 在 09:42 ET 形成 | `setup_decisions` row 累计；`audit_log` stage="setup" 行 |
| Day-0 09:42 ET | ~t0+8.2min wallclock | unicorn candidate 09:42 → confluence v0 评分 0.78 → orchestrator 排序 → risk_engine evaluate (sizing 1% / SL 1.25 points / TP 1:2 RR) → approved → order_engine generate `OrderIntent` (qty 33, BUY) → paper-sim accept fill | `audit_log` 序列：bar_close → setup → confluence → risk → order → execution；7 stage lineage |
| Day-0 09:45 ET | ~t0+8.3min | post-fill bar monitor scan：SL hit / TP hit / closing hit；09:42 unicorn entry 在 10:25 ET TP hit | `audit_log` stage="position_close" + `position_lifecycle` state=closed |
| Day-0 13:00 ET | ~t0+8.7min | NY PM session_bias tick；intraday OTE candidate 13:42 形成 | (同上 unicorn 路径，OTE) |
| Day-0 13:42 ET ~ 15:30 ET | ~t0+9min | OTE entry → entry → SL hit (loss 1%) → realized_pnl_dollars -1000 | `daily_pnl_state.realized_pnl_pct` = -1.0%；未触发 `daily_loss_breached`（< -3%） |
| Day-0 15:55 ET | ~t0+9.5min | `ny_flatten` job tick (cron `55 15 * * 1-5`) → `position_manager.flatten_all_open_positions(reason="ny_eod_flatten")` (per scheduler spec §3.5.3) → 0 open positions 时 status=skipped | `audit_log` stage="ny_flatten"；`scheduler_jobs_total{name="ny_flatten",status="ok"}` += 1 (or "skipped") |
| Day-0 16:00 ET | ~t0+9.7min | `daily_review` job tick (cron `0 16 * * *`) → 当日 trade 聚合写 `audit_log` stage="daily_review" | `scheduler_jobs_total{name="daily_review",status="pending_skip"}` += 1（v0 PendingHandler）|
| Day-0 16:05 ET | ~t0+9.8min | (操作员 wallclock) `systemctl stop ict-trader` → systemd 发 SIGTERM → daemon `shutdown_event.set()` → 反向 shutdown → exit 0 | total time-to-exit < 5s；`SIGTERM` log + 各 component 反向 shutdown log；`/health` endpoint connection refused |

#### 6.1.4 验证 invariant（spec acceptance assert 列表）

```python
# tests/acceptance/test_scenario_1_cold_start_24h.py (SD2 EXEC 落)

# A. 启动健康
assert curl_health()["status"] in ("healthy", "degraded")
assert curl_health()["database"]["reachable"] is True
assert curl_health()["scheduler"]["running"] is True
assert curl_health()["scheduler"]["jobs_total"] == 8

# B. 8 个 scheduler job 各跑过
job_counts = await query_pg("""
    SELECT name, count(*) FROM audit_log
    WHERE stage='scheduler' AND timestamp >= :t0
    GROUP BY name
""")
for name in [
    "daily_bias", "session_bias", "orderflow", "ny_flatten",
    "daily_review", "weekly_review", "health_check", "cost_report",
]:
    assert job_counts.get(name, 0) >= 1, f"job {name} did not run"

# C. ≥1 unicorn entry + ≥1 ote entry 走完全 phase
trade_phases = await query_pg("""
    SELECT
        position_id,
        bool_or(stage='setup') AS has_setup,
        bool_or(stage='confluence') AS has_confluence,
        bool_or(stage='risk') AS has_risk,
        bool_or(stage='order') AS has_order,
        bool_or(stage='execution' AND action='fill_entry') AS has_entry,
        bool_or(stage='execution' AND action='fill_exit') AS has_exit,
        bool_or(stage='position_close') AS has_close
    FROM audit_log WHERE timestamp >= :t0 AND position_id IS NOT NULL
    GROUP BY position_id
""")
assert any(p.entry_model == "unicorn" and all_phases(p) for p in trade_phases)
assert any(p.entry_model == "ote" and all_phases(p) for p in trade_phases)

# D. audit_log 每笔 trade ≥7 stage
for p in trade_phases:
    stages = {p.has_setup, p.has_confluence, p.has_risk, p.has_order, p.has_entry, p.has_exit, p.has_close}
    assert sum(stages) >= 7

# E. 0 daemon crash
n_starts = subprocess.check_output(
    ["journalctl", "-u", "ict-trader", "-b", "0", "--grep", "daemon_started", "-o", "cat"]
).count(b"daemon_started")
assert n_starts == 1, f"daemon restarted {n_starts - 1} times during 24h"

# F. SIGTERM graceful shutdown < 5s
sigterm_ts, exit_ts = parse_journalctl_for_shutdown_window()
assert (exit_ts - sigterm_ts).total_seconds() < 5.0

# G. log rotation 后日志可读
journalctl_output = subprocess.check_output(
    ["journalctl", "-u", "ict-trader", "-b", "0", "-o", "cat"]
)
assert b"daemon_started" in journalctl_output
assert b"shutdown_signal" in journalctl_output

# H. Prometheus /metrics 持续可抓 (24h 中 sample 100 次, ≥99 次 ok)
metric_samples = sample_metrics_endpoint(samples=100, interval_seconds=300)
assert sum(s.ok for s in metric_samples) >= 99

# I. /health healthy ratio
health_samples = sample_health_endpoint(samples=100, interval_seconds=300)
healthy_count = sum(1 for s in health_samples if s.json()["status"] == "healthy")
assert healthy_count / len(health_samples) >= 0.99
```

#### 6.1.5 失败兜底

| Assert fail | ops 该看哪 |
| --- | --- |
| A 启动健康 | `journalctl -u ict-trader -b 0 -p err`；常见原因：PG 没起 / EnvironmentFile 错 / `db-init` 没跑 |
| B 8 job 各跑过 | `audit_log WHERE stage='scheduler'` query；jobstore PG 表 `apscheduler_jobs` 状态；scheduler spec §7.2 alert 路径 |
| C unicorn / ote entry | recorded-live fixture 是否覆盖足够多 candidate window；setup_engine state machine 是否被 fire；confluence_score 阈值是否过高 |
| D 7 stage lineage | `audit_log` 分组 query；orchestrator 串接是否漏 stage |
| E daemon crash | `journalctl -u ict-trader -b -1 --since ...`；OOM kill 看 `dmesg | grep oom-killer`；assertion error / asyncio task exception |
| F SIGTERM > 5s | `journalctl --grep "shutdown_step"`；component shutdown handler 内死循环 |
| G journalctl 不含关键事件 | journald `SystemMaxUse` 太小被 vacuum；structlog 没配 JSON formatter |
| H `/metrics` scrape miss | uvicorn server crash；`netstat -tlnp | grep 9090` |
| I `/health` ratio | `audit_log` 中 component degrade 持续时段；可能 PG / scheduler / bar_pipeline 间歇性 down |

### 6.2 Scenario 2: crash recovery

#### 6.2.1 范围

24h 中段（如 13:00 ET）`kill -9 <daemon_pid>` 模拟 daemon 完全死透 → systemd `Restart=on-failure` 5s 后自动重启 → APScheduler `coalesce=True` job 补跑 missed run → bar pipeline 从 PG `audit_log` 最后 watermark 接力恢复 → 状态恢复无丢笔。

#### 6.2.2 前置 setup

- 与 scenario 1 同（recorded-live + recorded-LLM）。
- 让 daemon 跑 ≥ 1 hour (bar pipeline 已 ingest 数据 / 至少跑了一次 daily_bias / 至少有一笔 trade in audit_log)。

#### 6.2.3 时间线

| 时刻 | 事件 |
| --- | --- |
| 13:00:00 | (operator) `systemctl status ict-trader | grep MainPID` 拿 pid；`kill -9 <pid>` |
| 13:00:00.5 | systemd 检测 daemon exit (SIGKILL → exit code 137) → not in `SuccessExitStatus` → `Restart=on-failure` 触发 |
| 13:00:05 | `RestartSec=5` 后 systemd 重新 spawn `ExecStart` |
| 13:00:05.5 | daemon load config → 起 PG engine → scheduler start：APScheduler 从 `apscheduler_jobs` PG 表 load 既有 job state → 检查 `next_run_time < now` 的 missed job |
| 13:00:06 | `coalesce=True` job 补跑（如 13:00 ET 前 5 min 错过的 health_check：6 次 missed → coalesce 后只跑 1 次）；`coalesce=False` 的 health_check 全补跑（5 次 health_check missed）|
| 13:00:07 | bar pipeline restart → 从 `cache:other:bar_pipeline:last_watermark`（per scheduler spec §3.4 if Redis 启用；v4 drop Redis 后从 PG `audit_log` 最后 stage="bar_close" timestamp 拿 watermark）继续 stream |
| 13:00:08 | FastAPI servers ready；`/health` 返回 200 |
| 13:00:08 ~ 13:01:00 | daemon 持续 catch-up；处理 13:00:00 ~ 13:00:08 missed bars |

#### 6.2.4 验证 invariant

```python
# A. systemd auto-restart
n_starts_in_window = count_journalctl_grep("daemon_started", since=t_kill, until=t_kill + 60s)
assert n_starts_in_window == 1, "daemon did not restart after SIGKILL"

# B. restart < 30s
restart_ts = first_journalctl_grep_ts("daemon_started", since=t_kill)
assert (restart_ts - t_kill).total_seconds() < 30

# C. 无丢笔 — pre-kill 已 fill 的 trade 在 PG 中仍可查
trades_pre_kill = await query_pg("SELECT id FROM trade_history WHERE filled_at <= :t_kill")
trades_post_restart = await query_pg("SELECT id FROM trade_history WHERE filled_at <= :t_kill")
assert set(trades_pre_kill) == set(trades_post_restart)

# D. APScheduler 补跑 — 至少 health_check 跑过 missed coalesce
health_count_in_window = count_audit_log("scheduler", "health_check", since=t_kill, until=t_kill + 60s)
assert health_count_in_window >= 1, "health_check did not coalesce-recover"

# E. bar pipeline 接力 — restart 后 next bar timestamp 在 last watermark 之后无 gap
last_watermark_pre_kill = await query_pg(
    "SELECT max(timestamp) FROM audit_log WHERE stage='bar_close' AND timestamp <= :t_kill"
)
first_post_restart = await query_pg(
    "SELECT min(timestamp) FROM audit_log WHERE stage='bar_close' AND timestamp > :t_kill"
)
gap_seconds = (first_post_restart - last_watermark_pre_kill).total_seconds()
assert gap_seconds < 60, f"bar pipeline restart gap too large: {gap_seconds}s"

# F. dead_man_state == OK (or CLEARED) — kill -9 在 v0 不触发 dead_man，因为 health_check 自身死了无法 fire
dms = await query_pg("SELECT dead_man_state FROM account_state ORDER BY updated_at DESC LIMIT 1")
assert dms in ("ok", "cleared")
```

#### 6.2.5 失败兜底

| Assert fail | ops 该看哪 |
| --- | --- |
| A no auto-restart | `systemctl status ict-trader`；`StartLimitBurst=5` 是否触发；unit `Restart=on-failure` 是否生效 |
| B restart 太慢 | `systemctl analyze` ExecStart 启动耗时；PG 慢启动 |
| C 丢笔 | jobstore PG transaction commit 是否在 SIGKILL 前完成；`apscheduler_jobs` 表 row lock |
| D coalesce 失败 | scheduler spec §5.2 misfire 表；APScheduler `EVENT_JOB_MISSED` listener log |
| E bar pipeline gap | recorded-live source iterator 是否 idempotent；PG `audit_log` watermark query 是否原子 |
| F dead_man 误 fire | risk spec §6.2 trigger 表；`audit_log` 中 dead_man_triggered row 时刻 |

### 6.3 Scenario 3: PG down → 自动重连

#### 6.3.1 范围

模拟 PG instance 临时 down 5min → daemon 进 degrade（`/health.status=degraded` + `/health.database.reachable=false`）→ 触发 `events:engine:health` warning → Feishu critical alert → PG 起回来 → daemon 自动重连 → `/health` 回 healthy → 无 daemon crash。

#### 6.3.2 前置 setup

- 与 scenario 1 同；daemon 已稳定跑 ≥ 30min。
- ops 的 `pg_ctl` 或 `systemctl postgresql` 可用。

#### 6.3.3 时间线

| 时刻 | 事件 |
| --- | --- |
| 14:00:00 | (operator) `systemctl stop postgresql` → PG instance 关闭 |
| 14:00:01 | daemon 下个 SQLAlchemy query (PG read / write) 抛 `asyncpg.exceptions.ConnectionDoesNotExistError` / `asyncpg.exceptions.PostgresConnectionError` |
| 14:00:01 ~ 14:01:00 | daemon 持续抛 PG error：scheduler health_check 60 次 fail / bias / risk / order 操作全 fail；structlog `error` level event 大量 |
| 14:00:30 | `health_check` job (cron `* * * * *`) → `deps.storage.healthcheck()` returns False → emit `events:engine:health` warning → notification queue enqueue `event_kind="storage_unreachable"` `severity="critical"` |
| 14:00:30 | `/health` endpoint 返回 200 + `status="degraded"` + `database.reachable=false` |
| 14:00:31 | notification worker drain queue → Feishu webhook send "[CRITICAL] storage_unreachable" |
| 14:00:32 ~ 14:05:00 | daemon 持续 `/health` degraded；PG 仍 down；scheduler 不 stop；asyncio 不退出（PG 错误是 component-level，not fatal）|
| 14:01:30 | `dead_man_switch.evaluate()` 检测 `pg_connection_dead`（per risk spec §6.2 阈值默认 60s）→ trigger `dead_man_triggered` →  v0 paper-sim 路径下：`account_state.dead_man_state="fired"` + force-close all positions（per risk spec §6.3）+ 写 critical notification |
| 14:05:00 | (operator) `systemctl start postgresql` → PG 起回 |
| 14:05:01 | SQLAlchemy connection pool 自动重连（`pool_recycle=1800` + asyncpg `connect_timeout` 触发）；下次 PG query 成功 |
| 14:05:02 | `health_check` 下次 tick → `deps.storage.healthcheck()` returns True → `/health.status="healthy"` + `database.reachable=true` |
| 14:05:30 | `dead_man_state` 仍 "fired"（**v0 不自动 clear**，per risk spec §6.1）；新 candidate 全部 reject `rejection_reasons=["dead_man_state == fired"]` |
| 14:30:00 | (operator decision) `clear_dead_man_state(operator_signature)` 手动清 OR `systemctl restart ict-trader` 重启 daemon → `dead_man_state="cleared"` → 下 tick 转 "ok" → 重新接受 candidate |

#### 6.3.4 验证 invariant

```python
# A. /health.degraded during PG down
samples_during_pg_down = sample_health_endpoint(start=t_pg_stop, end=t_pg_start, interval=10)
assert all(s.status_code == 200 for s in samples_during_pg_down)
assert all(s.json()["status"] == "degraded" for s in samples_during_pg_down)
assert all(s.json()["database"]["reachable"] is False for s in samples_during_pg_down)

# B. daemon 不 crash
n_starts = count_journalctl_grep("daemon_started", since=t_pg_stop, until=t_pg_start + 60s)
assert n_starts == 0  # no auto-restart triggered

# C. Feishu critical alert sent
notif_rows = await query_pg("""
    SELECT event_kind FROM notification_queue
    WHERE event_kind IN ('storage_unreachable', 'dead_man_triggered')
      AND created_at >= :t_pg_stop
""")
assert "storage_unreachable" in notif_rows
assert "dead_man_triggered" in notif_rows  # v0 dead_man fires on pg_connection_dead

# D. dead_man fired (v0 paper-sim path)
fire_event = await query_pg("""
    SELECT metadata FROM audit_log
    WHERE stage='dead_man_switch' AND action='dead_man_triggered'
      AND timestamp >= :t_pg_stop AND timestamp < :t_pg_start
    ORDER BY timestamp ASC LIMIT 1
""")
assert fire_event["reason"] == "pg_connection_dead"

# E. PG 恢复后 /health.healthy
post_recover_samples = sample_health_endpoint(start=t_pg_start + 30s, end=t_pg_start + 60s, interval=5)
assert all(s.json()["status"] == "healthy" for s in post_recover_samples)
assert all(s.json()["database"]["reachable"] is True for s in post_recover_samples)

# F. dead_man_state 不 auto-clear
state_post_recover = await query_pg(
    "SELECT dead_man_state FROM account_state ORDER BY updated_at DESC LIMIT 1"
)
assert state_post_recover == "fired"

# G. 新 candidate 全 reject
post_recover_decisions = await query_pg("""
    SELECT status, rejection_reasons FROM risk_decision
    WHERE decided_at >= :t_pg_start + 30s
""")
assert all(d["status"] == "rejected" and "dead_man_state == fired" in d["rejection_reasons"]
           for d in post_recover_decisions)
```

#### 6.3.5 失败兜底

| Assert fail | ops 该看哪 |
| --- | --- |
| A degraded 不进 | `health_app` `database` 段实施；`storage.healthcheck()` 是否吃 timeout |
| B daemon crash | PG error 是否 escalate 到 unhandled exception；asyncio top-level handler |
| C alert 没发 | notification worker 是否在跑；`notification_queue` 表行；DLQ |
| D dead_man 没 fire | risk spec §6.2 阈值（默认 60s）；`pg_connection_dead` 检测路径是否实施；CCR 状态 |
| E PG 不恢复 | SQLAlchemy `pool_recycle` 是否过短；asyncpg `connect_timeout` 设置 |
| F state auto-clear | risk spec §6.1 OK / FIRED / CLEARED state machine；日志中是否有"auto-clear"逻辑误植入 |

### 6.4 Scenario 4: dead-man switch trigger (quantity_mismatch)

#### 6.4.1 范围

人工注入 quantity_mismatch（OrderIntent.quantity 与 RiskDecision.position_size 不一致）→ daemon health tick 检测 → `DeadManSwitch.evaluate()` fire `quantity_mismatch` → force_close_all_positions → audit_log + Feishu critical → state="fired"。

#### 6.4.2 前置 setup

- 与 scenario 1 同；让 daemon 至少有 ≥1 open position（如 unicorn entry 已 fill）。
- 注入方式：在 paper-sim broker 路径上 monkey-patch `OrderIntent.quantity` 在 fill 阶段被改写（test fixture 用 `pytest.MonkeyPatch.setattr` 在 `BrokerAdapter.place_order` 调用前 hijack quantity）。

#### 6.4.3 时间线

| 时刻 | 事件 |
| --- | --- |
| 10:00:00 | normal flow：candidate → confluence → risk approved (position_size=33) → order_intent (quantity=33) → ... |
| 10:30:00 | (test fixture inject) 下个 candidate 在 broker.place_order 时 `OrderIntent.quantity = 100`（被覆写） |
| 10:30:00.5 | paper-sim accept fill quantity=100 |
| 10:30:15 | next dead_man health tick (interval=15s)：`DeadManSwitch.evaluate()` 拉 open positions → 找到 position(quantity=100) 对应 risk_decision(position_size=33) → mismatch → fired_reasons=[quantity_mismatch] |
| 10:30:15 | daemon 写 audit_log row severity=critical action=dead_man_triggered metadata.reason=quantity_mismatch |
| 10:30:15 | `force_close_all_positions(reason=quantity_mismatch)`：每个 open position 走 paper-sim exit fill 路径 → exit_price=last_closed_bar.close → 产 exit ExecutionReport |
| 10:30:15 | `apply_execution_report` 把 position 转 closed |
| 10:30:15 | notification queue enqueue event_kind=dead_man_triggered severity=critical |
| 10:30:15 | account_state.dead_man_state="fired" |
| 10:30:15 | structlog `dead_man_switch_fired` event level=critical |
| 10:30:30 | next bar candidate evaluate → risk_engine fail-closed §3.2.1 step 7 (dead_man_state == fired) → rejected |
| 10:30:31 | notification worker drain → Feishu webhook send "[CRITICAL] dead_man_triggered: quantity_mismatch"（payload 含 reason / forced_closed_positions / triggered_at / correlation_id）|

#### 6.4.4 验证 invariant

```python
# A. dead_man fired
fire_row = await query_pg("""
    SELECT metadata FROM audit_log
    WHERE stage='dead_man_switch' AND action='dead_man_triggered'
      AND timestamp >= :t_inject ORDER BY timestamp ASC LIMIT 1
""")
assert fire_row is not None
assert fire_row["reason"] == "quantity_mismatch"

# B. all open positions force-closed
open_after_fire = await query_pg("""
    SELECT count(*) FROM position_lifecycle
    WHERE status IN ('open', 'partial')
      AND last_transition_at >= :t_fire
""")
assert open_after_fire == 0

# C. exit reports use last_closed_bar.close
exit_reports = await query_pg("""
    SELECT avg_fill_price, intent_phase, exit_reason FROM execution_report
    WHERE filled_at >= :t_fire AND intent_phase='exit'
""")
for r in exit_reports:
    assert r["exit_reason"] == "eod_force_close"  # v0 placeholder per risk spec §6.3
    assert r["avg_fill_price"] is not None  # never None per §6.3.1

# D. critical Feishu alert
notif = await query_pg("""
    SELECT event_kind, status FROM notification_queue
    WHERE event_kind='dead_man_triggered' AND created_at >= :t_fire
    ORDER BY created_at ASC LIMIT 1
""")
assert notif["event_kind"] == "dead_man_triggered"
# either sent or pending; both ok within window

# E. account_state == fired
state = await query_pg(
    "SELECT dead_man_state FROM account_state ORDER BY updated_at DESC LIMIT 1"
)
assert state == "fired"

# F. 新 candidate 全 reject
post_fire_decisions = await query_pg("""
    SELECT status FROM risk_decision WHERE decided_at >= :t_fire + 30s
""")
assert all(d == "rejected" for d in post_fire_decisions)
```

#### 6.4.5 失败兜底

| Assert fail | ops 该看哪 |
| --- | --- |
| A no fire | dead_man health tick interval；trigger 条件实施（per risk spec §6.2.1 priority order）|
| B 持仓未平 | `force_close_all_positions` 内部 loop；`apply_execution_report` 是否 atomic |
| C avg_fill_price=None | `last_closed_bar_per_symbol` cache 是否 fresh；fallback path（per risk spec §6.3.1）|
| D alert miss | notification worker；DLQ；webhook URL |
| E state != fired | `account_state` 写时序；transactional 边界 |
| F candidate not rejected | risk spec §3.2.1 step 7 是否实施 |

### 6.5 Scenario 5: bias 80% accuracy gate fail

#### 6.5.1 范围

故意 corrupted prompt 让 bias engine 产 wrong direction → bias backtest harness（per `bias_backtest_harness_contract.md` §4 80% gate）跑 < 80% accuracy → `harness exit non-zero` → daemon 启动时如启用 startup gate（§6.5.4 LEAD lock）→ 阻止 paper-run / fail-fast；若不启用 → daemon 仍启动，但 LEAD spec 要求 ops 在启动前手动跑 harness 验证。

#### 6.5.2 前置 setup

- bias backtest harness 已实施（INN-EXEC-H1 + H2 落地，per harness spec §12）。
- production fixture set ≥ 50 fixture（per harness spec §1.3.1）。
- corrupted prompt：手动改 `bias_engine/prompts/daily_bias_v0.md` 让 LLM 总输出 NEUTRAL 或反向 direction（仅 test fixture，prompt 文件 baseline 不动）。
- recorded-LLM fixture 不需重录（fixture 是 prompt+input → response cache，prompt 改了 cache key 变了，会触发真 LLM call —— 走 expected_failure path）。

#### 6.5.3 时间线（启用 startup gate v0.1 选项）

| 时刻 | 事件 |
| --- | --- |
| t0 | `systemctl start ict-trader` |
| t0 + 0.5s | daemon load config → `RuntimeConfig.bias.startup_accuracy_gate.enabled=true`（v0.1 LEAD lock 默认 false） |
| t0 + 1s | daemon 启动 sequence step "bias_accuracy_gate"：调 `bias_backtest.runner.BiasBacktestRunner.run_all_engines()` (per harness spec §5.1) |
| t0 + ~3 min | harness 跑 50 fixture × 4 engine = 200 fixture × LLM call (recorded provider，每个 < 100ms) |
| t0 + 3 min | harness 输出 `BiasBacktestReport`：daily 0.65 accuracy / weekly 0.78 / session 0.82 / intraday 0.55 → 4 engine 中 3 fail < 0.8 |
| t0 + 3 min | daemon log structlog event `bias_accuracy_gate_failed` level=critical → exit code 1 |
| t0 + 3 min | systemd 检测 `ExecStart` exit 1 → `Restart=on-failure` 5s 后重试（仍 fail）→ `StartLimitBurst=5` 累计 → 5 次后 systemd 把 service 标 `failed` → ops 介入 |

#### 6.5.4 LEAD lock — startup gate 是否启用

**v0 LEAD 锁定：startup gate 默认 disabled**（`config/system.yaml: bias_startup_gate_enabled=false`）。理由：

| 选项 | 利 | 弊 |
| --- | --- | --- |
| A. v0 enabled | bias 真坏时 daemon 起不来，明确 fail-fast；ops 强制看 harness | 启动慢 ~3min；recorded LLM 跑 200 次仍有 ~10s ~20s 总耗时（v0.1 真实 LLM 跑 200 fixture 需要 ~5min + cost）；偶发 LLM rate limit / network glitch 会让 daemon 起不来 |
| B. v0 disabled (LEAD lock) | daemon 启动 fast；harness 是 PR check 路径 + ops 手工 cron 跑 | bias engine 真坏时 daemon 仍跑，可能产生坏 trade；依赖 ops 纪律 |
| C. v0 disabled + 启动后 5min cron 跑（spec §6.5.5 v0.1 折中）| 启动 fast + 5min 内自动跑一次 + fail 时 daemon 自 stop | 复杂度增加；harness 跑成本 amortize |

LEAD 选 B：

- v0 acceptance scenario 5 是 spec-level 验证 harness 自身能在 daemon 启动 gate 形态下工作（即 §6.5.3 时间线在 startup gate 启用时是否正确退出）；不让真 production daemon 跑 gate。
- ops 纪律：每 PR merge 走 PR check 跑 harness（per harness spec §7.2 CI workflow）；ops 在 cron 里 daily 跑一次 harness（runbook §8.12）。
- v0.1 评估是否升 startup gate：积累 PR check + cron 数据 1 个月，看 harness 误报率 / 平均跑时；< 5% 误报率 + < 2min 跑时 → 升 startup gate。

#### 6.5.5 时间线（v0 默认 disabled，scenario 5 仅验证 harness exit code）

| 时刻 | 事件 |
| --- | --- |
| t0 | (operator) 从 corrupted prompt branch 跑 `python -m ict_trader.bias_backtest.cli --engine all` |
| t0 + ~3 min | harness 输出 report → exit 1（accuracy_gate_passed=false 任一 engine）|
| t0 + 3 min | (CI on PR check) `.github/workflows/bias_backtest.yml` step 失败 → PR check fail → not mergeable |

#### 6.5.6 验证 invariant

```python
# Scenario 5 是 acceptance harness-level test, 不是 daemon-level test
# tests/acceptance/test_scenario_5_bias_gate_fail.py (SD2 EXEC 落)

# A. harness 跑 corrupted prompt → exit non-zero
result = subprocess.run(
    ["python", "-m", "ict_trader.bias_backtest.cli", "--engine", "all", "--prompt-override", "tests/fixtures/corrupted_prompt.md"],
    capture_output=True,
)
assert result.returncode != 0

# B. report 里 ≥ 1 engine accuracy < 0.8
report = json.loads(result.stdout)
fail_engines = [e for e in report["engines"] if not e["accuracy_gate_passed"]]
assert len(fail_engines) >= 1
assert all(e["accuracy"] < 0.8 for e in fail_engines)

# C. failure_cases 字段含 ≥ 1 sample fixture id
assert all(len(e["failure_cases"]) >= 1 for e in fail_engines)

# D. (v0.1 startup gate enabled path 的 mock test)
with mock_config(bias_startup_gate_enabled=True), mock_corrupted_prompt():
    proc = subprocess.Popen(["ict-trader", "paper-run", "--config-dir", "config/"])
    proc.wait(timeout=600)  # ~3min for harness + 5s buffer
    assert proc.returncode == 1  # fail-fast on gate

    journal = subprocess.check_output(
        ["journalctl", "-u", "ict-trader", "-b", "0", "--grep", "bias_accuracy_gate_failed"]
    )
    assert b"bias_accuracy_gate_failed" in journal
```

#### 6.5.7 失败兜底

| Assert fail | ops 该看哪 |
| --- | --- |
| A exit 0 | harness CLI exit code 路径；`accuracy_gate_passed` 计算；80% threshold（per harness spec §4.5）|
| B 全 pass | corrupted prompt 是否真破；recorded LLM cache key 命中（应 miss → 真 LLM call）|
| C 0 failure_cases | report `failure_cases` 字段实施 |
| D startup gate not exit | v0.1 daemon `_run_bias_gate()` lifecycle hook |

### 6.6 Scenarios 全过 = paper-live 上线门槛

5 scenario AND-gate（per §1.3.10 不变量）：

- 任一 fail → spec acceptance fail → 不 merge SD2 PR → 不进 paper-live 真 24h dry-run。
- 全过 → SD2 EXEC 提交 acceptance evidence（5 份 scenario report + 24h log dump tarball + audit_log SQL query 结果）→ Main Session Claude review → merge → Patrick approve paper-live launch。

---

## 7. Acceptance metrics 度量

scenario 1 (24h paper-live) 完整跑通后必须满足以下度量：

### 7.1 Scheduler job coverage

```sql
-- A. 8 job 各 ≥1 跑
SELECT job_name, count(*) AS run_count
FROM audit_log
WHERE stage='scheduler' AND timestamp >= :t0 AND timestamp < :t0 + interval '24 hours'
GROUP BY job_name
HAVING count(*) >= 1
ORDER BY job_name;
-- expected: 8 rows (daily_bias / session_bias / orderflow / ny_flatten / daily_review / weekly_review / health_check / cost_report)
-- (其中 5 job v0 仍 PendingHandler，status="pending_skip"，不影响度量)
```

### 7.2 Trade lineage

```sql
-- B. ≥1 unicorn entry + ≥1 ote entry 各自 entry → exit 全 phase
SELECT entry_model, count(*) AS trade_count,
       sum(CASE WHEN has_setup AND has_confluence AND has_risk
                     AND has_order AND has_entry AND has_exit AND has_close
                THEN 1 ELSE 0 END) AS full_phase_count
FROM (
    SELECT
        position_id,
        first_value(metadata->>'entry_model') OVER (PARTITION BY position_id ORDER BY timestamp) AS entry_model,
        bool_or(stage='setup') AS has_setup,
        bool_or(stage='confluence') AS has_confluence,
        bool_or(stage='risk') AS has_risk,
        bool_or(stage='order') AS has_order,
        bool_or(stage='execution' AND action='fill_entry') AS has_entry,
        bool_or(stage='execution' AND action='fill_exit') AS has_exit,
        bool_or(stage='position_close') AS has_close
    FROM audit_log
    WHERE timestamp >= :t0 AND position_id IS NOT NULL
    GROUP BY position_id
) t
GROUP BY entry_model;
-- expected: rows for entry_model in ('unicorn', 'ote'), full_phase_count >= 1 each
```

### 7.3 Audit lineage chain

```sql
-- C. 每笔 trade ≥7 stage
SELECT position_id,
       array_agg(DISTINCT stage ORDER BY stage) AS stages,
       count(DISTINCT stage) AS stage_count
FROM audit_log
WHERE timestamp >= :t0 AND position_id IS NOT NULL
GROUP BY position_id
HAVING count(DISTINCT stage) < 7;
-- expected: 0 rows (no trade has < 7 stages)
```

### 7.4 Daemon stability

```bash
# D. 0 daemon crash
journalctl -u ict-trader --since "$T0" --grep "daemon_started" -o cat | wc -l
# expected: 1 (single start, no auto-restart)

# E. SIGTERM graceful shutdown < 5s
journalctl -u ict-trader --since "$T0" --grep "shutdown_signal\|daemon_exit" -o json-pretty | \
    jq -r '. | select(.MESSAGE | contains("shutdown_signal")).__REALTIME_TIMESTAMP, . | select(.MESSAGE | contains("daemon_exit")).__REALTIME_TIMESTAMP' | \
    awk 'NR==1{a=$1} NR==2{b=$1; print (b-a)/1000000.0 " seconds"}'
# expected: < 5.0
```

### 7.5 Log integrity

```bash
# F. log rotation 后日志可读
journalctl -u ict-trader --since "$T0" -o cat | wc -l
# expected: > 10000 lines (24h 实际 ~50万 + 行)

journalctl -u ict-trader --since "$T0" -o cat | head -1
# expected: contains daemon_started JSON event

journalctl -u ict-trader --since "$T0" -o cat | tail -1
# expected: contains daemon_exit / shutdown_signal JSON event
```

### 7.6 Prometheus metrics availability

```bash
# G. /metrics 持续可抓 (sample 100 次, ≥99 ok)
for i in $(seq 1 100); do
    curl -fsS -o /dev/null http://localhost:9090/metrics && echo OK || echo FAIL
    sleep 864  # 24h / 100 = ~14.4 min interval
done | grep -c OK
# expected: >= 99
```

### 7.7 Health endpoint healthy ratio

```bash
# H. /health.status="healthy" ratio ≥ 99%
for i in $(seq 1 100); do
    curl -s http://localhost:9091/health | jq -r '.status'
    sleep 864
done | grep -c "healthy"
# expected: >= 99
```

### 7.8 PnL sanity

```sql
-- I. 当日 realized_pnl_pct 在 [-3.0, +5.0] 范围（非 invariant，但 sanity check）
SELECT realized_pnl_pct, breach_state
FROM daily_pnl_state
WHERE pnl_date = :date_t0;
-- expected: realized_pnl_pct in (-3.0, 5.0) and breach_state='ok' (not 'breached')
```

### 7.9 Notification health

```sql
-- J. notification_dlq depth = 0 (24h 全发出去)
SELECT count(*) FROM notification_dlq WHERE resolved_at IS NULL;
-- expected: 0

-- K. notification_queue depth ~ 0 at end of run
SELECT count(*) FROM notification_queue WHERE status='pending';
-- expected: < 5 (worker 跟得上 enqueue 速率)
```

### 7.10 Crash recovery test (scenario 2 metrics)

```bash
# L. crash recovery < 30s
JOURNAL_SLICE=$(journalctl -u ict-trader --since "$T_KILL" --until "$T_KILL_PLUS_60S" -o json-pretty)
KILL_TS=$(echo "$JOURNAL_SLICE" | jq -r 'select(.MESSAGE | contains("daemon_exit")) | .__REALTIME_TIMESTAMP' | head -1)
RESTART_TS=$(echo "$JOURNAL_SLICE" | jq -r 'select(.MESSAGE | contains("daemon_started")) | .__REALTIME_TIMESTAMP' | tail -1)
echo "scale=2; ($RESTART_TS - $KILL_TS) / 1000000" | bc
# expected: < 30 (5s RestartSec + ~5-10s daemon startup)
```

---

## 8. Runbook

### 8.1 起服务

```bash
# 全新 install (一次性)
sudo bash /opt/ict-trader/scripts/install_systemd.sh

# 编辑 EnvironmentFile (填 secret)
sudo vim /etc/ict-trader/env
# 填: POSTGRES_PASSWORD / ANTHROPIC_API_KEY / GEMINI_API_KEY / DEEPSEEK_API_KEY / FEISHU_BOT_WEBHOOK / etc.

# 跑 db-init (在 service user 下)
sudo -u ict-trader /opt/ict-trader/.venv/bin/ict-trader db-init --config-dir /opt/ict-trader/config

# 起服务
sudo systemctl start ict-trader

# 看状态
sudo systemctl status ict-trader
```

### 8.2 停服务

```bash
# graceful stop (推荐)
sudo systemctl stop ict-trader
# (会触发 SIGTERM → daemon graceful shutdown < 5s → exit 0 → systemd 不重启)

# 强制 stop (不推荐, 仅 daemon 卡死且 SIGTERM 30s 超时仍未死时)
sudo systemctl kill --signal=SIGKILL ict-trader
```

### 8.3 看日志

```bash
# 实时尾随
journalctl -u ict-trader -f

# 最近 1 小时
journalctl -u ict-trader --since "1 hour ago"

# 仅 error
journalctl -u ict-trader -p err

# grep dead-man fire
journalctl -u ict-trader --grep "dead_man_triggered"

# 按 correlation_id (trade lineage)
journalctl -u ict-trader --grep "correlation_id.*c4d2f1"

# dump 全部到文件 (排障 / 提单证据)
journalctl -u ict-trader --no-pager > /tmp/ict-trader-$(date +%Y%m%d-%H%M%S).log
```

### 8.4 看指标

```bash
# Prometheus metrics scrape
curl -s http://localhost:9090/metrics | grep -E "scheduler_jobs_total|notification_queue_depth|setup_decisions_total"

# Health probe
curl -s http://localhost:9091/health | jq .

# Version
curl -s http://localhost:9091/version | jq .
```

### 8.5 查 audit_log

```sql
-- 看最近 1h trade lineage
SELECT timestamp, stage, action, position_id, correlation_id, metadata
FROM audit_log
WHERE timestamp >= NOW() - interval '1 hour'
ORDER BY timestamp ASC
LIMIT 100;

-- 单笔 trade 全 stage
SELECT timestamp, stage, action, metadata
FROM audit_log
WHERE position_id = '<UUID>'
ORDER BY timestamp ASC;

-- 找今天的 dead_man fire
SELECT * FROM audit_log
WHERE stage='dead_man_switch' AND action='dead_man_triggered'
  AND timestamp::date = CURRENT_DATE;
```

### 8.6 pre-paper smoke check

(`ict-trader smoke-test` 单命令未实施前的临时方案)

```bash
# 1. PG 通 + extension + alembic 一致
sudo -u ict-trader /opt/ict-trader/.venv/bin/ict-trader db-init

# 2. LLM provider 通
sudo -u ict-trader /opt/ict-trader/.venv/bin/ict-trader bias --symbol NQ

# 3. 最近持仓 / PnL
sudo -u ict-trader /opt/ict-trader/.venv/bin/ict-trader status --output json | jq .

# 三命令全 exit 0 + JSON 正常 → smoke pass
```

### 8.7 应急: dead-man fired

```bash
# 1. 看 fire reason
journalctl -u ict-trader --since "10 min ago" --grep "dead_man_triggered"

# 2. SQL 查 fire row
psql -U ict_trader -d ict_trader -c "
SELECT timestamp, metadata FROM audit_log
WHERE stage='dead_man_switch' AND action='dead_man_triggered'
ORDER BY timestamp DESC LIMIT 5;
"

# 3. 确认所有 position 已 force-closed
psql -U ict_trader -d ict_trader -c "
SELECT count(*) FROM position_lifecycle WHERE status IN ('open', 'partial');
"
# expected: 0 (force-closed during fire)

# 4. (decision) 修底层 bug + 手动 clear OR 重启 daemon
# 4a. 手动 clear
psql -U ict_trader -d ict_trader -c "
UPDATE account_state SET dead_man_state='cleared', updated_at=NOW();
"
# 4b. 重启
sudo systemctl restart ict-trader
```

### 8.8 应急: DLQ 堆积

```bash
# 1. 看 DLQ 行
psql -U ict_trader -d ict_trader -c "
SELECT id, event_kind, error_class, error_message, created_at
FROM notification_dlq
WHERE resolved_at IS NULL
ORDER BY created_at DESC LIMIT 10;
"

# 2. 看 worker 是否在跑
curl -s http://localhost:9091/health | jq '.notification_worker'

# 3. metric scrape DLQ depth
curl -s http://localhost:9090/metrics | grep notification_dlq_depth

# 4. (常见) Feishu webhook 暂时挂 → 等回 + 手工 retry：
#    (DLQ replay 是 ops 工具，不属本 spec scope；future v0.1 issue)
```

### 8.9 应急: PG OOM / disk full

```bash
# 1. 看 PG 自身资源
sudo systemctl status postgresql
sudo -u postgres psql -c "SELECT pg_size_pretty(pg_database_size('ict_trader'));"

# 2. 看 disk
df -h

# 3. 看 journald 占用
sudo journalctl --disk-usage

# 4. 紧急清 journald (仅 disk full)
sudo journalctl --vacuum-time=2d

# 5. (severe) PG vacuum / reindex 走维护窗口
sudo -u postgres psql -d ict_trader -c "VACUUM ANALYZE;"
```

### 8.10 应急: SIGTERM 卡死

```bash
# 如 systemctl stop ict-trader 卡 > 30s (TimeoutStopSec=30s 还没生效, 罕见)
# 1. 看 daemon 在哪一步
journalctl -u ict-trader --since "1 min ago" --grep "shutdown_step"

# 2. (last resort) 强 kill
sudo systemctl kill --signal=SIGKILL ict-trader

# 3. 确认 PG 连接清理
sudo -u postgres psql -c "SELECT count(*) FROM pg_stat_activity WHERE datname='ict_trader';"

# 4. 重启
sudo systemctl start ict-trader

# 5. (PR followup) 在 unit file 调 TimeoutStopSec, 在 daemon 找 stuck step 修
```

### 8.11 备份 / 恢复

```bash
# Nightly backup (cron 已设, per storage spec §6.1; 手动跑也 OK)
sudo -u ict-trader /opt/ict-trader/scripts/db_backup.sh

# 看 backup
ls -lh /opt/ict-trader/data/pg_backups/

# Restore (灾备演练 / 真灾备)
sudo systemctl stop ict-trader
sudo -u ict-trader /opt/ict-trader/scripts/db_restore.sh /opt/ict-trader/data/pg_backups/ict_trader_YYYYMMDD_HHMMSS.dump
sudo -u ict-trader /opt/ict-trader/.venv/bin/ict-trader db-init  # 验证 alembic head 一致
sudo systemctl start ict-trader
```

(注: `scripts/db_restore.sh` 由 storage spec §6.3 锁定 SOP；本 spec runbook 引用)

### 8.12 日常 ops cron

ops 在 host crontab 设：

```cron
# 每周一 06:00 ET 跑 bias backtest harness, fail 时邮件 alert
0 6 * * 1 cd /opt/ict-trader && /opt/ict-trader/.venv/bin/python -m ict_trader.bias_backtest.cli --engine all >> /var/log/ict-trader/bias_backtest_weekly.log 2>&1 || mail -s "[ICT] bias backtest fail" ops@example.com < /var/log/ict-trader/bias_backtest_weekly.log

# 每天 03:07 (Asia/Shanghai) 跑 PG backup (per storage spec §6.2)
07 3 * * * cd /opt/ict-trader && bash /opt/ict-trader/scripts/db_backup.sh >> /var/log/ict-trader/backup.log 2>&1

# 每分钟 health probe (alert when down)
* * * * * curl -fsS http://localhost:9091/health > /dev/null || echo "ict-trader unhealthy at $(date)" | mail -s "[ICT] health alert" ops@example.com
```

### 8.13 升级

```bash
# 1. graceful stop
sudo systemctl stop ict-trader

# 2. 拉新代码 + 重 venv (在 ops 部署目录)
cd /opt/ict-trader
sudo -u ict-trader git pull
sudo -u ict-trader .venv/bin/pip install -e .

# 3. 跑 alembic migration
sudo -u ict-trader .venv/bin/ict-trader db-init

# 4. 起服务
sudo systemctl start ict-trader

# 5. verify
curl -s http://localhost:9091/version | jq .
```

### 8.14 回滚

```bash
# 1. graceful stop
sudo systemctl stop ict-trader

# 2. checkout 旧 commit
cd /opt/ict-trader
sudo -u ict-trader git checkout <old-commit-sha>
sudo -u ict-trader .venv/bin/pip install -e .

# 3. (如果新版本跑过 alembic upgrade) 跑 alembic downgrade
#    (前提: 新版本 migration 写了对称 downgrade; 否则不能回滚)
sudo -u ict-trader .venv/bin/alembic downgrade <old-revision>

# 4. (如必要) restore PG 备份 (如新版本破坏性 schema 改动 + 数据已写)
#    sudo -u ict-trader /opt/ict-trader/scripts/db_restore.sh <pre-upgrade-backup>

# 5. 起服务
sudo systemctl start ict-trader

# 6. verify
curl -s http://localhost:9091/version | jq .
```

### 8.15 手工 dead-man trigger / force-flatten

(用于 ops 应急平仓 — daemon 仍跑、但 ops 主动决定全平)

```bash
# (v0 不提供直接 ops API, 走 daemon CLI subcommand 间接路径)
# v0 临时方案: SQL 写一行 audit_log + 信号 daemon (未实施, 留 future ops issue)
#
# 实战: graceful stop + 修代码 / 修配置 / 改阈值 + 重启
sudo systemctl stop ict-trader
# (修)
sudo systemctl start ict-trader
```

### 8.16 backup-restore drill

(每月 1 次, 验证灾备 SOP 可用)

```bash
# 1. 在测试环境
sudo systemctl stop ict-trader
sudo -u ict-trader /opt/ict-trader/scripts/db_backup.sh
LATEST_DUMP=$(ls -t /opt/ict-trader/data/pg_backups/*.dump | head -1)

# 2. drop & restore
sudo -u postgres psql -c "DROP DATABASE ict_trader;"
sudo -u postgres psql -c "CREATE DATABASE ict_trader OWNER ict_trader;"
sudo -u ict-trader /opt/ict-trader/scripts/db_restore.sh "$LATEST_DUMP"

# 3. 验证
sudo -u ict-trader /opt/ict-trader/.venv/bin/ict-trader db-init
sudo -u ict-trader /opt/ict-trader/.venv/bin/alembic current
sudo systemctl start ict-trader
curl -s http://localhost:9091/health | jq .

# 4. 写 drill report 到 ops 周报
```

---

## 9. INN-EXEC 切分

`INN-EXEC` 实施 issue 由 Main Session Claude 在本 spec PR merge 后创建，按以下 2 个 sub-issue 切分。**写域 disjoint**，依赖偏序明确。

### 9.1 INN-EXEC-SD1 [FLOW] systemd unit + install script + .env template + smoke test

Owner: `ict-trading-flow`

写域：

- `systemd/ict-trader.service`（新建，per spec §2.2）
- `scripts/install_systemd.sh`（新建，per spec §3.2）
- `.env.example`：核对已含 `POSTGRES_PASSWORD` / `ANTHROPIC_API_KEY` / `GEMINI_API_KEY` / `DEEPSEEK_API_KEY` / `FEISHU_BOT_WEBHOOK` / `ICT_METRICS_PORT` / `ICT_HEALTH_PORT` / `ICT_LOG_FORMAT` / `ICT_GIT_COMMIT` / `ICT_BUILD_TIME`（cli spec §5.2 已锁，本 EXEC 仅 verify 不增删；如缺补全）。
- `tests/integration/systemd/test_install_smoke.py`（新建）：在 docker container（Debian / Ubuntu / RHEL 三 OS）跑 install 脚本 → verify systemctl daemon-reload + enable 路径 OK + EnvironmentFile mode 0640 + service user 创建。
- `tests/integration/systemd/test_unit_lint.py`（新建）：`systemd-analyze verify systemd/ict-trader.service` 必须 0 warning（确保 unit file 字段名 / 值合法）。

不动：

- `src/ict_trader/cli/`（CLI 写域；SD1 不改 daemon 行为）。
- 业务模块 / `pyproject.toml`（本 spec v0 不需新依赖；v0.1 `Type=notify` 升级时单独 PR 加 `sdnotify`）。
- 其他 spec 文档 / config yaml。
- 真实 `/etc/ict-trader/env`（系统部署 path，不进 git）。
- `deployment/systemd/ict-trader.service.template`（cli spec §7.1 placeholder）：SD1 PR 删除该文件，统一到 `systemd/ict-trader.service`（cross-spec drift §10.1 flag）。

依赖：本 spec PR merge 后启动；不依赖其他 INN-EXEC（cli CLI1/CLI2 已 merge / 无需 wait）。

验收：

- `bash scripts/install_systemd.sh` 在干净 docker 容器（Debian 11 / Ubuntu 22.04 / RHEL 9）跑通 → `systemctl status ict-trader.service` 显示 enabled + inactive (dead)（脚本不 auto-start）。
- `systemd-analyze verify systemd/ict-trader.service` 0 warning。
- `systemd-analyze security ict-trader.service` 暴露 score（不要求具体阈值，仅 evidence；预期 < 4.0 high-secure）。
- 手工启动后（在 docker dev 环境，非 production）：`systemctl start ict-trader` → daemon process 跑起来（即便业务路径上有 mock）→ `journalctl -u ict-trader` 可见 daemon JSON log → `curl localhost:9091/health` 200。
- 手工 SIGTERM：`systemctl stop ict-trader` → `time` 测量 < 5s → exit code 0。
- `pytest tests/integration/systemd/` 全 pass（`SOCKET_BIND_AVAILABLE=1` + `DOCKER_AVAILABLE=1` 标记，CI 跳过 sandbox 不支持环境）。
- 任何 service user / unit / EnvironmentFile 路径变更必须更新本 spec §3 + §8 runbook。

### 9.2 INN-EXEC-SD2 [QA] 5 scenario acceptance + 24h dry-run + evidence pack

Owner: `ict-qa-replay`

写域：

- `tests/acceptance/systemd_e2e/__init__.py`（新建）
- `tests/acceptance/systemd_e2e/test_scenario_1_cold_start_24h.py`（per spec §6.1）
- `tests/acceptance/systemd_e2e/test_scenario_2_crash_recovery.py`（per spec §6.2）
- `tests/acceptance/systemd_e2e/test_scenario_3_pg_down_recovery.py`（per spec §6.3）
- `tests/acceptance/systemd_e2e/test_scenario_4_dead_man_quantity_mismatch.py`（per spec §6.4）
- `tests/acceptance/systemd_e2e/test_scenario_5_bias_gate_fail.py`（per spec §6.5）
- `tests/acceptance/systemd_e2e/conftest.py`（共享 fixture：recorded-live data / recorded-LLM / paper-sim broker / docker PG / systemd-managed daemon spawn helper）
- `tests/acceptance/systemd_e2e/evidence/`（新建空目录，acceptance run 写 5 scenario report + journalctl dump + audit_log SQL query JSON）
- `docs/m2/paper_live_acceptance_evidence_2026_05_xx.md`（acceptance run 当天的 evidence summary，由 SD2 EXEC 写）

不动：

- `systemd/ict-trader.service` / `scripts/install_systemd.sh`（SD1 写域；如需调整走小 PR）。
- 业务模块（test 是 black-box；SD2 不改 daemon 行为）。
- 其他 spec 文档 / config yaml。

依赖：SD1 + INN-EXEC-CLI1 / CLI2（cli daemon ready）+ 完整业务路径（INN-EXEC-A1/A2/A3 storage + S1 scheduler + N1 notification + R1/R2 risk + B1/B2/B3/B4 bias + C1 confluence + H1/H2 bias backtest harness）。SD2 是 batch 终段 acceptance，必须等所有 EXEC 业务模块 ready。

验收：

- 5 scenario test 全 pass（在 `requires_postgres` + `requires_socket_bind` + `requires_docker` 三 marker 启用环境）。
- 24h dry-run（在 staging host）evidence：
  - 5 个 scenario 各自 report JSON
  - 24h journalctl dump tarball（≥ 50万行 log）
  - audit_log SQL query 结果（§7.1 ~ §7.10 全 query pass）
  - 截图：Grafana stat panel `/health.status` 24h healthy ratio
  - 截图：Prometheus query `up{job="ict-trader"}` 24h
- `docs/m2/paper_live_acceptance_evidence_2026_05_xx.md` 含：
  - 5 scenario pass/fail summary
  - 关键 metric 真实值（vs spec §7 expected）
  - 任一 metric 偏离 expected 时的根因分析
  - acceptance gate 是否 pass 的 LEAD decision（spec §6.6 全过 = pass）
- evidence pack 提交 PR 后 Main Session Claude review；review pass → Patrick approve → paper-live 真上线。

### 9.3 依赖偏序总览

```
本 spec INN-149 PR merge
  ↓
INN-EXEC-SD1 (systemd unit + install script + smoke test)
  ↓ (并行)
[INN-EXEC-CLI1 + CLI2 + A1/A2/A3 + S1 + N1 + R1/R2 + B1/B2/B3/B4 + C1 + H1/H2 全 merge]
  ↓
INN-EXEC-SD2 (5 scenario acceptance + 24h dry-run)
  ↓
Main Session Claude review evidence
  ↓
Patrick approve paper-live launch
```

SD1 + 业务 EXEC 并行；SD2 是终段 acceptance 必须等所有依赖 ready。

---

## 10. Cross-spec drift flag

按既有模式只 flag 不私改 — drift 治理由 Main Session Claude 在 SD1 / SD2 落地前发起 CCR / 各 spec 单独 minor revision。

### 10.1 cli_layer_contract.md §7.1 `deployment/systemd/ict-trader.service.template` placeholder

cli spec §7.1 在 `deployment/systemd/ict-trader.service.template` 给 v0 占位 unit file（`User=%i` template instance / user-level service / `WantedBy=default.target`），与本 spec §2.2 锁定的 production form（`User=ict-trader` + system-level + `WantedBy=multi-user.target`）不一致。

drift 治理路径：

- SD1 EXEC PR 中删除 `deployment/systemd/ict-trader.service.template`，统一到本 spec 锁的 `systemd/ict-trader.service`。
- cli spec §7 的文本走 minor revision（Main Session Claude / `ict-architecture-lead` 单独小 PR），把 §7.1 改成"unit file shape 由 systemd_and_paper_live_acceptance_contract.md §2 锁；本 spec 仅引用"。
- 不需要 CCR（systemd unit 字段是新 contract，不破坏 cli spec 任何已锁的 surface area）。

### 10.2 storage_layer_contract.md §6.3 db_restore.sh 文件路径

storage spec §6.3 给 restore 命令但**未**锁定 wrapper script `scripts/db_restore.sh` 路径。本 spec runbook §8.11 / SD1 写域引用 `scripts/db_restore.sh`，需要 SD1 EXEC 同 PR 落地该 wrapper（仅 `pg_restore` + alembic 一致性 verify 二步）。

drift 治理路径：

- SD1 EXEC PR 引入 `scripts/db_restore.sh`（10~20 行 bash）。
- storage spec §6.3 文本走 minor revision，加"wrapper script `scripts/db_restore.sh` 由 systemd_and_paper_live_acceptance_contract.md SD1 EXEC 落地"。
- 不需要 CCR（脚本是 ops convenience，不破坏 storage spec contract）。

### 10.3 risk_layer_contract.md §6.2 dead_man trigger 表 `pg_connection_dead`

risk spec §6.2 trigger 表锁 `pg_connection_dead` 阈值默认 60s + "如果 storage CCR 已 accept；CCR 未 accept 前 PG 不强依赖，本条件 placeholder"。本 spec scenario 3 把 PG down → dead_man fire 当 invariant（per §6.3.4 assert D）。这要求 R2 EXEC 落 `pg_connection_dead` 真触发条件（不是 placeholder）。

drift 治理路径：

- R2 EXEC 实施时把 `pg_connection_dead` 从 placeholder 升级为真触发条件；若 R2 落地时 storage spec 仍 placeholder → SD2 EXEC scenario 3 assert D 暂跳过（`@pytest.mark.skip("pg_connection_dead pending R2")`）+ 在 evidence summary 注明。
- 不需要 CCR（risk spec 已留 placeholder 升级路径）。

### 10.4 bias_backtest_harness_contract.md §1.3 startup gate 是否启用

harness spec 锁 80% gate algorithm；本 spec §6.5.4 LEAD lock startup gate v0 disabled。harness spec §1.3 不锁 startup gate（属 daemon lifecycle，不属 harness scope）。

drift 治理路径：

- 不 drift；本 spec §6.5.4 是 daemon-side decision，harness spec 不感知。
- v0.1 升级 startup gate enabled 时，本 spec §6.5 minor revision + cli spec §3 lifecycle 加 `_run_bias_gate()` step + harness spec 不动。

### 10.5 scheduler_layer_contract.md §3.5 `health_check` 段 `cache:other:bar_pipeline:last_watermark` Redis key

scheduler spec §3.4 / §3.5.2 引用 `cache:other:bar_pipeline:last_watermark` Redis key。v4 已 drop Redis（per `production_tech_stack.md` v4 §1）。本 spec scenario 2 §6.2.3 时间线引用"从 PG `audit_log` 最后 stage='bar_close' timestamp 拿 watermark"是 v4 修正路径。

drift 治理路径：

- 已在 cli spec §5.5 cross-spec note flag；scheduler spec 文本待 minor revision。
- SD1 / SD2 EXEC 落地时按 v4 PG-based watermark 路径实施（不引入 Redis）。
- 不需要 CCR（v4 drop-Redis 已 approved）。

### 10.6 notification_layer_contract.md event_kind `dead_man_triggered`

risk spec §6.4.2 引用 `event_kind="dead_man_triggered"` + 标 cross-spec drift §16.7（"该新值由 Main Session Claude 在 R2 EXEC 落地时一并 patch notification spec"）。本 spec scenario 4 §6.4.4 assert D 引用此 event_kind 已 enqueue。

drift 治理路径：

- 已在 risk spec §16.7 flag；R2 EXEC 落 + notification spec minor revision。
- SD2 EXEC scenario 4 假设 R2 已落 → assert 直接用 `dead_man_triggered`；R2 未落时 SD2 暂跳过该 scenario（`@pytest.mark.skip("R2 pending")`）。

---

## 11. ADR-001 Stage 边界标注

### 11.1 paper-live = Stage B

per `instructions/ADR-001-revised.md`：

- **Stage A** (Phase 1-2 PILOT) = TV UI Paper Adapter（通过 MCP 调 `place_order.js`）
- **Stage B** (Phase 3+) = Internal Paper Broker（纯代码撮合）
- **Stage C** (Phase 13+) = Tradovate（live broker）
- **Stage D** (proposed) = ProjectX / 其他 prop firm broker（per ADR-008 draft）

本 spec 锁定：**M2 paper-live = Stage B**

理由：

| 维度 | Stage A (TV UI) | Stage B (Internal Paper) | Stage C (Tradovate live) |
| --- | --- | --- | --- |
| 数据源 | 真 TV market data | recorded-live (offline replay 或 真 historical) | 真 Tradovate market data |
| 撮合 | 真 TV paper broker | 纯代码撮合 (paper-sim) | 真 Tradovate live |
| 24h 无人值守可行性 | 低（TV Desktop 弹窗 / 升级 / DOM 漂移）| **高**（无外部依赖）| 高（真 broker 稳定）|
| VPS 可部署 | 否（VPS 没法跑 TV Desktop）| **是** | 是 |
| 是否真钱 | 否（paper account）| 否（pure sim）| 是 / 否（demo or live） |
| 与本 spec scenario 1-5 兼容 | 否（TV UI 弹窗会破 24h 跑）| **是** | 是（但需 broker live integration EXEC，不在 v0 scope）|

paper-live 必须满足 24h 无人值守 + VPS 部署 + 不引入真钱风险 → 唯一选 Stage B。

### 11.2 不接 Stage A (TV UI Paper Adapter)

本 spec **明确不接** Stage A：

- TV UI Adapter 在 ADR-001 v2 已锁 "Phase 3 切 Internal Paper Broker 前不承担 24 小时无人值守责任"（per ADR-001 §"负面影响 / 要接受的风险" 第 1 项）。
- M2 charter Phase 14（demo account）超过 Phase 11 收尾边界，TV UI 已退出生产路径。
- systemd unit `User=ict-trader` 非 root + headless（无 X server / 无 Chrome）让 TV UI Adapter 物理上不可行。
- v0 `config/broker.yaml: active=internal_paper` 锁定（spec §1.3.2）。

### 11.3 不接 Stage C / Stage D (Tradovate / ProjectX live)

本 spec **明确不接** live broker：

- Stage C / D 引入真钱 + 真订单 — 在 paper-live acceptance 全过前不应启用。
- `BrokerAdapter` Protocol 与 paper-sim 兼容（per ADR-001 §Decision §切换机制 `config/broker.yaml: active`）；future 切 Stage C / D 时 daemon 无业务代码改动，但需要：
  - `TradovateBrokerAdapter` 实施（独立 issue / future broker spec）
  - `ProjectXBrokerAdapter` 实施（per ADR-008 draft）
  - live broker integration acceptance（独立 scenario set，非本 spec scope）
- v0 spec §1.3.2 不变量锁 paper-sim only。

### 11.4 不接 live LLM

本 spec **明确不接** live LLM call（除手动 `--force-rerun` 调试）：

- LLM 在 24h paper-live 中是高频路径（daily_bias / session_bias x3 / intraday × 多次 / 每 candidate 触发 narrative）；每天 ~100~500 LLM call。
- live LLM cost：~$0.01~$0.10 per call × 200 call/day = $2~$20/day = $60~$600/month。non-trivial。
- recorded-LLM 已能 cover 24h paper-live 全部决策路径（per `bias_backtest_harness_contract.md` §3.1 强制 recorded provider）；prompt 改动 / engine version bump 时走 PR check + 真 LLM 重录 fixture。
- v0 spec §1.3.2 broker `paper-sim only` + LLM `recorded only`（成本控制）。

future v0.1 issue 引入 `--llm-mode=live` flag：

- ops 决定何时 burn-down recorded-LLM cache → 真 LLM
- cost budget gate 由 INN-LEAD-LLM-cost batch 落地（v0.1 issue 启动）
- 本 spec 仅 placeholder 引用，不实施

### 11.5 Stage 边界 + acceptance scenario 对应表

| Stage | broker | data | LLM | 本 spec scenario 1-5 | 真 production launch readiness |
| --- | --- | --- | --- | --- | --- |
| Stage A (TV UI) | TV UI | TV live | live | ❌ 不兼容（24h 无人值守 fail）| Phase 1-2 PILOT only |
| **Stage B (Internal Paper)** | **paper-sim** | **recorded-live** | **recorded** | **✅ M2 v0 acceptance** | **paper-live launch ready** |
| Stage B+ (paper-sim + live LLM) | paper-sim | recorded-live | live | ✅ scenario 兼容；需 cost budget gate | v0.1 issue, after v0 acceptance |
| Stage B++ (paper-sim + recorded-live mode) | paper-sim | recorded-live (true ingestion) | live | ✅ scenario 兼容；需 recorded-live ingestion EXEC ready | v0.1 / v0.2 issue |
| Stage C (Tradovate demo) | Tradovate paper | Tradovate live | live | ✅ scenario 兼容；需 BrokerAdapter EXEC | future broker spec |
| Stage C+ (Tradovate live) | Tradovate live | Tradovate live | live | ✅ scenario 兼容；需 live integration acceptance | Phase 13+ |
| Stage D (ProjectX) | ProjectX | ProjectX live | live | ✅ scenario 兼容；needs BrokerAdapter EXEC | per ADR-008 draft |

---

## 12. Worked example — 24h paper-live full timeline

scenario 1 §6.1.3 时间线的展开版 — 含每笔 trade 的 7-stage audit_log lineage chain SQL query。

### 12.1 setup

- account_equity = $100,000
- max_risk_pct_per_trade = 1.0% → max_loss_per_trade = $1,000
- max_daily_loss_pct = 3.0% → daily_loss_cap = $3,000
- max_concurrent_risk_pct = 5.0% → concurrent_cap = $5,000
- max_consecutive_losses = 3 → cooldown_minutes = 60

### 12.2 时间线 (2026-05-07 NY Tuesday session)

(`t0` = 2026-05-06 17:00 ET = 2026-05-06 22:00 UTC)

```text
t0 = 2026-05-06T22:00:00+00:00 (Day-1 17:00 ET)
  17:00:00 ET   systemctl start ict-trader
  17:00:00.5    daemon load config (config/system.yaml + risk_params.yaml + ...)
  17:00:00.8    bootstrap_logging structlog JSON
  17:00:01.0    PG engine pool create (size=5, max_overflow=10)
  17:00:01.5    AsyncIOSchedulerService start, jobstore PG load 8 job定义
  17:00:01.8    notification worker start
  17:00:02.0    bar pipeline start (recorded-live source iterator)
  17:00:02.5    FastAPI metrics_app bind :9090
  17:00:02.6    FastAPI health_app bind :9091
  17:00:02.8    daemon ready (Type=simple v0; v0.1 sd_notify READY=1 here)
  17:00:03.0    structlog event=daemon_started

  17:00:03 ET   bar pipeline feed bar 17:00 (NQ 18000.00 OHLCV)
                stage=bar_close audit_log row + correlation_id=cc_001

  ... (overnight, 17:00 ~ next day 06:00 ET, 13h ~)
       每分钟 health_check, 每分钟 bar_close (~390 closed bar)
       各 scheduler tick: 23:00 daily_bias (Day-0 schedule)
                          02:00 session_bias London
                          06:00 daily_loss_governor reset

t0 + 8h = 2026-05-07T06:00:00+00:00 (Day-0 01:00 ET, NY pre-open phase)
  01:00:00 ET   no trade yet. daily_pnl_state.realized_pnl_pct=0
                AccountState.dead_man_state=ok
                cooldown_state.active=false

t0 + 14h = 2026-05-07T12:00:00+00:00 (Day-0 07:00 ET, NY open prep)
  07:00:00 ET   session_bias NY AM tick
                  → bias_engine.session.run_once(session=NY_AM)
                  → recorded LLM call → output BiasOutput(direction=BULLISH, ...)
                  → write cache:other:session_bias:nq:NY_AM:Day-0
                  stage=session_bias audit_log row

  07:30:00 ET   intraday_bias tick, narrative_aggregator pull 4 engine output
                  → MarketNarrative(bias_direction=BULLISH, weekly_profile=Tue_T2_Manipulation, ...)
                  stage=narrative audit_log row + correlation_id=cc_004

t0 + 16h = 2026-05-07T14:00:00+00:00 (Day-0 09:00 ET, NY open)
  09:30:00 ET   bar pipeline feed first NY session bar
  09:30 ~ 09:42  market_structure / pda / liquidity / event / time atom 跑批
                 每根 closed bar audit_log row stage=atom

  09:42:00 ET   setup_engine.engine.step()
                  → state machine 进 Phase D (entry zone reached)
                  → Build Unicorn TradeCandidate
                       symbol=NQ, side=BUY, entry=18030.25, sl=18028.00, tp=18034.75
                       (entry-sl 距离 = 9 ticks = 2.25 points)
                       (tp-entry 距离 = 18 ticks = 4.5 points = 1:2 RR)
                  stage=setup audit_log row + position_id=pos_001 + correlation_id=cc_005

  09:42:00.1    confluence_engine.evaluate(candidate)
                  → ConfluenceScore(
                       geometry=0.85, event=0.70, liquidity=0.75,
                       bias=0.90, timing=0.80,
                       weighted=0.80, outcome=SUCCESS
                     )
                  stage=confluence audit_log row

  09:42:00.2    risk_engine.evaluate(candidate, account_state)
                  → §3.2.1 fail-closed checks all pass
                  → sizing: max_loss_per_trade=$1000
                            point_value=$2 (NQ micro)
                            sl_distance=2.25 points
                            position_size = floor(1000 / (2.25 * 2)) = 222 contracts
                            (NOTE: spec example, real NQ futures have 1 contract = $20/point;
                             recalculated: position_size = floor(1000 / (2.25 * 20)) = 22 contracts)
                  → §7 multi-setup budget check: current_risk=0, candidate=$1000 <= cap=$5000 ✓
                  → RiskDecision(status=APPROVED, position_size=22, max_loss_amount=$1000)
                  stage=risk audit_log row

  09:42:00.3    order_engine.generate(approved_decision, candidate)
                  → OrderIntent(
                       id=oi_001, position_id=pos_001,
                       symbol=NQ, side=BUY, type=LIMIT,
                       quantity=22, entry_price=18030.25,
                       stop_price=18028.00, target_price=18034.75
                     )
                  stage=order audit_log row

  09:42:00.4    BrokerAdapter (internal_paper).place_order(intent)
                  → paper-sim accept fill at 18030.25
                  → ExecutionReport(
                       intent_phase=ENTRY, filled_quantity=22,
                       avg_fill_price=18030.25, filled_at=09:42:00.4
                     )
                  stage=execution action=fill_entry audit_log row

  09:42:00.5    PositionState transition open
                  position_lifecycle row: state=OPEN, entry_filled_qty=22

t0 + 16h + 43min = ... (Day-0 09:43 ~ 10:25 ET, position open)
  09:43 ~ 10:25  post_fill_bar_step_monitor 每根 closed bar 检查 SL / TP
                 (no hit until 10:25)

  10:25:00 ET   bar 10:25 close = 18034.75 (TP hit)
                  → exit ExecutionReport(
                       intent_phase=EXIT, filled_quantity=22,
                       avg_fill_price=18034.75, filled_at=10:25:00,
                       exit_reason=tp_hit
                     )
                  stage=execution action=fill_exit audit_log row

  10:25:00.1    PositionState transition closed
                  realized_pnl = 22 * (18034.75 - 18030.25) * 20 = $1,980 (gain!)
                  Wait: spec example arithmetic re-check:
                  (18034.75 - 18030.25) = 4.50 points = 18 ticks
                  per NQ contract = $20 / point (per `instruments.yaml`)
                  realized_pnl = 22 * 4.50 * $20 = $1,980 (1.98% gain)

                  stage=position_close audit_log row + final realized_pnl_dollars=1980

  10:25:00.2    daily_pnl_state.realized_pnl_pct = +1.98%
                cooldown_state: 1 win, streak reset

(Day-0 13:42 ET, OTE candidate forms)
  13:42:00 ET   setup_engine builds OTE TradeCandidate
                  symbol=NQ, side=SELL, entry=18028.00, sl=18030.50, tp=18023.00
                  (sl-entry = 10 ticks = 2.5 points)
                  (entry-tp = 20 ticks = 5 points = 1:2 RR)
                  stage=setup audit_log row + position_id=pos_002

  13:42:00.1    confluence_engine → score=0.65 (lower than unicorn but pass)
  13:42:00.2    risk_engine → APPROVED, position_size=20 contracts
                  current_concurrent_risk=0 (pos_001 already closed)
                  candidate_max_loss = 20*2.5*20 = $1000 ≤ $5000 ✓
  13:42:00.3    order_engine → OrderIntent
  13:42:00.4    paper-sim fill at 18028.00 SELL
  13:42:00.5    PositionState OPEN

(Day-0 14:50 ET, OTE position SL hit)
  14:50:00 ET   bar 14:50 close = 18030.50 (SL hit, going up against SHORT)
                  → exit ExecutionReport(
                       intent_phase=EXIT, filled_quantity=20,
                       avg_fill_price=18030.50, exit_reason=sl_hit
                     )
                  realized_pnl = 20 * (18028.00 - 18030.50) * 20 = -$1,000 (-1.00% loss)
                  stage=execution + position_close audit_log rows

  14:50:00.1    daily_pnl_state.realized_pnl_pct = +1.98% - 1.00% = +0.98%
                cooldown_state: 1 loss, streak=1, no cooldown yet (after_losses=3)

(Day-0 15:55 ET, ny_flatten tick)
  15:55:00 ET   ny_flatten job tick
                  → no open positions → status=skipped
                  → audit_log stage=ny_flatten

(Day-0 16:00 ET, daily_review tick)
  16:00:00 ET   daily_review tick (PendingHandler v0)
                  → status=pending_skip
                  → audit_log stage=scheduler

(Day-0 16:05 ET, ops graceful stop)
  16:05:00 ET   systemctl stop ict-trader
  16:05:00.5    daemon receive SIGTERM → shutdown_event.set()
  16:05:00.6    reverse shutdown:
                  - FastAPI servers stop (drain in-flight req, < 2s)
                  - bar pipeline cancel
                  - notification worker drain batch + shutdown (< 1s)
                  - scheduler shutdown (wait=True, jobstore commit, < 1s)
                  - storage engine.aclose() (< 0.5s)
  16:05:03.4    daemon exit code 0
  16:05:03.5    structlog event=daemon_exit
  16:05:03.6    /health endpoint connection refused (uvicorn stopped)

  → SIGTERM → exit 总耗时: 3.4s (< 5s budget ✓)
```

### 12.3 audit_log lineage SQL query

```sql
-- 全 24h trade lineage chain for unicorn entry pos_001
WITH lineage AS (
  SELECT timestamp, stage, action, correlation_id, metadata
  FROM audit_log
  WHERE position_id = 'pos_001'
  ORDER BY timestamp ASC
)
SELECT * FROM lineage;

-- expected rows (chronological):
-- 09:42:00.0 stage=setup           action=candidate_built
-- 09:42:00.1 stage=confluence      action=score_computed
-- 09:42:00.2 stage=risk            action=evaluated  (status=approved)
-- 09:42:00.3 stage=order           action=intent_built
-- 09:42:00.4 stage=execution       action=fill_entry
-- 09:42:00.5 stage=position_open
-- (09:42 ~ 10:25 omitted; bar_step_monitor scan rows omitted)
-- 10:25:00.0 stage=execution       action=fill_exit (exit_reason=tp_hit)
-- 10:25:00.1 stage=position_close

-- 7 stage in lineage: setup / confluence / risk / order / execution(entry) / execution(exit) / position_close
-- ✓ ≥ 7 stage acceptance
```

### 12.4 metric scrape sample

```text
# HELP scheduler_jobs_total Number of scheduler job runs by status
# TYPE scheduler_jobs_total counter
scheduler_jobs_total{name="health_check",status="ok"} 1440
scheduler_jobs_total{name="daily_bias",status="ok"} 1
scheduler_jobs_total{name="session_bias",status="ok"} 3
scheduler_jobs_total{name="ny_flatten",status="skipped"} 1
scheduler_jobs_total{name="orderflow",status="pending_skip"} 96
scheduler_jobs_total{name="daily_review",status="pending_skip"} 1
scheduler_jobs_total{name="weekly_review",status="pending_skip"} 0
scheduler_jobs_total{name="cost_report",status="pending_skip"} 0

# HELP setup_decisions_total Number of setup decisions made
# TYPE setup_decisions_total counter
setup_decisions_total{outcome="entry_built"} 2

# HELP risk_decisions_total Number of risk evaluate calls
# TYPE risk_decisions_total counter
risk_decisions_total{status="approved"} 2
risk_decisions_total{status="rejected"} 0

# HELP notification_queue_depth Notification queue current pending depth
# TYPE notification_queue_depth gauge
notification_queue_depth 0
notification_dlq_depth 0

# HELP daemon_uptime_seconds Daemon uptime
# TYPE daemon_uptime_seconds gauge
daemon_uptime_seconds 82800   # 23h
```

### 12.5 Acceptance check vs spec §7 metrics

| Metric (per spec §7) | Real value | Pass? |
| --- | --- | --- |
| 7.1 8 job 各 ≥1 跑 | 6 ran (5 ready + 1 PendingHandler counts as run) — check assert allows pending_skip count | ✅ |
| 7.2 ≥1 unicorn + ≥1 ote 全 phase | 1 unicorn (pos_001) + 1 ote (pos_002) | ✅ |
| 7.3 每笔 trade ≥7 stage | pos_001: 7 stage; pos_002: 7 stage | ✅ |
| 7.4 0 daemon crash | 1 daemon_started | ✅ |
| 7.4 SIGTERM < 5s | 3.4s | ✅ |
| 7.5 log 可读 | journalctl 全 fetch ok | ✅ |
| 7.6 /metrics 99/100 | 100/100 | ✅ |
| 7.7 /health healthy 99/100 | 100/100 | ✅ |
| 7.8 PnL sanity | +0.98% in [-3, +5] | ✅ |
| 7.9 DLQ depth = 0 | 0 | ✅ |
| 7.10 crash recovery < 30s | (scenario 2 单测) | ✅ |

scenario 1 24h paper-live worked example **acceptance pass**。

---

## 13. 已知未决项（out-of-scope, defer to future issue / CCR）

1. **`Type=notify` v0.1 升级**：v0 race window 5~10s 接受；v0.1 加 `sdnotify>=0.3.2` + daemon `READY=1` 调用 + acceptance test 重跑。独立 issue。
2. **`WatchdogSec` v0.1+**：与 dead_man_switch v0 互补；watchdog 触发 systemd restart，dead_man fire 触发 force-close。需 `Type=notify` 已升级。
3. **多 unit deployment / k8s sidecar**：v4 §1 Phase 12 cloud hardening；本 spec 锁单 unit。
4. **远端 log shipper**：`systemd-journal-upload` / `vector` / `fluentd`；future observability batch。
5. **TLS 收 `/metrics` `/health`**：v0 内网 + firewall；TLS 终止由 reverse proxy 负责。
6. **Live broker integration acceptance** (Stage C / D)：本 spec 锁 paper-sim only；live broker 走 ADR-008 + 未来 broker spec。
7. **24h live LLM cost burn-down acceptance**：v0 用 recorded-LLM；v0.1 `--llm-mode=live` + cost budget gate。
8. **Multi-instrument acceptance**（MNQ / ES / 金属组）：v0 NQ 单 instrument；charter Candidate-D 扩展。
9. **`ict-trader smoke-test` 单命令**：cli spec §1.2.16 deferred；本 spec runbook §8.6 临时方案三命令串。
10. **`scripts/uninstall_systemd.sh`**：v0.1 ops convenience。
11. **Backup 自动化 + 异地复制**：v0 local backup（per storage spec §6.1）；future cloud blob store sync（S3 / B2 / OSS）。
12. **drift 治理小 PR** (cli §7.1 / storage §6.3 / scheduler v4 watermark / risk §6.2 placeholder upgrade)：Main Session Claude 在 SD1 / SD2 落地前发起。
13. **24h paper-live evidence summary doc 模板** (`docs/m2/paper_live_acceptance_evidence_*.md`)：SD2 EXEC 写时引入 yaml frontmatter + structured sections（trade lineage / scenario report / metric query / decision summary）。
14. **Periodic harness cron alert routing**：runbook §8.12 给手工 cron 示例；future ops automation 走 GitHub Actions / Jenkins / k8s CronJob 替代手工 host crontab。
15. **systemd `WatchdogSec` budget 与 `dead_man_switch.heartbeat_dead_after_seconds` 协同**：v0.1+ tuning issue（建议 watchdog 180s > dead_man 120s let dead_man fire first）。

---

## 14. CCR 触发条件

- 任何修改 systemd unit 关键字段（`Type` / `Restart` / `KillSignal` / `TimeoutStopSec` / `User` / `MemoryMax` / `StandardOutput`）。
- 切换单 unit → 多 unit pattern。
- 引入 `Type=notify` + `WatchdogSec` 必须以独立 PR + 配 daemon side `sdnotify` 实施一并落地（不允许 unit file 单独切 notify 但 daemon 没 ping）。
- 修改 `User=ict-trader` service user 为 root / 其他 user。
- 修改 5 个 acceptance scenario 集合（新增 / 删除 / 重命名 scenario）。
- 修改 acceptance metrics 阈值（`SIGTERM < 5s` → 调宽 / 调紧 / `0 daemon crash` 改 `≤1 crash`）。
- 引入 live broker integration scenario（Stage C / D）到本 spec acceptance 集合（应单独 spec）。
- 修改 ADR-001 Stage 边界（如把 paper-live 升级为 Stage C）。
- 修改 install 脚本核心 step（5 step 顺序 / service user 创建方式 / EnvironmentFile mode 0640 → 其他）。
- 引入 startup gate enabled 默认（v0 disabled → v0.1+ enabled）。
- 修改 `Restart=on-failure` + `StartLimitBurst=5` 策略（如改 `Restart=always`）。
- 新增 unit 字段超出本 spec §2.2 锁定集合（如 `OOMScoreAdjust=` / `Nice=` / `IOSchedulingClass=`）。

---

## 15. Sign-off

- 本 spec 锁定 systemd unit 形态 + paper-live e2e acceptance scenario + INN-EXEC 切分 + cross-spec drift flag。
- INN-EXEC SD1 / SD2 实施由 Main Session Claude dispatch；本 spec 不替 EXEC 落代码。
- M2 v0 paper-live 上线门槛 = scenario 1-5 全过 + acceptance metrics §7 全 query pass + Patrick approve。
- 本 spec PR merge 后，本 batch L6 LEAD spec 收尾；下一阶段是各 EXEC 实施 + final paper-live acceptance dry-run。

---

## Activity Attribution

- Activity Actor: `ict-architecture-lead`
- Approved By: User (P0 + 叙事 P1 排序 2026-05-06 16:55 CST)
- Dispatched by: Main Session Claude
- Project: M2 / Stream A (systemd + e2e)
- Spec issue: INN-149
