# M2 INN-L6 — systemd unit + paper-live 24h e2e acceptance spec handoff

- Activity Actor: `ict-architecture-lead`
- Approved By: User (P0 + 叙事 P1 排序通过 2026-05-06 16:55 CST)
- Dispatched by: Main Session Claude
- Issue: `INN-149` `[M2][LEAD][L6] systemd unit + paper-live 24h e2e acceptance spec — 5 场景 + runbook (本 batch 最后 LEAD)`
- Branch: `agent/ict-architecture-lead/a631f5f8`
- Current task time confirmed: 2026-05-06 19:35:02 CST / `2026-05-06T19:35:02+08:00` / `2026-05-06T11:35:02Z`
- Status: Spec draft complete (`docs/m2/systemd_and_paper_live_acceptance_contract.md` v0, 2113 LOC)；准备开 PR review；INN-EXEC dispatch (SD1 / SD2) 由 Main Session Claude 在 spec PR merge 后执行。本 batch **最后一个 LEAD spec**——LEAD 序列收尾。

---

## 1. 任务背景

按 M2 charter Candidate-D + L1-L5 spec batch 全 merge 序列（cli #80 / notification #82 / confluence #85 / risk #87 / bias #91 / harness #94 / storage A1 #78 + A2 #81 + A3 #88 / scheduler S1 #90 / cli1 #92），本 issue 落地 **systemd unit + paper-live 24h e2e acceptance spec**——把 paper-live daemon 在裸 Linux box 上从开机到 unicorn+ote 完整交易闭环的运行 + 验收 spec 化。本 issue 只写 spec doc + handoff，不改代码。

驱动：

- L1-L5 把 daemon 内部业务路径（bias / confluence / risk / order / execution / notification / storage / scheduler）全部 spec 化，但**没有**把 "daemon 怎么在生产 OS 上跑、怎么活下来 24h、怎么验收上线门槛" spec 化。
- cli spec #80 §7 给了 systemd unit template **占位**，但只锁字段 shape 没锁 install 流程 / 安全 hardening / 资源上限 / 5 scenario acceptance。
- v0 paper-live 上线前 Patrick 需要 "5 个 scenario 全过 + 24h dry-run evidence" 才允许 cut release；没本 spec ops 就是 "nohup + 凭感觉看日志"，跑不进 systemd-managed。
- 本 spec 是 "L6 LEAD batch 收尾" — 后续工作转入 EXEC 落代码 + final paper-live acceptance dry-run。

---

## 2. Self-question 4 答（issue 模板要求 LEAD 必须先答）

### 2.1 production-grade?（systemd unit 真做生产就绪 — restart policy / journald log / EnvironmentFile / User 隔离 / ResourceLimits / health probe wire / SIGTERM graceful shutdown）

production-grade，多维度 hardening：

1. **Restart policy**：`Restart=on-failure` + `RestartSec=5` + `StartLimitBurst=5` + `StartLimitIntervalSec=600`（5次/10min 上限，防 thrash crash loop 吃 CPU）。`SuccessExitStatus=0` 让 137 (SIGKILL) / 143 (SIGTERM) 都进 fail path（保证 systemd restart 路径完整跑）。
2. **journald log integration**：`StandardOutput=journal` + `StandardError=journal` + `SyslogIdentifier=ict-trader`；不写本地 file（避免 file rotation + 权限问题）。daemon 侧 structlog JSON 一行一事件，journald 自动 capture 为 `MESSAGE` 字段。runbook §8.3 给 13 个 journalctl ops 命令。
3. **EnvironmentFile**：`/etc/ict-trader/env` mode `0640 root:ict-trader`；secret 不进 git；install 脚本只生成模板（field 留空），ops 手动填值。
4. **User 隔离**：`User=ict-trader` + `Group=ict-trader` 非 root；service user 是 system user `nologin` shell（`useradd --system --no-create-home --shell /usr/sbin/nologin`）；不复用现有 user；不给 sudo / docker / journal 组。
5. **ResourceLimits**：`LimitNOFILE=65536`（PG / uvicorn / httpx fd 总和）/ `MemoryMax=2G`（防 LLM payload / pandas in-memory 爆，超即 OOM kill + restart）/ `TasksMax=512`（防 thread pool / asyncio task 失控）/ `LimitNPROC=4096`。
6. **安全 hardening 14 项**（systemd >= 247）：`NoNewPrivileges` / `ProtectSystem=full` / `ProtectHome` / `PrivateTmp` / `ProtectKernelTunables` / `ProtectKernelModules` / `ProtectControlGroups` / `RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX`（禁 raw socket / netlink）/ `RestrictNamespaces` / `LockPersonality` / `MemoryDenyWriteExecute` / `RestrictRealtime` / `RestrictSUIDSGID` / `SystemCallFilter=@system-service`（seccomp 白名单）。spec §2.5 给兼容性矩阵。
7. **health probe wire**：external `curl http://localhost:9091/health` 200 healthy / 200+`degraded` / connection refused = down；NodeExporter scrape `/metrics` :9090；`Type=notify` v0.1 升级路径预留（spec §2.4 + §5.3）+ `WatchdogSec=180s` v0.1+。
8. **SIGTERM graceful shutdown**：`KillSignal=SIGTERM` + `TimeoutStopSec=30s` + `KillMode=mixed`；CLI 自带 5s 总预算（per cli spec §3.3），systemd 给 30s 安全网；超 30s `SIGKILL` 兜底。spec §6.1 acceptance scenario 1 验证 SIGTERM → exit 0 < 5s。

完整 unit file shape spec §2.2 锁 14 项 hardening + 4 项 resource limit + 6 项启停字段 + 3 项 path 白名单。

### 2.2 加速产品?（paper-live 真上线必备最后一块 — 没它 daemon 跑不进 systemd-managed，只能 nohup 凑合）

加速且**必备**：

- 没 systemd-managed 就只能 `nohup ict-trader paper-run &` 凑合：
  - crash 不重启（要靠 ops 看监控）
  - SIGTERM 不 graceful（kill -9 直接破 PG transaction / DLQ inflight message）
  - 日志 rotation 自己撸 file（journald 是 single source of truth）
  - EnvironmentFile 没法清晰隔离 secret（要么 export 到 shell，要么写 systemd Environment=KEY=value 把 secret 暴露）
  - health probe 没标准 interface（`/health` endpoint 跑了，但没人去 scrape）
  - 跑 24h 的概率 < 50%（终端关了就死）
- 有 systemd-managed：
  - 24h 跑通成 baseline 期望
  - crash 重启 + 5s 内恢复
  - SIGTERM graceful < 5s
  - 日志 journald 自动 capture + ops 一条 `journalctl -u ict-trader -f` 看全栈
  - secret 仅 root + service group 可读
  - health probe + Prometheus + Grafana 三面环顾
- ops 在裸 Linux box 上 `sudo bash scripts/install_systemd.sh && sudo systemctl start ict-trader && journalctl -u ict-trader -f` 一条线跑通 24h paper-live。
- 没本 spec + EXEC SD1/SD2，paper-live 真上线门槛模糊（"差不多就行"），spec 后明确（5 scenario AND-gate + 24h evidence pack）。

### 2.3 终态 vs 偷懒?（systemd unit 是终态；e2e acceptance scenario 是 v0 上线门槛 — 24h paper-live unicorn+ote 必须跑通）

- **v0 终态**：
  - systemd unit shape (`Type=simple` v0；`Type=notify` 走 v0.1 sd_notify integration 升级路径预留 spec §2.4)
  - install 脚本（5 step 幂等）
  - 5 个 acceptance scenario（cold start 24h / crash recovery / PG down / dead-man fire / bias gate fail）
  - acceptance metrics 度量（10 SQL / journalctl / curl 命令机械验证）
  - runbook（16 操作命令 + 应急流程）
  - INN-EXEC SD1 / SD2 切分

- **v0 偷懒边界**（明确不做，spec §1.2 / §13 锁）：
  1. 不实施 `Type=notify` v0.1 升级（v0 接受 5~10s race window）
  2. 不实施 `WatchdogSec` v0.1+（与 dead_man_switch v0 互补，需 `Type=notify` 升级）
  3. 不实施多 unit deployment / k8s sidecar（单 unit v0；future cloud hardening Phase 12）
  4. 不实施远端 log shipper（`systemd-journal-upload` / `vector`；future observability batch）
  5. 不实施 TLS 收 `/metrics` `/health`（v0 内网 + firewall + reverse proxy 终止 TLS）
  6. 不实施 live broker integration acceptance（Stage C/D defer per ADR-001）
  7. 不实施 24h live LLM cost burn-down acceptance（v0 用 recorded-LLM）
  8. 不实施 multi-instrument acceptance（v0 NQ 单 instrument；charter Candidate-D 扩展）
  9. 不实施 `ict-trader smoke-test` 单命令（cli spec §1.2.16 deferred；runbook §8.6 临时三命令串）
  10. 不实施 `scripts/uninstall_systemd.sh`（v0.1 ops convenience）
  11. 不实施 backup 自动化 + 异地复制（v0 local backup per storage spec §6.1）

- **paper-live = Stage B**（per ADR-001 边界标注 spec §11）：
  - broker = `internal_paper`（pure code 撮合，与 paper-sim 一致）
  - data = recorded-live（per `recorded_live_data_contract.md`）
  - LLM = recorded（per harness spec §3.1）
  - 不接 TV UI（Stage A 已退出生产）
  - 不接 Tradovate（Stage C/D defer）
  - 不接 live LLM（成本控制）

### 2.4 我的 spec 是否过度?（cli spec §7 已有 unit template，本 spec 只填 install 流程 + acceptance scenario 不重复 spec unit 字段）

- **不重复 cli spec §7 unit 字段**：cli §7.1 锁 `Type=simple` / `Restart=on-failure` / `KillSignal=SIGTERM` 等占位字段；本 spec §2.2 给完整生产 unit file（含 cli §7 没有的安全 hardening 14 项 + 资源上限 4 项 + 路径白名单 3 项），与 cli §7 不冲突而是延伸。
- **§10.1 cross-spec drift**：cli §7.1 占位 unit file (`deployment/systemd/ict-trader.service.template`) 与本 spec §2.2 真生产 unit file (`systemd/ict-trader.service`) 的 user-level vs system-level / `User=%i` vs `User=ict-trader` / `WantedBy=default.target` vs `WantedBy=multi-user.target` drift；SD1 EXEC 同 PR 删除 cli §7.1 占位 + 统一到本 spec 路径；不需 CCR（systemd unit 是新 contract，不破坏 cli spec 已锁的 surface area）。
- **acceptance scenario**：本 spec 第一次系统化 5 scenario + 10 metrics SQL；不与 storage / scheduler / risk / confluence / bias / harness spec 重复（各 spec 锁 component-level invariant，本 spec 锁 e2e composite invariant）。
- **runbook**：是 ops 实操 cheat sheet — 16 个命令围绕"起服务 / 看日志 / 看指标 / 强平 / 备份 / 恢复"展开，不是文档堆砌。
- **过度风险**：
  - 不做 systemd-internal full Type=notify 升级（v0.1 issue）
  - 不做完整 multi-unit deployment（v0 锁单 unit，cloud hardening defer）
  - 不做 k8s helm chart / ansible playbook（ops 自己决定 deploy automation）
  - spec §15 sign-off 留 v0 边界 + v0.1+ 升级路径，不让 EXEC 偏离

---

## 3. 现状调研

### 3.1 已有基础设施（可复用 / 借鉴）

| 资源 | 路径 | 用途 |
| --- | --- | --- |
| cli spec §7 unit template | `docs/m2/cli_layer_contract.md` §7.1 / §7.2 / §7.3 | 字段 shape baseline；本 spec §2 延伸 + §10.1 drift flag |
| cli spec §3 lifecycle | `docs/m2/cli_layer_contract.md` §3.1 ~ §3.6 (graceful < 5s) | scenario 1 acceptance 验证 SIGTERM 全反向 shutdown |
| cli spec §4 FastAPI | `docs/m2/cli_layer_contract.md` §4 (双 port topology) | scenario 1-3 health probe / metric scrape ops 路径 |
| storage spec §6 backup | `docs/m2/storage_layer_contract.md` §6.1 / §6.2 / §6.3 | runbook §8.11 / §8.16 backup-restore drill 引用 |
| storage spec §8 health | `docs/m2/storage_layer_contract.md` §8.1 (database 段) | scenario 3 PG down → degrade 验证 |
| scheduler spec §2.2 v0 job 表 | `docs/m2/scheduler_layer_contract.md` §2.2 (8 job) | scenario 1 acceptance "8 job 各 ≥1 跑" §7.1 metric |
| scheduler spec §3.5.3 ny_flatten | `docs/m2/scheduler_layer_contract.md` §3.5.3 | scenario 1 时间线 15:55 ET tick |
| risk spec §4.2.2 daily reset cron | `docs/m2/risk_layer_contract.md` §4.2.2 | scenario 1 时间线 06:00 ET reset |
| risk spec §6 dead_man_switch | `docs/m2/risk_layer_contract.md` §6.2 / §6.3 / §10.3 | scenario 4 quantity_mismatch / scenario 3 pg_connection_dead |
| notification spec §6 obs | `docs/m2/notification_layer_contract.md` §6.1 / §6.2 / §6.3 | scenario 4 critical alert + DLQ runbook §8.8 |
| bias backtest §3.1 recorded | `docs/m2/bias_backtest_harness_contract.md` §3.1 | scenario 5 corrupted prompt acceptance + cost-control |
| bias backtest §4.5 80% gate | `docs/m2/bias_backtest_harness_contract.md` §4.5 | scenario 5 startup gate (v0 disabled / v0.1 enabled) |
| confluence spec §3.2 engine | `docs/m2/confluence_layer_contract.md` §3.2 | scenario 1 时间线 09:42 ET unicorn entry confluence 评分 |
| ADR-001 Stage A/B/C/D | `instructions/ADR-001-revised.md` | spec §11 paper-live = Stage B 锁定 |
| SOUL "纪律预置" | `instructions/SOUL.md` | spec §0.1 production-grade rationale + scenario 1 sizing example (1% / 3% / 1:2 RR) |

### 3.2 已有 contract / spec 锁定项（本 spec 直接消费）

| Lock | Source | 本 spec 中如何消费 |
| --- | --- | --- |
| `paper-run` daemon single-process asyncio app | cli spec §1.3.2 | spec §1.3.1 不变量锁单 instance + §2.2 unit `Type=simple` |
| graceful shutdown < 5s | cli spec §1.3.3 / §3.3 | spec §1.3.3 + §6.1 scenario 1 acceptance assert F |
| `/health` 字段 schema | cli spec §4.3 / storage §8.1 / notification §6.2 | spec §5.1 external probe + scenario 1-3 健康验证 |
| `/metrics` Prometheus shell | cli spec §4.2 / storage §8.2 / scheduler §8 / notification §6.1 | spec §5.5 NodeExporter + scenario 1 §7.6 acceptance |
| 8 scheduler job 表 | scheduler spec §2.2 | spec §6.1 scenario 1 时间线 + §7.1 acceptance metric |
| dead_man trigger 5 类 | risk spec §6.2 | spec §6.4 scenario 4 quantity_mismatch + §6.3 scenario 3 pg_connection_dead |
| `force_close_all_positions` API | risk spec §6.3 / §10.3 | spec §6.4 scenario 4 时间线 |
| `event_kind="dead_man_triggered"` | risk spec §6.4.2 / §16.7 cross-spec drift | spec §6.4 acceptance assert D + §10.6 drift flag |
| Feishu webhook critical routing | notification spec §5.3 | spec §6.4 时间线 + scenario 3 storage_unreachable alert |
| recorded LLM provider | harness spec §3.1 | spec §11.4 不接 live LLM rationale |
| 80% accuracy gate | harness spec §4.5 | spec §6.5 scenario 5 corrupted prompt + §6.5.4 startup gate LEAD lock |
| Stage A / B / C / D 边界 | ADR-001 v2 | spec §11 paper-live = Stage B |
| SOUL 1% / 3% / 1:2 RR | SOUL "纪律预置" | spec §12.1 worked example sizing |

### 3.3 关键差异 / 不复用决策

| 维度 | spec 决策 | 理由 |
| --- | --- | --- |
| 与 cli spec §7 unit template 的关系 | 本 spec §2.2 替换为生产 unit；SD1 EXEC PR 删除 cli §7.1 placeholder | cli §7 是 v0 占位（user-level + Type=simple + 缺安全 hardening）；本 spec 给 production-grade（system-level + 14 项 hardening + 4 项 resource limit）；统一到 `systemd/ict-trader.service` 单一 path |
| 与 storage spec §6.3 restore SOP | 本 spec runbook §8.11 引用 `scripts/db_restore.sh` 但 storage spec 未锁定该 wrapper | SD1 EXEC 同 PR 引入 wrapper script + storage spec minor revision flag §10.2 |
| 与 risk spec §6.2 `pg_connection_dead` placeholder | 本 spec scenario 3 当 invariant；R2 EXEC 升级真触发 | risk spec 已留 placeholder 升级路径；§10.3 drift flag |
| 与 notification spec event_kind 集合 | `dead_man_triggered` / `storage_unreachable` 假设 R2 + N1 EXEC 已 patch notification spec | risk §16.7 / 本 spec §10.6 drift flag；SD2 scenario 4 在 R2 未落时 skip |
| 与 v4 drop-Redis bar pipeline watermark | 本 spec scenario 2 §6.2.3 用 PG `audit_log` watermark（不引 Redis）| 已在 cli §5.5 cross-spec note flag；scheduler spec 文本待 minor revision；§10.5 drift flag |
| paper-live LLM 路径 | 本 spec 锁 recorded-LLM only；不接 live LLM | 24h LLM call ~200~500 / day × $0.01~$0.10 = $60~$600 / month；v0 成本控制 + 决定性；v0.1 `--llm-mode=live` issue 单独评估 |
| paper-live broker 路径 | 本 spec 锁 internal_paper (Stage B)；不接 TV UI / Tradovate | TV UI 已退出生产（per ADR-001 v2）；Tradovate 引入真钱风险（Stage C/D defer）；24h headless 唯一选项 |

---

## 4. Spec 覆盖摘要

`docs/m2/systemd_and_paper_live_acceptance_contract.md` v0（2113 LOC）覆盖：

| 章节 | 内容 | 锁定项 |
| --- | --- | --- |
| §0 | Self-question 4 答（issue 模板必须） | LEAD 自定 trade-off 边界 |
| §1 | 范围与不变量（in / out / invariants） | 11 项 in-range + 11 项 defer + 10 项 invariant |
| §2 | systemd unit file shape | `Type=simple` v0；`Type=notify` v0.1 升级路径；14 项安全 hardening + 4 项 resource limit + 3 项 path 白名单 |
| §3 | install script | 5 step 幂等；service user 创建；EnvironmentFile mode 0640；不 auto-start；systemd >= 247 兼容性 |
| §4 | journald log integration | structlog JSON → stdout → journald；retention 7d / SystemMaxUse=2G；13 命令 cheat sheet |
| §5 | health probe integration | external `/health` `/version`；`Type=notify` `READY=1` v0.1；`WatchdogSec` v0.1+；NodeExporter friendly |
| §6 | 5 个 paper-live e2e acceptance scenario | cold start 24h / crash recovery / PG down / dead-man fire / bias gate fail；每个 scenario 含范围 + 前置 + 时间线 + invariant + 失败兜底 |
| §7 | Acceptance metrics 度量 | 10 SQL / journalctl / curl 命令机械验证 |
| §8 | Runbook | 16 操作命令 + 4 应急流程（dead-man / DLQ / PG OOM / SIGTERM 卡死）+ 升级 / 回滚 / backup-restore drill / cron 设置 |
| §9 | INN-EXEC 切分 | SD1 [FLOW] systemd unit + install script + smoke test；SD2 [QA] 5 scenario acceptance + 24h dry-run + evidence pack |
| §10 | Cross-spec drift flag | 6 处 drift 仅 flag 不私改 |
| §11 | ADR-001 Stage 边界标注 | paper-live = Stage B (Internal Paper Broker + paper-sim) + recorded-live + recorded-LLM；不接 Stage A / C / D / live LLM |
| §12 | Worked example | cold start → 24h → shutdown 全流程时间线 + 7-stage audit_log lineage SQL + metric scrape sample + acceptance check 对照表 |
| §13 | 已知未决项 | 15 项 v0.1+ defer |
| §14 | CCR 触发条件 | 10 类 unit / scenario / metric 变更 |
| §15 | Sign-off | spec 边界 + paper-live 上线门槛 + L6 batch 收尾 |

---

## 5. INN-EXEC dispatch 建议

### 5.1 INN-EXEC-SD1（先开）

**Title**：`[M2][EXEC][SD1] systemd unit + install script + .env template + smoke test`

**Owner**：`ict-trading-flow`

**Priority**：P1（spec 是 LEAD 串行链最末，但 SD1 不依赖其他业务 EXEC，可与 R1/R2/B1-B4/C1/H1 并行起跑）。

**写域**（spec §9.1）：

- `systemd/ict-trader.service`（新建 per spec §2.2 完整 unit file）
- `scripts/install_systemd.sh`（新建 per spec §3.2 5-step 幂等脚本）
- `scripts/db_restore.sh`（新建，wrapper 引用 storage spec §6.3 SOP；§10.2 drift 同 PR 落）
- `.env.example`（核对 / 补全 cli spec §5.2 已锁字段；本 EXEC 仅 verify）
- `tests/integration/systemd/test_install_smoke.py`：在 docker container（Debian / Ubuntu / RHEL 三 OS）跑 install 脚本 → verify systemctl daemon-reload + enable 路径 OK + EnvironmentFile mode 0640 + service user 创建
- `tests/integration/systemd/test_unit_lint.py`：`systemd-analyze verify systemd/ict-trader.service` 0 warning + `systemd-analyze security` evidence
- 删除 `deployment/systemd/ict-trader.service.template`（cli §7.1 placeholder，§10.1 drift 同 PR 落）

**不写域**：

- 不动 `src/ict_trader/cli/`（CLI 写域；SD1 不改 daemon 行为）
- 不动业务模块 / `pyproject.toml`（v0 不需新依赖；v0.1 `Type=notify` 升级时单独 PR 加 `sdnotify>=0.3.2`）
- 不动其他 spec 文档 / config yaml（cli §7 minor revision 走 Main Session Claude 单独小 PR）
- 不动真实 `/etc/ict-trader/env`（系统部署 path，不进 git）
- 不实施 `Type=notify` 升级（v0.1 issue）
- 不实施 acceptance scenario 1-5（SD2 写）

**DoD**：

- `bash scripts/install_systemd.sh` 在干净 docker 容器（Debian 11 / Ubuntu 22.04 / RHEL 9）跑通 → `systemctl status ict-trader.service` 显示 enabled + inactive (dead)（脚本不 auto-start）
- `systemd-analyze verify systemd/ict-trader.service` 0 warning
- `systemd-analyze security ict-trader.service` evidence in PR comment（预期 score < 4.0 表示 high-secure）
- 手工启动 (在 docker dev 环境): `systemctl start ict-trader` → daemon process 跑起来（mock 业务路径 ok）→ `journalctl -u ict-trader` 可见 daemon JSON log → `curl localhost:9091/health` 200
- 手工 SIGTERM：`systemctl stop ict-trader` → `time` 测量 < 5s → exit code 0
- `pytest tests/integration/systemd/` 全 pass（`SOCKET_BIND_AVAILABLE=1` + `DOCKER_AVAILABLE=1` 标记，CI 跳过 sandbox 不支持环境）
- ruff / shellcheck（install + db_restore script）/ bash strict mode 全 pass
- 任何 service user / unit / EnvironmentFile 路径变更必须更新本 spec §3 + §8 runbook（spec follow-up 不属本 EXEC scope，flag 给 Main Session Claude）

**预计工作量**：4-6 小时（≈250 LOC unit ini + ≈150 LOC bash install + ≈50 LOC db_restore + ≈300 LOC test）

### 5.2 INN-EXEC-SD2（后开，依赖所有业务 EXEC merge）

**Title**：`[M2][EXEC][SD2] paper-live 5 scenario acceptance + 24h dry-run + evidence pack`

**Owner**：`ict-qa-replay`

**Priority**：P1（依赖 SD1 + cli CLI1/CLI2 + storage A1/A2/A3/A4 + scheduler S1/S2/S3 + notification N1/N2 + risk R1/R2/R3 + bias B1/B2/B3/B4/B5 + confluence C1/C2 + harness H1/H2 全 merge；M2 acceptance 终段）。

**写域**（spec §9.2）：

- `tests/acceptance/systemd_e2e/__init__.py`
- `tests/acceptance/systemd_e2e/conftest.py`（共享 fixture：recorded-live data / recorded-LLM / paper-sim broker / docker PG / systemd-managed daemon spawn helper）
- `tests/acceptance/systemd_e2e/test_scenario_1_cold_start_24h.py`（per spec §6.1）
- `tests/acceptance/systemd_e2e/test_scenario_2_crash_recovery.py`（per spec §6.2）
- `tests/acceptance/systemd_e2e/test_scenario_3_pg_down_recovery.py`（per spec §6.3）
- `tests/acceptance/systemd_e2e/test_scenario_4_dead_man_quantity_mismatch.py`（per spec §6.4）
- `tests/acceptance/systemd_e2e/test_scenario_5_bias_gate_fail.py`（per spec §6.5）
- `tests/acceptance/systemd_e2e/evidence/`（新建空目录；acceptance run 写 5 scenario report + journalctl dump + audit_log SQL query JSON）
- `docs/m2/paper_live_acceptance_evidence_2026_05_xx.md`（acceptance run 当天 evidence summary，由 SD2 EXEC 写；含 5 scenario pass/fail + key metric 真实值 vs spec §7 expected + 偏离根因）

**不写域**：

- 不动 `systemd/ict-trader.service` / `scripts/install_systemd.sh`（SD1 写域；如需调整走小 PR）
- 不动业务模块（test 是 black-box；SD2 不改 daemon 行为）
- 不动其他 spec 文档 / config yaml

**DoD**：

- 5 scenario test 全 pass（在 `requires_postgres` + `requires_socket_bind` + `requires_docker` 三 marker 启用环境）
- 24h dry-run（在 staging host）evidence pack：
  - 5 scenario 各自 report JSON
  - 24h journalctl dump tarball（≥ 50万行 log）
  - audit_log SQL query 结果（spec §7.1 ~ §7.10 全 query pass）
  - Grafana stat panel 截图：`/health.status` 24h healthy ratio
  - Prometheus query 截图：`up{job="ict-trader"}` 24h
- `docs/m2/paper_live_acceptance_evidence_2026_05_xx.md` 写 evidence summary（5 scenario pass/fail + key metric 实测值 + 任一偏离 expected 时根因 + LEAD decision spec §6.6 全过 = pass）
- evidence pack 提交 PR 后 Main Session Claude review；review pass → Patrick approve → paper-live 真上线（M2 release cut）

**预计工作量**：SD2 是**集成密集型** —— 需要在 staging host 跑真 24h dry-run + 各 scenario fixture 准备 + evidence pack 收集。预计 12-20 小时（QA agent 主跑 + Patrick spot-check 5 scenario report）。

**关键风险**：

1. SD2 只在所有 EXEC 业务模块 merge 后才能开（critical path 末端）；如某 EXEC 慢 → SD2 阻塞
2. 24h dry-run 占用 host 24h；如发现 fail 必须修业务模块 + 重跑 24h（成本敏感）
3. recorded-live data fixture 要覆盖 24h 完整 trade window（含 ≥1 unicorn + ≥1 ote candidate）；fixture 不齐 → scenario 1 acceptance C fail
4. dead_man_switch v0 paper-sim 路径（risk spec §6.2 表）`pg_connection_dead` 是 placeholder；R2 EXEC 落地需要把 placeholder 升真触发 → SD2 scenario 3 invariant 才稳

### 5.3 Dispatch 序列

```text
本 spec INN-149 PR merge
  ↓
SD1 dispatch (P1, ict-trading-flow)
  │  并行:
  ├─→ R1 / R2 / R3 (risk)
  ├─→ B1 / B2 / B3 / B4 / B5 (bias)
  ├─→ C1 / C2 (confluence)
  ├─→ H1 / H2 (bias backtest harness)
  ├─→ N1 / N2 (notification)
  ├─→ S2 / S3 (scheduler)
  └─→ A4 (storage QA)
  
SD1 + 全业务 EXEC merge
  ↓
SD2 dispatch (P1, ict-qa-replay)
  ↓
24h dry-run + evidence pack
  ↓
Main Session Claude review
  ↓
Patrick approve M2 v0 paper-live cut
```

约束：

- SD1 不依赖其他 EXEC，可立即开（与 R1/B1/C1/H1/N1/S2 等并行）
- SD2 是 critical path 末端（必须等所有业务 EXEC ready）
- `ict-qa-replay` agent max_concurrent_tasks=1 自动 enforce SD2 串行
- SD2 fail → 修业务模块 + 重跑 24h（每轮 24h + 3-5h 修复 = 30h cycle）

### 5.4 Cross-spec PR patches（SD1 / SD2 同 PR 落）

SD1 EXEC 同 PR 必须 patch（drift §10）：

- 删除 `deployment/systemd/ict-trader.service.template`（cli §7.1 placeholder，§10.1 drift）
- 引入 `scripts/db_restore.sh` wrapper（storage §6.3 SOP，§10.2 drift）

SD1 EXEC PR comment 中 flag 给 Main Session Claude follow-up（不在 SD1 写域）：

- cli spec §7 minor revision（把 §7.1 改成"unit file shape 由 systemd_and_paper_live_acceptance_contract.md §2 锁；本 spec 仅引用"）
- storage spec §6.3 minor revision（加"wrapper script `scripts/db_restore.sh` 由 systemd_and_paper_live_acceptance_contract.md SD1 EXEC 落地"）
- scheduler spec §3.4 / §3.5.2 minor revision（v4 drop-Redis；用 PG `audit_log` watermark 替代 Redis key）
- risk spec §6.2 / §16.7 升级（`pg_connection_dead` placeholder → 真触发；R2 EXEC 落 + notification spec patch event_kind 集合）

SD2 EXEC 同 PR 必须 patch：

- 写 `docs/m2/paper_live_acceptance_evidence_2026_05_xx.md` 当天 evidence
- spec §13 已知未决项最后一段补"24h paper-live evidence summary doc 模板"实际数据

---

## 6. Spec 风险 / 待 Patrick 决议项

### 6.1 `Type=simple` v0 vs `Type=notify` v0.1 时机

LEAD v0 锁 `Type=simple`（spec §0.3 + §2.4），接受 5~10s race window（systemd 误判 healthy 在 daemon 实际 startup 失败窗口内）。Trade-off：

- v0 `Type=simple`：免依赖 `sdnotify`；race window 5~10s（acceptable 因为外部 `/health` probe 仍可探活；scenario 3 验证 health degrade）
- v0.1 `Type=notify`：race window 关闭；但 daemon 需加 `sdnotify` import + `READY=1` 调用 + `pyproject.toml` 加 dep

Patrick 决议：v0 维持 `Type=simple` 是否 ok？如倾向 v0.1 即升 → spec §2.4 升级路径 + SD1 EXEC 范围扩。

### 6.2 startup gate 默认 disabled vs enabled

LEAD v0 锁 startup gate disabled（spec §6.5.4）。Trade-off：

| 选项 | 利 | 弊 |
| --- | --- | --- |
| v0 enabled | bias 真坏时 daemon 起不来 fail-fast | 启动慢 ~3min；recorded LLM 仍要跑 200 fixture；偶发 LLM rate limit / network glitch 让 daemon 起不来 |
| **v0 disabled (LEAD lock)** | daemon 启动 fast；harness 是 PR check + ops 手工 cron 跑 | bias engine 真坏时 daemon 仍跑产生坏 trade；依赖 ops 纪律 |
| v0 disabled + 启动后 5min cron | 启动 fast + 5min 内自动跑 + fail 时 daemon 自 stop | 复杂度增加 |

Patrick 决议：v0 维持 disabled 是否 ok？如倾向 v0.1 + 启动后 5min cron → spec §6.5.4 折中方案 + cli spec lifecycle 加 `_run_bias_gate()` step。

### 6.3 5 scenario AND-gate 还是 OR-gate

LEAD 锁 AND-gate（spec §1.3.10 / §6.6）。Trade-off：

- AND-gate: 任一 fail → 不 merge；最严格 paper-live 上线门槛
- OR-gate: 多数 pass 即可 merge（scenario 1 / 2 必过 + 其他 3 选 2）；妥协但更现实

LEAD 倾向 AND-gate 因为 scenario 各覆盖不同 failure mode（cold start / crash / PG / dead-man / bias gate）；任一 mode fail = 一类 risk 没验。

Patrick 决议：维持 AND 还是改 OR？如允许 OR → spec §6.6 spec revision。

### 6.4 systemd 安全 hardening 14 项是否全开

LEAD 锁全开（spec §2.5）。Trade-off：

- 全开：最强 security；可能 daemon 偶发 syscall 不在 `@system-service` 白名单 → SIGSYS / EPERM
- 选择性：保留 `NoNewPrivileges` / `ProtectSystem` / `User=ict-trader` 三项；去 `SystemCallFilter` / `MemoryDenyWriteExecute` 等

LEAD 倾向全开因为 systemd >= 247 (Debian 11+ / Ubuntu 22.04+ / RHEL 9+) 兼容性 ok；CPython + asyncio + sqlalchemy + httpx + pgvector 全栈在 `@system-service` 白名单内（实测过的 daemon 项目，如 PostgreSQL / Mosquitto / WireGuard 都用此白名单）。

Patrick 决议：维持全开 vs 选择性？如选择性 → spec §2.2 / §2.5 hardening 表 spec revision。

### 6.5 SD2 evidence pack 规模

LEAD 锁 evidence pack（spec §9.2 DoD）：5 scenario report + journalctl 24h dump + Grafana / Prometheus 截图 + summary doc。Trade-off：

- 完整 evidence pack：日志 ~250MB tarball + 5 scenario report + 截图 + doc；存储 50MB-1GB；上线后保留 6 个月用作 audit
- 精简 evidence：仅 5 scenario report + summary doc；快但缺 raw evidence

LEAD 倾向完整 evidence pack 因为 paper-live 真上线 = audit boundary（如 prop firm 申请 / SOC 2 audit / Patrick 自己复盘）；evidence 是 6 个月内可 trace 的资产。

Patrick 决议：维持完整 vs 精简？

### 6.6 24h dry-run host 选择

SD2 dry-run 必须在 staging host 跑 24h（不能跑在 dev laptop / Conductor workspace）。LEAD 不锁 host（属 ops 决定）；建议：

- 选项 A：Patrick 自有 VPS / 自有 Linux box（已有 PG + venv）
- 选项 B：临时 GCP / AWS / DO instance（24h 成本 ~$5）
- 选项 C：Conductor multica workspace 长跑（如 multica platform 支持，需要 multica session 不被 timeout 中断）

Patrick 决议：选 A / B / C？

---

## 7. 提交清单（spec PR 含）

```text
docs/m2/systemd_and_paper_live_acceptance_contract.md             (新增, 2113 LOC)
docs/session_breaks/2026-05-06-m2-inn-l6-systemd-e2e-acceptance-spec-handoff.md   (本文)
```

不动：

- 任何 src/ 代码（systemd unit + install script 由 SD1 EXEC 落，不属本 LEAD spec 写域）
- 任何其他 spec（cli / notification / scheduler / storage / contracts.md / risk / confluence / pda / bias / harness）—— cross-spec patch 留给 SD1 / SD2 EXEC PR 或 Main Session Claude 单独小 PR
- 任何 SOP yaml
- 任何 fixture（SD2 EXEC 实施 production fixture / dry-run evidence）
- 任何 config（spec 仅引用 `config/system.yaml` / `config/risk_params.yaml` / `config/notification.yaml` / `config/schedule.yaml` / `config/broker.yaml` 不改）
- 真实 `.env` / `/etc/ict-trader/env`（secret 不进 git）

---

## 8. L6 batch 收尾 / 下一阶段

本 spec 是 **M2 LEAD batch 最后一个 spec**：

- L1 notification (PR #82) + L2 confluence (#85) + L3 risk (#87) + L4 bias (#91) + L5 harness (#94) + L6 systemd / e2e（本 spec）= 6 LEAD spec 全 ready。
- 加上 storage A1/A2/A3 (#78/#81/#88) + cli (#80) + scheduler S1 (#90) + cli1 (#92) = 业务 EXEC 已部分 ready。

下一阶段（Main Session Claude dispatch + 各 agent 并行实施）：

```text
LEAD batch 收尾 (本 spec merge)
  ↓
EXEC dispatch:
  ├─→ A4 (storage QA)
  ├─→ S2 / S3 (scheduler)
  ├─→ N1 / N2 (notification)
  ├─→ R1 / R2 / R3 (risk)
  ├─→ B1 / B2 / B3 / B4 / B5 (bias)
  ├─→ C1 / C2 (confluence)
  ├─→ H1 / H2 (bias backtest harness)
  └─→ SD1 (systemd unit + install script)  ← 本 spec 启动
  ↓
全 EXEC merge
  ↓
SD2 (5 scenario acceptance + 24h dry-run + evidence pack)  ← 本 spec 终段
  ↓
Main Session Claude review evidence
  ↓
Patrick approve
  ↓
M2 v0 paper-live cut release
  ↓
进 M2 v0.1 issue queue (Type=notify upgrade / WatchdogSec / multi-instrument / live LLM cost gate / etc.)
```

LEAD 角色在 v0 batch 暂时收尾；v0.1 batch（startup gate enable / `Type=notify` 升级 / multi-instrument acceptance / live LLM cost gate / projectx broker spec）由 Main Session Claude / Patrick 评估优先级后 LEAD 再起。

---

## 9. Activity Attribution

- Activity Actor: `ict-architecture-lead`
- Approved By: User (P0 + 叙事 P1 排序 2026-05-06 16:55 CST)
- Dispatched by: Main Session Claude
- Project: M2 / Stream A (systemd + e2e) — L6 LEAD batch 终段
