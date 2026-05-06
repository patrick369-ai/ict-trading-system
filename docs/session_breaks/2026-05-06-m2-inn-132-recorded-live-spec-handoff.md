# M2 INN-132 Recorded-Live Data Adapter Spec Handoff

- Activity Actor: `ict-architecture-lead`
- Approved By: User (Patrick 2026-05-06 instruction "先按照 recorded-live 实现，后续我再补上实盘下单接口信息")
- Dispatched by: Main Session Claude
- Issue: `INN-132 [M2][LEAD][Stream-A] Recorded-Live data adapter spec — paper trading data source`
- Branch: `m2-inn-132-recorded-live-spec`
- Baseline: `dd3c6a9 Add numerical/ helpers + candles_to_arrays for M2 PDA vectorization (INN-128 / B1a) (#73)`
- Current task time: `2026-05-06T09:06:30+08:00` / 2026-05-06 09:06:30 CST
- Scope: spec-only（recorded-live 跨 context contract + INN-EXEC 4 sub-issue draft）；不触 src 业务代码、不改 `docs/m1/contracts.md`、不改 `docs/m2/storage_layer_contract.md`、不接 live broker / live data feed、不创建执行 issue。

Revision history:

- v0 (2026-05-06 09:06 CST)：初版 spec。落地 §2.7 future recorded-live 边界 = capture file 格式（Parquet primary + JSONL fallback）+ import_tool（复用 `market_data_candles` hypertable，不改 schema）+ `RecordedLiveCandleSource` adapter（产 `ClosedBarSourceStep`，接现有 `async_m1_closed_bar_inputs_from_source_steps`）+ 3 种 pacing（real_time / accelerated / as_fast_as_possible）+ §2.7 fail-closed cases 落地 + audit_log JSONB 记 capture-run summary（不新建表）+ v0 sample 复用 4 sanitized NQ slice + future Tradovate live 同 Protocol 对齐。INN-EXEC 切分 4 sub-issue（RL1 capture format / RL2 import_tool / RL3 replay adapter + pacing + 集成 / RL4 QA acceptance + chaos + runbook）。

---

## 1. Self-question Answers (Patrick 2026-05-05 reinforcement)

### Q1.1 这是 production-grade 选择么？

**是**。Vendor capture replay 是金融业回测 + 准生产标准；从 day one 锁 production 形态：

- **Parquet primary**：金融业时序持久化标准；schema 强类型 / decimal128 精度无漂移 / 列式压缩 / pyarrow 生态成熟；与 `docs/m2/storage_layer_contract.md` §2.1 `NUMERIC(20, 8)` 对齐。
- **TimescaleDB hypertable 复用**：不引入第二条 OHLCV 持久化路径；与 storage spec §2.1 chunk pruning + compression policy + retention policy 共享一套 production 设施。
- **§2.7 fail-closed 全覆盖**：closedness / 时区 / 严格单调 / dedup / out-of-order / revised closed bar / OHLC sanity / 显式 session calendar gap —— import 与 replay 双层强制；与 contract 不变量逐条对齐，不弱化。
- **Idempotent import**：`INSERT ON CONFLICT (symbol, timeframe, ts_utc, source_id) DO NOTHING` + revised-bar pre-check（OHLCV 不一致即 raise）—— 与金融审计 "不允许覆盖历史 closed bar" 一致。
- **Same-Protocol live alignment**：spec §9 锁定 future `LiveCandleSource` 必须实现同 `ClosedBarSource` Protocol；live 接入不重写 runner / 不重写 paper-sim / 不重写 contract；recorded-live 仍是长期 backtest / regression 基础设施。
- **Observability 端到端**：5 个 prometheus metric（bars_replayed_total / replay_lag / replay_state / import_rows_total / import_run_duration）+ audit_log JSONB capture-run summary + Feishu push hook stub —— production hardening 必须项。

production-grade 的关键不是"选了 Parquet"，而是 contract 锁定不变量（§1.3 8 条）+ §2.7 双层强制 + 只读 capture 文件不联网；这些是真正避免 "production 才发现 schema 不对" 的护栏。

### Q1.2 加速产品落地么？

**是**。spec 通过四处设计加速落地：

1. **零改 runner 主路径**：`M1BarDrivenRunner.run_pseudo_live_async()` 已在 `replay/runner.py:269` ready；`async_m1_closed_bar_inputs_from_source_steps()` 已在 `replay/closed_bar_adapter.py:73` ready。`RecordedLiveCandleSource.iter_closed_bar_steps()` 产 `ClosedBarSourceStep` 直接 plug-in，不改 runner / 不改 closed_bar_adapter / 不改 paper-sim。Stream A 不阻塞。
2. **复用 storage 层**：复用已锁的 `market_data_candles` hypertable + `MarketDataCandlesRepo` + `AuditLogRepo`；不申请 schema extension / 不建 companion table；INN-EXEC RL2 / RL3 都是 "调 repo + 写业务"。
3. **Sample 即用**：v0 不联网、不下载、不调 vendor API；`scripts/import_sample_captures.sh` 把现有 4 个 sanitized NQ slice 一键入库，PG 当场覆盖 Unicorn / OTE / bearish_mss / 通用 4 个场景；replay-side 串到 runner 即可跑通"NQ Unicorn / OTE setup 完整链路"，**不依赖 live broker / live feed**。
4. **测试矩阵双层**：unit 用 fake `PacingClock` + mock `MarketDataCandlesRepo`（毫秒级跑 3 种 pacing equivalence + fail-closed case + 控制信号）；integration 用 `pytest-postgresql` + `@pytest.mark.requires_timescaledb`（PG 特有行为：JSONB / hypertable / TIMESTAMPTZ / `INSERT ON CONFLICT`）。开发-验证循环不放大。

不加速的反例（**避坑**）：

- 如果 spec 要求 capture metadata 全部进 PG（sequence_number / received_at_utc / vendor_raw_ref），需走 storage spec CCR + schema extension + 数据迁移；spec §1.3.3 显式锁"capture metadata 留 capture 文件层"，不引发 storage 层级联变更。
- 如果 spec 要求 v0 接 Tradovate live capture-instance，需引 vendor SDK + WS reconnect 协议 + sandbox account；与 issue 显式 out-of-scope 冲突，spec §1.2 / §9 拒绝。
- 如果 spec 要求 cross-process replay pub-sub（Redis），需先有 INN-Redis 扩展 + 序列化 contract；spec §1.2 锁"v0 单进程 async iterator 已够用"。

### Q1.3 终态 vs 偷懒？

**终态**。

- **Recorded-live 是长期基础设施**：即使 future Tradovate live 已接入，spec §9.3 显式锁 recorded-live 仍是 backtest / regression / training data 的核心：每次 setup / risk / order / execution / position / review 改动都跑 recorded-live 全 capture 回归；LLM bias model 训练数据来自 recorded-live 历史；live + capture 双写让 backtest 数据连续。
- **Same-Protocol 设计**：`ClosedBarSource` Protocol（§9.2）让 `LocalHistoricalBarStream` / `RecordedLiveCandleSource` / future `LiveCandleSource` 三个实现并存；CLI flag `--data-source` 切换；runner 透明。这是 5 年 / 10 年都不需要重写的接口形态。
- **§2.7 fail-closed 全覆盖**：本 spec import + replay 双层强制 §2.7 全部不变量（closedness / 时区 / 严格单调 / dedup / out-of-order / revised closed bar / OHLC sanity / gap）。production paper trading 真接 live 时只需新加 `LiveCandleSource` 实现同 Protocol，fail-closed 路径已锁。
- **Idempotent + Auditable import**：金融审计要求"不允许覆盖历史 closed bar"；本 spec import_tool revised-bar 检测 + audit_log 写 capture-run summary + 退出码 2 = production-grade audit 设计。

偷懒的反例（**spec 拒绝**）：

- "先 CSV 直接喂 runner 不入 PG"——已经有 `LocalHistoricalCandleSource` 做 acceptance fixture；recorded-live 必须走 PG，否则与 future live 接入路径不对齐（live 必然落 PG），又是返工。
- "用 float 不用 Decimal"——金融系统精度损失零容忍；spec §2.2 Parquet decimal128(20, 8) / Pydantic `Decimal` 全链路。
- "schema 缺字段就给默认值"——`extra="forbid"` + fail-closed；§2.4 锁定。
- "DB error 静默重试"——§2.7 / §1.3 锁 fail-closed；DB error bubble up + audit + 调用方处理。
- "Capture file 路径与 LocalHistoricalCandleSource 复用同 root"——`<root>/<symbol>/<timeframe>/...` 与 `data_pipeline/storage/parquet.py` legacy ParquetStore 路径冲突；spec §2.1 显式分 root：legacy ParquetStore 是月度 OHLCV cache（Float64），recorded-live capture 是日度 vendor capture（Decimal + sequence_number + capture metadata），语义不同必须分隔。

### Q1.4 spec 是否过度设计？哪些 v0 不做？

**v0 严格按 issue 列表落地，6 项 defer**。

v0 必做（spec §10 INN-EXEC 4 sub-issue）：

| 项 | 理由 |
| --- | --- |
| Parquet + JSONL writer/reader（schema = §2 必填 + 可选 capture metadata） | 文件格式层；run-time 必备 |
| import_tool CLI（dry-run + idempotent + revised-bar fail-closed + audit） | PG 入库唯一路径 |
| `RecordedLiveCandleSource` + 3 pacing + control + `PacingClock` | replay 主入口 |
| `ClosedBarSource` Protocol（同时挂 `LocalHistoricalBarStream`） | 与未来 `LiveCandleSource` 对齐 |
| 5 个 prometheus metric stub + audit_log capture-run summary | observability 端到端 |
| sample import script + acceptance + chaos + runbook | demo + regression 基础 |

v0 defer（spec §1.2 / §11 共 12 项）：

| 项 | defer 理由 |
| --- | --- |
| Live data feed 接入（Tradovate / Databento / IB / TV） | issue 显式 out-of-scope；future capture-instance issue + CCR |
| Vendor SDK 集成 | 与 live 接入同批 |
| Capture acquisition 工具链（live → capture file 持续录制） | 与 live 接入同批 |
| Multi-day raw NQ / MNQ sample 采集与版本化 | 用户离线提供 + future acquisition 工具链；v0 复用 4 sanitized slice 已够 demo |
| Schema extension to `market_data_candles` 持久化 capture metadata | v0 留文件层；硬需求出现时走 CCR |
| `recorded_live_capture_runs` 独立 table | v0 用 audit_log JSONB；按 capture_run_id 范围批量管理硬需求出现时再升 |
| Cross-process replay 协调（Redis pub-sub） | v0 单进程 async iterator 已够；INN-Redis 扩展 |
| Session calendar override（解释 ts gap） | v0 不允许 gap；future session calendar issue |
| Capture file 加密 at rest / 传输 TLS | 单机 dev 不必装；cloud 部署时 single issue |
| Capture file S3 / 跨机房同步 | 与备份策略一并规划，future |
| Replay 与 backtest harness（Stream B `pda_vectorization_contract.md`）整合 | backtest harness 决定是否包装；v0 锁 async iter，不预埋 batch list-back 接口 |
| 多 source 合流 / source 切换 / 多 capture_run_id 拼接 | v0 一次 replay 一个 (source_id, capture_run_id?, 范围)；future issue |

**判定方式**：每个 v0 项必须能回答"如果不做，paper trading 主链路是否跑不通"。如果跑得通，defer。

---

## 2. Step 1 现状调研（引行号）

### 2.1 §2.7 Closed Candle Stream 现状哪些字段已 lock 给 future recorded-live？哪些是 v0 必须填的？

引基线：`docs/m1/contracts.md` §2.7（line 106-220）。

§2.7 已 lock 的 future recorded-live 边界字段（spec §1.3 / §2.2 必填）：

| 字段 / 不变量 | §2.7 引文 | spec v0 实现 |
| --- | --- | --- |
| `is_closed=True` 才 contract-visible | §2.7 Closedness 段 | capture 文件 schema `is_closed` validator 强制 True；open bar 不进文件 |
| 时区 UTC-aware open time | §2.7 Timestamp and identity 段 | `RecordedLiveCaptureRow.ts_utc` validator；`received_at_utc` 同规则 |
| 单一 stable `source_id` per stream | §2.7 "stream is scoped by one stable source_id" | spec §2.1 路径 `<source_id>` 段 + 文件内 `source_id` 列必须一致；CLI 参数 + 路径 + 文件三处一致校验 |
| 严格单调递增 `sequence_number`，起始 0 per `(source_id, symbol, timeframe)` | §2.7 Sequence and watermark 段 | spec §2.2 必填 `sequence_number`；import_tool 跨 row 校验单调 |
| `expected_next_ts = previous.ts_utc + timeframe.seconds()` | §2.7 同段 | import_tool §3.2.3 + replay §4.4 双层 ts gap fail-closed |
| `data_watermark` per-bar 推进 = current candle ts | §2.7 同段 | replay `ClosedBarSourceStep.data_watermark = candle.ts_utc`；与 `LocalHistoricalReplayBar` 一致 |
| `data_watermark <= as_of` | §2.7 同段 | `closed_bar_as_of` 计算等价；spec §4.3 复用 |
| Dedup before contract-visible stream | §2.7 Duplicate and reconnect 段 | import 用 PG PK `(symbol, timeframe, ts_utc, source_id)` + revised-bar pre-check；replay 因从 PG 读已天然无 dup |
| Conflicting duplicate / revised closed bar fail-closed | §2.7 同段 | import_tool 退出码 2 + audit "revised_closed_bar_conflict" |
| Out-of-order fail-closed | §2.7 同段 | import + replay 双层 strictly increasing 校验 |
| Gap require explicit session calendar | §2.7 Gap and session calendar 段 | v0 不引 calendar override；ts gap 直接 raise；future calendar issue 接 |
| 不能 silent backfill / future leakage | §2.7 同段 | replay `data_watermark = candle.ts_utc`（不会推进到未来） |
| `M1ClosedBarInput.data_watermark = candle.ts_utc` / `as_of >= ts + tf.seconds()` | §2.7 Pseudo-live runner input 段 | 复用 `async_m1_closed_bar_inputs_from_source_steps` 的现有映射 |

v0 必填字段：§2.2 11 列（symbol / timeframe / ts_utc / open / high / low / close / volume? / is_closed / sequence_number / source_id）；可选 4 列（received_at_utc / capture_run_id / vendor_raw_ref / dataset_id）。

### 2.2 `local_historical_bar_stream` 与 future recorded-live 怎么共存？

引基线：`src/ict_trader/data_pipeline/source/local_historical.py`（738 行）+ `src/ict_trader/data_pipeline/source/closed_bar.py`（390 行）。

**共存方式 = 同 Protocol，不同实现，不同存储**：

| 维度 | `LocalHistoricalBarStream`（保持不变） | `RecordedLiveCandleSource`（新增） |
| --- | --- | --- |
| 数据来源 | repo `tests/fixtures/replay_data/*.csv` + JSON manifest（21-32 行小 slice） | PG `market_data_candles` hypertable（任意大段 capture） |
| schema | `_HistoricalCandleRow` 短 schema（symbol / timeframe / ts_utc / OHLCV / is_closed） | `RecordedLiveCaptureRow` 长 schema（含 sequence_number / source_id / capture_run_id 等 §2.7 字段） |
| 时序 | iter 一次性遍历，无 pacing | real_time / accelerated / as_fast_as_possible 三种 pacing |
| Vendor metadata | 全 strip（`source=f"local_historical:{source_id}:{dataset_id}"`） | 保留（capture 文件 + audit_log） |
| Reconnect / dedup | 由 short slice 文件天然单调 + dedup 验证；§2.7 not-applicable | import_tool 用 PG PK + revised-bar pre-check；replay 因 PG 已 dedup |
| 用途 | acceptance test fixture / contract 边界 demo | paper trading 真实跑（替代 live data feed）+ 长 backtest |
| 输出 envelope | `LocalHistoricalReplayBar`（`ClosedBarSourceStep` 子类） | `ClosedBarSourceStep`（直接） |
| Protocol | `iter_bars()` (sync) + RL3 顺手加 `iter_closed_bar_steps()` 1-行 wrapper 实现 `ClosedBarSource` Protocol | `iter_closed_bar_steps()` (async) — 直接实现 Protocol |
| Runner 接入 | `m1_closed_bar_inputs_from_source_stream` (sync) | `async_m1_closed_bar_inputs_from_source_steps` (async) |

**结论**：spec **不在 local_historical 上加 mode flag**。两者并存的理由：

1. local_historical 是 acceptance fixture / git-friendly 调试形态；schema 简单 + sync iter 就够。
2. recorded-live 是 production paper trading 路径；必然走 async + PG + pacing + control + observability。
3. 强行合并 = local_historical 引 PG dep / async / pacing —— 破坏 acceptance fixture 的 fast / sync / portable 属性。
4. 两者通过 `ClosedBarSource` Protocol（spec §9.2）对齐；调用方按 `--data-source` 切。

**RL3 在 `LocalHistoricalBarStream` 上仅追加 1-行 `iter_closed_bar_steps()` wrapper**（async 包 `iter_bars()`），实现 Protocol，行为 / 字段 / iter 顺序不变；现有 fixture 不受影响。

### 2.3 TimescaleDB `market_data_candles` schema 是否够装 capture metadata？

引基线：`docs/m2/storage_layer_contract.md` §2.1（line 67-118）。

**够装 OHLCV + source_id；不够装 sequence_number / received_at_utc / vendor_raw_ref / capture_run_id**。

storage spec §2.1 现锁定列：

```text
symbol, timeframe, ts_utc, open, high, low, close, volume, source_id, dataset_id, inserted_at
```

PK = `(symbol, timeframe, ts_utc, source_id)`。

spec v0 决策（§1.3.3 锁）：

- **OHLCV + symbol/timeframe/ts_utc/source_id 走 PG**（runtime feed 用）。
- **capture metadata（sequence_number / received_at_utc / vendor_raw_ref / capture_run_id）留 capture 文件层（Parquet/JSONL）**（vendor capture 审计用）。
- capture-run 级别 summary（run_id / file_path / row counts / first/last ts）→ `audit_log` JSONB（storage spec §2.2）；以 `subject_kind="recorded_live_capture_run"` + `correlation_id=capture_run_id` 索引。

**为什么不申请 schema extension**：

- 走 CCR + storage_layer_contract.md 修订 = 多一轮 review / 多一轮 migration；与 issue 显式"不改 contracts.md / storage spec"边界冲突。
- runtime consumer（runner / detector / setup）只需要 OHLCV + ts；capture metadata 是审计用途，文件是天然审计载体。
- 从 PG 反查文件：`audit_log.context.file_path` + `audit_log.correlation_id = capture_run_id` 已能溯源。
- 真有"按 sequence_number 范围批量重放"硬需求时（§11 item 5），future CCR 升 schema 不晚。

**spec extension table 也不引**（§1.2 item 7）：v0 audit_log JSONB 已能溯源；专用表等"按 capture_run_id 范围批量删除 / 替换 / 重放"硬需求出现时再走 CCR。

### 2.4 `M1BarDrivenRunner.run_pseudo_live()` 当前接入参数怎么改才支持 "real-time pacing" replay？

引基线：`src/ict_trader/replay/runner.py` line 215-282 + `src/ict_trader/replay/closed_bar_adapter.py` line 73-79。

**runner 不需要改任何参数**。已有路径：

```python
# 现有 ready 方法
M1BarDrivenRunner.run_pseudo_live_async(
    steps: AsyncIterable[M1ClosedBarInput]
) -> M1BarDrivenRunResult                                        # runner.py:269

# 现有 ready adapter
async def async_m1_closed_bar_inputs_from_source_steps(
    steps: AsyncIterable[ClosedBarSourceStep],
) -> AsyncIterator[M1ClosedBarInput]                             # closed_bar_adapter.py:73
```

real-time pacing 在 `RecordedLiveCandleSource.iter_closed_bar_steps()` 内通过 `await pacing_clock.sleep(...)` 控制；runner 透明消费 `AsyncIterable[M1ClosedBarInput]`，每根 bar 来一次跑一次主路径，不感知 pacing。

调用链：

```text
RecordedLiveCandleSource(config=..., candles_repo=..., pacing=RealTimePacing())
    .iter_closed_bar_steps()                          # async iter，内部 sleep
  -> async_m1_closed_bar_inputs_from_source_steps(steps)
  -> M1BarDrivenRunner.run_pseudo_live_async(steps)
  -> M1BarDrivenRunResult
```

CLI 串接（INN-CLI scope）：

```text
ict-trader run --data-source recorded-live \
    --source-id local_historical_nq_06_26_1m_realdata \
    --symbol "NQ 06-26" \
    --timeframe 1m \
    --start 2026-03-20T13:30:00Z \
    --end 2026-03-20T13:50:00Z \
    --pacing as-fast-as-possible
```

INN-CLI 内部按 `--data-source` 分派到 `build_recorded_live_source(...)` 或 `LocalHistoricalCandleSource.load_bar_stream(...)`，转 `AsyncIterable[ClosedBarSourceStep]` 后喂同一 runner。

**Stream A 不阻塞**：本 spec INN-EXEC 4 sub-issue 完全不动 runner / closed_bar_adapter / paper_sim / 业务模块。

---

## 3. Step 2 Spec 摘要 (v0)

完整 spec：`docs/m2/recorded_live_data_contract.md`（13 个章节）。

13 个锁定项：

| § | 锁定内容 |
| --- | --- |
| §1 | 范围 / 不变量：v0 in-range 10 项（capture format + import + replay + pacing + fail-closed + storage 集成 + audit + sample + CLI hook + future live 对齐）；out-of-range 10 项（live feed / vendor SDK / acquisition 自动化 / multi-tenant / compression policy / schema extension / 独立 capture-runs table / Redis pub-sub / 多 source / 新 setup model）；9 条不变量（§2.7 是事实来源 / 不动 contract entity / 不动 storage schema / UTC + Decimal / dedup-out-of-order-revised 三件套 fail-closed / secret 不进 git / replay 只读 / pacing equivalence / runner 主路径不动） |
| §2 | Capture file format：路径 `<root>/<source_id>/<symbol>/<timeframe>/<YYYY-MM-DD>.{parquet,jsonl}`（与 legacy ParquetStore disjoint）；11 必填 + 4 可选字段（含 sequence_number / source_id / received_at_utc / capture_run_id / vendor_raw_ref / dataset_id）；`RecordedLiveCaptureRow` Pydantic v2 `extra="forbid"` schema；Parquet decimal128(20, 8) + JSONL Decimal as string；sample reference fixture |
| §3 | import_tool：CLI signature + 退出码 0/1/2 + 7 步流程（read → CLI/file 一致性 → §2.7 fail-closed → conflict pre-check → bulk insert ON CONFLICT DO NOTHING → audit_log 双轨 → summary report）；不变量（唯一写路径 / 不读 secret / 不联网 / dry-run 不写 PG / 走 storage repo） |
| §4 | RecordedLiveCandleSource：`RecordedLiveReplayConfig` frozen dataclass + 3 种 pacing union + `iter_closed_bar_steps()` async API + ClosedBarSourceStep 输出字段映射（与 LocalHistoricalReplayBar 同 envelope）+ fail-closed cases（DB error / 0-row / ts gap / cancel / retention drop）+ `ReplayControl`（pause/cancel/fast_forward）+ `PacingClock` Protocol（fake clock 注入） |
| §5 | M1BarDrivenRunner 集成：现有 `run_pseudo_live_async` + `async_m1_closed_bar_inputs_from_source_steps` 已 ready；spec 不动 runner；锁 stable factory `build_recorded_live_source()` 给 INN-CLI 串 `--data-source recorded-live` flag |
| §6 | Notification & observability：5 prometheus metric（recorded_live_bars_replayed_total / replay_lag_seconds / replay_state / import_rows_total / import_run_duration_seconds）；4 Feishu event（started/finished low + failed/import_failed high）stub 留给 INN-Notification；audit_log 写 capture-import + replay-run summary |
| §7 | Test 策略：unit（schema / parquet/jsonl io / dryrun import / config / pacing equivalence / fail-closed / control，fake clock + mock repo，毫秒级）；integration（pytest-postgresql + @pytest.mark.requires_timescaledb：import roundtrip / idempotent / revised-bar fail / replay PG → runner / replay vs local_historical equivalence）；chaos acceptance（DB drop / SIGINT / cancel / fast_forward）；pacing equivalence acceptance（3 模式 byte-identical）；新增 dep `pyarrow>=14.0` |
| §8 | Sample capture acquisition：v0 复用 4 sanitized NQ slice（21+22+22+32 行）；`scripts/import_sample_captures.sh` CSV → 临时 JSONL → import_tool 入库；不联网 / 不调 vendor API / 不下载 |
| §9 | 与未来 live broker 契约对齐：future `LiveCandleSource`（Tradovate / Databento）实现同 `ClosedBarSource` Protocol；CLI flag `--data-source recorded-live | tradovate-live` 切换；recorded-live 仍是 backtest / regression / training data 长期基础设施；live + capture 双写让 backtest 数据连续 |
| §10 | INN-EXEC 切分 4 sub-issue（RL1 capture format / RL2 import_tool / RL3 replay adapter + pacing + 集成 / RL4 QA acceptance + chaos + runbook）；写域 disjoint；依赖偏序 (RL1, A1+A2 storage) → RL2 → RL3 → RL4 |
| §11 | Defer 列表 12 项 |
| §12 | 与现有 spec 文档的引用矩阵 |
| §13 | Activity attribution |

涵盖 issue 验收 4 项：

- Self-question 4 问明确答案（本 handoff §1）
- spec 覆盖 §1-§10 全部段（spec doc 全文）
- INN-EXEC draft 4 sub-issue 写域 disjoint（spec §10 + 本 handoff §4）
- 切 in_review（本 handoff 完成 + spec PR 切 in_review）

---

## 4. Step 3 INN-EXEC 执行 issue Draft

**本 LEAD 不创建该 issue**。Main Session Claude 在 spec PR review / merge 后按 spec §10 的 4 个 sub-issue 创建并按依赖顺序 dispatch。

### 4.1 INN-EXEC-RL1 [FLOW] Capture 格式 + Pydantic schema + Parquet/JSONL writer/reader

```markdown
Title: [M2][FLOW] Recorded-Live RL1 — Capture format + schema + Parquet/JSONL IO
Owner: ict-trading-flow
Priority: high
Labels: M2, P0
Parent / depends on: INN-132 (本 spec issue) merge

## 目标

按 docs/m2/recorded_live_data_contract.md (v0) §2 落地 capture 文件格式 +
schema validator + Parquet writer/reader + JSONL writer/reader + sample
reference fixture。不写 import_tool（RL2 scope）/ 不写 replay adapter（RL3 scope）。

## 交付物

- src/ict_trader/data_pipeline/capture/__init__.py（新建）
- src/ict_trader/data_pipeline/capture/schema.py — RecordedLiveCaptureRow
- src/ict_trader/data_pipeline/capture/parquet_io.py
- src/ict_trader/data_pipeline/capture/jsonl_io.py
- pyproject.toml — 加 pyarrow>=14.0
- tests/unit/data_pipeline/capture/test_schema.py
- tests/unit/data_pipeline/capture/test_parquet_io.py
- tests/unit/data_pipeline/capture/test_jsonl_io.py
- tests/fixtures/recorded_live/sample_nq_06_26_1m.jsonl

## 不负责范围

- ❌ import_tool（RL2 scope）
- ❌ replay adapter / pacing / control / metrics（RL3 scope）
- ❌ acceptance / chaos / runbook（RL4 scope）
- ❌ 改 storage 层 / market_data_candles schema
- ❌ 改 docs/m1/contracts.md / docs/m2/storage_layer_contract.md
- ❌ 接 live feed / vendor SDK
- ❌ 改业务模块 / runner / paper_sim
- ❌ 写真实 .env

## 验收标准

- pytest tests/unit/data_pipeline/capture/ 全 pass
- Parquet round-trip 1000 行 < 200ms
- JSONL round-trip 单行 / 空文件 / schema mismatch 三档行为符合 spec §2.4 / §2.6
- RecordedLiveCaptureRow §2.7 fail-closed case 全覆盖（is_closed must True / UTC ts /
  OHLC sanity / non-monotonic sequence_number / extra="forbid"）
- 不引入 contract 变更 / 不改 storage schema
```

### 4.2 INN-EXEC-RL2 [FLOW] import_tool CLI + bulk insert into TimescaleDB

```markdown
Title: [M2][FLOW] Recorded-Live RL2 — import_tool CLI + bulk insert into TimescaleDB
Owner: ict-trading-flow
Priority: high
Labels: M2, P0
Parent / depends on: INN-132 spec merge + INN-EXEC-RL1 + INN-EXEC-A1 + INN-EXEC-A2 merge

## 目标

按 docs/m2/recorded_live_data_contract.md (v0) §3 落地 capture file →
TimescaleDB market_data_candles 入库工具 + sample import script + integration
test。不动 capture 文件格式（RL1 scope）/ 不写 replay adapter（RL3 scope）。

## 交付物

- src/ict_trader/data_pipeline/capture/import_tool.py — CLI entry + 主流程
- scripts/import_sample_captures.sh — wrap 现有 4 sanitized NQ slice 入库
- tests/integration/data_pipeline/capture/test_import_roundtrip.py
- tests/integration/data_pipeline/capture/test_import_idempotent.py
- tests/integration/data_pipeline/capture/test_import_revised_bar_fail.py
- tests/unit/data_pipeline/capture/test_import_tool_dryrun.py

## 不负责范围

- ❌ capture 文件格式 / schema / IO（RL1 scope）
- ❌ replay adapter / pacing / control（RL3 scope）
- ❌ acceptance / chaos / runbook（RL4 scope）
- ❌ 改 storage 层 ORM / repo（仅 caller）
- ❌ 改 docs/m1/contracts.md / docs/m2/storage_layer_contract.md
- ❌ 接 live feed / vendor SDK / network capture acquisition
- ❌ 改业务模块 / runner / paper_sim
- ❌ 写真实 .env

## 验收标准

- python -m ict_trader.data_pipeline.capture.import_tool 在 docker PG 上对 sample.jsonl 成功 import
- 校验 market_data_candles 行数 / OHLCV / audit_log capture-run summary 三件套
- 同一文件二次 import → 全 skipped_idempotent；行数不变
- 改 OHLCV 重 import → 退出码 = 2 + audit 命中 revised_closed_bar_conflict
- --dry-run 不写 PG（query market_data_candles 行数 = 0）
- bash scripts/import_sample_captures.sh 一键把 4 sanitized NQ slice 全入库
- 不引入 contract 变更 / 不改 storage schema
```

### 4.3 INN-EXEC-RL3 [FLOW] RecordedLiveCandleSource + pacing + 集成

```markdown
Title: [M2][FLOW] Recorded-Live RL3 — Replay adapter + pacing + ClosedBarSource Protocol + M1BarDrivenRunner 集成
Owner: ict-trading-flow
Priority: high
Labels: M2, P0
Parent / depends on: INN-EXEC-RL1 + RL2 merge + INN-EXEC-A2 merge

## 目标

按 docs/m2/recorded_live_data_contract.md (v0) §4 / §5 / §6 / §9 落地 PG
→ runner replay adapter + 3 种 pacing + control 信号 + 5 个 prometheus
metric stub + ClosedBarSource Protocol + LocalHistoricalBarStream 1-行 wrapper。
不动 runner / closed_bar_adapter / paper_sim 主路径。

## 交付物

- src/ict_trader/data_pipeline/source/recorded_live/__init__.py — build_recorded_live_source factory
- src/ict_trader/data_pipeline/source/recorded_live/source.py — RecordedLiveCandleSource + RecordedLiveReplayConfig
- src/ict_trader/data_pipeline/source/recorded_live/pacing.py — 3 pacing dataclass + PacingClock Protocol + RealPacingClock
- src/ict_trader/data_pipeline/source/recorded_live/control.py — ReplayControl
- src/ict_trader/data_pipeline/source/recorded_live/metrics.py — 5 prometheus metric stub
- src/ict_trader/data_pipeline/source/closed_bar_source.py — ClosedBarSource Protocol
- src/ict_trader/data_pipeline/source/__init__.py — 导出新增 symbols
- src/ict_trader/data_pipeline/source/local_historical.py — append iter_closed_bar_steps() 1-行 wrapper（不破坏现有行为）
- tests/unit/data_pipeline/source/recorded_live/test_config.py
- tests/unit/data_pipeline/source/recorded_live/test_source_pacing.py
- tests/unit/data_pipeline/source/recorded_live/test_source_failclosed.py
- tests/unit/data_pipeline/source/recorded_live/test_control.py

## 不负责范围

- ❌ capture 文件格式 / schema / IO（RL1 scope）
- ❌ import_tool（RL2 scope）
- ❌ acceptance / chaos / runbook（RL4 scope）
- ❌ 改 src/ict_trader/replay/runner.py / closed_bar_adapter.py
- ❌ 改 src/ict_trader/execution_engine/paper_sim.py
- ❌ 改 docs/m1/contracts.md / docs/m2/storage_layer_contract.md
- ❌ 接 live feed / vendor SDK
- ❌ 改业务模块（detector / setup / risk / order / position / review / bias / planning）
- ❌ 串 INN-CLI（A8 scope）/ 串 Feishu queue（A10 scope）
- ❌ 写真实 .env

## 验收标准

- pytest tests/unit/data_pipeline/source/recorded_live/ 全 pass
- 3 种 pacing 在 fake PacingClock 下 yield 序列 byte-identical（spec §1.3.8）；wall clock 差异符合 accel_factor
- isinstance(LocalHistoricalBarStream(...), ClosedBarSource) == True
- isinstance(RecordedLiveCandleSource(...), ClosedBarSource) == True
- DB error / 0-row range / ts gap / cancel / fast_forward 全部 fail-closed
- 不引入 contract 变更
- LocalHistoricalBarStream 现有 iter_bars() 行为字段顺序不变（regression test 通过）
```

### 4.4 INN-EXEC-RL4 [QA] Integration acceptance + chaos + sample import + replay equivalence + runbook

```markdown
Title: [M2][QA] Recorded-Live RL4 — Integration acceptance + chaos + replay equivalence + runbook
Owner: ict-qa-replay
Priority: high
Labels: M2, P0
Parent / depends on: INN-EXEC-RL1 + RL2 + RL3 merge

## 目标

按 docs/m2/recorded_live_data_contract.md (v0) §7 / §8 落地端到端 acceptance +
chaos + pacing equivalence + sample capture import 流水 + 故障排查 runbook。
read-only QA，不动 src 代码。

## 交付物

- tests/integration/data_pipeline/source/recorded_live/test_replay_pg_to_runner.py — PG → runner 端到端
- tests/integration/data_pipeline/source/recorded_live/test_replay_pg_to_local_historical_equivalence.py — 同 slice 两源等价
- tests/acceptance/test_recorded_live_chaos.py — DB drop / SIGINT / cancel / fast_forward 4 case
- tests/acceptance/test_recorded_live_pacing_equivalence.py — 3 模式 byte-identical
- docs/m2/runbook_recorded_live.md — capture 准备 + 入库 + replay + 故障排查

## 不负责范围

- ❌ src 代码（RL1/2/3 scope）
- ❌ 改业务模块 / runner / paper_sim
- ❌ 改 docs/m1/contracts.md / docs/m2/storage_layer_contract.md / docs/m2/recorded_live_data_contract.md
- ❌ 串 INN-CLI / Feishu queue
- ❌ 接 live feed / 自动 capture acquisition
- ❌ 写真实 .env

## 验收标准

- pytest tests/integration/data_pipeline/source/recorded_live/ 在 docker timescale/timescaledb-ha:pg16 上全 pass
- pytest tests/acceptance/test_recorded_live_chaos.py 全 pass，audit_log 命中所有 fail-closed entry
- pytest tests/acceptance/test_recorded_live_pacing_equivalence.py 全 pass
- 端到端：起 docker PG → alembic upgrade → bash scripts/import_sample_captures.sh → RecordedLiveCandleSource(as_fast_as_possible) → run_pseudo_live_async → M1BarDrivenRunResult 与 LocalHistoricalBarStream 同 slice 走 run_pseudo_live 等价（除 source metadata）
- runbook 含：capture 文件准备 SOP / import_sample_captures.sh 步骤 / replay CLI demo（mock，待 INN-CLI 串接）/ DB 故障 / pacing fast-forward / 常见 fail-closed 错误码与定位
- 不引入 contract 变更 / 不改业务语义
```

### 4.5 依赖偏序总览

```
INN-EXEC-A1 (storage schema) ─┐
                                ├─→ INN-EXEC-RL2 (import_tool)
INN-EXEC-A2 (storage repos)  ─┤
                                │
INN-EXEC-RL1 (capture format)─┘
                                │
                                └─→ INN-EXEC-RL3 (replay adapter)
                                            │
                                            └─→ INN-EXEC-RL4 (QA acceptance + runbook)
```

RL1 与 storage A1/A2 写域 disjoint，可以并行；RL2 串依赖 RL1 + A1 + A2；RL3 依赖 RL1（schema） + RL2（让 RL3 测试 fixture 可用 import_tool 准备）+ A2（`MarketDataCandlesRepo.fetch_range`）；RL4 收口。

---

## 5. 不变量与 No-go

本 LEAD 不写 src 代码、不动 contract entity 字段或状态、不动 contracts.md / storage_layer_contract.md / production_tech_stack.md / pda_vectorization_contract.md / llm_provider_contract.md、不动真实 `.env`、不创建 INN-EXEC 执行 issue、不接 broker / live LLM / live data feed / 真订单。M1 现有 `LocalHistoricalCandleSource` / `M1BarDrivenRunner` / `paper_sim` / 第 16-21 批 closed-bar boundary 全部不变。recorded-live 是 cross-cutting data-source infrastructure；spec 锁定不读 detector 私有结构 / 不读 snapshot 私有 map / 不替业务做决策。capture metadata（sequence_number / received_at_utc / vendor_raw_ref）defer 到 audit_log JSONB 不够用时再走 CCR + storage spec 修订。`recorded_live_capture_runs` 独立 table defer。Live data feed / vendor SDK / capture acquisition 自动化 defer 到 capture-instance issue + CCR。

---

## 6. 后续节奏

1. spec PR `m2-inn-132-recorded-live-spec` 提交（含 `docs/m2/recorded_live_data_contract.md` + 本 handoff）。
2. INN-132 issue comment 写 Self-question 4 答案 + spec 概要 + PR 链接 + 切 in_review。
3. Main Session Claude review spec（重点 §1.3 不变量 / §2 capture format / §3 import_tool 流程与 fail-closed 退出码 / §4 RecordedLiveCandleSource API / §6 audit_log + prometheus 集成 / §9 future live alignment / §10 4 sub-issue 写域 disjoint / §11 defer 列表）。
4. spec PR merge 后由 Main Session Claude 按 §10 顺序创建：
   - `INN-EXEC-RL1` dispatch `ict-trading-flow`（与 INN-EXEC-A1 / A2 并行启动；写域 disjoint）
   - `INN-EXEC-A1` / `INN-EXEC-A2`（storage 链）继续推进
   - `INN-EXEC-RL2` 等 RL1 + A1 + A2 review/merge
   - `INN-EXEC-RL3` 等 RL2 + A2 review/merge
   - `INN-EXEC-RL4` 等 RL3 review/merge → `ict-qa-replay`
5. INN-EXEC-RL1 / RL2 / RL3 / RL4 串行 review/merge 后 P0 recorded-live data path 完成；recorded-live → runner → paper-sim → post-fill monitor 完整链路 ready for paper trading 启动。
6. 后续 Stream A：A6 INN-redis（cache / queue 扩展，与本 spec 解耦）/ A7 INN-scheduler / A8 INN-cli-api（串 `--data-source recorded-live` flag 接 `build_recorded_live_source`）/ A9 INN-observability（接 5 prometheus metric emit + Grafana dashboard）/ A10 INN-notification（串 4 Feishu event + DLQ）/ A11 INN-systemd。
7. 长期（capture-instance issue + CCR）：Tradovate / Databento live capture 接入 → `LiveCandleSource` 同 `ClosedBarSource` Protocol；live + capture 双写让 backtest 数据连续；recorded-live 仍是 backtest / regression / training data 长期基础设施。
