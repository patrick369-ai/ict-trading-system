# M2 Recorded-Live Data Adapter Contract

- Activity Actor: `ict-architecture-lead`
- Approved By: User (Patrick 2026-05-06 instruction "先按照 recorded-live 实现，后续我再补上实盘下单接口信息")
- Dispatched by: Main Session Claude
- Source: `docs/m1/contracts.md` §2.7 Closed Candle Stream（future recorded-live 边界已 lock）；`docs/m2/storage_layer_contract.md` §2.1 `market_data_candles` hypertable；`docs/m2/production_tech_stack.md` v3 §2.1 / §2.4
- Investigation baseline: `dd3c6a9 Add numerical/ helpers + candles_to_arrays for M2 PDA vectorization (INN-128 / B1a) (#73)`
- Current task time: 2026-05-06 09:06:30 CST / `2026-05-06T09:06:30+08:00`
- Status: Draft v0 for `INN-132`. spec-only；INN-EXEC 实施由 Main Session Claude 创建并指派 `ict-trading-flow` / `ict-qa-replay`。

Revision history:

- v0 (2026-05-06 09:06 CST)：初版 spec。锁定 capture 文件格式（Parquet primary + JSONL fallback）、import_tool 入库 TimescaleDB（复用 §2.1 `market_data_candles`，不改 schema）、`RecordedLiveCandleSource` adapter 实现 `ClosedBarSourceStep` 流（与 `LocalHistoricalBarStream` 同 envelope）、real_time / accelerated / as_fast_as_possible 三种 pacing、§2.7 fail-closed cases（dedup / out-of-order / gap / OHLC 异常 / symbol-timeframe mismatch）落到 import 与 replay 双层、`audit_log` 记 capture-run 摘要而非新建表、CLI integration hook 留给 INN-CLI 串接、prometheus / Feishu observability 留 hook、v0 sample 复用现有 4 个 sanitized NQ slice、未来 live broker 接入对齐为同 Protocol。INN-EXEC 切分为 4 sub-issue（RL1 capture 格式 + writer/reader / RL2 import_tool + bulk insert / RL3 replay adapter + pacing + runner 集成 / RL4 acceptance + chaos + sample import + replay equivalence）。

---

本文是 M2 Stream A 数据源 contract spec — 把 §2.7 已 lock 的 future recorded-live 边界落地为 production-grade "capture + replay" 数据基础设施，喂入现有 `M1BarDrivenRunner.run_pseudo_live_async()` + paper-sim execution，让 NQ Unicorn / OTE setup 在不依赖 broker / live feed 的情况下跑通完整链路。

本 spec 与已有组件的关系：

- **不改** `docs/m1/contracts.md`（§2.7 Closed Candle Stream interface 已 lock；本 spec 是落地它）
- **不改** `docs/m2/storage_layer_contract.md`（`market_data_candles` schema 已 lock；本 spec 复用，不要求 schema 扩展）
- **不改** `src/ict_trader/data_pipeline/source/local_historical.py`（短 sanitized slice CSV → 喂 closed bar，acceptance fixture 用途；与 recorded-live 共存，不替代）
- **不改** `src/ict_trader/replay/closed_bar_adapter.py` / `src/ict_trader/replay/runner.py`（`run_pseudo_live_async` + `async_m1_closed_bar_inputs_from_source_steps` 已 ready；本 spec 的 source 实现 `ClosedBarSourceStep` envelope 即可 plug-in，不改 runner 主路径）
- **不改** `src/ict_trader/execution_engine/paper_sim.py`（execution target，不动）
- **不接** Tradovate / Databento / IB / TV 任何 live data feed（明确：本 spec 只读已 capture 的历史数据；live 接入留给后续 CCR + issue）

---

## 1. 范围与不变量

### 1.1 In-range（v0）

1. **Capture 文件格式**：Parquet（primary，按 `(symbol, trading_date)` 文件分片）+ JSONL（fallback，每行一个 closed Candle JSON），含 §2.7 capture metadata extension。
2. **Capture import tool**：`python -m ict_trader.data_pipeline.capture.import_tool ...` CLI；读 capture 文件 → schema 验证 → §2.7 fail-closed checks → bulk insert TimescaleDB `market_data_candles` → 写 `audit_log` capture-run summary → emit summary report。
3. **Replay adapter**：`RecordedLiveCandleSource`，从 `market_data_candles` hypertable 按 `(symbol, timeframe, [start, end], source_id)` 读 closed Candle，产出 `ClosedBarSourceStep` 流；与 `LocalHistoricalBarStream` 同 envelope，可直接走 `async_m1_closed_bar_inputs_from_source_steps()` 喂 `M1BarDrivenRunner.run_pseudo_live_async()`。
4. **Pacing 模式**：`real_time` / `accelerated`（`accel_factor` × 实时）/ `as_fast_as_possible`（无 sleep，与 local_historical 行为等价）。控制信号（pause / fast-forward / cancel）走 asyncio Event。
5. **Fail-closed 落地**：§2.7 全部不变量 —— closedness / 时区 / 严格单调递增 ts / dedup / out-of-order / 跨 chunk 唯一性 / OHLC sanity / 显式 session calendar gap —— 在 import 与 replay 双层都强制；不允许 fixture / monkeypatch 绕过。
6. **Storage 集成**：复用 storage_layer_contract.md §2.1 `market_data_candles` hypertable 与 PK `(symbol, timeframe, ts_utc, source_id)` 的 `INSERT ... ON CONFLICT DO NOTHING` idempotent insert path（§3.5）。
7. **Audit / observability**：capture-import 与 replay-run 的关键事件（开始 / 完成 / 中途 fail / 跳过 / 拒绝 bar 数）写 `audit_log` table（JSONB context），并 emit prometheus counter / gauge；Feishu push hook 留 stub 待 INN-Notification 串接。
8. **Sample capture acquisition**：v0 复用 `tests/fixtures/replay_data/local_historical_nq_06_26_1m_realdata_*.csv`（4 个 sanitized NQ slice），通过 `scripts/import_sample_captures.sh` 一键 wrap import_tool 入库；无网络 / 无 vendor SDK / 无自动下载。
9. **CLI integration hook**：`RecordedLiveCandleSource` 暴露 stable factory + `--data-source recorded-live` flag 协议，留待 INN-CLI（A8 INN-cli-api spec）串到 `ict-trader run` entry。
10. **Future live broker 对齐**：spec §9 显式锁定未来 `LiveCandleSource`（Tradovate / Databento）必须实现同 `ClosedBarSourceStep` envelope；recorded-live 仍作 backtest / regression / training data 基础设施长期保留。

### 1.2 Out-of-range（v0 不做，需要后续 CCR / issue 推进）

1. **Live data feed 接入**：Tradovate Market Data WS / Databento / IB / TV 任意一家。本 spec 只读 capture 文件 → PG → replay；live 接入由独立 issue（A11 / 后续 CCR）治理。
2. **Vendor SDK 集成**：本 spec 不引入 vendor SDK 依赖；capture 文件由用户离线产出（手工 dump / 第三方工具 / 后续 capture 工具链）。
3. **Capture acquisition 自动化**：v0 不做"启动一个进程持续把 live feed 写成 capture 文件"。capture 录制工具链留给 future live 接入时的 capture-instance issue。
4. **Multi-tenant capture 管理**：单 trader / 单 source_id 路径；不引 tenant key / 多账号隔离。
5. **Compression / retention policy 改动**：沿用 storage spec §2.1 已锁的 `7 day compress` / `5 year retention`；不在本 spec 调整。
6. **Schema extension to `market_data_candles`**：本 spec 不申请增列。如果未来需要把 capture metadata（sequence_number / received_at_utc / vendor_raw_ref）持久化进 PG，需走 CCR + storage_layer_contract.md 修订。
7. **`recorded_live_capture_runs` 独立 table**：v0 通过 `audit_log` JSONB 记 capture-run summary，已能溯源；专用 table 等真有"按 capture_run_id 范围批量查询 / 删除 / 重放"的硬需求时再走 CCR。
8. **Redis pub-sub 跨进程 replay 事件总线**：production_tech_stack §2.2 已锁 Redis 用途（scheduler / notification / cache）；本 spec 不接入 Redis（async iterator 在单进程内已够用）。future cross-process replay 协调留给 INN-Redis 后续扩展。
9. **多 source 合流**：v0 一次 replay 只读一个 `(source_id, symbol, timeframe)`；多 source 比对 / 切换由 future issue 治理。
10. **新 setup model**：M2 仍只覆盖 Unicorn / OTE。

### 1.3 不变量

1. **§2.7 contract 是事实来源**：本 spec 落地不得弱化或放宽 §2.7 任何 fail-closed case；任何不一致以 §2.7 为准。
2. **不动 contract entity 字段**：`Candle` / `CandleSeries` / `ClosedBarSourceStep` / `M1ClosedBarInput` 现有字段语义不变；本 spec 只新增 source 实现，不改 envelope。
3. **不动 `market_data_candles` schema**：复用 storage spec §2.1 已锁列；capture 特有 metadata 留在 capture 文件（Parquet/JSONL）层，不上 PG。
4. **time field 一律 timezone-aware UTC**；price field 一律 `Decimal`；与 contract / storage spec 不变量保持一致。
5. **dedup / out-of-order / revised-bar 处理**：import 阶段 `INSERT ON CONFLICT (symbol, timeframe, ts_utc, source_id) DO NOTHING`（idempotent）；replay 阶段已由 hypertable PK 保证不重复；revised closed bar 不允许覆盖 —— 与 §2.7 "Conflicting duplicates, revised closed bars ... fail closed" 一致，import 检测到不同 OHLCV but same key 必须 raise + 写 audit。
6. **secret 永远不进 git / log / capture file**：vendor api key / token / account id 不得出现在 capture 文件 / `audit_log.context` / prometheus label / 异常 message。
7. **replay 不写 `market_data_candles`**：replay adapter 是只读路径；写库走 import_tool；这是单向数据流。
8. **pacing mode equivalence**：`accelerated`（任意 accel_factor）与 `as_fast_as_possible` 输出 bar 序列必须 byte-identical（仅 wall-clock 不同）；用 fixture acceptance 锁定。
9. **Pseudo-live runner 主路径不动**：本 spec source 通过现有 `async_m1_closed_bar_inputs_from_source_steps()` 喂 `run_pseudo_live_async()`，不修改 `M1BarDrivenRunner` 内部状态机或 `_process_pseudo_live_step` 私有逻辑。

---

## 2. Capture File Format

Capture 文件是 vendor live feed 的"已录制"持久化形态，是 import_tool 的唯一输入。Parquet 是 primary，JSONL 是 fallback（人类可读、git-friendly 调试）；两者 schema 一致，import_tool 自动按文件后缀分派。

### 2.1 文件命名与分片

`<root>/<source_id>/<symbol>/<timeframe>/<YYYY-MM-DD>.{parquet,jsonl}`

约束：

- `<root>` 可配，默认 `data/recorded_live_captures/`（与 `data_pipeline/storage/parquet.py` 已用的 `<root>/<symbol>/<timeframe>/<YYYY-MM>.parquet` 路径**互不冲突**：legacy ParquetStore 是月度分片 OHLCV cache，本 spec 是按日分片的 vendor capture；不同 root 不同语义）。
- `<source_id>`：稳定 vendor capture 标识，例如 `tradovate_marketdata_v1` / `databento_glbx_mdp3_v1`。命名稳定性 = §2.7 "stream is scoped by one stable `source_id`" 要求。
- `<YYYY-MM-DD>`：以 capture 日 UTC 开盘日为准（NY RTH 一日一文件方便审计），跨 trading_date 边界须分文件；spec 不引 vendor 的 trading_date 概念，统一以 UTC 日。
- 文件后缀：`.parquet`（primary）或 `.jsonl`（fallback）；不允许 `.csv` 防止与 acceptance fixture slice 混淆。

### 2.2 Schema（必填字段）

Parquet schema（Arrow types）/ JSONL schema（JSON types）一一对应：

| field | Arrow / JSON type | 说明 | 来源 |
| --- | --- | --- | --- |
| `symbol` | `string` | §2.7 `Candle.symbol`；e.g. `NQ 06-26` | required |
| `timeframe` | `string` | §2.7 `Candle.timeframe.value`；e.g. `1m` / `5m` | required |
| `ts_utc` | `timestamp[ns, UTC]` / RFC3339 string | §2.7 UTC-aware open time | required |
| `open` | `decimal128(20, 8)` / string | `Candle.open`；不得为 float（精度损失） | required |
| `high` | `decimal128(20, 8)` / string | `Candle.high` | required |
| `low` | `decimal128(20, 8)` / string | `Candle.low` | required |
| `close` | `decimal128(20, 8)` / string | `Candle.close` | required |
| `volume` | `decimal128(20, 8)` / string / null | `Candle.volume`；§2.7 允许 null | optional |
| `is_closed` | `bool` | §2.7 closedness；本 spec 强制 `True`，开盘 / 推进中 bar 不进 capture 文件 | required |
| `sequence_number` | `int64` | §2.7 strictly increasing per `(source_id, symbol, timeframe)`；起始 0 | required |
| `source_id` | `string` | §2.7 `source_id`；与文件路径 `<source_id>` 段一致 | required |

### 2.3 Schema（可选 capture metadata）

| field | type | 说明 |
| --- | --- | --- |
| `received_at_utc` | `timestamp[ns, UTC]` / RFC3339 | adapter-local 接收时刻；用于排查"capture 录制是否实时" |
| `capture_run_id` | `string` (UUID) | 单次 capture 录制运行 id；同一 vendor 多次断连重连时区分 |
| `vendor_raw_ref` | `string` | 指向 capture-instance 内部 sanitized 原始证据（不放原 payload） |
| `dataset_id` | `string` | §2.7 `dataset_id` 可选字段 |

约束：

- 可选字段不得替代必填字段；缺失时 importer 不补默认值，写 `audit_log` warning。
- `vendor_raw_ref` 不得包含 vendor api key / token / account id 全文（capture-instance 提取时已 sanitize，spec 假设外部已 redact，importer 二次校验关键词 deny-list；命中即拒收并 audit）。
- `capture_run_id` 是 capture-instance 级别的运行 id；与 PG `audit_log.correlation_id` 对齐，方便从 PG 反查文件。

### 2.4 JSON Schema validator（v0 必做）

`src/ict_trader/data_pipeline/capture/schema.py`：

```python
class RecordedLiveCaptureRow(BaseModel):
    """One closed-bar row from a recorded-live capture file."""
    model_config = ConfigDict(extra="forbid", frozen=True)

    symbol: str
    timeframe: Timeframe
    ts_utc: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal | None = None
    is_closed: bool
    sequence_number: int = Field(ge=0)
    source_id: str

    received_at_utc: datetime | None = None
    capture_run_id: str | None = None
    vendor_raw_ref: str | None = None
    dataset_id: str | None = None

    # 5 个 validator 锁住 §2.7 不变量：
    # - ts_utc / received_at_utc 必须 timezone-aware UTC
    # - is_closed must be True (open/forming bars 不进 capture)
    # - high >= max(open, low, close) / low <= min(open, high, close)
    # - volume >= 0 when present
    # - source_id / symbol non-empty
```

`extra="forbid"` 防 capture instance 多写未声明字段；schema mismatch fail-closed。

### 2.5 Parquet writer / reader

`src/ict_trader/data_pipeline/capture/parquet_io.py`：

```python
def write_capture_parquet(rows: Iterable[RecordedLiveCaptureRow], path: Path) -> int: ...
def read_capture_parquet(path: Path) -> Iterator[RecordedLiveCaptureRow]: ...
```

- 用 `pyarrow.parquet`（pyarrow 已是 polars 间接依赖；INN-EXEC RL1 显式加进 dep 集合）。
- 写入按 `ts_utc` 单调递增校验；非单调 raise（不重排）。
- 读取按 `ts_utc` 升序 yield；schema mismatch raise。
- decimal128 精度 `(20, 8)` 与 storage_layer_contract.md §2.1 `NUMERIC(20, 8)` 对齐。

### 2.6 JSONL writer / reader

`src/ict_trader/data_pipeline/capture/jsonl_io.py`：

```python
def write_capture_jsonl(rows: Iterable[RecordedLiveCaptureRow], path: Path) -> int: ...
def read_capture_jsonl(path: Path) -> Iterator[RecordedLiveCaptureRow]: ...
```

- 每行一个 JSON object；Decimal 序列化为 string 防 IEEE-754 漂移；ts_utc 序列化为 RFC3339 with `Z`。
- JSONL 适合 git-tracked 小 capture 调试与 schema reference；不适合 5+ MB 实战 capture。

### 2.7 Sample reference

`tests/fixtures/recorded_live/sample_nq_06_26_1m.jsonl`（v0 INN-EXEC RL1 落地）：基于现有 `local_historical_nq_06_26_1m_realdata_slice.csv` 的 20 行，每行附 `sequence_number=0..19` / `source_id="local_historical_nq_06_26_1m_realdata"` / `is_closed=True`，作为 schema 演示与 import_tool 自测 fixture。Parquet 等价文件由 RL1 通过 `write_capture_parquet` 当场生成（不 commit binary 进 repo）。

---

## 3. Capture Import Tool

`python -m ict_trader.data_pipeline.capture.import_tool` —— 把 capture 文件入 PG 的唯一入口。

### 3.1 CLI 签名

```bash
python -m ict_trader.data_pipeline.capture.import_tool \
    --file <path>                 # capture file (.parquet | .jsonl)
    --symbol NQ                   # 必填；与文件内 symbol 必须一致
    --timeframe 1m                # 必填；与文件内 timeframe 必须一致
    --source-id <id>              # 必填；与文件路径 <source_id> 段必须一致
    [--capture-run-id <uuid>]     # 默认 uuid4 新建
    [--dry-run]                   # 仅校验 + audit；不写 PG
    [--allow-skip-rejected]       # 默认 false；遇到 §2.7 fail-closed case 必须中止
```

退出码：

- `0`：所有 row 校验通过 + bulk insert 成功 + audit_log 写入。
- `1`：schema validator 失败 / OHLC sanity 失败 / monotonicity 违反 / symbol/timeframe/source_id 与 CLI 参数不一致 / DB 连接失败。
- `2`：成功 import，但有 row 命中 `INSERT ON CONFLICT DO NOTHING`（duplicate）且 OHLCV 与现有 row 不一致（`revised closed bar` —— §2.7 fail-closed），写 audit + 退出。

### 3.2 流程

1. **读文件**：按后缀派 `read_capture_parquet` / `read_capture_jsonl`；按 `ts_utc` 升序流式 yield（不全量 load）。
2. **CLI vs file 一致性校验**：每行 `symbol` / `timeframe` / `source_id` 必须等于 CLI 参数；任一不一致 → raise + audit。
3. **§2.7 fail-closed checks**（per row + cross-row）：
   - `is_closed != True` → raise
   - `ts_utc` 非 timezone-aware UTC → raise
   - `high < max(open, low, close)` / `low > min(open, high, close)` / `volume < 0` → raise
   - `sequence_number` 非严格递增 → raise
   - 跨 row `ts_utc` 非严格递增 → raise
   - 跨 row `expected_ts = previous.ts_utc + timeframe.seconds()`，ts gap → raise（除非 caller 提供 session calendar override，v0 不引入此 override）
4. **Conflict pre-check**（detect revised closed bars）：对将要插入的 row 跨 PG 做 `SELECT 1 FROM market_data_candles WHERE (symbol, timeframe, ts_utc, source_id) = ...`；若已存在，比对 OHLCV：
   - 字段完全一致 → idempotent skip（计数）
   - 字段不一致 → raise + audit "revised_closed_bar_conflict"
5. **Bulk insert**：分批 1000 行，`INSERT INTO market_data_candles (...) VALUES (...) ON CONFLICT (symbol, timeframe, ts_utc, source_id) DO NOTHING`。
6. **Audit log**：`audit_log` 写两条 entry：
   - `stage="data"`, `subject_kind="recorded_live_capture_run"`, `correlation_id=capture_run_id`, `outcome="pass"|"fail"`, `context={file_path, total_rows, inserted, skipped_idempotent, rejected, first_ts, last_ts, source_id, symbol, timeframe}`
   - 每个 fail-closed row（如有，且 `--allow-skip-rejected` 显式允许 skip）单独一条 `outcome="fail"`, `failure_reason=<§2.7 类型>`
7. **Summary report**（stdout）：`{inserted, skipped_idempotent, rejected, first_ts, last_ts, capture_run_id}` JSON 一行。

### 3.3 不变量

- import_tool 是唯一允许写 `market_data_candles` 的 capture-side 路径（除 `MarketDataCandlesRepo.insert_many` 在 acceptance test 内的等价路径外）。
- import_tool 不读 secret / token；CLI 参数不接受 vendor api key。
- import_tool 不联网；只读本地文件 + 写本地 PG。
- `--dry-run` 必须不在 PG 留任何写痕迹（不写 `market_data_candles`、不写 `audit_log`）—— 但允许打印 summary report 到 stdout。
- import_tool 使用 storage_layer_contract.md §3 `transactional_session` + `MarketDataCandlesRepo.insert_many`，不绕过 ORM 层直写 SQL。

---

## 4. Recorded-Live Replay Adapter

`RecordedLiveCandleSource` 是 spec §1.1.3 锁定的 replay-side 入口 —— 把 PG 中已 import 的 closed Candle 流式喂给 `M1BarDrivenRunner.run_pseudo_live_async()`。

### 4.1 类签名

`src/ict_trader/data_pipeline/source/recorded_live/source.py`：

```python
@dataclass(frozen=True)
class RecordedLiveReplayConfig:
    """Replay 参数封装，frozen 防中途篡改。"""

    source_id: str
    symbol: str
    timeframe: Timeframe
    start_ts: datetime           # UTC-aware；inclusive
    end_ts: datetime             # UTC-aware；inclusive
    pacing: RecordedLivePacing   # see §4.2
    capture_run_id: str | None = None  # 如果提供，限定到单次 capture run

    # __post_init__ 校验：start_ts <= end_ts；UTC-aware；非空 ids


@dataclass(frozen=True)
class RecordedLiveCandleSource:
    """Replay 一段已 import 的 recorded-live capture 给 pseudo-live runner。"""

    config: RecordedLiveReplayConfig
    candles_repo: MarketDataCandlesRepo  # storage_layer_contract.md §3.3
    pacing_clock: PacingClock | None = None  # 测试可注 fake clock
    control: ReplayControl | None = None     # pause / fast-forward / cancel

    async def iter_closed_bar_steps(self) -> AsyncIterator[ClosedBarSourceStep]: ...
```

### 4.2 Pacing 模式

`RecordedLivePacing` 是封闭 union：

```python
@dataclass(frozen=True)
class RealTimePacing:
    """每根 bar 之间按原 ts 间隔 sleep。"""

@dataclass(frozen=True)
class AcceleratedPacing:
    """每根 bar 间隔 = 原间隔 / accel_factor。"""
    accel_factor: Decimal  # > 0；e.g. Decimal("60") = 60x 实时

@dataclass(frozen=True)
class AsFastAsPossiblePacing:
    """无 sleep；与 LocalHistoricalBarStream 行为等价。"""

RecordedLivePacing = RealTimePacing | AcceleratedPacing | AsFastAsPossiblePacing
```

不变量（§1.3.8）：三种 pacing 在同一 `(source_id, symbol, timeframe, start_ts, end_ts)` 下输出的 `ClosedBarSourceStep` 序列必须 byte-identical（仅 wall-clock 差异）；`RecordedLiveCandleSource.iter_closed_bar_steps` 必须按 PG `ts_utc ASC` 单调 yield，不允许重排或 dedup（dedup 已由 PG PK 保证）。

### 4.3 ClosedBarSourceStep 输出

每根 bar 产出一个 `ClosedBarSourceStep`（与 `LocalHistoricalReplayBar` 同 envelope，复用现有 dataclass）：

| field | 来源 |
| --- | --- |
| `sequence` | replay 内 0..N 重新编号（与 capture 文件中的 `sequence_number` 解耦：replay 范围可以是 capture 子段） |
| `candle` | hydrate 自 `market_data_candles` row（symbol / timeframe / ts_utc / open / high / low / close / volume / is_closed=True） |
| `source_id` | `config.source_id` |
| `source_path` | `None`（PG-backed，无文件路径） |
| `dataset_id` | `f"{source_id}:{symbol}:{timeframe}:{capture_run_id or 'all'}"` |
| `series_id` | `uuid5(NAMESPACE_URL, ":".join([source_id, dataset_id, symbol, timeframe.value]))` —— deterministic |
| `series_source_id` | `f"{source_id}:{capture_run_id or 'all'}"` |
| `data_watermark` | `candle.ts_utc`（per-bar 推进，与 §2.7 / `ClosedBarSourceStream.iter_steps` 一致） |
| `as_of` | `closed_bar_as_of(candle)` = `candle.ts_utc + timeframe.seconds()` |

### 4.4 Fail-closed 行为

| Case | 处理 |
| --- | --- |
| DB 连接失败 / `MarketDataCandlesRepo.fetch_range` raise | bubble up `RecordedLiveDataError` (`[data]` prefix per `DataSourceDataError` 约定) |
| `start_ts > end_ts` 或非 UTC-aware | `__post_init__` raise |
| query 范围内 0 row | raise `RecordedLiveDataError("recorded-live capture not found for ...")`（与 `LocalHistoricalDatasetNotFoundError` 同语义） |
| query 范围内 ts gap（`expected_ts = prev.ts_utc + timeframe.seconds()` 不等） | raise；与 §2.7 "Gap and session calendar" 一致；session calendar override 不在 v0 引入 |
| `pacing` 中途取消（control.cancel_event 触发） | 优雅 stop yielding；调用方处理为 `RunResult` 中已处理部分 + 一个 `cancelled` audit entry |
| Hypertable chunk 跨 retention 边界（5 年外 row 已 retention drop） | 与 "0 row" 同语义 raise |

### 4.5 控制信号

`ReplayControl`（`src/ict_trader/data_pipeline/source/recorded_live/control.py`）：

```python
@dataclass
class ReplayControl:
    pause_event: asyncio.Event = field(default_factory=asyncio.Event)
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    fast_forward_to: datetime | None = None  # 跳到指定 ts，pacing 内部跳过中间 sleep
```

- `pause_event.is_set() == True` 时 source 在下一个 bar 边界前 await pause_event.wait_for(False)。
- `cancel_event.is_set() == True` 时 source 在下一个 bar 边界前 raise StopAsyncIteration。
- `fast_forward_to` 设值时 pacing 跳过 sleep 直到 ts 触达；设值不能往回退。

控制信号是**调试 / 监控**用，不是 production runner 的硬依赖；v0 spec 锁定接口，runner 默认不注入 control。

### 4.6 PacingClock 抽象

`PacingClock` 注入 monotonic clock + sleep 函数，让单测可用 fake clock 验证 pacing：

```python
class PacingClock(Protocol):
    def monotonic(self) -> float: ...
    async def sleep(self, seconds: float) -> None: ...
```

默认实现 `RealPacingClock`（`time.monotonic` + `asyncio.sleep`）。

---

## 5. Integration with M1BarDrivenRunner

`M1BarDrivenRunner.run_pseudo_live_async(steps: AsyncIterable[M1ClosedBarInput])` 已 ready（`replay/runner.py:269`）；现有 `async_m1_closed_bar_inputs_from_source_steps()` adapter 把 `AsyncIterable[ClosedBarSourceStep]` 转 `AsyncIterable[M1ClosedBarInput]`（`replay/closed_bar_adapter.py:73`）。本 spec 落地后 plug-in 链路：

```text
RecordedLiveCandleSource.iter_closed_bar_steps()
  -> AsyncIterable[ClosedBarSourceStep]
  -> async_m1_closed_bar_inputs_from_source_steps(steps)
  -> AsyncIterable[M1ClosedBarInput]
  -> M1BarDrivenRunner.run_pseudo_live_async(steps)
```

不变量：

- `M1BarDrivenRunner` 类与 `_process_pseudo_live_step` 私有逻辑**不动**（issue Stream A 强约束）。
- 不新增 `closed_bar_adapter.py` 中已有的 helper；现有 `async_m1_closed_bar_inputs_from_source_steps` 已覆盖。
- CLI 串接（`--data-source recorded-live`）属 INN-CLI scope；本 spec 只锁定 stable factory 函数：

```python
# src/ict_trader/data_pipeline/source/recorded_live/__init__.py
def build_recorded_live_source(
    *,
    config: RecordedLiveReplayConfig,
    candles_repo: MarketDataCandlesRepo,
    pacing_clock: PacingClock | None = None,
    control: ReplayControl | None = None,
) -> RecordedLiveCandleSource: ...
```

INN-CLI（A8 spec）按 `--data-source` 分派到 `build_recorded_live_source` 或 `LocalHistoricalCandleSource.load_bar_stream`；branch 由 CLI flag 决定，runner 透明。

---

## 6. Notification & Observability

### 6.1 Prometheus metrics

`src/ict_trader/data_pipeline/source/recorded_live/metrics.py`（INN-EXEC RL3 落地）：

| metric | type | labels | 说明 |
| --- | --- | --- | --- |
| `recorded_live_bars_replayed_total` | Counter | `source_id`, `symbol`, `timeframe`, `pacing_mode` | 每 yield 一根 closed bar +1 |
| `recorded_live_replay_lag_seconds` | Gauge | `source_id`, `symbol`, `timeframe`, `pacing_mode` | `wall_clock_now - candle.ts_utc`；`real_time` 模式下 lag 应 ≈ 0；`accelerated` 模式下 lag 加速增长是正常 |
| `recorded_live_replay_state` | Gauge | `source_id`, `symbol`, `timeframe`, `state` | `state ∈ {running, paused, cancelled, finished}`；1=active state |
| `recorded_live_import_rows_total` | Counter | `source_id`, `outcome` | `outcome ∈ {inserted, skipped_idempotent, rejected}` |
| `recorded_live_import_run_duration_seconds` | Histogram | `source_id` | import_tool 单次 wall clock |

emit 责任：

- replay-side：`RecordedLiveCandleSource.iter_closed_bar_steps` 每 yield 前后 update。
- import-side：`import_tool` 主流程结束时 update。

与 storage spec §8.2 / production_tech_stack §2.6 metric 命名空间一致；`/metrics` endpoint 由 INN-cli-api scope 暴露。

### 6.2 Feishu push hooks（待 INN-Notification 串接）

事件类别（urgency 按 production_tech_stack §2.8 路由表）：

| event_kind | urgency | 触发条件 |
| --- | --- | --- |
| `recorded_live_replay_started` | low | `iter_closed_bar_steps` 第一根 bar yield 前 |
| `recorded_live_replay_finished` | low | 范围结束自然终止 |
| `recorded_live_replay_failed` | high | DB 错误 / fail-closed gap / cancel |
| `recorded_live_import_failed` | high | import_tool 退出码 != 0 |

v0：本 spec 只锁 event 名称与 urgency 路由；具体 webhook payload 与 retry queue 串到 INN-Notification（A10）落地。当前 INN-EXEC RL3 留 stub 函数 `notify_replay_event(event_kind, context)`，调用 no-op + log，待后续 wire 到 Redis queue。

### 6.3 Audit log integration

`audit_log`（storage spec §2.2）写入责任：

- import_tool：每次运行写 1 条 capture-run summary（§3.2.6）+ 0..N 条 row-level fail 详情。
- replay：每次 `iter_closed_bar_steps` 启动 / 完成 / 失败 / 取消各写 1 条 entry，`stage="data"`, `subject_kind="recorded_live_replay_run"`, `correlation_id=replay_run_id`（uuid4 新建）, `context={config.dict(), final_bar_count, last_ts, duration_seconds, terminal_state}`.

不变量：`audit_log.context` JSONB 不放 vendor secret / api key / 完整 capture file path 之外的敏感数据。

---

## 7. Test 策略

### 7.1 Unit test（速度优先 + 不依赖 docker PG）

`tests/unit/data_pipeline/capture/`：

- `test_schema.py`：`RecordedLiveCaptureRow` 边界 —— `extra="forbid"` / OHLC sanity / `is_closed=True` 强制 / non-monotonic sequence_number 拒收 / non-UTC ts 拒收。
- `test_parquet_io.py` / `test_jsonl_io.py`：写入 + 读出 round-trip；schema mismatch 抛错；空文件 / 单行 / 1000 行三档。
- `test_import_tool_dryrun.py`：mock `MarketDataCandlesRepo`；`--dry-run` 不调 `insert_many`；fail-closed case 全覆盖（CLI vs file 不一致 / OHLC fail / monotonicity fail / revised-bar conflict）。

`tests/unit/data_pipeline/source/recorded_live/`：

- `test_config.py`：`RecordedLiveReplayConfig.__post_init__` 边界。
- `test_source_pacing.py`：fake `PacingClock`；3 种 pacing yield 同序列、不同 wall clock；equivalence assertion（§1.3.8）。
- `test_source_failclosed.py`：mock repo；0-row range / ts gap / DB error 三类 fail-closed。
- `test_control.py`：pause / resume / cancel / fast_forward 4 种控制信号。

### 7.2 Integration test（docker PG required）

`tests/integration/data_pipeline/capture/`：

- `test_import_roundtrip.py`：起 ephemeral PG（pytest-postgresql，`@pytest.mark.requires_timescaledb`）→ alembic upgrade head → import_tool 跑 sample JSONL → query `market_data_candles` → 行数 / OHLCV / `audit_log` summary 三件套校验。
- `test_import_idempotent.py`：同一 capture file 跑两次 → 第二次全部 skipped_idempotent → row count 不变。
- `test_import_revised_bar_fail.py`：写一个 row 后改 OHLCV 重 import → import_tool 退出码 = 2 + audit 命中 `revised_closed_bar_conflict`。

`tests/integration/data_pipeline/source/recorded_live/`：

- `test_replay_pg_to_runner.py`：起 PG → import sample → 起 `RecordedLiveCandleSource(pacing=AsFastAsPossible)` → 串 `async_m1_closed_bar_inputs_from_source_steps` → 跑 `M1BarDrivenRunner.run_pseudo_live_async(...)` → 校验 `M1BarDrivenRunResult` per-bar summary 与 acceptance fixture 等价。
- `test_replay_pg_to_local_historical_equivalence.py`：同一 sanitized slice 一边走 `LocalHistoricalCandleSource.load_bar_stream(...).as_closed_bar_source_stream()` 一边走 `RecordedLiveCandleSource(...)` → 输出 `ClosedBarSourceStep` 序列除 `dataset_id` / `source_id` 元数据外字段一致；`Candle` 等价（OHLCV + ts_utc + symbol + timeframe + is_closed）。

### 7.3 Chaos / fail-closed acceptance

`tests/acceptance/test_recorded_live_chaos.py`：

- DB connection drop mid-replay → `RecordedLiveDataError` 升至调用层；replay state metric → `cancelled`；audit_log 写 fail entry。
- import_tool 中途 SIGINT → 已 commit 的 transaction 不回滚不增多（依赖 storage spec §3.2 transactional_session）。
- `cancel_event.set()` mid-replay → 优雅 stop + audit_log entry。
- `fast_forward_to` 超出 end_ts → raise + audit。

### 7.4 Equivalence acceptance（§1.3.8 锁）

`tests/acceptance/test_recorded_live_pacing_equivalence.py`：

- 同一 capture range × 3 种 pacing（real_time、accelerated factor=60 / 600、as_fast_as_possible）→ yield 的 `ClosedBarSourceStep` 序列除 wall-clock 相关字段外 byte-identical（`sequence` / `candle` 全字段 / `source_id` / `dataset_id` / `series_id` / `data_watermark` / `as_of`）；wall-clock 用 fake `PacingClock` 注入控制。

### 7.5 Test 依赖

`pyproject.toml` dev extra（INN-EXEC RL1 加）：

| 包 | 版本约束 | 用途 |
| --- | --- | --- |
| `pyarrow` | `>=14.0` | Parquet writer / reader（与 polars 既有 dep 协同；显式声明） |

JSONL 用 stdlib `json`，不引依赖。pytest / asyncpg / pytest-postgresql 已由 storage spec §7.4 引入。

---

## 8. Sample Capture Acquisition

### 8.1 v0 sample seed（spec 锁，不联网）

`tests/fixtures/replay_data/local_historical_nq_06_26_1m_realdata_*.csv` 4 个 sanitized NQ 1m slice 已 in repo（21 / 22 / 22 / 32 行）。本 spec v0 把这 4 个 slice 视为 "可入库的 sample capture"：

- INN-EXEC RL2 提供 `scripts/import_sample_captures.sh`，把 4 个 CSV 通过临时 JSONL（schema mapping：CSV column → `RecordedLiveCaptureRow` field + 强制 `sequence_number=row_index` / `source_id=local_historical_nq_06_26_1m_realdata` / `is_closed=True`）入 PG。
- 入库后 PG 的 `market_data_candles` 内容覆盖 Unicorn / OTE / bearish_mss / 通用 slice 4 个场景；replay-side 整段 backtest / paper trading 主链路 demo 即 ready。

### 8.2 未来 sample acquisition（spec 留接口，v0 不实现）

未来用户提供 multi-day raw NQ / MNQ capture（CSV / Parquet）→ 用同一 import_tool 入库；schema mapping 见 §2 必填字段。脚本化批量录入 / 网盘同步 / S3 拉取等 acquisition 自动化都属 future capture-instance issue，**不在本 spec scope**。

### 8.3 不变量

- v0 不下载 / 不联网 / 不调 vendor API。
- v0 sample 仅用于 acceptance test + manual paper-trading demo；不做"5 年回测"声称（短 slice 无法支持长 backtest）。
- 长期回测 sample 与 capture-instance 工具链 = future issue scope。

---

## 9. 与未来 live broker 的契约对齐

### 9.1 同 Protocol，不同实现

future Tradovate 接入时，新增 `LiveCandleSource`（`src/ict_trader/data_pipeline/source/live/tradovate.py`，未来 issue）：

```python
@dataclass
class LiveCandleSource:
    """Subscribe Tradovate Market Data WS -> normalize closed bar -> ClosedBarSourceStep."""
    config: LiveSubscriptionConfig
    websocket_client: TradovateMarketDataClient
    # ...

    async def iter_closed_bar_steps(self) -> AsyncIterator[ClosedBarSourceStep]: ...
```

不变量：

- `LiveCandleSource` 与 `RecordedLiveCandleSource` 同 `iter_closed_bar_steps()` 接口（实现 `ClosedBarSource` Protocol，本 spec §9.2 锁）。
- runner 透明：CLI flag `--data-source recorded-live | tradovate-live` 切换；`run_pseudo_live_async()` 主路径不变。
- live 接入必须先有：CCR for vendor `source_id` / WS reconnect & dedup contract 落地 / sandbox capture instance（live 时同步写 capture file → 同时也是未来 backtest 数据源）。

### 9.2 ClosedBarSource Protocol（spec 落地）

本 spec §9.1 的 "同 Protocol" 形式化为：

```python
# src/ict_trader/data_pipeline/source/closed_bar_source.py（新文件，INN-EXEC RL3 落地）
@runtime_checkable
class ClosedBarSource(Protocol):
    """Source 抽象 — 产出符合 §2.7 的 ClosedBarSourceStep 流。"""

    async def iter_closed_bar_steps(self) -> AsyncIterator[ClosedBarSourceStep]: ...
```

约束：

- `LocalHistoricalBarStream` 现有 `iter_bars()` 已产 `LocalHistoricalReplayBar`（`ClosedBarSourceStep` 子类）；`iter_closed_bar_steps()` 是 1-行 thin wrapper（INN-EXEC RL3 顺手加，无破坏）。
- `RecordedLiveCandleSource` 直接实现该 Protocol。
- future `LiveCandleSource` 必须实现该 Protocol（live 接入 CCR 同步锁）。
- `M1BarDrivenRunner` 从来不直接读 source；仅消费 `M1ClosedBarInput`，所以 Protocol 落地不影响 runner。

### 9.3 Recorded-live 长期角色

即使 future Tradovate live 已接入：

- recorded-live 仍是 backtest / regression / training data 的核心基础设施。
- 每次 setup / risk / order / execution / position model 改动 → 跑 recorded-live 全 capture 回归（避免 detector 退化）。
- LLM bias model（INN-LLM 后续 issue）训练数据来自 recorded-live 历史。
- live + capture 双写：live runner 同时把每根 closed bar 写 capture 文件（capture-instance 设计 issue 决议），保证 backtest 数据连续。

---

## 10. INN-EXEC 切分

`INN-EXEC` 实施 issue 由 Main Session Claude 在本 spec PR merge 后创建，按以下 4 个 sub-issue 切分。**写域 disjoint**，依赖偏序明确。

### 10.1 INN-EXEC-RL1 [FLOW] Capture 格式 + Pydantic schema + Parquet/JSONL writer/reader

Owner: `ict-trading-flow`

写域：

- `src/ict_trader/data_pipeline/capture/__init__.py`（新建）
- `src/ict_trader/data_pipeline/capture/schema.py`（`RecordedLiveCaptureRow`）
- `src/ict_trader/data_pipeline/capture/parquet_io.py`
- `src/ict_trader/data_pipeline/capture/jsonl_io.py`
- `pyproject.toml`：加 `pyarrow>=14.0` 进 dev/main extra
- `tests/unit/data_pipeline/capture/test_schema.py`
- `tests/unit/data_pipeline/capture/test_parquet_io.py`
- `tests/unit/data_pipeline/capture/test_jsonl_io.py`
- `tests/fixtures/recorded_live/sample_nq_06_26_1m.jsonl`（v0 sample reference，行级与现有 NQ slice 一致）

不动：

- `src/ict_trader/data_pipeline/source/`（RL3 scope）
- `src/ict_trader/data_pipeline/storage/parquet.py`（legacy ParquetStore，不动）
- `src/ict_trader/storage/`（storage layer 已锁）
- 业务模块 / contract 文档 / 真实 `.env`

验收：

- `pytest tests/unit/data_pipeline/capture/` 全 pass。
- Parquet round-trip 1000 行 < 200ms。
- JSONL round-trip 单行 / 空文件 / schema mismatch 三档行为符合 §2.4 / §2.6。
- `RecordedLiveCaptureRow.model_validate(...)` 全部 §2.7 fail-closed case 全覆盖。

### 10.2 INN-EXEC-RL2 [FLOW] import_tool CLI + bulk insert into TimescaleDB

Owner: `ict-trading-flow`

写域：

- `src/ict_trader/data_pipeline/capture/import_tool.py`（CLI entry + 主流程）
- `scripts/import_sample_captures.sh`（v0 4 个 sample CSV → JSONL → 入库）
- `tests/integration/data_pipeline/capture/test_import_roundtrip.py`
- `tests/integration/data_pipeline/capture/test_import_idempotent.py`
- `tests/integration/data_pipeline/capture/test_import_revised_bar_fail.py`
- `tests/unit/data_pipeline/capture/test_import_tool_dryrun.py`

依赖：

- INN-EXEC-RL1 review/merge（schema + Parquet/JSONL IO）
- INN-EXEC-A1 / A2 review/merge（storage 层 PG schema + `MarketDataCandlesRepo` + `AuditLogRepo`）

不动：

- `src/ict_trader/data_pipeline/source/`（RL3 scope）
- `src/ict_trader/storage/repositories/market_data_candles.py`（仅 caller，不改）
- 业务模块 / `M1BarDrivenRunner`

验收：

- `python -m ict_trader.data_pipeline.capture.import_tool --file <sample.jsonl> --symbol "NQ 06-26" --timeframe 1m --source-id local_historical_nq_06_26_1m_realdata` 在 docker PG 上成功，row 数 / OHLCV / audit summary 校验通过。
- 同一文件二次 import → 全 skipped_idempotent；row 数不变。
- 改 OHLCV 重 import → 退出码 = 2 + audit 命中 `revised_closed_bar_conflict`。
- `--dry-run` 不写 PG（query `market_data_candles` 行数为 0）。
- `bash scripts/import_sample_captures.sh` 一键把 4 个 sanitized NQ slice 全部入库。

### 10.3 INN-EXEC-RL3 [FLOW] RecordedLiveCandleSource + pacing + M1BarDrivenRunner 集成

Owner: `ict-trading-flow`

写域：

- `src/ict_trader/data_pipeline/source/recorded_live/__init__.py`
- `src/ict_trader/data_pipeline/source/recorded_live/source.py`（`RecordedLiveCandleSource` + `RecordedLiveReplayConfig`）
- `src/ict_trader/data_pipeline/source/recorded_live/pacing.py`（3 种 pacing dataclass + `PacingClock` + `RealPacingClock`）
- `src/ict_trader/data_pipeline/source/recorded_live/control.py`（`ReplayControl`）
- `src/ict_trader/data_pipeline/source/recorded_live/metrics.py`（5 个 prometheus stub；emit 逻辑接 storage / observability spec 落地后再串）
- `src/ict_trader/data_pipeline/source/closed_bar_source.py`（`ClosedBarSource` Protocol）
- `src/ict_trader/data_pipeline/source/__init__.py`（导出新增 symbols；不破坏现有 export）
- `tests/unit/data_pipeline/source/recorded_live/test_config.py`
- `tests/unit/data_pipeline/source/recorded_live/test_source_pacing.py`
- `tests/unit/data_pipeline/source/recorded_live/test_source_failclosed.py`
- `tests/unit/data_pipeline/source/recorded_live/test_control.py`

依赖：

- INN-EXEC-RL1 + RL2 review/merge
- INN-EXEC-A2 review/merge（`MarketDataCandlesRepo.fetch_range`）

不动：

- `src/ict_trader/replay/runner.py`（runner 主路径不动）
- `src/ict_trader/replay/closed_bar_adapter.py`（已存在 `async_m1_closed_bar_inputs_from_source_steps`）
- `src/ict_trader/data_pipeline/source/local_historical.py`（已存在；RL3 在 `local_historical.LocalHistoricalBarStream` 上仅追加 `iter_closed_bar_steps()` 1-行 wrapper 实现 Protocol，行为不变）
- 业务模块 / contract 文档

验收：

- `pytest tests/unit/data_pipeline/source/recorded_live/` 全 pass。
- 3 种 pacing 在 fake `PacingClock` 下输出序列 byte-identical（§1.3.8）；wall-clock 差异符合 accel_factor。
- `ClosedBarSource` Protocol `runtime_checkable` 检查通过：`isinstance(LocalHistoricalBarStream(...), ClosedBarSource)` + `isinstance(RecordedLiveCandleSource(...), ClosedBarSource)` 都 True。
- DB 错误 / 0-row range / ts gap / cancel 全部 fail-closed。

### 10.4 INN-EXEC-RL4 [QA] Integration acceptance + chaos + sample capture import + replay equivalence

Owner: `ict-qa-replay`

写域：

- `tests/integration/data_pipeline/source/recorded_live/test_replay_pg_to_runner.py`
- `tests/integration/data_pipeline/source/recorded_live/test_replay_pg_to_local_historical_equivalence.py`
- `tests/acceptance/test_recorded_live_chaos.py`
- `tests/acceptance/test_recorded_live_pacing_equivalence.py`
- `docs/m2/runbook_recorded_live.md`（capture 准备 → 入库 → replay → 故障排查）
- 不动 src 代码（read-only QA）

依赖：

- RL1 + RL2 + RL3 review/merge

不动：

- 业务模块 / `M1BarDrivenRunner` / `paper_sim` / contract 文档 / storage spec

验收：

- 端到端：起 docker PG → alembic upgrade → import 1 个 sample → `RecordedLiveCandleSource(as_fast_as_possible)` → `run_pseudo_live_async` → `M1BarDrivenRunResult` 与 `LocalHistoricalBarStream` 同 slice 走 `run_pseudo_live` 等价（除 source metadata 字段）。
- chaos：DB drop / SIGINT / cancel / fast_forward 4 case 全 fail-closed + audit_log 命中。
- pacing equivalence：3 模式 fake-clock byte-identical。
- runbook 含：capture 文件准备 SOP / `import_sample_captures.sh` 步骤 / replay CLI demo（mock，待 INN-CLI 串接）/ DB 故障 / pacing fast-forward / 常见 fail-closed 错误码与定位。

### 10.5 依赖偏序总览

```
INN-EXEC-A1 / A2 (storage)         ─┐
                                     ├─→ INN-EXEC-RL2 (import_tool)
INN-EXEC-RL1 (capture format)      ─┘
        │
        └─→ INN-EXEC-RL3 (replay adapter + pacing + M1 集成)
                    │
                    └─→ INN-EXEC-RL4 (QA acceptance + chaos + runbook)
```

RL1 / RL2 写域 disjoint；RL3 依赖 RL1（schema） + RL2（import 路径已就绪让 RL3 可建测试 fixture）；RL4 收口。

---

## 11. 已知未决项（out-of-scope, defer to future issue）

1. **Live data feed 接入**（Tradovate / Databento / IB / TV）：未来 capture-instance issue + CCR；本 spec 只锁 `LiveCandleSource` Protocol 对齐。
2. **Capture acquisition 工具链**（live → capture file 持续录制）：future capture-instance issue；与 live 接入同批。
3. **Multi-day NQ / MNQ raw capture sample 采集与版本化**：v0 复用 4 sanitized slice；真长 backtest 数据由用户离线提供 + 后续 acquisition 工具链。
4. **Schema 扩展 `market_data_candles` 持久化 capture metadata**：v0 留在文件层；如需 PG 端按 sequence_number 查询走 CCR + storage spec 修订。
5. **`recorded_live_capture_runs` 独立 table**：v0 用 audit_log JSONB；专用表等"按 capture_run_id 范围批量管理"硬需求。
6. **Cross-process replay 协调（Redis pub-sub）**：v0 单进程 async iterator 已够；future cross-process / multi-engine fan-out 由 INN-Redis 扩展 issue 治理。
7. **Session calendar override（解释 ts gap）**：v0 不允许 gap；future issue 引入 session calendar 后允许显式 documented gap，与 §2.7 "Gaps allowed only when explained by versioned session calendar" 一致。
8. **Replay state UI / dashboard**：prometheus metric 已 emit；Grafana dashboard 在 observability spec 批次设计。
9. **Capture file 加密 at rest / 传输 TLS**：单机 dev 不必装；cloud 部署时 single issue。
10. **Capture file 跨机房 / S3 同步**：与备份策略一并规划，future。
11. **Replay 与 backtest harness（`docs/m2/pda_vectorization_contract.md` Stream B）的整合**：backtest harness 用 batch detector，可消费 `RecordedLiveCandleSource` 的"批量读 PG 全段"接口（v0 锁 `iter_closed_bar_steps` async 流；批量 list-back 接口由 backtest harness spec 决定是否包装）。
12. **多 source 合流 / source 切换 / 多 capture_run_id 拼接**：v0 一次 replay 一个 (source_id, capture_run_id?, 范围)；多 source 比对由 future issue 治理。

---

## 12. 与现有 spec 文档的引用矩阵

| 本 spec § | 引用源 |
| --- | --- |
| §1 / §1.3 不变量 | `docs/m1/contracts.md` §2.7 全文 |
| §2 capture file format | §2.7 "Sequence and watermark" / "Timestamp and identity" |
| §3 import tool | `docs/m2/storage_layer_contract.md` §2.1 + §3.3 + §3.5 |
| §4 replay adapter | `replay/closed_bar_adapter.py:73` (`async_m1_closed_bar_inputs_from_source_steps`) |
| §5 runner integration | `replay/runner.py:269` (`run_pseudo_live_async`) |
| §6 observability | `docs/m2/production_tech_stack.md` §2.6 metrics + §2.8 notification routing + `docs/m2/storage_layer_contract.md` §2.2 `audit_log` |
| §9 future live alignment | `docs/m1/contracts.md` §2.7 "future realtime candle adapter" + `docs/m2/production_tech_stack.md` §2.1 broker/data feed = Tradovate |

---

## 13. Activity Attribution

- Activity Actor: `ict-architecture-lead`
- Approved By: User (Patrick 2026-05-06 instruction "先按照 recorded-live 实现")
- Dispatched by: Main Session Claude
- Issue: `INN-132 [M2][LEAD][Stream-A] Recorded-Live data adapter spec — paper trading data source`
- Branch: `m2-inn-132-recorded-live-spec`
- Stream: A（main paper path；与 PDA vectorization Stream B 写域 disjoint）
