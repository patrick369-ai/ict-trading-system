# Pine 指标 inventory(每概念 Pine 候选清单)

**Status**: v0 — Decision #26 / ADR-005 / `PINE_TO_PYTHON_METHODOLOGY.md` 配套
**Date**: 2026-04-28
**Purpose**: 为 Phase 2-4 全部 detector 列出 1-2 个最佳 Pine 候选 + 选优理由,作 Pine→Python 翻译的源头清单。

**填充节奏**:Sprint 1 起逐 detector 填充(每个 detector 启动前 Patrick TV 协助挑 + 我评估)。

---

## 候选 Pine 指标库索引

### 通用 Pine 来源(已知)
- **LuxAlgo SMC**(Smart Money Concepts):涵盖 OB / Liquidity / FVG / Breaker / Premium-Discount / OTE / MSS。**注意:OB 是 swing-based,与 ICT canon candle-based 不一致**(Decision #24)
- **Drevax** indicators:ICT 流派,部分指标更接近 ICT canon
- **+ts fork**:常用于在原指标基础上加 label / box 暴露内部状态作 ground truth(Phase 2 已用此模式)
- **ICT mentor 私推 indicators**:ICT 教学体系内部推荐(Patrick 通过 mentorship 渠道获取)
- **twingall**:Phase 2 已用,纯几何 FVG,ICT canon 一致

### inventory 表(逐 detector 填)

#### Phase 2 redo

##### FVG(Fair Value Gap)
- **当前 Phase 2 实现**:`pda_engine/fvg.py`(from-scratch,已 Pine alignment 92.75%)
- **选定 Pine**:**twingall**(已用 + workshop 已有 pinescript:`fvg_pine_indicator_with_ts.pinescript`)
- **选优理由**:(1) ICT canon 一致 — 纯 3-bar 几何缺口;(2) Phase 2 已经 92.75% 对齐,翻译版应继续接近;(3) +ts label fork 已存在,ground truth 现成
- **风险**:无重大风险,翻译应直接套既有 schema
- **预计工时**:0.5 天
- **状态**:Sprint 1.A 待启动

##### IFVG(Inversion FVG)
- **当前 Phase 2 实现**:`pda_engine/ifvg.py`(from-scratch)
- **选定 Pine**:**待挑**(twingall 是否覆盖 IFVG?需 Patrick 确认 + workshop 检查)
- **候选**:
  - twingall FVG 派生(若有 inversion 段)
  - LuxAlgo SMC IFVG
- **风险**:IFVG 概念较冷,Pine 实现可能少
- **预计工时**:0.5 天
- **状态**:Sprint 1.A 待选优

#### Phase 3 redo

##### OrderBlock
- **当前 Phase 3.OB v2 实现**:`pda_engine/order_block.py`(from-scratch,Decision #25 v2 整改;Pine alignment 失败 LuxAlgo SMC 是 swing-based)
- **选定 Pine**:**待挑** ⚠️(需 Patrick 在 TV 协助 30 分钟挑候选)
- **候选**:
  - **LuxAlgo SMC OB**(swing-based,与 ICT canon candle-based 不一致 — 不优先;若选则需 adapter 层 swing→candle 转换)
  - **Drevax Order Block**(可能 ICT canon 较近)
  - **+ts ICT OB fork**(若存在)
  - **ICT mentor 私推**(Patrick mentorship 渠道)
- **风险**:**最高风险概念** — 已知 LuxAlgo 不匹配,需找替代
- **回退路径**:
  - (a) 若找到 ICT-canonical Pine 候选 → 直接翻译
  - (b) 若没有 → adapter 层修正 swing→candle + 写 conflicts.md #034 lock
  - (c) 若 (b) 也不行 → OB v3 标 deferred,等 Phase 5 启动后再回头
- **预计工时**:2 天(若 Pine 候选好);3+ 天(若需 adapter 层大量修正)
- **状态**:**等 Patrick 协助挑 Pine 候选** ★

##### Displacement
- **当前 Phase 3 实现**:`pda_engine/displacement.py`(from-scratch,Decision #23 detector 化 + (II) anchor-parametrized 接口)
- **选定 Pine**:**可能不独立翻译**(待评估)
- **候选**:
  - 直接 absorb 进 OB / MSS 的 Pine 内部判据(Pine 社区少有独立 Displacement 指标)
  - 若必须独立:LuxAlgo Energetic Move 或类似
- **风险**:Pine 社区 Displacement 实现稀缺,可能保持当前判据(close-through-anchor pure geometry)+ adapter wrap
- **预计工时**:0.5-1 天
- **状态**:Sprint 1.A 待评估

#### Phase 3 后续

##### Breaker Block
- **候选**:
  - **LuxAlgo SMC Breaker**(swing failure → 翻转 OB)
  - **+ts ICT Breaker fork**
  - **Drevax Breaker**
- **风险**:与 OB 同源,若 OB 选 swing-based 则 Breaker 应一致;若 OB 选 candle-based 则 Breaker 也要 candle-based
- **预计工时**:1.5 天
- **状态**:Sprint 2 待启动

##### Propulsion Block
- **候选**:
  - LuxAlgo SMC Premium/Discount + Continuation OB 组合
  - ICT 社区 PB 指标
- **关键参数**:`mean_threshold = 0.5`(已锁,conflicts.md #002 lock)
- **预计工时**:1 天
- **状态**:Sprint 2 待启动

##### Unicorn Model
- **候选**:
  - **LuxAlgo SMC**(Breaker + FVG 重叠检测)
  - 可能需多 Pine 输出组合(Breaker + FVG)
- **复杂度**:复合概念,可能需自行组合多 Pine 翻译版
- **预计工时**:2 天
- **状态**:Sprint 2 待启动

##### OTE Zone
- **候选**:
  - **LuxAlgo SMC OTE**
  - **Drevax Fibonacci OTE**
- **关键参数**:0.62 / 0.705 / 0.79 三档(锁)
- **复杂度**:简单几何
- **预计工时**:1 天
- **状态**:Sprint 2 待启动

#### Phase 4 全部

##### MSS(Market Structure Shift)
- **候选**:
  - **LuxAlgo SMC MSS**
  - **Drevax MSS**
- **优先级**:**最高优先**(OB v2 formation_type 回填依赖此 detector,#019-r1)
- **预计工时**:1.5 天
- **状态**:Sprint 3 待启动

##### CISD(Change in State of Delivery)
- **候选**:
  - LuxAlgo SMC + ICT 2022 mentorship 衍生
  - **关联**:OB ↔ CISD 二元论(冲突 #005)
- **预计工时**:1.5 天
- **状态**:Sprint 3 待启动

##### Liquidity Sweep
- **候选**:
  - **LuxAlgo SMC Liquidity Sweep**
  - **Drevax Stop Hunt**
- **优先级**:**次高优先**(OB v2 简化版 sweep 切真版,Decision #24 留扩展点)
- **预计工时**:1.5 天
- **状态**:Sprint 3 待启动

##### Dealing Range
- **候选**:
  - ICT 社区 Dealing Range 指标(较少 Pine 实现)
  - 可能要项目自构(若 Pine 不足)
- **预计工时**:1 天
- **状态**:Sprint 3 待启动

##### Premium-Discount
- **候选**:
  - **LuxAlgo SMC Premium-Discount**
  - **Drevax**
- **复杂度**:简单几何(50% 中线)
- **预计工时**:1 天
- **状态**:Sprint 3 待启动

---

## inventory 填充流程

每个 detector 启动 Pine→Python 翻译前:

1. **Patrick TV 协助** — 在 TV 上挑 1-2 个候选 Pine 指标,共享代码到 `/mnt/e/ICT Trading Workshop/`(参考 Phase 2 twingall 的工作流)
2. **我评估** — 按 `PINE_TO_PYTHON_METHODOLOGY.md` Step 1 选优标准评估,选定后填充本表
3. **+ts fork** — 若选定指标无 ts label fork,我做一个发回 Patrick 在 TV 加载产 ground truth
4. **进 Step 2-7** — 走完 7 步流程

---

## 版本历史

- v0 (2026-04-28):scaffold,Decision #26 全局 propagation 时建立。Sprint 1 起逐 detector 填充。
