# ADR-002: 历史数据源 — 分段递进(试用源 → Databento 正式)

**状态**:Accepted(试用阶段);**最终签字延后到 Phase 3 前**
**日期**:2026-04-23
**决策人**:Patrick

---

## Context(背景)

Phase 1-2 需要的历史数据量:**NQ + GC 过去 3-6 个月 1 分钟 K 线**,用于:

- Phase 1 数据管道压力测试 / 聚合结果对照 TV 图表
- Phase 2 FVG PILOT 的 100+ 样本 sanity check(ICT 可视化审阅)
- Phase 3 核心 PDA 每个 30-50 样本复核
- 后续 Structure / Entry Model 都需要回放历史数据

需求画像:

- **精度**:至少 1m OHLCV,带 tick 或 sub-minute 更好
- **准确性**:官方交易所数据,非合成
- **成本**:Phase 1-2 PILOT 阶段不想在数据上花钱
- **时间轴**:至少覆盖最近 6 个月,可选回溯数年
- **合约处理**:能明确区分 front-month,支持手动切 roll

潜在候选:

| 源 | 成本 | 覆盖 | API 质量 | 备注 |
|---|---|---|---|---|
| tvdatafeed(非官方 TV scraper) | 免费 | 较全 | Python 包,依赖 TV 账号 | 灰色地带,可能随时失效 |
| polygon.io | 免费 tier 有限,$29/月起 | 近 2 年 1m | 官方 REST + WebSocket,质量高 | 期货数据在更贵 tier |
| Databento | 按量付费,历史 NQ/GC 1m 约 $100-300 covers 3-6 月 | 交易所官方数据 | 高质量,行业标准 | Phase 3+ 正式路径 |
| CME DataMine | 官方但贵 | 全量 | 繁琐,适合机构 | 过度 |
| yfinance / Interactive Brokers TWS | 免费 / 账户附带 | 较差(1m 数据稀疏) | 延迟数据多 | 不适合 ICT 精度 |

本项目:

- `IMPLEMENTATION_PLAN.md` Part 4.1 阶段 1 含"历史数据回填工具"
- Part 8 测试策略依赖历史数据做 E2E 回放

## Decision(决策)

**分两段**:

**段 1 — Phase 1 开工 到 Phase 2 PILOT 完成(预计 3-6 周)**:
- 主用 **tvdatafeed**(或 polygon.io 免费 tier 作备)
- 下载 NQ / GC 过去 3 个月 1m 数据,存 `data/historical/*.parquet`
- 用途仅限开发 / PILOT sanity check,**不参与任何生产/发布路径**

**段 2 — Phase 3 核心 PDA 批量实施前**:
- 评估是否切 **Databento** 为正式数据源
- 签字前做一次小规模比对(同日期 NQ 1m,看 Databento vs tvdatafeed 差异)
- 确认后写 ADR-002-R1(Revision 1)正式定稿
- Phase 3+ 的所有测试数据 / 回放基准统一换 Databento

**段 1 的交付物**:`tools/backfill_historical.py` 支持 `--source {tvdatafeed,polygon}`,源切换无需动业务代码

## Rationale(理由)

- **不让"选数据源"卡住 Phase 1 开工**:tvdatafeed 是最低摩擦选项,1 天内搞定
- **避免过早承诺昂贵路径**:Phase 1-2 的数据量级还在"摸索"阶段,订阅 Databento 可能超出实际需要
- **Phase 3 时机合适**:届时对"实际需要覆盖多长 / 什么品种 / 什么 TF"已有清晰需求,Databento 询价更准
- **tvdatafeed 的已知风险**(依赖 TV 账号、非官方 scraper 可能失效)可以通过 **parquet 本地缓存**(已进 `data/historical/`)化解 —— 一次下来,后面即使源失效也有备份

## Alternatives Considered(备选方案)

### 方案 A:Phase 1 就订阅 Databento,一步到位
- 优点:数据质量最高,正式路径;省一次迁移
- 缺点:前期成本 $100-300,此时还不确定具体要多少;配置 Databento 的 schema / 合约映射学习成本在最焦虑的 Phase 1 头上
- 为什么没选:过早优化,不符合"依赖驱动、一次做一件事"

### 方案 B:只用 polygon.io(付费 tier)
- 优点:单一源,REST API 规范
- 缺点:期货数据要 Starter ($29/月) 以上,1m 历史深度不如 Databento,不是交易所官方
- 为什么没选:既不最便宜也不最好,中间态

### 方案 C:混合 tvdatafeed + yfinance,完全零成本
- 优点:白嫖
- 缺点:yfinance 期货 1m 数据不全,时区 / 合约月份处理需自己拼,容易出错
- 为什么没选:Phase 2 PILOT 对数据准确性敏感,不能在基础数据上带噪声

## Consequences(影响)

### 积极
- Phase 1 无数据成本阻塞
- 数据源切换抽象化:`tools/backfill_historical.py --source ...`,Phase 3 只换 `--source databento`
- 本地 parquet 缓存让"源失效"变成非阻塞事件

### 消极 / 风险
- tvdatafeed 可能因 TV 改动而失效 → 缓解:**Phase 1 启动当周**就一次性下好 NQ + GC 3-6 月数据,存 parquet;即使源挂掉,PILOT 数据不受影响
- 段 1 数据 vs 段 2 数据可能有微小差异 → 缓解:Phase 3 切换时做一次样本对比,若差异 > 0.1%(价格层面)记 ADR 决定如何处理
- 双阶段意味着 Phase 3 前要再开一次 ADR(ADR-002-R1),增加流程开销 → 接受

### 对现有代码 / 计划的影响
- 无需修改 `IMPLEMENTATION_PLAN.md` baseline(原文没指定具体源)
- Phase 1 新增工具:`tools/backfill_historical.py`(已在 Part 4.1 任务清单)
- Phase 3 前置 task:"评估 Databento 并签 ADR-002-R1"

## Implementation Notes(实施说明)

- 不在 `pyproject.toml` 主依赖中固化数据源 SDK(避免切换时动主依赖)
- `tools/backfill_historical.py` 通过 **CLI 可选扩展** 方式装数据源 SDK(例:`pip install tvdatafeed` 单独装)
- Parquet schema 固定:`symbol / timeframe / open / high / low / close / volume / ts_utc`,源无关
- 下载时落盘 `data/historical/<symbol>_<tf>_<yyyyqq>.parquet`,带 source 元数据

## Revisit Trigger(重新评估条件)

- **Phase 3 启动前必做**:ADR-002-R1 正式定稿 Databento 或替代源
- tvdatafeed 在段 1 内失效 → 立即切 polygon.io 免费 tier,不等 Phase 3
- 实际存储 / IO 成本高于预期(> $50/月),评估是否需要 Polygon 代替 Databento
- Phase 12 上云后,如 VPS 在东京 / 新加坡,考虑数据 latency 对选源的影响

## References(引用)

- `docs/IMPLEMENTATION_PLAN.md` Part 4.1 阶段 1 任务清单
- `docs/IMPLEMENTATION_PLAN.md` Part 8 测试策略
- `docs/phase0_delivery_report.md` Section 6 Phase 1 前置决策
- tvdatafeed: https://github.com/StreamAlpha/tvdatafeed (非官方,风险提示)
- Databento: https://databento.com/
- Polygon.io Futures API: https://polygon.io/docs/futures
