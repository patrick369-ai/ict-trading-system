# ADR-005: Pine→Python translation as primary detector path

**Status**: Accepted
**Date**: 2026-04-28
**Decision**: Patrick(Decision #26 战略 pivot)
**Context**: 本 ADR 替代 task #54 中临时占位的 ADR-005 槽位(Internal Paper Broker)。Internal Paper Broker 的 ADR 让位 ADR-006(尚未编写,Phase 3.1 启动时再补)。

---

## Context

InnerCircleTrader 项目原 baseline(IMPLEMENTATION_PLAN v1.4)规划所有 PDA / Structure detector 走 from-scratch 路径(L2 yaml → design doc → Python 实现 → 30+ 单测 → Pine benchmark)。截至 2026-04-28,已完成:
- Phase 2 FVG + IFVG detector(commit `d2e10cc`,Pine alignment 92.75% via twingall)
- Phase 3.OB + Displacement detector(commit `bcae61b`,v2 整改 commit `3dbe692`)

剩余 Phase 3 后续(Breaker / Propulsion / Unicorn / OTE)+ Phase 4 全部(MSS / CISD / Liquidity Sweep / Dealing Range / Premium-Discount)按原计划继续 from-scratch 需 ~9 周。

### 战略悖论

Patrick 在 OB v2 整改完成后做战略 review 时识别出:
- 我们用 Pine 社区指标(twingall)作 Phase 2 benchmark + 92.75% 通过 → **已默认 Pine 是 ground truth**
- Phase 3.OB 因 LuxAlgo SMC 口径不匹配 → Decision #24 跳 Pine benchmark 硬闸 → 产出"既不对齐 Pine 也无 canonical 验证"的 detector
- Phase 3.OB v2 整改是错路径上的精装修 — 修了 5 处 quality 问题,但战略层错位没解决

### 经济账

| 路径 | 单 detector 工时 | 9 个剩余 detector 工时 |
|---|---|---|
| from-scratch | ~5-6 天 | ~9 周 |
| Pine→Python | ~1-2 天 | ~2-3 周 |
| **节省** | — | **6-7 周** |

节省的 6-7 周直接投入 Phase 5(Confluence)/ Phase 6(Entry Models)/ Phase 7(Daily Bias LLM)— 这才是这套系统对实盘 P&L 有正贡献的差异化层。

---

## Decision

**所有 detector(包括已完成的 FVG / IFVG / Displacement / OrderBlock)** 切换为 Pine→Python 翻译路径。**不保留 from-scratch detector**(避免双轨维护成本)。

### 实施流程

```
Pine 源码 review
    ↓
+ts label fork 暴露逐 bar 输出作 ground truth
    ↓
Python translation(geometric + state machine)
    ↓
与 +ts fork 输出对齐 ≥ 95%
    ↓
Adapter wrap(套用既有 Pydantic schema:state machine + quality flags + model_validator + event)
    ↓
视觉 sanity check(L4 demo + viz_ob)
    ↓
commit(单 detector 1-2 天)
```

详见 `docs/PINE_TO_PYTHON_METHODOLOGY.md`。

### 适用范围

**全部生效**:
- Phase 2 FVG / IFVG(Sprint 1 redo via twingall pinescript)
- Phase 3.OB + Displacement(Sprint 1 redo,需 Patrick 协助挑 OB Pine 候选)
- Phase 3 后续:Breaker / Propulsion / Unicorn / OTE(Sprint 2)
- Phase 4 全部:MSS / CISD / Liquidity Sweep / Dealing Range / Premium-Discount(Sprint 3)

**不适用**(保留 from-scratch / 项目自构):
- Phase 5 Confluence Engine(SOP 编排 — 项目自构,无 Pine 等价)
- Phase 6 Entry Models(SL/TP/qty 决策 — 项目自构)
- Phase 7 Daily Bias LLM(narrative 推理 — LLM 驱动,无 Pine 等价)
- Phase 10 Risk Manager / Position Manager(风控逻辑 — 项目自构)
- Phase 1 BrokerAdapter / DataPipeline / TV MCP(基础设施 — 项目自构)

### 保留的资产(不浪费)

- **Pydantic schema**:OrderBlock / FVG / IFVG / Displacement / OBState / OBFormationType / state machine / quality flags / model_validator / None convention(Decision #25 整改产物)
- **测试 suite**:62 个单测作 black-box behavioral specs,Pine 版重建后大部分应继续 pass
- **知识库 yaml**:概念定义 + ICT canonical reference 不变;`implementation_strategy` 段标 `pine_to_python`
- **L4 schema bridge**:`tools/ob_l4_demo.py` `_build_order_from_ob` 等映射逻辑保留

### 锁定原则在 Pine 翻译版仍适用

- **Decision #21**(识别 = 几何 / 结构条件,质量 = flag)
- **Decision #23**(概念定义本身的属性 = 识别条件,quality 加成 = flag)
- **Decision #25**(None / UNCLASSIFIED = 未知,不当 False;quality flag 填充时序 convention)

Pine 翻译版若与 ICT canon 偏离 → adapter 层修正 + 写 conflicts.md 留痕。**ICT canon primacy 仍是最高约束**(`feedback_ict_canon_primacy.md` 不变)。

---

## Consequences

### Positive

- **节省 6-7 周差异化预算**,直接投入 Phase 5/6/7 真差异化层
- Pine 社区指标经过 stress test,更接近成熟基准
- detector 体系 ~2 周完整就位,Phase 5 启动门槛大幅降低
- Phase 7 LLM Daily Bias 可与 detector 翻译并行启动(独立 track)

### Negative / Risk

- **OB 没有 ICT-canonical Pine 候选**(已知 LuxAlgo SMC swing-based 与 ICT 候选不一致,Decision #24)
  - Mitigation:Patrick 在 TV 上挑更接近 ICT canon 的 fork(候选:Drevax / +ts / ICT mentor 私推)
  - Fallback:adapter 层修正 swing→candle 转换 + 写 conflicts.md 留痕
- **既有 62 测试可能部分失败** — Pine 版与 from-scratch 版语义不完全等价
  - Mitigation:legitimate 差异走 v3 重新对齐;non-legitimate 失败 = Pine 实现 bug,修
- **Pine 指标质量参差** — 需选优 + 跨指标对齐
  - Mitigation:Pine inventory 阶段做横向对比;选 ICT-canonical 最近的;必要时多指标融合

### Neutral

- 抛弃了 Phase 2/3 已完成的 detector 内部判据(沉没成本),但 Patrick 明确"不接受沉没成本"
- 学习曲线:Pine 与 Python 语义略有差异,初期翻译需熟悉 Pine 内置函数

---

## Alternatives Considered

### Alternative A: 保留 Phase 2/3 已完成 detector,后续走 Pine→Python(双轨)
**Rejected**:维护两套 detector 长期成本远高于一次性 redo;不一致的语义会污染下游 Phase 5/6 测试

### Alternative B: 完全放弃 Pine,from-scratch 路径继续
**Rejected**:经济账 -7 周,且 Phase 3.OB 已暴露 from-scratch 与 benchmark 不能同源的根因

### Alternative C: 部分 detector(简单的)from-scratch,部分(复杂的)Pine 翻译
**Rejected**:边界判定主观,且不解决 benchmark 同源问题

---

## Implementation Plan

详见:
- `/mnt/e/ICT Trading Workshop/Decision_26_Strategic_Pivot_Master.md` Part 2 Sprint 时间表
- `docs/IMPLEMENTATION_PLAN.md` v1.5(Phase 2-3-4-5-6-7 重排 + Pine 路径声明)
- `docs/PINE_TO_PYTHON_METHODOLOGY.md`(实施步骤 + adapter wrap 模板)
- `docs/PINE_INDICATOR_INVENTORY.md`(每概念 Pine 候选 + 选优理由)

---

## References

- Decision #21 — 识别 / 质量分离铁则(`Project_Memory_and_Strategy.md` Part 3.1)
- Decision #22 — Phase 2 PILOT 收口
- Decision #23 — OB 三部分定义 + Displacement detector 化
- Decision #24 — Phase 3.OB 跳 Pine benchmark 硬闸(本 ADR 触发的根因悖论)
- Decision #25 — OB v2 整改(本 ADR 之前的最后一次 from-scratch 路径精装修)
- Decision #26 — 战略 pivot 主决策(本 ADR 即落实)
- conflicts.md #033 — 战略 pivot lock
- conflicts.md #034 — OB Pine 候选风险(swing-based vs candle-based)
