# M2 BrokerAdapter Scope Expansion v1

- Activity Actor: `ict-architecture-lead`
- Approved By: User (Patrick 2026-05-06 22:30 CST 决断 — broker 自研 + multi-instrument，Tradovate / ProjectX 后续扩展，本 spec 锁 scope)
- Dispatched by: Main Session Claude (备用账号)
- Issue: `INN-154 [M2][broker-spec] BrokerAdapter scope expand — multi-instrument + 3 profile + CandleSource Protocol`
- Sources: `docs/ADR/001-broker-adapter-choice.md` v2 (Stage A → B → C 路线图 + Shared-Account Safety Policy)；`docs/ADR/008-projectx-broker-stage-c.md` (prop firm 路径草案，pending Patrick D1-D4)；`src/ict_trader/adapters/broker/base.py:53` 9-method Protocol；`src/ict_trader/adapters/broker/models.py` BrokerCapabilities / Order / Position / HealthStatus；`docs/m1/contracts.md` §6.5 ExecutionReport / §6.5.1 Broker Projection Boundary；`docs/m2/risk_layer_contract.md` v1 §7 / §10 multi-setup concurrent budget；`docs/m2/recorded_live_data_contract.md` §9 ClosedBarSource Protocol。
- Investigation baseline: `11bbd68 M2 backup-account overnight kickoff handoff — wave-1 派单 + nightly self-drive 计划 (#102)`
- Current task time: 2026-05-07 00:02:30 CST / `2026-05-07T00:02:30+08:00`
- Status: Draft v0 for `INN-154`. spec-only；INN-EXEC 实施 issue 由 Main Session Claude 在本 PR merge 后派 `ict-trading-flow` / `ict-broker-research`。

Revision history:

- v0 (2026-05-07 00:02 CST)：初版 spec。锁定 (1) `BrokerCapabilities` 扩 `supports_multi_instrument` / `supports_concurrent_orders` / `max_concurrent_positions` 三字段；(2) 三个 BrokerAdapter profile (`paper-sim` / `tv-mcp` / `external`) 的 capability matrix + scope 边界；(3) 新增 `get_portfolio_summary() -> PortfolioSummary` capability-gated 方法 + `PortfolioSummary` / `PortfolioSymbolBreakdown` Pydantic shape；(4) `ClosedBarSource` Protocol 在三个 source 实现 (`LocalHistoricalCandleSource` / `RecordedLiveCandleSource` / future `LiveCandleSource`) 上的 enforce 规则与"消费方不区分"不变量。**不动**现有 9 method 签名（per ADR-001 v2 frozen）；**不动** `contracts.md` §6.5 / §6.5.1 broker projection 边界；**不动** Redis 路径（per v4 drop-Redis directive，portfolio aggregation 走方法调用 + adapter in-memory cache）。**不写** `src/`；**不起新 ADR**（changelog 追加在 ADR-001 v2 的 implementation notes，不升大版本）。

---

本文是 M2 broker adapter scope 扩展 spec — 把 ADR-001 v2 既有 `BrokerAdapter` 9-method Protocol 在不动签名前提下扩三件事：(a) multi-instrument capability 字段，让 caller / Risk Engine / Scheduler 知道 adapter 是否支持并发多品种；(b) 三个 adapter profile (`paper-sim` / `tv-mcp` / `external`) 的 spec 定型与边界；(c) portfolio aggregation hook 给 Risk Engine multi-instrument 资金竞争判定用；(d) `ClosedBarSource` Protocol 收口"链路同源 — 历史 K 线 / 真实 K 线 / 未来真 broker 走同一 pipeline"的架构债，让消费方（`M1BarDrivenRunner` / paper-sim / setup engine）不区分 source。

本 spec 与已有组件的关系：

- **不改** `docs/m1/contracts.md` §6.5 / §6.5.1（broker projection boundary 已 lock；新加 capability 与 portfolio summary 都在 adapter 私域，不进 M1 contract entity 字段）
- **不改** `docs/ADR/001-broker-adapter-choice.md` 的 Decision / Stage A-B-C 决策；只在 changelog 追加 v2.2 implementation note 指向本 spec（非 ADR 接口变更，不升大版本）
- **不改** `docs/ADR/008-projectx-broker-stage-c.md` 的 D1-D4 决议（仍 pending Patrick）；本 spec 仅把 ProjectX / Tradovate adapter 框架性收进 `external` profile，具体 caveat / mitigation 落 ADR-008 与 future INN-EXEC-PX-* issue
- **不改** `docs/m2/risk_layer_contract.md` v1 `RiskEngine.evaluate()` 签名 / `AccountState` 字段；portfolio summary 是 Risk Engine 的输入侧（caller adapter 拉取 → 喂 `AccountState.current_concurrent_risk_amount`），不是 RiskDecision contract 字段
- **不改** `src/ict_trader/adapters/broker/base.py` 9-method Protocol 签名；新增的 `get_portfolio_summary` 是 `@runtime_checkable` Protocol 的 capability-gated **第 10 method**，capability=False 时实现可不存在或 raise `BrokerCapabilityError`，caller 必须先查 `capabilities.supports_multi_instrument` 再调用
- **不接** Redis / 跨进程 portfolio cache（per v4 drop-Redis directive；portfolio aggregation 全部走 adapter in-memory cache + 方法调用）
- **不写** `src/`（spec-only，由 Main Session Claude 派 INN-EXEC 落地）

---

## 1. 范围与不变量

### 1.1 In-range（v0）

1. **`BrokerCapabilities` 扩字段**：新增 `supports_multi_instrument: bool` / `supports_concurrent_orders: bool` / `max_concurrent_positions: int | None`。所有现有 capability (`supports_modify_order` / `supports_partial_close` / `supports_trailing_sl`) 字段名 / 类型 / default 不变；扩字段默认值 = 保守 False / None，三个现有 adapter 实现都不需要立即改 default 行为。
2. **三个 BrokerAdapter profile 定型**：
   - `paper-sim` (Phase 3 `InternalPaperBrokerAdapter`，ADR-001 v2 Stage B) → 支持 multi-instrument，drive 自 `InstrumentSpec` registry，capabilities matrix 见 §3.1。
   - `tv-mcp` (Phase 1-2 `TVPaperBrokerAdapter`，ADR-001 v2 Stage A) → 不支持 multi-instrument（TV UI 单 tab / 单图表竞争），capability 全保守，capabilities matrix 见 §3.2；`get_positions` / `flatten_all` 在 TV MCP server Node 侧的 tool 完整化留 Stage C / 后续 INN-EXEC-TV-* issue。
   - `external` (future Tradovate / ProjectX `TradovateBrokerAdapter` / `ProjectXBrokerAdapter`，ADR-001 v2 Stage C / ADR-008) → 占位 spec，capabilities 与 D1-D4 决议绑定，本 spec **不替** ADR-008 决议，只锁住"未来一旦实施，必须遵守 §3.3 capability 默认值与 §4 portfolio hook 实现规则"。
3. **Portfolio aggregation hook**：新增 `async def get_portfolio_summary() -> PortfolioSummary`；shape + capability gating + caching 行为 + invariants 见 §4。
4. **`ClosedBarSource` Protocol 收口**：把 `docs/m2/recorded_live_data_contract.md` §9.2 已锁的 `ClosedBarSource` Protocol 提升为本仓库 candle 数据源**唯一**消费侧 Protocol；`LocalHistoricalCandleSource` / `RecordedLiveCandleSource` / future `LiveCandleSource` 三实现都必须 conform；`M1BarDrivenRunner` 与下游消费方不允许出现 source-specific branch。详 §5。
5. **Capability gating 强制**：caller 必须先查 `adapter.capabilities` 再调用对应方法；调用时 capability=False / 实际能力缺失 → `BrokerCapabilityError`（不静默 fallback / 不假装成功）。详 §6。
6. **Test 矩阵约束**：每个 profile 的 `BrokerAdapter` 实现 PR 必须含 capability matrix unit test（`isinstance(adapter, BrokerAdapter)` runtime check + 每条 capability 的 truth test）；`get_portfolio_summary` 在 capability=True 时必须有 multi-symbol fixture-driven unit test，capability=False 时必须有 raise `BrokerCapabilityError` test。详 §7。
7. **CCR 治理边界**：本 spec 不改 `docs/m1/contracts.md` 任何字段；如果未来 portfolio aggregation 要进 M1 contract（例如 `RiskDecision.portfolio_snapshot_ref`），必须先走 CCR-0005 草案（本 spec §9 起 placeholder）。

### 1.2 Out-of-range（v0 不做，需要后续 CCR / issue 推进）

1. **`InstrumentSpec` registry 扩展**：本 spec 不改 `src/ict_trader/setup_engine/models.py::InstrumentSpec`；multi-instrument paper-sim 的 per-symbol `InstrumentSpec` lookup 由 future INN-EXEC-PaperSim-* 治理，可能涉及 `CCR-0004 InstrumentMetadata registry` 的同步。
2. **`OrderIntent` / `ExecutionReport` 字段扩**：本 spec 不申请新字段；multi-instrument 信号已经在 `OrderIntent.symbol` / `ExecutionReport.symbol` 中，不需要 portfolio-level 新字段。
3. **跨账户 / 跨 broker 的 portfolio aggregation**：本 spec 只覆盖单 broker / 单账户的 portfolio summary（adapter 自己看到的 positions）；多账户 / 多 broker 合并由 future Risk Engine v2（multi-account governance）治理。
4. **Stage C external broker 实现细节**：Tradovate / ProjectX 的 REST / WS / 错误码 / token / sandbox 校验 / dead-man watchdog 等已在 ADR-008 §IM-1..IM-10 锁；本 spec 不重复，仅引用。
5. **TV UI 数据路径独立 tab**：ADR-001 v2 提到的"`tab_new` 开独立 TV tab 做数据路径"是 Stage C-agg / Stage D 的优化方向，本 spec 不展开。
6. **Redis 跨进程 portfolio cache**：v4 drop-Redis directive 已锁 — 本 spec **不引入 Redis**，portfolio aggregation 全部 adapter in-memory；future 跨进程协调（多 daemon 场景）走 CCR + production_tech_stack 修订。
7. **Trailing SL / partial-close 实施**：本 spec 不重新讨论；按 ADR-001 v2 与现有 `BrokerCapabilities` 字段语义，Phase 6 / Stage C 各自落地。
8. **`InternalPaperBrokerAdapter` 撮合算法 / 滑点模型**：留给 Phase 3 kickoff ADR（ADR-005 placeholder per ADR-001 v2 changelog）；本 spec 仅锁住"它必须实现 9-method + multi-instrument + portfolio summary"。
9. **ProjectX `time_in_force` / sandbox / bar `t` semantics 等 8 caveat 的 mitigation 实现**：ADR-008 §11 + IM 段已锁；本 spec 不重复。

### 1.3 不变量

1. **9-method Protocol 签名 frozen**：`capabilities` (property) + `place_order` / `cancel_order` / `get_positions` / `get_orders` / `flatten_all` / `health_check` / `modify_order` / `partial_close` / `close_position` 九个签名一字不动 — per ADR-001 v2 + Patrick Phase 1 kickoff constraint #1 + 本 spec 重申。
2. **Capability matrix 是事实来源**：本 spec §3 表格里某 profile 某 capability 默认值 = adapter 实现 PR 的 default 值；偏离需要 CCR + spec revision，不允许 PR 静默改 default。
3. **`get_portfolio_summary` capability-gated**：`supports_multi_instrument=False` 的 adapter 调用即 raise `BrokerCapabilityError`；caller 必须先查 capability 才能调用。
4. **`ClosedBarSource` Protocol 是消费侧唯一入口**：消费方 (`M1BarDrivenRunner.run_pseudo_live_async()` / paper-sim / setup engine pipelines) 不允许针对 source 类型分支；新增 source 必须 conform 该 Protocol，不允许新增 sibling Protocol。
5. **Shared-Account Safety Policy 继承**：ADR-001 v2 implementation notes 的 Shared-Account Safety Policy（`cancel_order` / `flatten_all` / `close_position` 必须 scope 到 adapter 自己登记的订单）— 本 spec 三个 profile **全部继承**，不许在 multi-instrument 场景下出现"扫全账户清仓"行为。
6. **§6.5.1 Broker Projection Boundary 仍是事实来源**：portfolio summary 是 adapter 私域 read-only snapshot，**不进** `OrderIntent` / `ExecutionReport` / `PositionState` / `TradeReview` 任何字段；Risk Engine 与 Scheduler 通过方法调用拉取，不通过 contract entity 流转。
7. **No-Redis 不变量**：portfolio aggregation 不依赖 Redis；adapter 内部 cache 失效 → 重新调用 broker（REST / WS / DOM read）拉取，不读外部缓存。
8. **CandleSource 消费方不区分**：`recorded` / `live` / `historical` 三 source 在 setup engine / Bias / Confluence / Risk / Order / Execution 链路上行为完全等价（除 wall-clock pacing），任何引入 source-specific 分支的 PR 必须先走 CCR。

---

## 2. `BrokerCapabilities` 扩字段定义

### 2.1 新字段

在现有 `src/ict_trader/adapters/broker/models.py::BrokerCapabilities`（`frozen=True`）上**追加**三个字段，**不改**现有三个字段：

```python
class BrokerCapabilities(BaseModel):
    model_config = ConfigDict(frozen=True)

    # --- existing (Phase 1 frozen, do not touch) ---
    supports_modify_order: bool = False
    supports_partial_close: bool = False
    supports_trailing_sl: bool = False

    # --- NEW (M2 INN-154, Phase 3+ multi-instrument) ---
    supports_multi_instrument: bool = False
    supports_concurrent_orders: bool = False
    max_concurrent_positions: int | None = None
```

字段语义：

| 字段 | 类型 | Default | 含义 |
| --- | --- | --- | --- |
| `supports_multi_instrument` | `bool` | `False` | 是否允许同一 adapter 实例同时承载多个 `symbol` 的 open positions / pending orders。`False` = 单品种 adapter（TV UI 单 tab 限制 / 一些 prop firm 评估账户限制）；`True` = 多品种 adapter。 |
| `supports_concurrent_orders` | `bool` | `False` | 是否允许 caller **并发** `place_order` 调用（asyncio gather）。`False` = caller 必须串行（TV UI 单 dialog 竞争）；`True` = adapter 内部已隔离（pure async REST / paper-sim 撮合队列）。注意：`supports_multi_instrument=True` 不蕴含 `supports_concurrent_orders=True`（可以多品种但顺序提交）。 |
| `max_concurrent_positions` | `int \| None` | `None` | 同一 adapter 实例最多同时持有的 open position 数量上限。`None` = 无 adapter 层硬上限（具体由 Risk Engine `risk_budget.max_open_positions` + `max_concurrent_risk_pct` 决定）；具体整数值 = adapter 自身硬上限（例如 prop firm 评估账户每 symbol 最大 5 张 / 总持仓最大 N 个 symbol）。 |

### 2.2 字段间约束

- 当 `supports_multi_instrument=False` 时：
  - `max_concurrent_positions` 必须 `None` 或 `1`（语义上一致 — 单品种本质上 ≤ 1 个 open position 是合理上限，但 Risk Engine 仍可允许同 symbol 多张合约，count=1 视作 "position 实例数" 而非 "合约数量"）；adapter 实现可在 `__post_init__` / `model_validator` 校验。
  - `supports_concurrent_orders` 可以是 `True`（同 symbol 内部允许并发提交，例如 multi-leg）也可以是 `False`，由 adapter 决定。
- 当 `supports_multi_instrument=True` 时：
  - `max_concurrent_positions` 可为 `None`（无上限）或正整数（adapter 硬上限）；不允许 `0`。
  - 强制要求 adapter 实现 `get_portfolio_summary()`；不实现 → 启动时由 factory 校验失败（`create_broker(kind="paper-sim")` raise `BrokerConfigError`）。
- `supports_concurrent_orders=True` 时 caller 可以 `await asyncio.gather(adapter.place_order(o1), adapter.place_order(o2))`；adapter 必须在内部保证 idempotency（per ADR-001 v2 implementation notes shared-account safety + ADR-008 IM-5 customTag）。

### 2.3 现有 adapter 默认值（不变）

`TVPaperBrokerAdapter._CAPS` 当前是：

```python
_CAPS = BrokerCapabilities(
    supports_modify_order=False,
    supports_partial_close=False,
    supports_trailing_sl=False,
)
```

加新字段后等价于：

```python
_CAPS = BrokerCapabilities(
    supports_modify_order=False,
    supports_partial_close=False,
    supports_trailing_sl=False,
    supports_multi_instrument=False,   # 新字段，default False，行为不变
    supports_concurrent_orders=False,  # 新字段，default False，行为不变
    max_concurrent_positions=None,     # 新字段，default None，行为不变
)
```

INN-EXEC 落地时**不要求**修改 `tv_paper.py` 显式传新字段（用 default 即可），但建议在 `_CAPS` 显式写出三个新字段以便 grep。

### 2.4 capability 与 9-method 的关系

| 9-method | 受 capability 影响？ |
| --- | --- |
| `capabilities` | 自身不受 capability 影响（property）。 |
| `place_order` | 受 `supports_concurrent_orders`（仅约束并发，不影响单次签名）。 |
| `cancel_order` | 不受新 capability 影响（继承 ADR-001 v2 Shared-Account Safety Policy）。 |
| `get_positions` | 不受新 capability 影响；但 multi-instrument adapter 返回的 list 长度可能 > 1。 |
| `get_orders` | 同上。 |
| `flatten_all` | 不受新 capability 影响；继承 Shared-Account Safety Policy（即使 multi-instrument 也只动 adapter 自己登记的订单）。`symbol` 参数语义在 `supports_multi_instrument=True` 下变得有意义（按 symbol 过滤），`False` 下退化为 "全 flatten"（与原行为一致）。 |
| `health_check` | 不受新 capability 影响；multi-instrument adapter 的 `details` 字段建议加 `instruments_subscribed: list[str]`。 |
| `modify_order` | 仅受 `supports_modify_order` 控制（已 frozen）。 |
| `partial_close` | 仅受 `supports_partial_close` 控制（已 frozen）。 |
| `close_position` | 不受新 capability 影响；继承 Shared-Account Safety Policy。 |

新增的第 10 method `get_portfolio_summary` 由 `supports_multi_instrument` 控制，详 §4。

---

## 3. 三个 Adapter Profile 的 Capability Matrix

### 3.1 `paper-sim` profile （Phase 3 `InternalPaperBrokerAdapter`，Stage B）

**目标**：纯代码撮合（in-process matching engine），驱动来源于 closed-bar `ClosedBarSource` 流；**multi-instrument**，每个 symbol 由 `InstrumentSpec` lookup 给定 tick_size / tick_value / point_value；用作 backtest / regression / paper-live 24h e2e（per `docs/m2/systemd_and_paper_live_acceptance_contract.md`）的 execution 端。

**Capability default 值**：

| capability | value | 理由 |
| --- | --- | --- |
| `supports_modify_order` | `True` | 撮合在内存可任意改单（Stage B 实现一并落地）。 |
| `supports_partial_close` | `True` | 撮合可拆量（Stage B M2 多档 TP 必需）。 |
| `supports_trailing_sl` | `False` (v0) → `True` (v1) | v0 撮合不引入 trailing；trailing SL 与 monitor 解耦走 `OrderIntent.metadata` CCR（per risk_layer §17 placeholder），ADR / spec 同步 accept 后 turn-on。 |
| `supports_multi_instrument` | `True` | 核心目标 — multi-instrument 撮合是 paper-sim profile 的 raison d'être。 |
| `supports_concurrent_orders` | `True` | 撮合队列在 asyncio loop 内部排序，caller 可并发 `place_order`。 |
| `max_concurrent_positions` | `None` | 无 adapter 硬上限；上限由 Risk Engine `max_concurrent_risk_pct` / `max_open_positions` enforce。 |

**InstrumentSpec 驱动**（multi-instrument 落地的关键）：

- 撮合内核接 `InstrumentRegistry: Mapping[str, InstrumentSpec]`（接口签名留给 INN-EXEC-PS-A）；caller 在 factory 构造时显式传入或从 `config/instruments.yaml`（future）读取。
- `place_order(Order(symbol="MNQ", ...))` → adapter 查 `registry["MNQ"]` → `InstrumentSpec(tick_size=0.25, tick_value_dollars=0.50)` → tick rounding / fill price normalize / point_value 算 P&L。
- 未注册 symbol → `BrokerOrderError("instrument not registered: <symbol>")`；不静默用 MNQ default（fail-closed，与 Risk Engine §10 `point_value missing → needs_review` 对齐）。
- `get_portfolio_summary` 的 per-symbol breakdown 用 registry 查 `point_value_dollars` 算 unrealized PnL（详 §4.4）。

**Scope 边界**（INN-EXEC-PS-A 落地参考）：

- 写域：`src/ict_trader/adapters/broker/internal_paper.py`（新建）+ `src/ict_trader/adapters/broker/instruments.py`（新建，`InstrumentRegistry` 与 lookup utils）+ `src/ict_trader/adapters/broker/factory.py`（`create_broker(kind="internal", ...)` 从 NotImplementedError 升级到真正构造）。
- **不写**：撮合算法细节（滑点 / 延迟 / queue priority）— 留给 Phase 3 kickoff ADR（ADR-005 placeholder）；本 spec 仅锁住 capability 与 Protocol conformance。
- **不写**：`InstrumentSpec` registry 的持久化 / config 文件 schema — 留给 INN-EXEC-PS-B + production_tech_stack 同步修订。

**与现有 `setup_engine/simulator.py::SetupSimulator` 的关系**：

- 当前 `SetupSimulator` 是**单 instrument 单 setup** 的状态机驱动 P&L 模拟器（per `setup_engine/simulator.py` v0 contract），**不是** `BrokerAdapter`。
- M2 paper-sim profile 的 `InternalPaperBrokerAdapter` **不**复用 `SetupSimulator` 内核，而是 **同 `InstrumentSpec` 抽象**（`src/ict_trader/setup_engine/models.py::InstrumentSpec` v0 已 frozen）— 撮合内核独立实现，但 InstrumentSpec lookup 与 `SetupSimulator.simulate(instrument: InstrumentSpec)` 共享同一份数据结构。
- 之后 `SetupSimulator` 是否退役 / 与 `InternalPaperBrokerAdapter` 合并由 Phase 3 ADR-005 决议；本 spec 不预设。

### 3.2 `tv-mcp` profile （Phase 1-2 `TVPaperBrokerAdapter`，Stage A）

**目标**：现有 ADR-001 v2 Stage A 的 PILOT adapter；TV Desktop UI + MCP CDP；只承担 PILOT 验证，不承担 24h 无人值守生产。

**Capability default 值**：

| capability | value | 理由 |
| --- | --- | --- |
| `supports_modify_order` | `False` | TV UI 无干净的 modify path；走 cancel + replace。 |
| `supports_partial_close` | `False` | TV UI 无 partial close 控件原语；M2 多档 TP 不走 TV。 |
| `supports_trailing_sl` | `False` | 同上。 |
| `supports_multi_instrument` | `False` | TV Desktop 单 tab 单图表，自动化切 symbol 会与 Patrick 手动操作冲突（ADR-001 v2 Shared-Account Safety Policy 引申）；`tab_new` 多 tab 优化是 Stage C-agg 方向，未实施。 |
| `supports_concurrent_orders` | `False` | "place order" dialog 是 TV UI 单例；并发 click 必然 race。 |
| `max_concurrent_positions` | `None` | 单 instrument 下 `max_concurrent_positions=None` 等价于 `1`（adapter 不强制 cap，由 Risk Engine 限制）；**不**写成 `1` 是为了让 caller 看到"adapter 不主动限制 position 数"。 |

**Scope 边界**（INN-EXEC-TV-* 落地参考）：

- 写域（INN-154 不写）：`src/ict_trader/adapters/broker/tv_paper.py` `_CAPS` 显式写出三个新字段（可选，default OK）；`src/ict_trader/adapters/broker/js/place_order.js` + `tradingview-mcp` (Node) tool 集合的 `get_positions` / `flatten_all` 完整化留给 Stage C INN-EXEC-TV-Pos（独立 issue）。
- **不写**：MCP server Node 侧 tool 完整化（Stage C 独立 issue）。

**为什么不在 Stage A 升级 multi-instrument**：TV UI 自动化的稳定性与 shared-account 风险已经是 PILOT 唯一 acceptable 上限；引入 multi-symbol 会把 chart_set_symbol race 与 Patrick 手动操作的冲突放大到无法 acceptance。

### 3.3 `external` profile （future Tradovate / ProjectX，Stage C，pending ADR-008）

**目标**：占位 spec，让本 spec 成为"未来 Tradovate / ProjectX 实施的 capability matrix 入口"，**不**预判 ADR-008 D1-D4 决议。

**Capability default 值（占位 — D1-D4 决议后由 ADR-008 / ADR-001 v3 锁死）**：

| capability | tentative value | 理由 / 未决 |
| --- | --- | --- |
| `supports_modify_order` | `True` | Tradovate / ProjectX REST 都支持 ModifyOrderRequest（ProjectX 限 size/price，per ADR-008 §IM-1.1）。 |
| `supports_partial_close` | `True` | 两家 REST 都支持 partialCloseContract（per ADR-008 IM-1.5 / Tradovate REST docs）。 |
| `supports_trailing_sl` | `False` (v0) → 待决 | Tradovate trailing 由 broker server 端支持；ProjectX 文档未明示 — caveat-3 / caveat-4 同步。conservative default 为 `False`，CCR 走入 v1+。 |
| `supports_multi_instrument` | `True` | 两家 broker 账户都允许 multi-symbol 持仓。 |
| `supports_concurrent_orders` | `True` | REST + customTag idempotency（per ADR-008 IM-5）；前提 adapter 内部 in-flight set 实现到位。 |
| `max_concurrent_positions` | `None` (Tradovate) / `int` (ProjectX prop firm 限制) | Tradovate retail 无 adapter 层硬上限；ProjectX 走 prop firm 评估时受 max position size / max daily loss 约束 — 由 `BrokerAdapter` 启动校验拉 `searchAccounts.maxPositions` 写到 `_CAPS.max_concurrent_positions`。 |

**Scope 边界**（INN-EXEC-PX-* / INN-EXEC-TV-Tradovate-* 落地参考）：

- 写域：`src/ict_trader/adapters/broker/projectx.py`（新建，pending ADR-008 accept）/ `src/ict_trader/adapters/broker/tradovate.py`（新建，pending ADR-001 v3）/ factory 注册。
- **不写**：本 spec 不锁 D1-D4；具体实现细节 / customTag / SignalR / token / sandbox 校验等已在 ADR-008 §IM 段锁定，本 spec 仅引用。

**Trigger condition**（external profile capability 实施前置）：

1. ADR-008 改 Status: Accepted（任一分支 A / B / C）；或同等 Tradovate 决议 ADR-001 v3。
2. Patrick 显式 dispatch INN-EXEC-PX-A / INN-EXEC-Tradovate-A scaffolding issue。
3. 本 spec §3.3 capability matrix 行为该 issue 的 PR review 时被 architecture-lead 显式确认（`Activity Actor: ict-architecture-lead` review comment 含 capability lock 表）。

未达成上述 3 条前，`create_broker(kind="projectx")` / `create_broker(kind="tradovate")` 必须 raise `NotImplementedError("Stage C scope; pending ADR-008 / ADR-001 v3 decision")`，与现有 factory `kind="internal"` / `kind="tradovate"` 保持一致。

### 3.4 Profile 与 ADR-001 v2 Stage 映射

| profile | ADR-001 v2 Stage | Phase | factory `kind` | 当前实施状态 |
| --- | --- | --- | --- | --- |
| `tv-mcp` | Stage A | Phase 1-2 | `tv_paper` | 已实施 (`tv_paper.py`) |
| `paper-sim` | Stage B | Phase 3+ | `internal` | NotImplementedError；INN-154 后由 INN-EXEC-PS-* 实施 |
| `external` (Tradovate) | Stage C | Phase 13+ | `tradovate` | NotImplementedError；pending ADR-001 v3 |
| `external` (ProjectX) | Stage C alt | Phase 13+ | `projectx` | NotImplementedError；pending ADR-008 |

---

## 4. Portfolio Aggregation Hook

### 4.1 新增方法签名

在 `src/ict_trader/adapters/broker/base.py::BrokerAdapter` 末尾**追加**第 10 method（不动 9 method 签名）：

```python
@abstractmethod
async def get_portfolio_summary(self) -> PortfolioSummary: ...
```

`@abstractmethod` 在 `Protocol` 上仍然要求 `@runtime_checkable` 验证；`isinstance(adapter, BrokerAdapter)` 检查包含此方法。

**Capability gating**：

- `adapter.capabilities.supports_multi_instrument == False` → caller 调用 `get_portfolio_summary()` 必须直接得到 `BrokerCapabilityError("multi-instrument not supported by this adapter")`，**不**返回 single-symbol 退化值。
- `adapter.capabilities.supports_multi_instrument == True` → adapter 必须实现，不允许 raise `NotImplementedError`。
- adapter 实现可选 strategy：(a) `_CAPS.supports_multi_instrument=False` 的 adapter 直接 raise（`tv_paper.py` 与现有 single-instrument adapter 走这条路）；(b) capability=True 的 adapter（`internal_paper.py` / `projectx.py` / `tradovate.py`）实现真实拉取。

### 4.2 `PortfolioSummary` 数据结构

落在 `src/ict_trader/adapters/broker/models.py`（与 `BrokerCapabilities` / `Order` 同文件）：

```python
class PortfolioSymbolBreakdown(BaseModel):
    """Per-symbol open-position aggregation row in PortfolioSummary."""

    model_config = ConfigDict(frozen=True)

    symbol: str
    side: PositionSide  # long | short （flat 不出现在 breakdown 中）
    qty: Decimal
    avg_price: Decimal | None  # broker 已知则填，否则 None（与 Position.avg_price 对齐）
    unrealized_pnl: Decimal | None  # broker 已知则填，否则 None
    point_value_dollars: Decimal | None  # InstrumentSpec.point_value_dollars 复用
    raw: dict[str, Any] | None = None  # adapter-private evidence reference; 不进 contract


class PortfolioSummary(BaseModel):
    """Adapter-side multi-instrument portfolio snapshot.

    Adapter-private read-only snapshot. NOT a contract entity:
        - 不进 OrderIntent / ExecutionReport / PositionState / TradeReview 字段
        - 仅由 Risk Engine / Scheduler / observability layer 通过 BrokerAdapter
          .get_portfolio_summary() 拉取
        - 失效策略 = adapter 自管 in-memory cache，TTL 见 §4.5
    """

    model_config = ConfigDict(frozen=True)

    # Aggregated facts
    total_unrealized_pnl: Decimal | None
    # Sum of breakdown unrealized_pnl. None when ANY breakdown row's
    # unrealized_pnl is None (fail-closed; caller must not assume 0).

    per_symbol: list[PortfolioSymbolBreakdown]
    # 0..N entries; one per symbol with non-flat position. Empty list = no
    # open positions (NOT an error).

    open_positions_count: int
    # len(per_symbol). Redundant but cheap to read; caller can validate.

    total_concurrent_risk_pct: Decimal | None
    # Optional: sum(max_loss_per_symbol) / account_equity * 100 when adapter
    # has authoritative account_equity (e.g. ProjectX TradingAccountModel
    # .balance, Tradovate equivalent). None for adapters that don't pull
    # account_equity (paper-sim defaults None; caller's RiskEngine joins
    # with its own AccountState.account_equity to compute).

    max_concurrent_positions_remaining: int | None
    # capabilities.max_concurrent_positions - open_positions_count when the
    # cap is set; None when the cap is None.

    snapshot_at: datetime
    # Wall-clock UTC of when adapter computed this snapshot.

    raw_ref: EntityRef | None = None
    # Optional adapter-local sanitized evidence pointer (kind="portfolio_snapshot",
    # context="broker_adapter") for audit / TradeReview reference; not
    # required to populate.
```

### 4.3 字段语义与不变量

1. **`total_unrealized_pnl` fail-closed**：任意 breakdown row 的 `unrealized_pnl is None` → `total_unrealized_pnl = None`。caller 不允许把 None 视作 0；Risk Engine 在 `daily_loss_state` 计算时收到 None 走 `needs_review`（per risk_layer §9）。
2. **`per_symbol` 排序**：按 `symbol` 字典序升序排列，确定性输出（便于 unit test diff、observability 上展示稳定）。
3. **`open_positions_count` 与 `per_symbol` 一致**：caller 可断言 `len(per_symbol) == open_positions_count`；adapter 不允许返回不一致组合。
4. **`total_concurrent_risk_pct` 计算口径**：仅当 adapter 拉到 broker 端 authoritative `account_equity`（例如 ProjectX `searchAccounts.balance`）才计算 `sum_i(qty_i * sl_distance_i * point_value_dollars_i) / account_equity * 100`；否则 `None`。计算时 `sl_distance_i` 来自 adapter 私域订单簿（adapter 知道每个 open position 的 SL 价 — 因为它自己 place 的 bracket）。**这是 adapter 的 best-effort，不替代 Risk Engine**：Risk Engine 仍以 `AccountState.current_concurrent_risk_amount` 为准（caller 累加）；本字段是 sanity cross-check + observability。
5. **`max_concurrent_positions_remaining` 单调**：caller 可基于该字段提前 short-circuit 不必要的 risk evaluation（"adapter 已满，连提交都不必"）；adapter 必须保证该字段与 `capabilities.max_concurrent_positions` / `len(per_symbol)` 实时一致。
6. **`snapshot_at` 时区**：必须 timezone-aware UTC `datetime`；与 ExecutionReport `reported_at` / `filled_at` 一致。
7. **`raw_ref` 边界**：可选 `EntityRef(kind="portfolio_snapshot", context="broker_adapter", id=<adapter-local snapshot id>)`；adapter 内部决定是否实质化（filesystem / sqlite 缓存 / nothing）。**不允许** raw_ref 指向 broker raw payload；遵守 contracts.md §6.5.1 broker projection boundary。

### 4.4 `paper-sim` profile 实施口径

```python
# src/ict_trader/adapters/broker/internal_paper.py (INN-EXEC-PS-A 落地)
async def get_portfolio_summary(self) -> PortfolioSummary:
    # 1. snapshot 内部撮合 ledger（不调外部）
    rows: list[PortfolioSymbolBreakdown] = []
    for symbol, ledger in sorted(self._positions.items()):
        if ledger.side == PositionSide.FLAT:
            continue  # flat 不出现在 breakdown
        spec = self._instruments.get(symbol)  # InstrumentSpec lookup
        if spec is None:
            raise BrokerOrderError(f"instrument not registered: {symbol}")
        unrealized = self._compute_unrealized(ledger, spec)  # 用最近一根 closed bar
        rows.append(PortfolioSymbolBreakdown(
            symbol=symbol,
            side=ledger.side,
            qty=ledger.qty,
            avg_price=ledger.avg_price,
            unrealized_pnl=unrealized,
            point_value_dollars=spec.point_value_dollars,
        ))
    total = sum((r.unrealized_pnl for r in rows), Decimal(0)) if all(r.unrealized_pnl is not None for r in rows) else None
    return PortfolioSummary(
        total_unrealized_pnl=total,
        per_symbol=rows,
        open_positions_count=len(rows),
        total_concurrent_risk_pct=None,  # paper-sim 不知 account_equity
        max_concurrent_positions_remaining=None,  # paper-sim 无硬上限
        snapshot_at=datetime.now(UTC),
        raw_ref=None,  # 可选
    )
```

要点：
- `_positions` 由撮合内核维护；`get_portfolio_summary` **read-only**，不锁定撮合。
- `_instruments: InstrumentRegistry` 由 factory 时注入；查询失败 → fail-closed。
- `_compute_unrealized` 用最近 closed bar 的 close 价（来自 `ClosedBarSource`，per §5）— 注意这与 `Position.unrealized_pnl` 来源一致。
- 不调 `get_positions()`（避免循环）；直接访问内核 ledger。

### 4.5 Caching / TTL

- `tv-mcp` profile：`supports_multi_instrument=False` → 直接 raise `BrokerCapabilityError`，无 cache 概念。
- `paper-sim` profile：每次调用走 in-memory ledger，**不缓存**（O(N) symbols，<<1ms）；不读外部 cache。
- `external` profile（future）：
  - default TTL = `1.0` 秒（per-call），实现 = adapter 内部 `_portfolio_cache: tuple[PortfolioSummary, monotonic_at] | None`；调用时 monotonic_clock 检查；过期 → 重新拉 broker（REST `searchOpenPositions` / SignalR snapshot）。
  - TTL 可由 adapter config 覆盖；但**不允许超过** 5 秒（fail-closed — Risk Engine 决策不能基于 stale 5+ 秒的 portfolio）。
  - 不引入 Redis（per v4 drop-Redis directive）。
  - 强制刷新接口：caller 可调 `await adapter.get_portfolio_summary()` 不带 force_refresh 参数；如果 caller 需要强刷，先调 `get_positions()` 触发 adapter 内部 cache invalidate（adapter 自己关联 — INN-EXEC 落地约定）；本 spec **不**新增 `force_refresh: bool` 参数（保持签名最小）。

### 4.6 与 RiskEngine 的接线

per `docs/m2/risk_layer_contract.md` v1：

- `RiskEngine.evaluate(candidate, snapshot, account_state, current_open_positions)` 不接收 `PortfolioSummary` — 仍以 `AccountState.current_concurrent_risk_amount` / `open_positions_count` 为准；这两个字段由 caller (`paper-run` daemon) 维护。
- caller 可以**额外**在每次 `evaluate` 前调 `await adapter.get_portfolio_summary()` 做 sanity cross-check：
  - `summary.open_positions_count` vs `account_state.open_positions_count` 一致 → OK；不一致 → emit warning metric `risk_engine_account_state_drift_total{symbol="<...>"}`（不直接 reject，避免单点 broker 抖动 → 全 reject）。
  - `summary.total_unrealized_pnl` 用作 daily loss 计算的 cross-check（与 closed PnL 累加汇总对账）。
- 不进 RiskDecision contract 字段（per §1.3 不变量）。

---

## 5. `ClosedBarSource` Protocol 收口

### 5.1 现状回顾

代码层：

- `src/ict_trader/data_pipeline/source/local_historical.py::LocalHistoricalCandleSource`（已实施）— 历史 sanitized slice CSV → `LocalHistoricalReplayBar`（`ClosedBarSourceStep` 子类）。
- `src/ict_trader/data_pipeline/source/recorded_external.py::RecordedExternalCandleSource`（已实施）— 第二份历史 source，复用 manifest 抽象。
- `src/ict_trader/replay/closed_bar_adapter.py::async_m1_closed_bar_inputs_from_source_steps`（已实施）— `AsyncIterable[ClosedBarSourceStep] -> AsyncIterable[M1ClosedBarInput]` 桥。
- `src/ict_trader/replay/runner.py::M1BarDrivenRunner.run_pseudo_live_async`（已实施）— 主链路消费方，只看 `M1ClosedBarInput`。

Spec 层：

- `docs/m2/recorded_live_data_contract.md` §9.2 已锁 `ClosedBarSource` Protocol（`runtime_checkable`，单方法 `iter_closed_bar_steps()`）；**未实施**新文件 `src/ict_trader/data_pipeline/source/closed_bar_source.py`（INN-EXEC-RL3 待落）。
- `RecordedLiveCandleSource`（INN-EXEC-RL3 待落）— 同 RL spec §4 / §6 锁定从 PG 读 closed bars 实现。
- 未来 `LiveCandleSource`（Tradovate / Databento / ProjectX，INN-EXEC-Live-* 待落）— RL spec §9.1 已锁住"必须实现同 Protocol"。

### 5.2 本 spec 收口规则（**enforce 由本 spec 锁，不再 by individual source spec 各自重申**）

1. **唯一 Protocol = `ClosedBarSource`**：`docs/m2/recorded_live_data_contract.md` §9.2 的 Protocol 是消费侧唯一入口；本 spec 接受其作为事实来源，不重新定义 Protocol。
2. **三 source 实现 conformance 要求**：

| source 实现 | 文件路径 | conformance 要求 |
| --- | --- | --- |
| `LocalHistoricalCandleSource` | `src/ict_trader/data_pipeline/source/local_historical.py` | INN-EXEC-RL3 落 `iter_closed_bar_steps()` thin wrapper（1 行复用 `iter_bars()`），过 `isinstance(..., ClosedBarSource)` runtime check。 |
| `RecordedExternalCandleSource` | `src/ict_trader/data_pipeline/source/recorded_external.py` | 同上 — INN-EXEC-RL3 同 PR 加 `iter_closed_bar_steps()` thin wrapper。 |
| `RecordedLiveCandleSource` | `src/ict_trader/data_pipeline/source/recorded_live.py`（INN-EXEC-RL3 新建） | 直接实现 Protocol（`iter_closed_bar_steps` 是其原生方法）。 |
| `LiveCandleSource` | `src/ict_trader/data_pipeline/source/live/<vendor>.py`（future） | 直接实现 Protocol；CCR + spec 同步 — Tradovate / Databento / ProjectX 落地 issue 时 architecture-lead review 必检。 |

3. **消费方不区分 source 类型**：
   - `M1BarDrivenRunner.run_pseudo_live_async()` 只看 `AsyncIterable[M1ClosedBarInput]`；不允许下行 isinstance branch。
   - paper-sim execution / setup engine / Bias / Confluence / Risk / Order 链路任何阶段不允许写"如果是 LiveCandleSource 则 ..."的代码。
   - source-specific behavior（pacing / dataset_id / source_id）应该只在 source 实现内部消化或通过 `ClosedBarSourceStep.metadata` 字段流转，**不**在消费侧分支。
4. **Pacing 是 source 实现私域**：`real_time` / `accelerated` / `as_fast_as_possible` 三种 pacing per RL spec §1.1.4 — source 内部以 `PacingClock` / `asyncio.sleep` 决定 yield 节奏，消费方不感知。
5. **`ClosedBarSource` 不耦合 broker**：`LiveCandleSource` 即使来自 broker WS（Tradovate / ProjectX），它**仍是 candle source**，不是 BrokerAdapter；在 architecture 上严格分离 — broker 负责订单 / 持仓，candle source 负责 bar stream。同一 vendor adapter（例如 Tradovate）会同时 expose 两个抽象（`TradovateBrokerAdapter` 实现 `BrokerAdapter`，`TradovateLiveCandleSource` 实现 `ClosedBarSource`），但代码上是**两个 class**，避免 god object。

### 5.3 与本 spec 其他 §的 cross-link

- §3.1 paper-sim profile 的 `_compute_unrealized` 用"最近 closed bar"算 unrealized PnL — 这根 bar 来自当前 active `ClosedBarSource`（caller 注入）；adapter 不直接订阅 source，由 daemon scheduler 推送给 adapter（避免 broker / data 路径耦合）。具体推送机制（method 调 `adapter.on_closed_bar(bar)` 还是 broker 内部 subscribe）留给 Phase 3 ADR-005 决议；本 spec 不锁。
- §4.4 portfolio summary 的 `unrealized_pnl` 字段语义在三个 profile 下统一：基于 `latest_close_price`（来自 `ClosedBarSource`），不基于 broker tick / DOM mid（避免 multi-source 跳值导致 PnL 抖动）。
- §6 capability gating 不影响 candle source（candle source 不走 BrokerAdapter Protocol）；但 `capabilities.supports_multi_instrument=True` 的 broker adapter 假设有"多 symbol 的 bar stream 可用"— 即 caller 必须为每个 symbol 注入对应 `ClosedBarSource`（multi-instrument paper-sim 用 `Mapping[str, ClosedBarSource]`，INN-EXEC-PS-A 落实）。

### 5.4 引入"链路同源"不变量（Architecture Debt 收口）

把以下三条加入 architecture invariant set（与 `docs/m1/contracts.md` §8 Forbidden Data Paths 同等地位，但归属 m2/broker scope）：

> **同源不变量 1**：候选 setup / Risk evaluation / Order projection / Execution report 在 historical replay / recorded-live replay / future live broker 三种 source 上必须**字节等价**（除时区 / wall-clock / `dataset_id` / `source_id` 元数据外）；任何 source-specific divergence 必须先走 CCR。

> **同源不变量 2**：`M1BarDrivenRunner` 主路径与 paper-sim execution 主路径在三种 source 上是**同一份代码**；不允许任何"if recorded_live: ... else: ..." 分支。新加 source 类型必须 PR review 显式确认无主路径分支。

> **同源不变量 3**：消费方对 source 的依赖**只**通过 `ClosedBarSource` Protocol；不允许 import source 实现的具体 class 做 type narrow（`isinstance(src, RecordedLiveCandleSource)` 这类代码不允许出现在 `M1BarDrivenRunner` / `setup_engine` / `risk_engine` / `execution_engine` 任何 main path 文件中，allow 在 test fixture / observability 中）。

这些不变量将在 INN-EXEC-RL3 PR review 与 future live broker 引入 PR review 时由 architecture-lead 显式核查；违反 → reject merge + 起 CCR。

---

## 6. Capability Gating 强制规则

### 6.1 调用前查 capability

caller（Risk Engine / Scheduler / order_engine / observability）调用任何 capability-gated 方法前必须先查 `adapter.capabilities`：

```python
caps = adapter.capabilities  # 同步 property；O(1) 读
if not caps.supports_multi_instrument:
    # 不调用 get_portfolio_summary()
    return None
summary = await adapter.get_portfolio_summary()
```

不允许 try / except 当 capability 检查（即"先 try 再失败"）：因为某些 adapter 可能在 capability=False 时返回空值 / 退化值，而不是 raise — 这违反 fail-closed 原则。

### 6.2 capability=False 时方法行为

| 方法 | capability=False 时行为 |
| --- | --- |
| `modify_order` | raise `BrokerCapabilityError("modify_order not supported; check supports_modify_order")`，包含字符串 `"Phase 6"` 或 `"Stage C"`（per ADR-001 v2 constraint #3）。 |
| `partial_close` | 同上。 |
| `get_portfolio_summary` | raise `BrokerCapabilityError("multi-instrument not supported; check supports_multi_instrument")`，包含字符串 `"Stage B"` 或 `"INN-154"`（便于 grep 当 milestone marker）。 |
| 其他 9-method | 不受新 capability 影响；按原行为执行。 |

### 6.3 capability=True 时实现要求

| 方法 | capability=True 时要求 |
| --- | --- |
| `modify_order` / `partial_close` / `get_portfolio_summary` | 必须真实实现，不允许 raise `NotImplementedError`；**实现失败**（broker 拒绝 / 网络错误）应 raise `BrokerOrderError` / `BrokerConnectionError`，**不**降级为 `BrokerCapabilityError`。 |

`BrokerCapabilityError` 与 `BrokerOrderError` / `BrokerConnectionError` 的语义差异由 `src/ict_trader/adapters/broker/base.py` 已定义；本 spec 不改类层级。

### 6.4 capability 在运行时是否可变

**不**允许：`capabilities` 是 `frozen=True` model + `@property`，adapter 实例化后**不变**。如果 adapter 启动时通过 broker REST 检测到账户 cap (e.g. ProjectX prop firm `maxPositions=5`) 需要写入 `max_concurrent_positions`，必须在 `__init__` 完成 before exposing；`async def health_check()` 期间不允许动态改 capability。

如果 broker 中途变更 cap（罕见，e.g. prop firm 升级账户），adapter 应该 raise `BrokerError("capability shift detected; restart required")`；caller 看到该错误的处理 = restart daemon。

### 6.5 caller 侧防御代码示例

```python
async def evaluate_with_portfolio_cross_check(
    adapter: BrokerAdapter,
    candidate: TradeCandidate,
    snapshot: MarketStateSnapshot,
    account_state: AccountState,
    open_positions: list[Position],
) -> RiskDecision:
    decision = await risk_engine.evaluate(candidate, snapshot, account_state, open_positions)

    # cross-check (best-effort; doesn't block decision)
    if adapter.capabilities.supports_multi_instrument:
        try:
            summary = await adapter.get_portfolio_summary()
            if summary.open_positions_count != account_state.open_positions_count:
                logger.warning(
                    "account_state drift: adapter=%d account_state=%d",
                    summary.open_positions_count,
                    account_state.open_positions_count,
                )
                # NOT rejecting; just observability
        except BrokerCapabilityError:
            pass  # capability flipped between query and call (shouldn't happen but safe)

    return decision
```

---

## 7. Test 矩阵（INN-EXEC PR 必含）

### 7.1 BrokerCapabilities 扩字段 unit test

- `test_broker_capabilities_default_values`：`BrokerCapabilities()` default 值断言。
- `test_broker_capabilities_immutable`：`frozen=True` 验证（assignment raise）。
- `test_broker_capabilities_field_constraints`：`supports_multi_instrument=False` + `max_concurrent_positions=5` 是否合法 / `supports_multi_instrument=True` + `max_concurrent_positions=0` 是否合法（per §2.2）。

### 7.2 三 profile 的 capability matrix conformance test

每个 profile 实施 PR 必须含：

```python
# tests/test_broker_<profile>_capabilities.py
def test_<profile>_capabilities_match_spec():
    adapter = build_<profile>_adapter(...)
    caps = adapter.capabilities
    assert caps.supports_modify_order == <expected_per_spec>
    assert caps.supports_partial_close == <expected_per_spec>
    assert caps.supports_trailing_sl == <expected_per_spec>
    assert caps.supports_multi_instrument == <expected_per_spec>
    assert caps.supports_concurrent_orders == <expected_per_spec>
    assert caps.max_concurrent_positions == <expected_per_spec>

def test_<profile>_implements_broker_adapter_protocol():
    adapter = build_<profile>_adapter(...)
    assert isinstance(adapter, BrokerAdapter)  # runtime_checkable
```

### 7.3 `get_portfolio_summary` test

`paper-sim` profile (capability=True)：

- `test_get_portfolio_summary_empty`：无 open position → `per_symbol=[]`, `open_positions_count=0`, `total_unrealized_pnl=Decimal("0")`（`sum([], 0) == 0`，all([]) is True）。
- `test_get_portfolio_summary_single_symbol`：1 个 long position → 1 行 breakdown，`total_unrealized_pnl` 与单行一致。
- `test_get_portfolio_summary_multi_symbol`：3 个 symbol（如 NQ / MNQ / MGC）→ 3 行 breakdown，按字典序排序。
- `test_get_portfolio_summary_unknown_unrealized`：1 个 symbol unrealized=None → `total_unrealized_pnl=None`（fail-closed）。
- `test_get_portfolio_summary_max_concurrent_positions_remaining`：cap=None → remaining=None；cap=5 / open=2 → remaining=3。
- `test_get_portfolio_summary_snapshot_at_utc`：`snapshot_at` 是 timezone-aware UTC `datetime`。

`tv-mcp` profile (capability=False)：

- `test_tv_paper_get_portfolio_summary_raises`：调用 → `BrokerCapabilityError` containing `"Stage B"` 或 `"INN-154"`。

### 7.4 ClosedBarSource Protocol conformance test

INN-EXEC-RL3 PR：

- `test_local_historical_candle_source_implements_protocol`：`isinstance(LocalHistoricalCandleSource(...), ClosedBarSource)` is True。
- `test_recorded_external_candle_source_implements_protocol`：同上。
- `test_recorded_live_candle_source_implements_protocol`：同上。

future `LiveCandleSource` PR：

- `test_<vendor>_live_candle_source_implements_protocol`：同上。

### 7.5 同源不变量 regression test

- `test_m1_runner_no_source_specific_branches`：grep `M1BarDrivenRunner` 主文件不含 `isinstance(..., RecordedLiveCandleSource)` / `isinstance(..., LocalHistoricalCandleSource)` / `isinstance(..., LiveCandleSource)` 等 narrow 检查（用 `ast` parse 而非 string match，避免 comment / docstring 误伤）。

---

## 8. INN-EXEC 切分（Main Session Claude 在本 PR merge 后派）

> 本 spec 不直接开 issue；以下是 dispatch 路径建议，Main Session Claude 在 INN-154 PR merge 后按需切分。

| INN-EXEC | Owner | 写域 | 内容 | 前置 |
| --- | --- | --- | --- | --- |
| INN-EXEC-PS-A | `ict-trading-flow` | `src/ict_trader/adapters/broker/internal_paper.py` + `instruments.py` + `factory.py` 改 | InternalPaperBroker scaffolding + 9 method + multi-instrument ledger + InstrumentRegistry + capabilities matrix per §3.1 | 本 spec merge + Phase 3 ADR-005 (matching algo) accepted |
| INN-EXEC-PS-B | `ict-trading-flow` | InternalPaperBroker `get_portfolio_summary` impl + cache strategy + InstrumentRegistry config schema | `get_portfolio_summary` 落地 + test 矩阵 §7.3 | -A done |
| INN-EXEC-PS-C | `ict-qa-replay` | tests/ + acceptance fixture | InternalPaperBroker 多品种 acceptance test（NQ + MGC + MNQ 同 daemon 跑通） | -B done |
| INN-EXEC-RL3 | `ict-trading-flow` | `src/ict_trader/data_pipeline/source/closed_bar_source.py` (新) + `recorded_live.py` + `local_historical.py` thin wrapper | ClosedBarSource Protocol 落地 + RecordedLiveCandleSource impl + 3 source conformance test per §7.4（已 RL spec §10.3 锁，本 spec §5 同步） | RL spec merge + 本 spec merge |
| INN-EXEC-PX-A..I | `ict-broker-research` / `ict-trading-flow` | `src/ict_trader/adapters/broker/projectx.py` 等 | ProjectX adapter 实施（ADR-008 §IM） | ADR-008 accepted + 本 spec merge |
| INN-EXEC-Tradovate-A..I | `ict-trading-flow` | `src/ict_trader/adapters/broker/tradovate.py` 等 | Tradovate adapter 实施 | ADR-001 v3 accepted + 本 spec merge |
| INN-EXEC-TV-Pos | `ict-trading-flow` | `tradingview-mcp` Node 侧 + `tv_paper.py` | TV `get_positions` / `flatten_all` Node tool 完整化 | Stage C-agg 决策 |

---

## 9. CCR Drafts（本 spec 引出但不 accept）

### 9.1 CCR-draft-Broker-PortfolioSummary-1

**Subject**：`PortfolioSummary` / `PortfolioSymbolBreakdown` 是否进入 M1 contract 字段。

**当前选项**：
- A（本 spec 推荐）：保持 adapter 私域 Pydantic shape，**不进** contracts.md；caller 通过方法调用拉取。
- B：进 `docs/m1/contracts.md` §6.5.1 broker projection boundary 作为 sanity snapshot 字段（例如 `RiskDecision.portfolio_snapshot_ref` 指向 sanitized `PortfolioSummary`）。

**Recommended**：A — portfolio summary 是 adapter read-only 视角，与 contract entity 流不在同一时间维度（Risk Engine 决策时拉取一次，不沉淀），进 contract 反而引入不必要的 schema migration。

**Trigger**：当 multi-account governance 出现（v2 Risk Engine）时重审。

### 9.2 CCR-draft-Broker-Capability-StageC

**Subject**：external profile (Tradovate / ProjectX) 的 `supports_trailing_sl` / `max_concurrent_positions` 默认值。

**当前选项**：
- A（本 spec 占位）：default `supports_trailing_sl=False`；`max_concurrent_positions` 由 adapter 启动校验拉取。
- B：default `supports_trailing_sl=True`；具体 broker 不支持 → `__init__` 校验失败。
- C：`max_concurrent_positions` 强制 caller 显式传 — adapter 不主动从 broker 拉。

**Trigger**：ADR-008 / ADR-001 v3 accept + 第一个 external adapter PR review。

### 9.3 CCR-draft-Broker-OnClosedBarHook

**Subject**：multi-instrument paper-sim 收 closed bar 的 push 机制（method-driven vs subscription-driven）。

**当前选项**：
- A：`adapter.on_closed_bar(bar: M1ClosedBarInput)` 由 `M1BarDrivenRunner` 在每根 bar 推送给所有 attached adapter。
- B：adapter 在 `__init__` 注册 callback 给 `M1BarDrivenRunner`；runner 反向调。
- C：用 asyncio queue / channel 解耦。

**Trigger**：INN-EXEC-PS-A scaffolding 时由 architecture-lead + ict-trading-flow 决议；本 spec **不锁**，留给 Phase 3 ADR-005。

---

## 10. References

### 10.1 ADR

- `docs/ADR/001-broker-adapter-choice.md` v2 — Stage A → B → C 路线图 + Shared-Account Safety Policy
- `docs/ADR/008-projectx-broker-stage-c.md` — prop firm 路径草案（pending Patrick D1-D4 + CCR-draft-PX-1）
- `docs/ADR/006-execution-report-paper-sim-boundary.md` — CCR-0002 execution boundary
- `docs/ADR/007-broker-execution-projection-boundary.md` — CCR-0003 broker projection boundary

### 10.2 Contract specs

- `docs/m1/contracts.md` §6.5 ExecutionReport / §6.5.1 Broker Projection Boundary / §6.4 OrderIntent
- `docs/m2/risk_layer_contract.md` v1 §7 multi-setup concurrent budget / §10 AccountState
- `docs/m2/recorded_live_data_contract.md` §9.1 / §9.2 ClosedBarSource Protocol
- `docs/m2/scheduler_layer_contract.md` §3.4 closed-bar trigger semantics
- `docs/m2/storage_layer_contract.md` §2.1 `market_data_candles` hypertable

### 10.3 Code

- `src/ict_trader/adapters/broker/base.py:53` — BrokerAdapter Protocol（9 method 签名 frozen）
- `src/ict_trader/adapters/broker/models.py` — Pydantic models（BrokerCapabilities / Order / OrderResponse / Position / HealthStatus）
- `src/ict_trader/adapters/broker/tv_paper.py` — Stage A 实施
- `src/ict_trader/adapters/broker/factory.py` — kind 分派
- `src/ict_trader/setup_engine/models.py::InstrumentSpec` — multi-instrument lookup 数据结构
- `src/ict_trader/data_pipeline/source/local_historical.py::LocalHistoricalCandleSource` — 历史 source 实施
- `src/ict_trader/data_pipeline/source/recorded_external.py::RecordedExternalCandleSource` — recorded-external source 实施
- `src/ict_trader/replay/runner.py::M1BarDrivenRunner.run_pseudo_live_async` — 主链路消费方
- `src/ict_trader/replay/closed_bar_adapter.py::async_m1_closed_bar_inputs_from_source_steps` — envelope adapter

### 10.4 Decisions / context

- Patrick 2026-05-06 22:30 CST 决断：broker 自研 + multi-instrument，Tradovate / ProjectX 后续扩展（Approved By: User）
- v4 drop-Redis directive (per `docs/m2/production_tech_stack.md` v4) — portfolio aggregation 不引 Redis
- ADR-001 v2 Phase 1 kickoff constraint #1：9-method Protocol 签名 frozen
- ADR-001 v2 implementation notes Shared-Account Safety Policy（2026-04-24）— `cancel_order` / `flatten_all` / `close_position` scope 到 adapter 自己登记的订单；本 spec 三 profile 全部继承

---

## 11. PR / commit metadata

- PR title：`[M2][broker-spec] BrokerAdapter scope expand — multi-instrument + 3 profile + CandleSource Protocol`
- branch：`agent/ict-architecture-lead/39020b89`
- commit：`Co-Authored-By: ict-architecture-lead`（agent identity 标注）
- 关联 issue：`INN-154`（mention 链接由 Multica issue comment 形成，**不**在 PR description 中 @mention 其他 agent，避免触发 loop）
- review by：Main Session Claude（merge gate）

---

## 12. Activity Attribution

- Activity Actor: `ict-architecture-lead`
- Approved By: User (Patrick 2026-05-06 22:30 CST broker 自研 + multi-instrument 决断)
- Dispatched by: Main Session Claude (备用账号)
- Drafted: 2026-05-07 00:02:30 CST / `2026-05-07T00:02:30+08:00`
