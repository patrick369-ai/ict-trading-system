# ICT 系统知识库 · 覆盖矩阵 (COVERAGE)

- **版本**: Phase 2 v1.0
- **作用**: 记录 Phase 1 inventory ↔ Phase 2 实际交付的映射关系,明确哪些在 MVP 内、哪些 tier2 延后、哪些合并
- **读者**: Phase 3 SOP 实现、Phase 4 Python 加载器、后续 tier2 扩展时的规划者

---

## 1. 总览

| 维度 | Phase 1 Inventory | Phase 2 MVP 交付 | 覆盖率 |
|---|---|---|---|
| Concepts | 135 候选 | **34** | 25% (Tier 1 核心) |
| SOPs | 60 候选 | **30** | 50% (Tier 1 核心 + 合并) |
| 冲突 | 25 条 | 5 条硬冲突已裁决 + locked 参数 | 20% (阻塞 MVP 的全部处理) |

**MVP 裁剪原则** (来自 `concepts_inventory.md` + `sops_inventory.md`):
- 先生成 Tier 1 核心 (全共识 + 工程化程度高) → MVP 完成
- Tier 2 (外围 / 场景特化) → tier2 扩展阶段再生成
- Tier 3 (引用出现过但语料稀) → 暂不生成,仅在 inventory 记录

---

## 2. Concepts 覆盖详情

### 2.1 已交付 MVP (34 个) — 参见 `GLOSSARY.md`

### 2.2 Tier 2 延后列表 (核心 14 个,在 MVP YAML 中以 `# tier2, deferred` 标注)

| ID | 类别 | 理由 / 何时补 | 在 MVP 中的引用位置 |
|---|---|---|---|
| `IMPLIED_FVG` | PDA | 无实际缺口的隐式 FVG,MVP 由 FVG + CE 代替 | `concepts/pda/ce.yaml` |
| `VOLUME_IMBALANCE` | PDA | Candle body 间的 VI,可用 FVG 近似 | `concepts/pda/ce.yaml` |
| `VACUUM_BLOCK` | PDA | NWOG 是其典型子情况,MVP 由 NWOG 覆盖 | `concepts/time/nwog.yaml` |
| `REJECTION_BLOCK` | PDA | 极端 wick 拒绝;可延后 | `concepts/pda/order_block.yaml` |
| `MITIGATION_BLOCK` | PDA | Breaker = failed Mitigation,已在 Breaker notes 体现 | `concepts/pda/order_block.yaml`, `breaker_block.yaml`, `propulsion_block.yaml` |
| `INVERSION_BREAKER` | PDA | Breaker 的反转版本,MVP 由 INVERSION_FVG 代表 | `concepts/pda/breaker_block.yaml`, `mean_threshold.yaml` |
| `BALANCED_PRICE_RANGE` | PDA | 双向重叠区;Venom 需用,MVP 由 FVG overlap 替代 | `sops/entry/venom.yaml`, `concepts/liquidity/liquidity_void.yaml` |
| `OLD_HIGH_LOW` | Liquidity | BSL/SSL 的父概念抽象;MVP 由 BSL/SSL + HTF_KEY_LEVELS 覆盖 | `htf_key_levels.yaml`, `bsl.yaml`, `ssl.yaml`, `equal_highs_lows.yaml`, 等 |
| `LIQUIDITY` | Liquidity | 父分类;BSL/SSL 已独立建档 | `bsl.yaml`, `ssl.yaml`, `equal_highs_lows.yaml`, `draw_on_liquidity.yaml` |
| `JUDAS_SWING` | Structure | PO3 Manipulation 同义,MVP 由 POWER_OF_3 覆盖 | `concepts/structure/power_of_3.yaml` |
| `SECOND_STAGE_DISTRIBUTION` | Structure | MMxM Stage 2 的 50% SMR-to-liquidity 门槛;关键但 tier2 | `concepts/structure/{mmxm,mmbm,mmsm}.yaml` |
| `WEEKDAY_PROFILE` | Structure | 周内节奏 (周一 M / 周二 T);正交于 WEEKLY_RANGE_PROFILE | `concepts/structure/weekly_range_profile.yaml`, `sops/bias/intraday_profile_bias.yaml` |
| `DAILY_PROFILE` | Structure | 3 种日内剧本 (LR-NYC / NYR / NYM);MVP 内嵌在 INTRADAY_PROFILE_BIAS_SOP | `sops/bias/{session_bias,intraday_profile_bias}.yaml` |
| `ORG` | PDA | Opening Range Gap (日内版 NWOG);MVP 由 NWOG/NDOG 近似 | `concepts/pda/ce.yaml`, `concepts/time/{nwog,ndog}.yaml`, 等 |

**Tier 2 扩展时机**: Phase 4 MVP 稳定后 → 第二轮知识库扩展

### 2.3 合并处理 (Phase 2 合并规则)

| 原 inventory 候选 | 实际交付 | 处理方式 |
|---|---|---|
| BISI + SIBI (2 个独立) | `FVG` 内 `variants: [BISI, SIBI]` | **variants 合并** |
| PDH + PDL + PWH + PWL + PMH + PML (6 个独立) | `HTF_KEY_LEVELS` 内 `variants: [PDH_PDL, PWH_PWL, PMH_PML]` | **variants 合并** |
| PREMIUM + DISCOUNT + EQUILIBRIUM (3 个独立) | `PREMIUM_DISCOUNT` 内 `zones: [PREMIUM, DISCOUNT, EQUILIBRIUM]` | **zones 合并** |
| STOP_HUNT + STOP_RAID (2 个独立) | `LIQUIDITY_SWEEP` 内 `variants: [GENERIC, STOP_HUNT, STOP_RAID]` | **variants 合并** |
| MMBM + MMSM | `MMXM` 内 `composed_of: [MMBM, MMSM]` + 3 份独立文件 | **composed_of + 独立** |
| Killzones (ASIA/LO/LC/NY_AM/NY_PM/NY_LUNCH/NFP/FOMC) (8 个) | `KILLZONE` 内 `variants: [8 个]` | **variants 合并** |
| Macro windows (09:50/10:50/等) (8 个) | `MACRO_WINDOW` 内 `variants: [8 个]` | **variants 合并** |

---

## 3. SOPs 覆盖详情

### 3.1 已交付 MVP (30 个) — 参见 `GLOSSARY.md`

### 3.2 Tier 2 延后 SOPs (关键类别)

| 原 inventory 条目 | 归宿 | 说明 |
|---|---|---|
| `PARTIAL_EXIT_25_50_75_SOP` | **内嵌到** `TRADE_MANAGEMENT_SOP.strategies[default_25_50_75]` | 按 Phase 2 合并规则 |
| `RUNNING_DOWN_EQUITY_SOP` | **内嵌到** `TRADE_MANAGEMENT_SOP.strategies[running_down_equity]` | 按 Phase 2 合并规则 |
| `TRAILING_STOP_40_20_SOP` | **内嵌到** `TRADE_MANAGEMENT_SOP.trailing_modes[trailing_40_to_20_day]` | 按 Phase 2 合并规则 |
| `INVALIDATION_CHECK_SOP` | **内嵌到** `TRADE_MANAGEMENT_SOP.global_invalidation` | 按 Phase 2 合并规则 |
| `DAILY_LOSS_LIMIT_SOP` | **内嵌到** `RISK_GATE_SOP` (`daily_loss_count` / `max_daily_losses` 参数) | 按 Phase 2 合并规则 |
| `CPM_01` ~ `CPM_13` (13 个 Charter Models) | **tier2, deferred** (`sops_inventory.md` 已标注) | MVP 的核心入场逻辑由 ICT_2022 / OTE / UNICORN / OSOK 承载,Charter 展开在 tier2 |
| `BREAKER_ENTRY_SOP` | **tier2, deferred** | Breaker 入场逻辑已在 UNICORN_ENTRY_SOP 的 overlap 算法中内嵌 |
| `WEEKLY_REVIEW_SOP` / `MONTHLY_REVIEW_SOP` | tier2 延后 | MVP 只交付 POST_TRADE + DAILY_REVIEW,周/月度自顶而下由 DAILY 聚合 |
| `NEWS_IMPACT_SOP` | tier2 延后 | 已由 `ECONOMIC_CALENDAR_SCAN_SOP` 覆盖新闻窗识别 |

---

## 4. 事件清单覆盖

18 个运行时事件名统一落在 `events.yaml`,分 6 类:

| 类别 | 事件数 | 示例 |
|---|---|---|
| market_data | 4 | `NEW_TICK`, `NEW_BAR_CLOSED`, `NEW_LTF_CANDLE_CLOSED`, `NEW_HTF_CANDLE_CLOSED` |
| analysis | 5 | `MSS_EVENT`, `CISD_EVENT`, `DISPLACEMENT_EVENT`, `LIQUIDITY_SWEEP_EVENT`, `IFVG_FORMED` |
| time | 1 | `TIME_WINDOW_ENTERED` |
| order | 3 | `ORDER_FILLED`, `ORDER_PARTIAL_FILLED`, `ORDER_REJECTED` |
| trade_lifecycle | 3 | `TRADE_CLOSED`, `TRADE_STOPPED_OUT`, `TRADE_INVALIDATED` |
| control | 1 | `RISK_GATE_PASSED` |

**注**: `TRADE_SIGNAL_GENERATED` 在 RISK_GATE trigger 中引用但未入 events.yaml 主清单 (属 Phase 4 补录项 — 是 RISK_GATE 的上游事件,其 emitter = 各 Entry SOP 的 output)。

---

## 5. 冲突裁决覆盖

Phase 1 `conflicts.md` 识别 25 条跨文件冲突 + 6 条 out-of-scope。Phase 2 处理了**阻塞 MVP 的所有硬冲突**:

| # | 冲突 | MVP 状态 | 锁定参数位置 |
|---|---|---|---|
| #002 | PB MT = 50% (Drevax) vs 80% (Playbook v1) | ✅ 已裁决 50% body | `propulsion_block.yaml` `mean_threshold: 0.5 locked: true` |
| #005 | CISD 与 OB 的先后关系 | ✅ 已裁决二元论 | `cisd.yaml` triggers + `order_block.yaml` depends_on |
| #012 | Weekly Profile 3 / 6 / 12 变体数 | ✅ 已裁决 12 | `weekly_range_profile.yaml` 12 variants |
| #022 | Displacement 量化判据 (ICT 无量化) | ✅ 项目自定 1.5 × ATR | `displacement.yaml` `atr_multiple: 1.5` |
| #024 | OTE 62/79 vs 62/70.5/79 | ✅ 已裁决 62/70.5/79 | `ote_zone.yaml` `ote_bounds: [0.62, 0.79]` + sweet_spot 0.705 |

**剩余 20 条冲突**: 分为 2 类处理
- **非阻塞 MVP** (如术语别名差异、次要数值差异): Phase 4 加载时按 `inventory_ref` 查表
- **out-of-scope** (如 6 条跨语料扩展性概念): 已在 `conflicts.md` 标明,不进 MVP

---

## 6. 缺口跟踪 (What's NOT Covered)

MVP **有意跳过**的项目,以便后续扩展者不做重复调研:

### 6.1 交易工具类
- MT5 / MT4 / TradingView 的 EA/指标实现 — 属 Phase 5 代码实现
- Broker 接入 (Rithmic / CQG / Interactive Brokers) — 属 Phase 5

### 6.2 情境特化 SOPs (tier2)
- **Per-instrument override**: GC/CL 的特殊 killzone 时间、SI 的 London Open 偏置 — 当前用通用 KILLZONE + parameters 覆盖
- **Per-session override**: Asia Session 的低流动性调整 — tier2 的 `ASIA_SESSION_ADAPTATION_SOP`
- **Macro event override**: FOMC 当日的风险降档 — 当前在 `RISK_GATE_SOP` 以参数体现,tier2 可独立 SOP

### 6.3 高阶复盘
- Weekly / Monthly Review 独立 SOPs — tier2,当前由 DAILY_REVIEW 聚合
- 跨周/跨月的 Bias 准确率 backtest loop — Phase 5 级别

---

## 7. 变更日志 (Phase 2 → Phase 4 过渡)

- **2026-04-22**: Phase 2 YAML 交付 (64 文件)
- **2026-04-22**: Phase 2 自查通过 (`phase2_review_report.md`,24.4/25)
- **2026-04-23**: Phase 4 启动
  - 4 MINOR 处理: tier2 注释规范化 / SB+TS notes 补充 / sops_inventory Charter 段补注 / events.yaml 新建
  - 文档三件套: GLOSSARY.md / COVERAGE.md / README.md

后续变更请追加 changelog,勿覆盖历史。
