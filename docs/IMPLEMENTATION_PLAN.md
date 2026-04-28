# ICT Trading System 实施计划书 v1.6

> **本文档作为项目 baseline,后续所有开发工作以此为准。**
> **如有需求变更,先改本文档,再改代码。**

**版本**:**v1.6(Taxonomy v2.1 重构后)**
**创建日期**:2026-04-23
**最后更新**:**2026-04-28(Decision #27 / Taxonomy v2.1 全栈重构 — 5 层架构 + 7 类 ~50 atoms 重列)**
**状态**:ACTIVE BASELINE

---

## ⚠️ v1.6 核心变更 — Decision #27 Taxonomy v2.1 重构(2026-04-28)

**Patrick 在 Decision #26 后续讨论中点出**:(1) 当前 GLOSSARY 分类是工程视角不是 ICT canonical;(2) PDA / SOP / Engine 是三层概念应显式分;(3) Layer 1 atoms 漏 14 个 ICT 经典(BOS / Inducement / Swing Point / VI / BPR / Suspension Block / NMO / True Day Open / RTH Open / M90 H/L / Mitigation / Rejection / NY Opening Gap / RTH Opening Gap)。

**核心调整**:
1. **5 层架构显式化**:Layer 0 Data → Layer 1 Atoms → Layer 2 Detectors → Layer 3 SOPs → Layer 4 Engines → Layer 5 System
2. **关键区分**:SOP yaml = 数据(规则声明),Engine = 代码(规则执行器);一个 Engine 跑多个 SOP
3. **Layer 1 Atoms 7 类**(共 ~50 个):A. Internal Liquidity (Gap) / B. Delivery State Change / C. Key Levels / D. External Liquidity / F1. Events / F2. Narrative / F3. Time + F4. Foundation
4. **目录重组**:`pda/` `liquidity/` `structure/` `bias/` → `gap/` `delivery/` `key_level/` `external_liq/` `event/` `narrative/`
5. **新建 14 个 atom yaml + 1 SOP yaml**(详见 Decision #27 / 主文档)
6. **8 个 Layer 4 Engine 显式化**(Bias / Confluence / Plan / Entry / Risk / Position / Review / Notification)
7. **6 个 small Q lock**:Stop Hunt variant / MMSM 平级 / Inducement 独立 / Swing Point 独立 / Engine SOP 双层命名 / Trading Plan SOP 新建

**详见**:`/mnt/e/ICT Trading Workshop/Taxonomy_v2.1_Architecture_Layered.md`(主文档)+ `instructions/Project_Memory_and_Strategy.md` Decision #27 + `knowledge/GLOSSARY.md` v2.0(全栈重写)

**保留**:Decision #21/#23/#25/#26 锁定原则在 v2.1 atoms 全部继承

---

## ⚠️ v1.5 核心变更 — Decision #26 战略 pivot(2026-04-28)

**Patrick 在 OB v2 review 后期识别出 from-scratch detector 路径与 Pine benchmark 体系存在战略级悖论 → 全栈 pivot 到 Pine→Python 翻译路径**。

**核心调整**:
1. **所有 detector**(Phase 2 FVG/IFVG + Phase 3.OB/Displacement + Phase 3 后续 4 个 + Phase 4 全部 5 个)切换为 Pine→Python 翻译路径
2. **Phase 2/3 已完成 detector v3 redo via Pine**(Patrick 拒绝沉没成本;schema/test/L4 bridge 资产保留)
3. **Phase 5/6/7 主线加速** + 与 detector 翻译并行;**Phase 7 LLM Daily Bias Sprint 1 即启动**(独立 track,真差异化层最早触水)
4. 节省 ~6-7 周差异化预算,直接投入 Phase 5/6/7
5. 新方法论:`docs/PINE_TO_PYTHON_METHODOLOGY.md` + `docs/PINE_INDICATOR_INVENTORY.md`(NEW)
6. 配套:ADR-005 Pine→Python policy / Decision #26 写入 Project_Memory_and_Strategy / conflicts #033 战略 pivot lock + #034 OB Pine 候选风险

**详见**:`/mnt/e/ICT Trading Workshop/Decision_26_Strategic_Pivot_Master.md`(全局 propagation 主文档)

**保留的 v1.3/v1.4 决策**:Decision #21(识别=几何/质量=flag)/ Decision #23(OB 三部分定义)/ Decision #25(quality flag fill convention)— 在 Pine 翻译版仍 100% 适用

---

## 目录

- [Part 1: 需求固化](#part-1-需求固化)
- [Part 2: 系统架构设计](#part-2-系统架构设计)
- [Part 3: 目录结构与模块规范](#part-3-目录结构与模块规范)
- [Part 4: 分阶段实施计划](#part-4-分阶段实施计划)
- [Part 5: 关键技术决策记录](#part-5-关键技术决策记录-adr)
- [Part 6: 风险登记册](#part-6-风险登记册)
- [Part 7: 监控、告警与可观测性](#part-7-监控告警与可观测性)
- [Part 8: 测试策略](#part-8-测试策略)
- [Part 9: 配置管理规范](#part-9-配置管理规范)
- [Part 10: 附录](#part-10-附录)
- [Part 11: L2 → L3 代码翻译方法论](#part-11-l2--l3-代码翻译方法论)

---

## Part 1: 需求固化

本节将前置需求对齐的所有决策固化为文档。后续实施以此为准。

### 1.1 项目定位

构建一个基于 ICT(Inner Circle Trader)方法论的**全自动端到端交易系统**,目标是:

1. 最大化代码化所有可计算任务(PDA 检测、订单管理、风控)
2. 最小化 LLM 参与,仅在叙事推理场景调用(bias、orderflow 叙事)
3. 以项目完成的 L1/L2 知识库(34 concepts + 30 SOPs + events.yaml)为基础

### 1.2 用户场景

| 维度 | 决策 |
|---|---|
| 使用强度 | 全谱系支持(完全托管 / 轻度关注 / 中度参与 / 深度参与 皆可) |
| 执行模式 | 全自动 / 半自动 / 混合 / 纯信号 — config 运行时切换 |
| 运行模式 | **半自动**(关键动作需确认)与 **无人值守**(全自动 + 异常告警)可切换 |
| 时段 | 全天候(Asia + London + NY),用户睡觉时系统独立运行 |
| 交互入口 | 飞书机器人(主),Dashboard Web UI(可选增强) |

### 1.3 品种与分组

**两组执行通道**:

| 组 | 执行品种(下单) | 参考品种(仅分析,不下单) |
|---|---|---|
| 股指组 | NQ(默认,可切 ES / YM) | 组内另两个股指(SMT)+ DXY(反向验证) |
| 金属组 | GC(默认,可扩展 SI) | SI(正向 SMT)、CL(商品组大势)、DXY(反向验证) |

**合约规格**:默认微型合约,可 config 切换标准合约。

### 1.4 分析与下单解耦

```yaml
trading_mode:
  analysis:
    enabled_instruments: [NQ, GC]  # 永远多标的并行分析
  execution:
    mode: single_best | all_parallel | specified
    specified_instrument: null
```

- **分析层**:始终多标的并行(产生完整盘面),不论是否下单
- **下单层**:默认 `single_best`,由 Ranker 在多候选信号中选一个下单
- **Ranker 规则**:Confluence Score × Expected R:R × Bias Confidence 加权,**不用 LLM 仲裁**(保持确定性)

### 1.5 风险参数(默认值 + 全可配)

```yaml
risk_params:
  per_trade_risk_pct: 2.0            # 单笔风险 %,范围 0.5-5.0
  daily_loss_limit_pct: 25.0         # 单日亏损上限 %,范围 5-50
  daily_max_trades: 3                # 单日最大交易次数,范围 1-10
  max_concurrent_positions: 2        # 同时持仓上限,范围 1-5
  consecutive_loss_cooldown: true    # 连亏后冷静期
```

所有参数进 `config/risk_params.yaml`,**无硬编码**。

### 1.6 Dead Man's Switch

- **每日 NY 15:55 ET 强制平仓**(所有品种、所有仓位,留 5 分钟 buffer)
- **断连检测**:broker WebSocket 断开 > 30 秒触发告警
- **异常 shutdown**:进程异常时,自动进入"不开新仓,只管理持仓"的降级模式
- **心跳机制**:系统 + broker 双心跳,任一中断触发告警

### 1.7 LLM 策略

| 项 | 决策 |
|---|---|
| Provider 抽象 | **Anthropic + Google Gemini** 双抽象,config 切换 |
| 默认 Provider | Anthropic(主)+ Anthropic 备用 key(副)+ Gemini(兜底) |
| 模型分级 | Weekly=Opus / Daily/Session=Sonnet / Orderflow=Haiku,可配置 |
| Prompt Caching | 强制启用(cost × 1/10,latency × 1/10) |
| 预算 | 不设硬上限,但调用频率可配(orderflow 15/30/60 分钟) |
| Bias 错处理 | 宽松模式:bias 是参考,错了不停机 |

### 1.8 技术栈(精简优先)

| 组件 | MVP 阶段(本地) | 上云后 |
|---|---|---|
| 语言 | Python 3.11+ | 同左 |
| LLM | Anthropic + Google Gemini 抽象 | 同左 |
| Broker | **TradingView Paper Trader**(Adapter) | Tradovate(Adapter) |
| 缓存 | Redis | Redis |
| 持久化 | **SQLite** | PostgreSQL |
| 容器化 | 不用 | Docker |
| 数据 | Parquet + pandas/polars | 同左 |
| 消息推送 | 飞书机器人(Adapter 抽象) | 同左 |
| 回测框架 | **暂不做**,paper trading 替代 | 视需要引入 |
| 开发工具 | **gstack** 工作流集成(详见 Part 4 / 11) | 同左 |

### 1.9 MVP 范围

**明确包含**:
- 34 concepts + 30 SOPs + events.yaml 知识库(已完成)
- 全部 8 个 Entry 模型(Unicorn / OTE / ICT_2022 / Silver Bullet / Turtle Soup / IFVG / Venom / OSOK)
- Bias 四层(Weekly / Daily / Session / Intraday Profile)
- 股指组 + 金属组双通道
- Paper Trading 完整支撑

**明确不做**:
- 机器学习 / LoRA
- 多资产组合优化
- 高频 / tick 级策略
- 新闻情绪 / 社交媒体
- 非 ICT 流派
- 加密 / 外汇

### 1.10 完成定义(MVP)

**MVP DoD**:
1. 所有设计功能已实现
2. Paper Trading 稳定运行(NY 半个月以上无宕机、无持仓失控)
3. 每天正常产出 Trading Plan + 信号 + 下单记录
4. 关键失败场景(断连、LLM 不可用、平仓异常)有预期行为

无硬性 PnL 或胜率要求(paper trading 验证是功能性,不是盈利性)。

---

## Part 2: 系统架构设计

### 2.1 总览分层

```
┌─────────────────────────────────────────────────────────────┐
│ L0 用户接入层                                                │
│   飞书机器人 · Web Dashboard(可选)· CLI 紧急干预          │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────┴──────────────────────────────────┐
│ L1 编排与调度层                                              │
│   Scheduler · Event Bus · API Gateway                       │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────┴──────────────────────────────────┐
│ L2 核心应用层(SOP 执行引擎)                                │
│   Bias Engine · Analysis Engine · Entry Engine · Execution  │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────┴──────────────────────────────────┐
│ L3 数据与知识层                                              │
│   Market Data · Redis State · Knowledge YAML · Trade Log    │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────┴──────────────────────────────────┐
│ L4 外部服务层(全部通过 Adapter 抽象)                       │
│   Broker Adapter · LLM Provider Adapter · Notification      │
└─────────────────────────────────────────────────────────────┘
```

### 2.2 核心模块划分

```
核心模块:
├── data_pipeline/         实时+历史数据聚合,OHLCV 规范化
├── pda_engine/            PDA 识别(FVG/OB/Breaker/IFVG/Unicorn 等)
├── structure_engine/      结构识别(MSS/CISD/Displacement/Sweep)
├── liquidity_engine/      流动性分析(BSL/SSL/EQH/EQL/DOL)
├── bias_engine/           LLM 偏见层(Weekly/Daily/Session/Intraday)
├── orderflow_engine/      HTF Orderflow 叙事(hybrid)
├── entry_engine/          8 个 entry 模型检测器
├── confluence_engine/     共振评分 + Ranker
├── risk_engine/           风控闸门 + position sizing
├── order_engine/          订单管理状态机
├── trade_manager/         持仓管理(partial exits / trailing / invalidation)
├── scheduler/             时间触发器(bias / NY 15:55 平仓等)
├── dead_man_switch/       异常降级与紧急平仓
└── notification/          飞书推送 + 告警
```

### 2.3 抽象层设计(核心)

**本项目三大抽象层**。所有核心代码**不直接依赖具体实现**,通过 interface 调用。

#### 2.3.1 LLM Provider Abstraction

```python
class LLMProvider(Protocol):
    async def generate(
        self,
        system: str,
        messages: list[Message],
        model_tier: Literal["opus", "sonnet", "haiku"],
        use_cache: bool = True,
        timeout: int = 30,
    ) -> LLMResponse: ...

class AnthropicProvider(LLMProvider): ...
class GoogleGeminiProvider(LLMProvider): ...

# 工厂
class LLMFactory:
    def get_provider(self, tier: str) -> LLMProvider:
        # 根据 config 返回主 Provider
        # 失败时 fallback 到备用

# 使用(业务代码完全不感知具体 provider)
llm = llm_factory.get_provider("sonnet")
resp = await llm.generate(system=prompt, messages=[...])
```

**Config 切换**(`config/llm.yaml`):
```yaml
providers:
  primary: anthropic
  fallback_chain: [anthropic_backup, gemini]

routing:
  weekly_bias: opus
  daily_bias: sonnet
  session_bias: sonnet
  orderflow: haiku
  post_trade_review: sonnet

caching:
  enabled: true
  keep_alive_interval: 240  # 4 分钟 keep-alive
```

#### 2.3.2 Broker Abstraction

**BrokerAdapter** 定义 **9 方法契约**(place_order / cancel_order / get_positions
/ get_orders / flatten_all / health_check + modify_order / partial_close /
close_position)+ `BrokerCapabilities` 能力声明。Phase 1-2 PILOT 由 **TVPaperBrokerAdapter** 实现,
Phase 3 切 **InternalPaperBroker**,Phase 13 切 **TradovateBrokerAdapter**;
interface 一次冻结,实现分阶段。

> 市场数据(OHLCV)已**脱钩**,走独立的 `DataSource` 抽象(见 ADR-002 v2),
> 不再挂在 BrokerAdapter 上。

**权威源**:
- `docs/ADR/001-broker-adapter-choice.md`(决策理由 + 三段式策略)
- `src/ict_trader/adapters/broker/base.py`(Protocol 签名、异常层次)
- `src/ict_trader/adapters/broker/models.py`(Order / OrderStatus 状态机 / BrokerCapabilities)

**Config 切换**(`config/broker.yaml`):
```yaml
broker:
  active: tv_paper         # Phase 1-2
  # active: internal       # Phase 3+
  # active: tradovate      # Phase 13+
```

#### 2.3.3 Notification Abstraction

```python
class NotificationAdapter(Protocol):
    async def send(self, message: Notification) -> None: ...
    async def send_urgent(self, message: Notification) -> None: ...

class FeishuBotAdapter(NotificationAdapter): ...
class TelegramAdapter(NotificationAdapter): ...  # 后续扩展
```

### 2.4 数据流

```
Broker WebSocket(实时 tick / 1m / 5m)
         ↓
[data_pipeline] 聚合到 1m/5m/15m/1H/4H/1D
         ↓
[pda_engine + structure_engine] 代码识别所有 PDA + 结构事件
         ↓  写 Redis
    active_pda:NQ = [FVG@..., OB@..., ...]
    structure_events:NQ = [MSS@..., CISD@...]
         ↓
    ┌────────────────┬─────────────────┐
    ↓                ↓                 ↓
[bias_engine]  [orderflow_engine]  [entry_engine]
(定时 LLM)     (15 分钟 LLM)      (每根 K 线,代码)
    ↓                ↓                 ↓
 bias JSON     orderflow 叙事    entry signals
    ↓                ↓                 ↓
写 Redis        写 Redis         [confluence + ranker]
                                      ↓
                                [risk_engine]
                                      ↓
                                [order_engine]
                                      ↓
                                Broker API 下单
                                      ↓
                                [trade_manager] 订单管理
                                      ↓
                                [notification] 飞书推送
```

### 2.5 进程拓扑

**MVP 本地阶段**——单进程多异步协程:

```
ict_trader (单 Python 进程)
├── asyncio event loop
│   ├── data_feed_task         (实时数据)
│   ├── pda_scan_task          (每根 K 线扫描)
│   ├── bias_scheduler_task    (定时 bias)
│   ├── orderflow_task         (15 分钟叙事)
│   ├── entry_scan_task        (entry 检测)
│   ├── trade_manager_task     (订单管理)
│   ├── dead_man_task          (心跳 + NY 15:55)
│   └── notification_task      (飞书推送)
├── Redis 连接池
└── SQLite 连接
```

**上云阶段**——多进程 + Docker Compose:

```
docker-compose.yml
├── ict_core(主进程,上面的所有 task)
├── redis(专用容器)
├── postgres(替代 SQLite)
├── dashboard_web(可选,Plotly Dash)
└── healthcheck(独立进程,监控 ict_core 心跳)
```

---

## Part 3: 目录结构与模块规范

### 3.1 仓库结构

```
ict-trading-system/
├── README.md
├── pyproject.toml
├── requirements.txt
├── .env.example
├── .gitignore
│
├── config/                          所有 YAML 配置
│   ├── system.yaml                 系统总配置
│   ├── llm.yaml                    LLM provider 配置
│   ├── broker.yaml                 broker 配置
│   ├── risk_params.yaml            风控参数
│   ├── trading_mode.yaml           交易模式(analysis/execution)
│   ├── instruments.yaml            品种定义
│   ├── ranker.yaml                 Ranker 权重
│   ├── notification.yaml           飞书配置
│   └── schedule.yaml               任务定时
│
├── knowledge/                       L1/L2 知识库(已完成的产出)
│   ├── concepts/                   34 个概念 YAML
│   ├── sops/                       30 个 SOP YAML
│   ├── events.yaml
│   ├── GLOSSARY.md
│   ├── COVERAGE.md
│   └── README.md
│
├── src/ict_trader/                 主代码
│   ├── __init__.py
│   ├── main.py                     入口
│   ├── core/
│   │   ├── events.py
│   │   ├── state.py
│   │   └── exceptions.py
│   ├── data_pipeline/
│   ├── pda_engine/
│   │   ├── base.py                 PDA 基类
│   │   ├── fvg.py
│   │   ├── order_block.py
│   │   ├── breaker.py
│   │   ├── ifvg.py
│   │   ├── unicorn.py
│   │   └── propulsion_block.py
│   ├── structure_engine/
│   ├── liquidity_engine/
│   ├── bias_engine/
│   │   ├── weekly.py
│   │   ├── daily.py
│   │   ├── session.py
│   │   └── intraday.py
│   ├── orderflow_engine/
│   ├── entry_engine/
│   │   ├── base.py
│   │   ├── unicorn_entry.py
│   │   ├── ote_entry.py
│   │   ├── ict_2022_entry.py
│   │   ├── silver_bullet.py
│   │   ├── turtle_soup.py
│   │   ├── ifvg_entry.py
│   │   ├── venom.py
│   │   └── osok.py
│   ├── confluence_engine/
│   ├── risk_engine/
│   ├── order_engine/
│   ├── trade_manager/
│   ├── scheduler/
│   ├── dead_man_switch/
│   ├── notification/
│   │   ├── base.py
│   │   ├── feishu.py
│   │   └── message_types.py
│   ├── adapters/                   外部服务抽象
│   │   ├── llm/
│   │   │   ├── base.py
│   │   │   ├── anthropic.py
│   │   │   └── gemini.py
│   │   └── broker/
│   │       ├── base.py
│   │       ├── tv_paper_trader.py
│   │       └── tradovate.py
│   └── utils/
│       ├── logging.py
│       ├── yaml_loader.py
│       └── time_utils.py
│
├── tests/                          单元测试 + 集成测试
│   ├── unit/
│   │   ├── pda/
│   │   ├── structure/
│   │   └── ...
│   ├── integration/
│   └── fixtures/                   测试数据(K 线样本)
│
├── tools/                          开发工具
│   ├── visualize_pda.py            PDA 可视化 sanity check
│   ├── backfill_historical.py
│   └── prompt_tester.py            LLM prompt 单独测试
│
├── data/                           运行时数据(gitignore)
│   ├── historical/                 Parquet 历史数据
│   ├── cache/
│   └── logs/
│
├── docs/                           项目文档
│   ├── ARCHITECTURE.md
│   ├── CODING_STANDARDS.md
│   ├── L2_TO_L3_METHODOLOGY.md    ← 重要,本计划书 Part 11 单独文件
│   └── ADR/                        架构决策记录
│
└── scripts/                        运维脚本
    ├── setup_local.sh
    ├── start_paper_trading.sh
    └── docker-compose.yml
```

### 3.2 命名约定

| 类型 | 规则 | 示例 |
|---|---|---|
| 文件/目录 | snake_case | `pda_engine/` / `order_block.py` |
| 类 | PascalCase | `FVGDetector` / `UnicornEntryModel` |
| 函数/方法 | snake_case | `detect_fvg()` / `compute_confluence()` |
| 常量 | UPPER_SNAKE | `MAX_DAILY_TRADES` |
| YAML ID | UPPER_SNAKE | `FAIR_VALUE_GAP` / `DAILY_BIAS_SOP` |
| 模块名 | 单数 | `pda_engine`(非 pdas_engine) |

### 3.3 类型标注强制要求

**所有 public 函数必须有完整类型标注**:

```python
# ✅ Good
async def detect_fvg(
    candles: list[Candle],
    timeframe: Timeframe,
    config: FVGConfig,
) -> list[FVG]:
    ...

# ❌ Bad
async def detect_fvg(candles, timeframe, config):
    ...
```

使用 `mypy --strict` 作为 CI 门槛。

### 3.4 Pydantic 模型强制

所有跨模块数据结构必须用 Pydantic v2 定义。包括:
- 从 Broker 收到的 market data
- LLM 的输出
- 写入 Redis 的状态
- 写入 SQLite 的记录

```python
from pydantic import BaseModel, Field
from datetime import datetime

class FVG(BaseModel):
    id: str
    symbol: str
    timeframe: str
    direction: Literal["bullish", "bearish"]
    top: float
    bottom: float
    ce: float = Field(..., description="Consequent Encroachment,50% 中点")
    formed_at: datetime
    state: Literal["active", "tested", "mitigated", "inverted"]
    parent_candle_idx: int
    # ...
```

---

## Part 4: 分阶段实施计划

**原则**:
- **依赖驱动**:下一阶段开始的前提是上一阶段的 DoD 全部通过
- **不卡时间**:每阶段有**经验性时长**作为参考,不是 deadline
- **一次只做一件事**:避免多线作战

### 4.1 核心方法论:L2 → L3 代码翻译流程(贯穿始终)

**这是本项目最关键的方法论,详细见 Part 11**。

每次实现一个 PDA / Structure / Entry 检测器时,必须走完标准流程:

```
Step 1: 阅读 YAML(L2 定义)
Step 2: /plan-eng-review  → 生成代码设计文档(ASCII 数据流图 + 状态机 + 边界清单)
Step 3: 实现代码 + 单元测试(覆盖 20+ 边界条件)
Step 4: 在历史数据上运行,生成识别结果清单
Step 5: 可视化 sanity check(Plotly 图,人工审阅 100+ 样本)
Step 6: /review  → gstack 代码审查
Step 7: 如有偏差,迭代 Step 2-6
Step 8: DoD 通过,进入下一个
```

### 4.2 阶段规划总览

```
阶段 0: 环境与基础设施
  ↓
阶段 1: 数据管道(broker adapter + OHLCV 聚合)
  ↓
阶段 2: PILOT — FVG 检测器(验证方法论)★★★关键节点
  ↓
阶段 3: 核心 PDA 批量实现(OB / Breaker / IFVG)
  ↓
阶段 4: Structure 引擎(MSS / CISD / Displacement / Sweep)
  ↓
阶段 5: Liquidity + Confluence 评分
  ↓
阶段 6: 第一个 Entry 模型(Unicorn)+ Ranker 原型
  ↓
阶段 7: Bias 层 LLM 集成
  ↓
阶段 8: Orderflow 叙事 + Trading Plan 合成
  ↓
阶段 9: Entry 模型批量(剩余 7 个)
  ↓
阶段 10: 订单管理 + 风控 + Dead Man's Switch
  ↓
阶段 11: Paper Trading 全链路联调
  ↓
阶段 12: 上云 + Docker 化
  ↓
阶段 13: Broker 切换(TV Paper → Tradovate)
  ↓
阶段 14: Demo Account 验证
  ↓
阶段 15: Live 小仓上线
```

### 4.3 阶段详细定义

下面每个阶段包含:**前置条件** / **任务清单** / **DoD** / **gstack 工作流指引** / **经验性时长**。

---

#### 阶段 0: 环境与基础设施

**前置条件**:L1/L2 知识库已交付(已完成)

**任务清单**:

- [ ] 创建 Git 仓库,`main` + `develop` 分支策略
- [ ] Python 3.11+ 虚拟环境,`pyproject.toml` 配置
- [ ] 核心依赖安装:pandas, polars, redis, pydantic, anthropic, google-generativeai, pyyaml, plotly, httpx
- [ ] 本地 Redis 服务启动(Docker 或 brew install)
- [ ] SQLite schema 初始化(trade_log, daily_summary 表)
- [ ] `config/` 目录创建,所有 YAML 配置模板
- [ ] `.env.example` 创建(API keys 占位符)
- [ ] Logging 框架搭建(结构化日志,JSON 输出)
- [ ] Pre-commit hooks(black, ruff, mypy)
- [ ] 基础 CI(GitHub Actions 或本地 pre-push):lint + type check + unit test
- [ ] 安装 gstack,配置常用命令
- [ ] `L2_TO_L3_METHODOLOGY.md` 文档从本计划书 Part 11 复制到 `docs/`

**DoD**:
- 仓库 `git clone` 后跑 `./scripts/setup_local.sh` 能一键启动环境
- `pytest tests/` 能运行(即使 0 test)
- `mypy src/` 通过
- Redis 能 `PING` 回 `PONG`
- 能用 `anthropic.Anthropic().messages.create(...)` 调 LLM 成功
- gstack 的 `/plan-eng-review` 能在项目内正常调用

**经验时长**:1-3 天

---

#### 阶段 1: 数据管道

**前置条件**:阶段 0 通过

**任务清单**(v1.1 修订 — 详见 `docs/ADR/001-broker-adapter-choice.md` v2 + `docs/ADR/004-tradingview-mcp-usage-boundary.md`):

- [x] 设计 `MarketData` / `Candle` / `Timeframe` 核心数据结构(Pydantic)
- [x] `adapters/broker/base.py` — BrokerAdapter 抽象接口(Protocol + Pydantic models + 异常类型)
- [x] `adapters/mcp/client.py` — Python ↔ MCP JSON-RPC client(stdio spawn Node tradingview-mcp)
- [x] `adapters/mcp/host_detect.py` — CDP host IP 自动检测(WSL 重启后不 break)
- [x] `adapters/broker/tv_paper.py` — **TV UI Paper Broker Adapter**(via MCP + CDP + place_order.js)
- [x] `adapters/broker/js/place_order.js` 迁移 + 版本控制(项目内 copy,不与上游同步)
- [x] `adapters/broker/factory.py` — 根据 config 选择 adapter(预留 internal / tradovate 实现位)
- [x] `config/tradingview.yaml` — MCP server 路径、CDP host、轮询与超时参数
- [x] `data_pipeline/source/tv_mcp.py` — 历史 OHLCV(`get_historical_ohlcv`,Stage C-hist,500 bar MVP)
- [x] `data_pipeline/storage/parquet.py` — Parquet 持久化(monthly sharding,幂等写入)
- [ ] `data_pipeline/source/tv_mcp.py` — 实时 OHLCV(`subscribe_realtime` 轮询,Stage C-rt,进行中)
- [x] `data_pipeline/aggregator.py` — 多时间框架聚合(**1m → 5m / 15m / 1H** Stage C-agg-min 已完成;4H / 1D + ICT session 对齐延到 C-agg-full,Phase 2 期间回补)
- [ ] 历史数据回填工具(via TV MCP `data_get_ohlcv` + `chart_scroll_to_date` 分页,Stage D)
- [ ] Redis 状态 schema 设计(`candle:NQ:1m:latest` 等)+ `redis_keys.py` 常量函数(Stage E)
- [ ] 数据一致性校验(时间戳对齐、volume 非空等)

**gstack 工作流**:
- 在设计 BrokerAdapter interface 之前,跑 `/plan-eng-review`
- Broker 实现完成后,跑 `/review`

**DoD**:
- 能订阅 NQ 实时数据,实时写入 Redis
- 历史数据能回填并存 Parquet
- 多时间框架聚合结果与 TV 图表对照一致
- 压力测试:连续跑 24 小时无内存泄漏
- 断网重连逻辑 work(模拟网络断开 60 秒后,数据能自动补齐)

**经验时长**:1-2 周

---

#### 阶段 2: PILOT — FVG 检测器 ★★★ 关键节点 ✅ **完成 (2026-04-25)**

**前置条件**:阶段 1 按决策 13 最小交付收口
**特殊地位**:**这是整个项目的方法论验证阶段**。目标不是"做完 FVG",是"证明 L2→L3 翻译方法论 work"。
**v1.3 scope 调整**(决策 15):FVG + IFVG 一次做完,完整状态机。不拆散到 Phase 3。

**收口结论 (Decision #22, 2026-04-25)**:
- 30/30 PDA 单测绿(commit `38cfce6` → `d2e10cc`)
- Pine 基准 (twingall +ts) alignment **92.75%**, 70% 硬闸 PASS, margin 22.75pp(commit `d2e10cc`)
- L4 demo schema bridge 7/7 eligible FVGs → valid `Order`(commit `3227ff3`)
- Decision #21 锁定:FVG 识别 = 纯几何 + session-break,质量 = flag(此原则推广至 Phase 3 所有 PDA)
- conflicts.md #029 / #031 / #032 全部 lock
- **方法论验证**:L2→L3 翻译流程 + Pine 基准 + memory 决策回环 work,Phase 3 沿用
- **遗留**(不阻塞):MNQ vs Pine 1.25-tick OHLCV 漂移(数据源差),5m+ TF inversion rate ~80%(规则属性,不是 bug)

**任务清单**:

- [x] **可翻译性诊断**(决策 14)— FVG/IFVG yaml + GLOSSARY 交叉读完,Patrick Q1-Q4 决策清单完成
- [x] Pine indicator benchmark 选定 — twingall "FVGs & CEs + Alerts: simple & efficient method" + 我自做 +ts fork(暴露 LEFT bar 时间戳)
- [x] 跑 `/plan-eng-review`,产出 `docs/design/fvg_detector.md` v1 → v4(**包含 IFVG**):
  - FVG + IFVG 代码表达(数据结构 + 两者关系)
  - 检测算法伪代码(逐根 K 线 or 窗口扫描?)
  - 完整状态机(active → tested → mitigated → inverted;inverted 后进入 IFVG 状态子图)
  - 边界条件清单:
    - 三根 K 线中间那根是 doji?
    - FVG 在周末断裂处?
    - 实时增量更新 vs 批量扫描?
    - 不同时间框架的 FVG 如何区分?
    - Micro vs Standard 合约的 tick size 差异?
    - FVG → IFVG 的触发判定(什么算 "inverted")?
  - 单元测试矩阵(至少 20 case,覆盖 FVG + IFVG)
- [x] 实现 `pda_engine/base.py`(PDA 基类,定义通用 interface)(commit `38cfce6`)
- [x] 实现 `pda_engine/fvg.py`(FVG Detector + 状态机)(commit `38cfce6`)
- [x] 实现 `pda_engine/ifvg.py`(IFVG Detector + 状态机;可能和 fvg.py 共享基础设施)(commit `38cfce6`)
- [x] 实现 `pda_engine/fvg_state_machine.py`(FVG + IFVG 统一状态机) — 合并进 `pda_engine/models.py` 的 `_FVG_TRANSITIONS` / `_IFVG_TRANSITIONS` 表 + `check_transition` static。见 decision 16 (合并工程洁癖)
- [x] 单元测试(`tests/unit/pda/test_fvg.py` + `test_ifvg.py`)30 case 覆盖(commit `38cfce6`)
- [x] 实现 `tools/visualize_pda.py`:读取历史数据 + 跑 detector + Plotly 图叠加 FVG + IFVG 标注 + FVG size distribution(Observer O-1.4 软门槛)(commit `de0b69c`)
- [x] 实现 `tools/fvg_l4_demo.py`:L4 最小闭环(FVG → pseudo entry/SL/TP)(design doc v3 §12.3)(commit `de0b69c`)
- [x] 实现 `tools/pine_benchmark_compare.py`:自动对齐度检查 vs twingall 指标(ADR-004 §Decision.4 硬闸 ≥ 70%)(commit `de0b69c`)
- [x] **Sanity Check** — 用 Pine 基准替代人眼漏/误识别(更客观), Pine alignment 92.75% 即结构判定 ≥ 85% 一致率;6 TF HTML 已生成在 `data/viz_pda/` 等 Patrick 视觉确认(软 gate)
- [x] 跑 `/review` 等价路径 — Pine missed/extra 逐条 review + Decision #21 锁定
- [x] 如有偏差:回改 YAML 或改代码 — 删除 `min_body_ratio`,锁定识别/质量分离(commit `d2e10cc`)

**gstack 工作流**:
- `/plan-eng-review` 在实现前
- `/review` 在实现后
- `/investigate` 如果 sanity check 发现可疑问题

**DoD**:
- FVG detector 单元测试 100% 通过,覆盖 ≥ 20 个边界
- NQ 过去 1 个月数据 sanity check:
  - 与你视觉识别一致率 ≥ 85%
  - 误识别 ≤ 10%
- 可视化工具能一键生成标注图
- 性能:单根 K 线检测 < 10 毫秒
- 确定性:同样输入跑 100 次结果完全一致
- gstack `/review` 无 critical issue
- **你主观判断"我对 FVG 检测心里有底了"**

**经验时长**:1-2 周(PILOT 阶段宁可慢,不能糙)

**PILOT 失败的处置**:如果 sanity check 严重偏离预期(一致率 < 70%),**停下来不要继续下一个 PDA**。先搞清楚是 YAML 定义问题、代码实现问题、还是方法论本身问题。

---

#### 阶段 3: 核心 PDA 批量实现 + Internal Paper Broker

**前置条件**:阶段 2 PILOT 通过,方法论已验证

> ⚠️ **v1.5 战略调整(Decision #26 / ADR-005)**:Phase 3 全部 detector(包括已完成的 OB / Displacement)切换为 Pine→Python 翻译路径。每个 detector ~1-2 天(对比 from-scratch ~5-6 天),节省 ~3-4 周。详见 `docs/PINE_TO_PYTHON_METHODOLOGY.md` 7 步流程 + `docs/PINE_INDICATOR_INVENTORY.md` 候选清单。

**任务清单**(每个 PDA 走 Pine→Python 7 步流程):

- [ ] **Internal Paper Broker 实现(纯代码撮合)** — 新增任务(v1.1,参见 ADR-001 v2)
  - 新增 `adapters/broker/internal_paper.py`,按 BrokerAdapter interface 实现
  - 撮合参数(滑点、延迟等)参考 Phase 1-2 PILOT 的真实 TV UI 数据校准
  - Phase 4 切入生产路径,TV UI Adapter 降级为可选验证工具
  - **ADR 编号调整**:本任务 ADR 编号从 ADR-005 改为 **ADR-006**(ADR-005 让位 Pine→Python translation policy / Decision #26)
- [⏳] **OB Pine→Python redo (v3)** — Sprint 1.A,Decision #26 全栈 redo
  - 当前 v2 (commit `3dbe692`) detector 内部判据 v3 redo via Pine
  - **Patrick 协助挑 OB Pine 候选**(候选:Drevax / +ts / ICT mentor;LuxAlgo SMC 是 swing-based 不优先,Decision #24 已确认)
  - schema (Pydantic OrderBlock + state machine + quality flags + validator) 保留,internal 替换
  - 测试套(32 单测)作 black-box behavioral specs,legitimate 差异走对齐
  - 工时:~2 天(若 Pine 候选好);3+ 天(若需 adapter 层修正)
- [⏳] **Displacement Pine→Python redo (v3)** — Sprint 1.A
  - 当前 v2 (commit `f248c38`) detector 内部 redo via Pine
  - 可能 absorb 进 OB / MSS 的 Pine 内部判据,或独立 Pine
  - 工时:~0.5-1 天
- [ ] **Breaker Block** — Pine→Python(`breaker_block.yaml` → `breaker.py`)Sprint 2
  - 候选:LuxAlgo SMC Breaker / +ts ICT Breaker / Drevax
  - 工时:~1.5 天
- [ ] **Propulsion Block** — Pine→Python(`propulsion_block.yaml` → `propulsion_block.py`)Sprint 2
  - 候选:LuxAlgo SMC Premium/Discount + ICT 社区 PB
  - mean_threshold = 0.5(YAML 已锁定)
  - 工时:~1 天
- [ ] **Unicorn Model** — Pine→Python(`unicorn_model.yaml` → `unicorn.py`)Sprint 2
  - 复合概念,可能多 Pine 输出组合(Breaker + FVG)
  - 工时:~2 天
- [ ] **OTE Zone** — Pine→Python(`ote_zone.yaml` → `ote_zone.py`)Sprint 2
  - 候选:LuxAlgo SMC OTE / Drevax Fibonacci
  - 0.62 / 0.705 / 0.79 三档(锁)
  - 工时:~1 天

**每个 PDA Pine→Python 7 步**(详见 `docs/PINE_TO_PYTHON_METHODOLOGY.md`):
1. Pine 选优(Patrick TV 协助挑)
2. +ts label fork 暴露 ground truth
3. Python translation
4. 与 +ts fork 输出对齐 ≥ 95%
5. Adapter wrap(套用既有 Pydantic schema)
6. 视觉 sanity(L4 demo + viz)
7. Commit + 归档

**DoD**:
- 5 个核心 PDA 全部 Pine→Python 翻译完成(OB v3 / Breaker / Propulsion / Unicorn / OTE)
- IFVG 在 Phase 2 已 redo(同 Sprint 1.A)
- 所有 +ts fork 对齐 ≥ 95%
- 视觉 sanity Patrick pass
- 整体性能:6 个 PDA 并行检测 < 50ms

**经验时长**:**Sprint 1-2 ≈ 1.5-2 周**(对比原 v1.4 baseline 3-4 周;节省 ~50%)

> **v1.3 调整(保留)**:Inversion FVG → Phase 2(Patrick 节奏偏好:每概念一次做完)
> **v1.4 调整(保留)**:Displacement → Phase 3 提前(Decision #23)
> **v1.5 调整**:全部 detector Pine→Python(Decision #26 / ADR-005);Phase 2/3 已完成 detector v3 redo

---

#### 阶段 4: Structure 引擎

**前置条件**:阶段 3 通过

> ⚠️ **v1.5 战略调整(Decision #26 / ADR-005)**:Phase 4 全部 detector 走 Pine→Python 翻译路径。每个 ~1-2 天,合计 ~1-2 周(对比 from-scratch 路径 2-3 周;节省 ~30-40%)。

**任务清单**(每个 detector 走 Pine→Python 7 步流程):

- [ ] **MSS Detector** — Pine→Python — Sprint 3,**最高优先**
  - 理由:OB v3 的 formation_type 回填依赖此 detector(#019-r1)
  - 候选:LuxAlgo SMC MSS / Drevax MSS
  - 工时:~1.5 天
- [ ] **Liquidity Sweep Detector**(BSL / SSL sweep) — Pine→Python — Sprint 3,**次高优先**
  - 理由:OB v3 简化 sweep 切真版(Decision #24 留扩展点)
  - 候选:LuxAlgo SMC Liquidity Sweep / Drevax Stop Hunt
  - 工时:~1.5 天
- [ ] **CISD Detector**(Change in State of Delivery) — Pine→Python — Sprint 3
  - 关联:OB ↔ CISD 二元论(冲突 #005)
  - 候选:LuxAlgo SMC + ICT 2022 mentorship 衍生
  - 工时:~1.5 天
- [ ] **Dealing Range** 识别 — Pine→Python — Sprint 3
  - 候选少,可能要项目自构(若 Pine 不足)
  - 工时:~1 天
- [ ] **Premium / Discount / Equilibrium** 区分 — Pine→Python — Sprint 3
  - 候选:LuxAlgo SMC Premium-Discount
  - 简单几何(50% 中线)
  - 工时:~1 天
- [x] ~~Displacement Detector~~ — **v1.4 已移至 Phase 3**(v1.5 redo via Pine 同步)

**DoD**:同 PDA 流程(Pine→Python 7 步 + +ts fork ≥ 95% 对齐 + 视觉 sanity)

**经验时长**:**Sprint 3 ≈ 1-1.5 周**(对比原 v1.4 baseline 2-3 周;节省 ~50%)

---

#### 阶段 5: Liquidity 引擎 + Confluence 评分

**任务清单**:

- [ ] BSL / SSL 池识别(未被扫的 swing H/L)
- [ ] EQH / EQL 识别
- [ ] Draw on Liquidity 推导
- [ ] Key Level Marker(PDH/PDL/PWH/PWL/PMH/PML)
- [ ] IPDA 20/40/60 day range
- [ ] NWOG / NDOG 识别
- [ ] Killzone / Macro Window 时间窗
- [ ] **Confluence Scoring Engine** — 综合评分核心
  - 权重配置化
  - 维度可扩展
  - 打分可解释(每个分数能追溯到哪些维度贡献)

**DoD**:
- 所有 liquidity 类能被代码正确识别
- Confluence 评分在已知 "高质量位置" 上能给出高分,"随机位置" 上给低分
- 评分有 explain 接口(输出贡献分解)

**经验时长**:2-3 周

---

#### 阶段 6: 第一个 Entry 模型(Unicorn)+ Ranker 原型

**前置条件**:阶段 5 通过

**任务清单**:

- [ ] 阅读 `sops/entry/unicorn.yaml`
- [ ] `/plan-eng-review` → Unicorn entry design doc
- [ ] 实现 `entry_engine/base.py`(Entry 基类)
- [ ] 实现 `entry_engine/unicorn_entry.py`:
  - detection_sequence 7 步
  - SL 计算
  - TP 计算(多级,含 partial)
  - invalidation 条件
- [ ] 实现 `confluence_engine/ranker.py`(初版,只处理单品种单信号)
- [ ] 单元测试 + 历史回放 sanity check
- [ ] **新增**:生成信号后,输出"可读的 trade plan"到日志(JSON + 人读版本)
- [ ] `/review`

**DoD**:
- Unicorn entry 在 NQ 历史数据上能识别出合理 setup
- SL/TP 位置在图表上视觉合理
- 人读版 trade plan 可直接给你手动跟单对照

**经验时长**:2 周

---

#### 阶段 7: Bias 层 LLM 集成

**前置条件**:阶段 6 通过

**任务清单**:

- [ ] `adapters/llm/base.py` + `anthropic.py` + `gemini.py`
- [ ] Prompt 模板框架(从 YAML 渲染为 LLM prompt)
- [ ] `utils/prompt_builder.py`(读 SOP YAML + concept YAMLs → 拼 prompt)
- [ ] Prompt Caching 工具(cache key 管理 + keep-alive)
- [ ] `bias_engine/daily.py` — Daily Bias 完整实现
  - 数据准备(代码)
  - Prompt 构造
  - LLM 调用
  - 结果解析(Pydantic)
  - 写 Redis
- [ ] `tools/prompt_tester.py` — 离线跑 prompt,对比不同 provider/model 输出
- [ ] Weekly / Session / Intraday Profile Bias 的实现
- [ ] Fallback 逻辑:Anthropic 失败 → Gemini
- [ ] Cost tracking(记录每次 LLM 调用的 token + 费用)

**gstack 工作流**:
- Prompt 设计完成,用 `/review` 审 prompt 本身
- Provider abstraction 实现后,用 `/review`

**DoD**:
- 能在每天 00:00 自动跑 Daily Bias 并写 Redis
- 人工对 10 个真实日期跑 Daily Bias,主观评价质量 ≥ 80% 合理
- Anthropic 手动故意断网,系统能 fallback 到 Gemini
- Prompt Caching 命中率(second-call)> 90%
- 月度 LLM 成本在预期范围内(< $50)

**经验时长**:2-3 周

---

#### 阶段 8: HTF Orderflow 叙事 + Trading Plan 合成

**任务清单**:

- [ ] `orderflow_engine/htf_orderflow.py` — 每 15 分钟叙事(hybrid)
- [ ] `trading_plan/generator.py` — 合成日盘 Trading Plan:
  - 整合 Weekly/Daily/Session Bias
  - 附 HTF Orderflow 当前状态
  - 列出 Key Levels / Active PDAs / DOL
  - 生成可能情景(bullish continuation / reversal 等)
- [ ] Trading Plan 以飞书卡片格式推送(每天 NY AM 开始前)

**DoD**:
- 每天 NY AM 开始前,你手机上收到完整 Trading Plan
- Plan 内容与你手动分析一致性 ≥ 80%

**经验时长**:1-2 周

---

#### 阶段 9: Entry 模型批量(剩余 7 个)

**任务清单**(同阶段 6 流程,逐个走):

- [ ] OTE Entry
- [ ] ICT 2022 Entry
- [ ] Silver Bullet
- [ ] Turtle Soup
- [ ] IFVG Entry
- [ ] Venom Model
- [ ] OSOK

**DoD**:
- 8 个 Entry 模型全部实现并通过 sanity check
- Ranker 能在多信号场景中选出"最优"(人工复核一致率 ≥ 80%)

**经验时长**:3-5 周(每个约 3-5 天)

---

#### 阶段 10: 订单管理 + 风控 + Dead Man's Switch

**任务清单**:

- [ ] `risk_engine/gate.py`:
  - 单笔风险检查
  - 日亏损限制
  - 日交易次数限制
  - 并发持仓限制
  - Prop firm 规则(如适用)
- [ ] `risk_engine/position_sizing.py` — 仓位计算
- [ ] `order_engine/state_machine.py` — 订单状态机(pending → filled → partial → closed)
- [ ] `trade_manager/`:
  - Partial exits(25/50/75 或其他策略)
  - Trailing stop
  - Invalidation 监控
  - Breakeven 移动
- [ ] `dead_man_switch/`:
  - NY 15:55 强制平仓
  - 断连检测与降级
  - 异常 shutdown handler
  - 心跳机制
- [ ] 紧急平仓 CLI 命令(ssh 到服务器,`ict-trader flatten-all`)

**gstack 工作流**:
- 所有涉及资金/订单的代码,**必须**跑 `/cso` 做安全审计
- `/review` 彻底审查

**DoD**:
- 模拟 10 种异常场景(断网、broker 异常、LLM 异常、资金不足、订单 reject 等),全部有预期行为
- NY 15:55 平仓在模拟时间下能按时触发
- 紧急 CLI 能一键平所有仓

**经验时长**:2-3 周

---

#### 阶段 11: Paper Trading 全链路联调

**前置条件**:阶段 10 通过

**任务清单**:

- [ ] 在 TV Paper Trader 上开新账户
- [ ] 跑完整系统(无人值守模式),每天 NY 全程
- [ ] 连续跑 2 周,每日检查:
  - Trading Plan 是否合理?
  - 信号是否识别到位?
  - 下单/平仓时机是否与计划一致?
  - 有无未捕获异常?
- [ ] 飞书推送样本审查(是否清晰?是否过度刷屏?)
- [ ] PnL 统计(虽然不作为 MVP 验收标准,参考意义)
- [ ] 体感优化(Telegram 通知频率、格式等)

**DoD**:
- 连续 2 周无宕机
- 每天都产出完整 Trading Plan + 至少 1 次下单循环
- 飞书推送清晰可读
- **你主观判断"这个系统可以替我盯盘了"**

**经验时长**:2-3 周(含观察期)

---

#### 阶段 12: 上云 + Docker 化

**前置条件**:阶段 11 通过

**任务清单**:

- [ ] 选定 VPS(东京 / 新加坡),2 CPU / 4GB 起步
- [ ] SQLite 迁移到 PostgreSQL(schema 迁移脚本)
- [ ] Docker 化:
  - `Dockerfile`(多阶段构建)
  - `docker-compose.yml`(ict_core + redis + postgres)
  - 健康检查配置
- [ ] 部署脚本(ansible 或 shell)
- [ ] 日志收集(至少本地轮转 + 飞书告警)
- [ ] Secret 管理(API keys 通过环境变量)
- [ ] Network 配置(SSH 密钥 + 防火墙)
- [ ] 在 VPS 上重新跑 paper trading,验证无水土不服

**DoD**:
- VPS 上稳定跑 paper trading 1 周
- 模拟 VPS 重启,系统 auto-recovery
- 本地 + VPS 日志能对齐查看

**经验时长**:1-2 周

---

#### 阶段 13: Broker 切换(TV Paper → Tradovate Demo)

**前置条件**:阶段 12 通过 + 你已注册 Tradovate demo 账户

**任务清单**:

- [ ] 实现 `adapters/broker/tradovate.py`:
  - WebSocket 实时数据
  - REST 下单
  - 订单状态同步
  - 持仓同步
- [ ] 单元测试 + 集成测试
- [ ] Config 切换:`broker.active: tradovate`
- [ ] 在 Tradovate demo 账户跑 1 周
- [ ] 与 TV Paper 对比结果一致性

**gstack 工作流**:
- Tradovate adapter 完成后,**必做** `/cso` 安全审计(API key 泄露、越权下单等)

**DoD**:
- Tradovate demo 账户稳定跑 1 周
- 订单生命周期完整(pending / fill / partial / cancel / reject)都被正确处理
- 断线重连机制在 Tradovate 下验证过

**经验时长**:1-2 周

---

#### 阶段 14: Demo Account 完整验证

**前置条件**:阶段 13 通过

**任务清单**:

- [ ] 在 Tradovate demo 账户连续跑 **至少 4 周**(硬性要求)
- [ ] 期间覆盖:
  - 正常交易日 × N
  - NFP 日
  - FOMC 日
  - 周末跨周
  - VIX 高波动日
  - 低流动性日
- [ ] 每周做一次 `/retro` 复盘:
  - 系统表现
  - 异常场景
  - 改进点
- [ ] 任何异常 bug 修复后,2 周内不上 live(观察窗口)
- [ ] 生成完整 4 周 report

**DoD**:
- 4 周无重大事故
- PnL 趋势可观察(不必为正)
- 系统 uptime > 99%
- 所有预期事件(NFP / FOMC / 周末)都被正确处理
- **你主观判断"可以上真实资金了"**

**经验时长**:4-6 周(不可压缩)

---

#### 阶段 15: Live 小仓上线

**前置条件**:阶段 14 通过

**任务清单**:

- [ ] 小仓位上线(建议 < $5K 或 prop firm 最小 eval 账户)
- [ ] **第一周每天手动监控**(不放全自动)
- [ ] 一周后逐步减少监控
- [ ] 一个月后评估:
  - PnL
  - 系统稳定性
  - 心理负担
- [ ] 考虑扩仓 / 功能迭代

**DoD**:
- Live 账户稳定运行 1 个月
- 没有系统性失误
- 你能安心睡觉

**经验时长**:持续进行

---

## Part 5: 关键技术决策记录(ADR)

### ADR-001: 双 LLM Provider 抽象

**决策**:同时支持 Anthropic + Google Gemini
**理由**:
- 单一供应商依赖风险
- 中国大陆访问稳定性需要冗余
- 未来可做 consensus check

**替代方案**:
- 只用 Anthropic(成本最低,但风险集中)
- 多家 Load Balancing(过度工程,破坏 cache)

### ADR-002: Redis 作为进程间共享状态

**决策**:MVP 即引入 Redis
**理由**:
- 多 async task 共享状态
- LLM 结果缓存
- 可观测性("能 redis-cli GET 查看实时状态")

**替代方案**:
- Python `multiprocessing.Manager`(上云时要重构)
- SQLite(并发锁问题)

### ADR-003: SQLite 先行,上云前换 PostgreSQL

**决策**:MVP 用 SQLite
**理由**:
- 0 运维开销
- 单机性能足够
- SQLAlchemy 迁移成本低

### ADR-004: 不做回测框架,Paper Trading 替代

**决策**:MVP 跳过回测
**理由**:
- 回测框架投入周期长
- Paper Trading 能真实反馈
- 用户已实盘验证 thesis,不需要统计回测

**风险**:无法快速参数调优
**缓解**:Paper Trading 足够长(4+ 周)能逼出问题

### ADR-005: gstack 作为正式工作流

**决策**:`/plan-eng-review`、`/review`、`/investigate`、`/cso`、`/careful`、`/retro` 正式纳入
**理由**:
- L2→L3 翻译质量是项目最大风险
- `/plan-eng-review` 强制先想清楚再写代码
- `/review` 提供"自动同事" code review

### ADR-006: [SUPERSEDED by ADR-001 v2] Broker 抽象层(原两段式)

> **本条已被 ADR-001 v2 取代(2026-04-24,v1.1)**。权威决策见:
> - `docs/ADR/001-broker-adapter-choice.md`(v2,三段式)
> - `docs/ADR/004-tradingview-mcp-usage-boundary.md`(MCP 使用边界)
> - `docs/ADR/archive/001-broker-adapter-choice-v1.md`(v1 历史存档)

**新决策**:Phase 1-2 PILOT TV UI Paper(via MCP)→ Phase 3 Internal Paper Broker → Phase 13 Tradovate。业务代码通过 `BrokerAdapter` interface 保持零改动。

原 v1 决策(TV Paper Trader 直接用到 Phase 11,然后切 Tradovate)已被推翻,原因见 ADR-001 v2 的 "为什么推翻" 节(核心:Patrick 已验证 TV UI 自动化可工作,Phase 12 上云前 TV 必须退出生产路径)。

### ADR-007: FVG 作为 PILOT PDA

**决策**:第一个实现 FVG,验证 L2→L3 方法论
**理由**:
- FVG 几何规则最简单
- 用户最熟悉
- 即使做错也容易看出

### ADR-008: Confluence Ranker 不用 LLM

**决策**:跨组信号 Ranker 纯代码
**理由**:
- 保持确定性(可回放)
- 性能需求(毫秒级决策)
- LLM variance 会引入不稳定

### ADR-009: 日内平仓统一 NY 15:55 ET

**决策**:所有品种统一 NY 15:55 强制平仓
**理由**:简单一致,避免多时区复杂性

### ADR-010: 默认微型合约

**决策**:默认 MNQ / MES / MGC 等微型合约
**理由**:
- 降低 MVP 风险
- 合约规格差异通过 config 抽象处理

---

## Part 6: 风险登记册

| # | 风险 | 概率 | 影响 | 缓解 |
|---|---|---|---|---|
| R-01 | **L2 → L3 翻译质量不足**(最大风险)| 高 | 致命 | Part 11 方法论 + gstack 工作流 + 视觉 sanity check + PILOT 验证 |
| R-02 | LLM Provider 不可用(Anthropic 在国内被限)| 中 | 高 | 双 Provider 抽象 + Gemini fallback + 海外 VPS |
| R-03 | Broker API 断连 | 高 | 中 | 心跳 + 重连 + 断连期间"不开新仓" |
| R-04 | 系统自动下单但 broker 实际未成交(silent fail)| 低 | 致命 | 订单状态机强一致性 + 定时全量 reconcile + 飞书告警 |
| R-05 | LLM 输出 JSON 格式错误 | 中 | 低 | Anthropic tool_use 强制 schema + Pydantic validator |
| R-06 | Prompt cache 失效导致成本暴涨 | 中 | 中 | keep-alive + 成本监控 + 月度预警 |
| R-07 | 你 VPS 被攻击 / API key 泄露 | 低 | 致命 | 密钥环境变量 + `/cso` 审计 + fail2ban + 定期轮换 |
| R-08 | 实盘 PnL 不符预期 | 中 | 中 | paper + demo 累计 6 周验证 + `/retro` 持续复盘 |
| R-09 | 系统长跑后内存泄漏 | 中 | 中 | 压力测试 24h + 定时健康检查 + 定期 restart |
| R-10 | 工程拖期 > 半年 | 中 | 中 | 严格 DoD + 阶段不重叠 + 定期 `/retro` 评估方向 |
| R-11 | Prop firm 规则未编码,违规 | 中 | 高 | Risk Engine 明确编码 Ylos/TPT 规则 + 实盘前模拟违规场景测试 |
| R-12 | 用户(你)心理压力过大弃坑 | 低 | 高 | 分阶段验证 + 允许调整节奏 + paper/demo 先行降低心理负担 |

---

## Part 7: 监控、告警与可观测性

### 7.1 日志分级

```
DEBUG   — 开发调试(默认关闭)
INFO    — 正常运行事件(下单、bias 生成、PDA 识别)
WARNING — 可恢复异常(LLM retry、broker 短时断连)
ERROR   — 错误(下单失败、数据缺失)
CRITICAL — 致命(持仓失控、dead man 触发)
```

所有日志结构化 JSON,便于后期查询。

### 7.2 飞书告警级别

| 级别 | 触发条件 | 推送方式 |
|---|---|---|
| INFO | 信号触发、下单成功 | 普通消息 |
| WARNING | LLM fallback、broker 短时断连 | 普通消息 + 每小时汇总 |
| URGENT | broker 断连 > 30 秒、LLM 全部 fallback 失败 | @所有人 + 置顶 |
| CRITICAL | dead man switch 触发、持仓异常、系统即将崩溃 | @所有人 + 置顶 + 手机振动 |

### 7.3 健康检查指标

每分钟记录并监控:
- 系统心跳(last_heartbeat_at)
- Broker 连接状态
- Redis 连接状态
- LLM API 最近 1 小时调用成功率
- 当日 PnL
- 当日交易次数
- 持仓数量

### 7.4 定时任务

```yaml
scheduled_jobs:
  daily_bias:        "0 0 * * *"   # 每日 00:00 ET
  session_bias:      ["02:00", "07:00", "13:00"]  # KZ 前
  orderflow:         "*/15 * * * *"  # 每 15 分钟
  ny_1555_flatten:   "55 15 * * 1-5"  # 工作日 NY 15:55
  daily_review:      "0 16 * * *"     # 16:00 ET
  weekly_review:     "0 17 * * 5"     # 周五 17:00 ET
  health_check:      "* * * * *"      # 每分钟
  cost_report:       "0 0 1 * *"      # 每月 1 日
```

### 7.5 运维命令(CLI)

```bash
ict-trader status          # 系统状态
ict-trader positions       # 当前持仓
ict-trader flatten-all     # 紧急平仓
ict-trader pause           # 暂停(不开新仓)
ict-trader resume          # 恢复
ict-trader bias --show     # 查看当前 bias
ict-trader logs --tail     # 实时日志
```

---

## Part 8: 测试策略

### 8.1 测试金字塔

```
           /\
          / E2E \        5%(少量,成本高)
         /------ \
        / Integr. \      20%(broker adapter、LLM 集成)
       /----------\
      /  Unit Test \     75%(每个 PDA/structure detector 都覆盖 20+ cases)
     /------------ \
```

### 8.2 单元测试要求

每个 detector / engine 必须覆盖:
- Happy path(正常识别)
- Edge cases:
  - 周末断裂
  - 数据缺失
  - 极端 K 线形态(doji / 大阳线 / 大阴线 / 跳空)
  - 不同时间框架的组合
  - Partial fill / Order reject
- 状态转换完整性(所有 state → state 路径)
- 确定性(同输入跑 100 次输出一致)
- 性能(单次调用 < N ms)

### 8.3 集成测试

- Broker adapter 连通性测试
- LLM Provider fallback 测试
- Redis 读写一致性
- SQLite 事务完整性
- 飞书推送真实推送测试

### 8.4 端到端测试

- 回放历史数据,跑完整 pipeline(data → bias → entry → order → management)
- 验证指标:信号数量、下单成功率、平仓时机

### 8.5 混沌测试(上云后)

- 随机 kill broker 连接
- 随机 kill Redis
- 随机让 LLM 返回错误 / timeout
- 观察系统恢复能力

---

## Part 9: 配置管理规范

### 9.1 配置文件分类

```
config/
├── system.yaml           系统级(运行模式、时区等)
├── llm.yaml              LLM 配置
├── broker.yaml           Broker 配置
├── risk_params.yaml      风控参数
├── trading_mode.yaml     交易模式
├── instruments.yaml      品种定义
├── ranker.yaml           Ranker 权重
├── notification.yaml     飞书 webhook 等
└── schedule.yaml         定时任务
```

### 9.2 敏感信息

**永远不进 Git**:
- API keys(Anthropic, Google, Broker, Feishu)
- 账户密码

**使用 `.env`**:
```bash
ANTHROPIC_API_KEY=sk-...
GEMINI_API_KEY=...
TRADOVATE_API_KEY=...
FEISHU_BOT_WEBHOOK=...
```

YAML 引用:
```yaml
llm:
  anthropic:
    api_key: !env ANTHROPIC_API_KEY
```

### 9.3 配置热加载

风控参数、模式切换等支持**热加载**(无需重启进程)。关键参数改动触发飞书通知:

```
📢 Risk param changed:
  per_trade_risk_pct: 2.0 → 1.5
  by: manual via CLI
  at: 2026-05-01 14:32 ET
```

### 9.4 配置版本化

`config/` 纳入 Git,但敏感值用占位符。每次 production 改动:
1. Git commit 配置变更
2. 飞书通知团队(虽然是单人,也留 audit trail)
3. 系统记录变更日志

---

## Part 10: 附录

### 10.1 术语表

详见 `knowledge/GLOSSARY.md`。

### 10.2 参考文档

- `knowledge/README.md` — L1/L2 知识库总入口
- `knowledge/COVERAGE.md` — Phase 1 inventory 覆盖追踪
- `knowledge/CONFLICTS.md` — 冲突裁决记录
- `docs/L2_TO_L3_METHODOLOGY.md` — L2→L3 翻译方法论(Part 11 独立文件)
- `docs/ARCHITECTURE.md` — 架构详细图(Part 2 补充)
- `docs/ADR/` — 架构决策记录

### 10.3 外部依赖清单

- Anthropic API:https://docs.anthropic.com
- Google Gemini API:https://ai.google.dev
- TradingView Paper Trader API:(需申请文档)
- Tradovate API:https://api.tradovate.com
- 飞书机器人 Webhook:https://open.feishu.cn

### 10.4 命令速查

```bash
# 开发
pytest tests/                      # 跑测试
mypy src/                          # 类型检查
ruff check src/                    # lint

# 运行
python -m ict_trader              # 启动系统
python -m tools.visualize_pda NQ  # PDA 可视化

# gstack
/plan-eng-review                   # 实现前
/review                            # 实现后
/investigate                       # 诊断问题
/cso                               # 安全审计
/retro                             # 周复盘

# 运维
ict-trader status
ict-trader flatten-all
ict-trader pause
```

---

## Part 11: 翻译方法论(双轨)

> ⚠️ **v1.5 调整(Decision #26)**:Pine→Python 是 detector 主路径;L2→L3 from-scratch 是 Phase 5+ 自构层主路径。

### 11.1 Pine→Python(detector 主路径)
**适用**:Phase 2-4 全部 PDA / Structure detector(包括已完成的 FVG / IFVG / OB / Displacement v3 redo)
**详见**:`docs/PINE_TO_PYTHON_METHODOLOGY.md` 7 步流程
**配套**:`docs/PINE_INDICATOR_INVENTORY.md` 候选清单

### 11.2 L2→L3 from-scratch(自构层主路径)
**适用**:
- Phase 5 Confluence Engine(SOP 编排)
- Phase 6 Entry Models(SL/TP/qty 决策)
- Phase 7 Daily Bias LLM(narrative 推理)
- Phase 10 Risk Manager / Position Manager
- Phase 1 BrokerAdapter / DataPipeline / TV MCP(基础设施 — 已完成)

**详见配套文件**:`docs/L2_TO_L3_METHODOLOGY.md`

核心要点(自构层适用):
1. 每个 SOP / Entry Model / Engine 走标准 7 步翻译流程
2. 视觉化 Sanity Check 是硬性要求,不能跳过
3. gstack `/plan-eng-review` 在实现前运行
4. gstack `/review` 在实现后运行
5. YAML 与代码不符时,有明确决策树

---

## 文档维护

- 本文档是 **ACTIVE BASELINE**
- 所有需求变更先改本文档,再改代码
- 每阶段 DoD 通过后,在本文档对应阶段 check ☑
- 每次 `/retro` 后回顾本文档是否需要更新

**版本历史**:
- v1.0(2026-04-23):初始版本
- v1.1(2026-04-24):Phase 2 启动 + IFVG 并入 Phase 2(决策 15)
- v1.2(2026-04-24):IFVG / Displacement Phase 调整
- v1.3(2026-04-24):baseline 升级(决策 14)
- v1.4(2026-04-25):Phase 2 PILOT 收口 + Phase 3 启动 + Decision #21/#22 落地
- **v1.5(2026-04-28):Decision #26 战略 pivot — Pine→Python 全栈替代 from-scratch detector;Phase 5/6/7 主线加速;Phase 7 Sprint 1 即启动;新方法论 PINE_TO_PYTHON_METHODOLOGY + PINE_INDICATOR_INVENTORY;ADR-005 改 Pine policy(Internal Paper Broker 让位 ADR-006);保留 Decision #21/#23/#25 锁定原则**
- v1.1(2026-04-24):ADR-001 升级到 v2(TV UI Paper → Internal Paper → Tradovate 三段式),新增 ADR-004(TradingView MCP 使用边界)。Part 4 Phase 1/3 任务表相应调整,Part 5 ADR-006 标记为 SUPERSEDED。
- v1.2(2026-04-24):Part 2.3.2 Broker Abstraction code block 改为精简说明 + 指向 ADR-001 v2 / `adapters/broker/base.py` 权威源,对齐 9 方法 contract + `BrokerCapabilities` + 状态机。原 6 方法 code block(含 `connect` / `get_market_data`)移除,市场数据脱钩到 `DataSource`(ADR-002 v2)。遵循 Part 5 ADR-006 的 supersede 处理 pattern,避免 baseline 与实现双份维护。
- v1.3(2026-04-24):Phase 2 scope 扩展到 **FVG + IFVG 完整实现**(原 v1.0-v1.2 把 IFVG 归到 Phase 3),Phase 3 任务表移除 "Inversion FVG" 项并把 DoD 从 6 个 PDA 改为 5 个。触发自 Patrick 节奏偏好 "每个概念聚焦解决,不拆散"。Phase 2 任务表同步增加:可翻译性诊断前置步骤、Pine benchmark 指标选定流程、IFVG detector 实现 + 测试 + 可视化。Sanity check 数据窗口口径从 "NQ 过去 1 个月 5m" 放宽为 "Stage C 能拉到的短窗口高分辨率 + 人眼审视,不足再回补 Stage D"。配套 memory 决策 13-15 + CHANGELOG v1.3。
- v1.4(2026-04-25 → 2026-04-26):
  * **2026-04-25 Phase 2 PILOT 收口** — Pine 基准 alignment 92.75% (硬闸 70% PASS),L4 demo schema bridge 7/7 valid Order,Decision #21 锁定"FVG 识别 = 纯几何 + session-break, 质量 = flag"原则,推广至 Phase 3 所有 PDA。conflicts.md #029 / #031 / #032 全部 lock。Phase 2 任务表全标 [x]。**Phase 3 启动**(Internal Paper Broker + OB + Breaker + Propulsion + Unicorn + OTE,5 个 PDA + 1 个新 broker)。配套 memory 决策 21 / 22 + CHANGELOG v1.4。Phase 2 commits:`38cfce6` (detector + 30 测试) → `de0b69c` (L4 demo + viz + Pine benchmark) → `d2e10cc` (Decision #21 闭环) → `3227ff3` (L4 v4 + schema bridge)。
  * **2026-04-26 OB 概念 lock + Displacement detector 提前** — Patrick 直接定义 OB 三部分(sweep + 反向 K cluster + displacement-close-through-cluster-last-K-open),Decision #23 留痕。冲突 #019/#022 全部 lock。**Displacement detector 从 Phase 4 提前到 Phase 3**(Phase 6 Entry Model 需要事件流接口,Patrick 复议确认 detector 化 + (II) anchor-parametrized 接口)。Phase 3 任务表新增 Displacement detector 项,Phase 4 同名项标 ~~已移~~。OB yaml v1.0→v1.1, displacement yaml v1.0→v1.2。Phase 3 OB 工作量从 5 天调整到 ~6 天(+1 天 Displacement)。

---

- **v1.5 (2026-04-28)**:Decision #26 战略 pivot — Pine→Python 全栈替代 from-scratch detector;Phase 5/6/7 主线加速;Phase 7 Sprint 1 即启动;新方法论 `docs/PINE_TO_PYTHON_METHODOLOGY.md` + `docs/PINE_INDICATOR_INVENTORY.md`;ADR-005 改 Pine policy;保留 Decision #21/#23/#25 锁定原则
- **v1.6 (2026-04-28)**:Decision #27 / Taxonomy v2.1 全栈重构 — 5 层架构(Atoms/Detectors/SOPs/Engines/System)+ 7 类 ~50 atoms 显式;corpus 目录从 `pda/` `liquidity/` `structure/` `bias/` 4 子目录重组到 `gap/` `delivery/` `key_level/` `external_liq/` `event/` `narrative/` 6 子目录(+ time/ + meta/ 保留);新建 14 个 atom yaml + 1 SOP yaml(trading_plan_synthesis);Stop Hunt 作 LIQUIDITY_SWEEP variant;MMSM 独立 yaml 与 MMBM 平级;Inducement / BOS / Swing Point 独立 yaml;8 个 Layer 4 Engine 显式化;GLOSSARY v1.0 → v2.0(全栈重写);关联 conflicts.md #035

---

**END OF IMPLEMENTATION PLAN v1.6**
