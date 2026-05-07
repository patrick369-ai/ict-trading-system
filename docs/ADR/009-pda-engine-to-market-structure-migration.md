# ADR-009: `pda_engine/` → `market_structure/` 全栈迁移

**Status**: Accepted(codex 2026-05-01 architecture audit lock,实施 defer 至 Phase 11+)
**Date**: 2026-05-01(codex lock) / 2026-05-07(spec written by `ict-architecture-lead`)
**Decision Owner**: Patrick(2026-05-07 决断:先起 spec,3 空骨架不删,defer 实施)
**Author**: `ict-architecture-lead`(架构治理 Agent;Activity Actor 同名)
**Approved By**: User(Patrick)
**Dispatched by**: Main Session Claude(备用账号 PM)

---

## §1 Context(背景 — 完整演进史追溯)

> 本节为 ADR-009 的历史追溯证据,**不能被压缩为 reference**,内容由 PM 主控(Main Session Claude,备用账号)2026-05-07 整理并 inline 进 ADR §1。基于 subagent 深扫 `docs/IMPLEMENTATION_PLAN.md` / `instructions/Project_Memory_and_Strategy.md` / `docs/session_breaks/` / `docs/m1/` / `knowledge/conflicts.md` / `GLOSSARY.md` / `Decision_26_Strategic_Pivot_Master.md` / `Taxonomy_v2.1_Architecture_Layered.md` 全产出。

### §1.1 关键决策时间线(7 节点)

| 日期 | 决策 | 文件引用 |
|---|---|---|
| 2026-04-23 | Sprint 0 启动,IMPLEMENTATION_PLAN v1.1 隐式 3 层(Data → yaml → Detector) | `docs/IMPLEMENTATION_PLAN.md` v1.1 |
| 2026-04-26 | Decision #23 — OB 三要素 + Displacement 独立 detector | `Project_Memory_and_Strategy.md` #564-622 |
| 2026-04-28 早 | Decision #24 — Phase 3.OB 跳 Pine benchmark(战略错位伏笔) | 同上 #689-839 |
| **2026-04-28 傍晚** | **Decision #26 — Pine→Python pivot 全栈替代 from-scratch** | `/mnt/e/.../Decision_26_Strategic_Pivot_Master.md` + `docs/ADR/005` |
| **2026-04-28 午夜** | **Decision #27 — Taxonomy v2.1:5 层架构 + 7 类原子 + SOP yaml ≠ Engine py** | `/mnt/e/.../Taxonomy_v2.1_Architecture_Layered.md` + GLOSSARY v2.0 |
| **2026-05-01** | **M1 architecture audit — `pda_engine` → `market_structure` 替代 LOCK** | `docs/session_breaks/2026-05-01-m1-architecture-pre-feishu.md` |
| 2026-05-05 | codex → claude runtime swap(M1 acceptance done,architecture refactor 留 chore) | `docs/session_breaks/2026-05-05-m1-runtime-swap-...md` |

### §1.2 命名争议根源(`pda_engine` 为何过窄)

PDA = **P**rice **D**iscount **A**rray,ICT 一类特定概念(Fib 区 / key level 子集)。

但 `src/ict_trader/pda_engine/` 实际容纳的 detector(20 个 concept,18 个 .py 文件):

```
真 PDA(Key Level / 价格 array)只有:
  ├─ OTEZone (Fib 62-79% sweet spot)
  ├─ HTFPDAOverlap (多周期 PDA 重叠 — wave-1 加)
  ├─ DealingRange + PremiumDiscountZone (wave-2 加;同一 .py 文件)

非 PDA 但被错放在 pda_engine/:
  ├─ FVG / IFVG / BPR / OpeningGap        ← gap 类(internal liquidity)
  ├─ OrderBlock / Breaker                  ← delivery state change
  ├─ LiquidityPool / EqualLevels           ← external liquidity
  ├─ LiquiditySweep / CISD / Displacement / StructureEvent (MSS/BOS) / Inducement / SMTDivergence  ← event 类
  └─ AMDPhase                              ← narrative 类(wave-5 加)
```

**20 个 detector concept 里仅 ~3 个真是 PDA**。命名严重过窄 → Patrick 2026-05-01 lock 替换为 `market_structure`。

### §1.3 Decision #27 — 7 类原子分类(Taxonomy v2.1,ICT canonical 维度)

```
Layer 1: Atoms 7 类(~50 个)— src/market_structure/ 应有的子目录映射:

├─ A. Internal Liquidity (Gap 类,~10)
│   FVG / IFVG / BPR / VI / NWOG / NDOG / NY-Opening-Gap /
│   RTH-Opening-Gap / Suspension-Block / Liquidity-Void
│   → src: market_structure/gap/
│
├─ B. Delivery State Change (~5+tier2)
│   OB / Breaker / Mitigation / Rejection / Propulsion (+tier2)
│   → src: market_structure/delivery/
│
├─ C. Key Levels (~10)
│   NMO / TrueDayOpen / RTH-Open / London-Open / Asia-Open /
│   OTEZone / MeanThreshold / ConsequentEncroachment /
│   Equilibrium / Premium-Discount / HTFPDAOverlap / DealingRange
│   → src: market_structure/key_level/  (← 真 PDA 都在这)
│
├─ D. External Liquidity (~10+派生)
│   PDH/PDL / PWH/PWL / PMH/PML / Session-H/L / M90-H/L /
│   BSL/SSL / EQH/EQL / IPDA-Lookback / Asian-Range / DOL
│   → src: market_structure/external_liq/
│
├─ F1. Events (~7)
│   MSS / BOS / CISD / LiquiditySweep (含 Stop-Hunt variant) /
│   Displacement / SMTDivergence / Inducement
│   → src: market_structure/event/
│
├─ F2. Narrative (~6)
│   MMXM / MMBM / MMSM / Power-of-3 / Weekly-Profile /
│   Daily-Profile / AMDPhase
│   → src: market_structure/narrative/
│
├─ F3. Time (~2)
│   Killzone / Macro-Window
│   → src: time_engine/  (已存在,不动)
│
└─ F4. Foundation (~2)
    Swing-Point / Day-of-Week
    → src: market_structure/foundation/  (或共享 _swings.py)
```

`knowledge/concepts/` 已按这 7 类重组(Decision #27 已 lock),但 `src/` 同步 **未做**。

### §1.4 3 个空骨架的真意图(codex 决策)

| 空骨架(0 bytes) | codex 真意图归宿 | 当前实施状态 |
|---|---|---|
| `src/ict_trader/structure_engine/` | **Confluence Engine**(Phase 5)| ✅ 已实施 `confluence_engine/`(wave-1+3) |
| `src/ict_trader/liquidity_engine/` | LiquiditySweep detector + Confluence signal | ✅ LiquiditySweep 已 detector + Confluence v0.2 已实施 |
| `src/ict_trader/orderflow_engine/` | **Bias Engine**(Phase 7,LLM 叙事)| ✅ 已实施 4-tier `bias_engine/`(wave-2) |

3 空骨架**都已被 codex 决策替代,但目录骨架还在**。Patrick 2026-05-07 决断:**先保留作历史标记 + future audit,起 spec 后再决处置**(本 ADR §8 Non-goals)。

### §1.5 M1 没做完的 architecture refactor(留 chore)

codex 在 2026-05-01 architecture audit 已 lock:
> "**`pda_engine` 命名过窄且容易误导,应在 M1 被 `market_structure` 替代**"

实际 M1 sprint 0 做了什么:
- ✅ 创建 `src/ict_trader/market_structure/`(commit `fcc91cb` "feat: add M1 market structure projection")
- ✅ 放入 base types(Direction / EventStatus / EventFamily / EntityRef / PriceZone / MarketStructureEvent;现存 `base.py` / `models.py` / `projections.py` / `detector_stack.py`)
- ❌ **detector 文件未真迁过来**(都还在 `pda_engine/`)
- ❌ 7 类子目录未建

留作 "future sprint chore"。codex → claude runtime swap 时这是最大悬置项之一。

### §1.6 claude session wave 1-5 加重的隐性债(PM 失误,主控承认)

接管后 Main Session 没识别"`pda_engine → market_structure`"是已 lock 的悬置项,继续往 `pda_engine/` 添加 6 个新 detector:

| Wave | 新 detector | 应放位置(per Taxonomy v2.1) |
|---|---|---|
| W1-04 | Inducement | `market_structure/event/` |
| W1-05 | HTFPDAOverlap | `market_structure/key_level/`(真 PDA)|
| W2-06 | SMTDivergence | `market_structure/event/` |
| W2-07 | DealingRange + PremiumDiscountZone | `market_structure/key_level/`(真 PDA)|
| W5-02 | AMDPhase | `market_structure/narrative/` |

总计 wave 1-5 加了 6 文件 + ~1500 行代码到 `pda_engine/`,**违反 codex 已 lock 的命名替换 directive**。这是 PM 失误 — 应及早 surface 给 Patrick 而非默默继续。

### §1.7 Decision #21 / #25 / #26 / #27 跨 Phase 适用铁则

migration 时必须保留这些 lock(本 ADR §5 实施步骤、§9 success criteria 必须显式引用):

- **Decision #21**:识别 = 几何/结构条件,质量 = quality flag(non-emit gate)
- **Decision #25**:None / UNCLASSIFIED ≠ False;quality flag 时序 fill convention
- **Decision #26**:Pine→Python translation policy(detector 实施路径,见 ADR-005)
- **Decision #27**:5 层架构 + 7 类 atom + SOP yaml ≠ Engine py 锁

---

## §2 Status

**Accepted** — codex 2026-05-01 architecture audit 已 lock 命名替换;Patrick 2026-05-07 决断 spec 先行、实施 defer。

- 决策本身(rename + 重组结构):**Accepted**,锁定。
- 实施(代码 mv + import 重写 + test path mv + spec 更新):**Deferred**,见 §7 Schedule。
- 本 ADR 是 "spec only" 阶段产物;**不修改任何 `src/` 代码**。

---

## §3 Decision

将 `src/ict_trader/pda_engine/`(20 个 detector concept / 18 个 detector .py 文件 + 1 个 3185 行 mega `models.py`)整体迁移并按 ICT canonical Taxonomy v2.1 拆分为:

```
src/ict_trader/market_structure/
├── __init__.py           (re-export 7 子目录公共类型)
├── base.py               (现有,保留:Direction / EventStatus / EventFamily / EntityRef / PriceZone)
├── models.py             (现有,保留:MarketStructureEvent 等 M1 projection types)
├── projections.py        (现有,保留)
├── detector_stack.py     (现有,保留;import 改写到 7 子目录)
├── _geometry.py          ← 从 pda_engine/_geometry.py 迁入(共享 helper)
├── _swings.py            ← 从 pda_engine/_swings.py 迁入(共享 helper,foundation 类)
│
├── gap/                  Internal Liquidity(A 类)
│   ├── __init__.py
│   ├── fvg.py            ← from pda_engine/fvg.py
│   ├── ifvg.py           ← from pda_engine/ifvg.py
│   ├── bpr.py            ← from pda_engine/bpr.py
│   └── opening_gap.py    ← from pda_engine/opening_gap.py
│
├── delivery/             Delivery State Change(B 类)
│   ├── __init__.py
│   ├── order_block.py    ← from pda_engine/order_block.py
│   └── breaker.py        ← from pda_engine/breaker.py
│
├── key_level/            Key Levels(C 类,真 PDA)
│   ├── __init__.py
│   ├── ote_zone.py       ← from pda_engine/ote_zone.py
│   ├── htf_pda_overlap.py← from pda_engine/htf_pda_overlap.py
│   └── dealing_range.py  ← from pda_engine/dealing_range.py (DealingRange + PremiumDiscountZone)
│
├── external_liq/         External Liquidity(D 类)
│   ├── __init__.py
│   ├── liquidity_pool.py ← from pda_engine/liquidity_pool.py
│   └── equal_levels.py   ← from pda_engine/equal_levels.py
│
├── event/                Events(F1 类)
│   ├── __init__.py
│   ├── structure_event.py← from pda_engine/structure_event.py (MSS/BOS)
│   ├── cisd.py           ← from pda_engine/cisd.py
│   ├── liquidity_sweep.py← from pda_engine/liquidity_sweep.py
│   ├── displacement.py   ← from pda_engine/displacement.py
│   ├── inducement.py     ← from pda_engine/inducement.py
│   └── smt_divergence.py ← from pda_engine/smt_divergence.py
│
├── narrative/            Narrative(F2 类)
│   ├── __init__.py
│   └── amd_phase.py      ← from pda_engine/amd_phase.py
│
└── foundation/           Foundation(F4 类,可选 — 若 _swings.py 不够独立可建)
    └── __init__.py
```

`pda_engine/__init__.py`(231 行)的 re-export 与 `pda_engine/models.py`(3185 行 mega module)按 §5 Step 2 拆分到对应 7 子目录。

`pda_engine/` 目录在迁移完成后保留为空 `__init__.py` + deprecation comment(`docs/ADR/009` 引用),防止下游历史 reference 静默失败;视情况可在更晚阶段 archive。

---

## §4 Mapping(detector 文件 → 7 子目录详细映射)

完整文件级映射(以当前 `src/ict_trader/pda_engine/` 实际文件为准,2026-05-07 snapshot):

| 当前文件 | 行数 | 目标子目录 | 7 类 atom | 备注 |
|---|---:|---|---|---|
| `pda_engine/fvg.py` | 618 | `market_structure/gap/fvg.py` | A. Internal Liquidity | Pine→Python wave-1 已收 |
| `pda_engine/ifvg.py` | 504 | `market_structure/gap/ifvg.py` | A. Internal Liquidity | |
| `pda_engine/bpr.py` | 321 | `market_structure/gap/bpr.py` | A. Internal Liquidity | |
| `pda_engine/opening_gap.py` | 308 | `market_structure/gap/opening_gap.py` | A. Internal Liquidity | NWOG / NDOG / NY-OG / RTH-OG variant |
| `pda_engine/order_block.py` | 763 | `market_structure/delivery/order_block.py` | B. Delivery State | OB v3 (ADR-005 Pine pivot) |
| `pda_engine/breaker.py` | 431 | `market_structure/delivery/breaker.py` | B. Delivery State | |
| `pda_engine/ote_zone.py` | 409 | `market_structure/key_level/ote_zone.py` | C. Key Levels(真 PDA) | Fib 62-79% |
| `pda_engine/htf_pda_overlap.py` | 459 | `market_structure/key_level/htf_pda_overlap.py` | C. Key Levels(真 PDA) | wave-1 |
| `pda_engine/dealing_range.py` | 317 | `market_structure/key_level/dealing_range.py` | C. Key Levels(真 PDA) | DealingRange + PremiumDiscountZone(wave-2)|
| `pda_engine/liquidity_pool.py` | 323 | `market_structure/external_liq/liquidity_pool.py` | D. External Liquidity | |
| `pda_engine/equal_levels.py` | 427 | `market_structure/external_liq/equal_levels.py` | D. External Liquidity | EQH / EQL |
| `pda_engine/structure_event.py` | 452 | `market_structure/event/structure_event.py` | F1. Events | MSS / BOS |
| `pda_engine/cisd.py` | 214 | `market_structure/event/cisd.py` | F1. Events | |
| `pda_engine/liquidity_sweep.py` | 381 | `market_structure/event/liquidity_sweep.py` | F1. Events | 含 Stop-Hunt variant |
| `pda_engine/displacement.py` | 482 | `market_structure/event/displacement.py` | F1. Events | |
| `pda_engine/inducement.py` | 304 | `market_structure/event/inducement.py` | F1. Events | wave-1 |
| `pda_engine/smt_divergence.py` | 472 | `market_structure/event/smt_divergence.py` | F1. Events | wave-2 |
| `pda_engine/amd_phase.py` | 390 | `market_structure/narrative/amd_phase.py` | F2. Narrative | wave-5 (Power-of-3) |
| `pda_engine/_geometry.py` | 26 | `market_structure/_geometry.py` | (helper) | 共享 |
| `pda_engine/_swings.py` | 95 | `market_structure/_swings.py`(或 `foundation/_swings.py`) | F4. Foundation | Swing-Point |
| `pda_engine/base.py` | 41 | merge into `market_structure/base.py`(去重) | (helper) | base types 已在 `market_structure/base.py` 部分覆盖 |
| `pda_engine/models.py` | **3185** | 拆分至 7 子目录(详 §5 Step 2)| (mega) | 当前最大单文件 |
| `pda_engine/__init__.py` | 231 | `market_structure/__init__.py` re-export 收纳 | (re-export) | |

**总计**:18 detector + 4 helper(`_geometry` / `_swings` / `base` / `models`)+ 1 `__init__` = **23 .py 文件**;~11,153 行代码(含 3185 行 mega `models.py`)。`ls src/ict_trader/pda_engine/*.py | wc -l` 在 2026-05-07 baseline 返 23,与本表对齐。

**Time / Foundation 类不动**:
- Killzone / Macro-Window → `time_engine/`(已存在,本 ADR 不触碰)
- Swing-Point 由 `_swings.py` 提供,迁入 `market_structure/_swings.py` 后保持 import path 集中

---

## §5 Migration Steps(future sprint 实施 SOP — 6 step,每步可机器复跑)

以下步骤假定在单一 PR / 单一 day-of-effort 完成,顺序不可乱(否则 import 半红半绿)。每步 PM 复跑命令明示。

### Step 1 — 建 7 子目录骨架 + 文件 mv

```bash
# 1.a 建子目录
mkdir -p src/ict_trader/market_structure/{gap,delivery,key_level,external_liq,event,narrative,foundation}
for d in gap delivery key_level external_liq event narrative foundation; do
  touch src/ict_trader/market_structure/$d/__init__.py
done

# 1.b mv 18 detector + 2 helper 文件(per §4 Mapping)
git mv src/ict_trader/pda_engine/fvg.py            src/ict_trader/market_structure/gap/
git mv src/ict_trader/pda_engine/ifvg.py           src/ict_trader/market_structure/gap/
git mv src/ict_trader/pda_engine/bpr.py            src/ict_trader/market_structure/gap/
git mv src/ict_trader/pda_engine/opening_gap.py    src/ict_trader/market_structure/gap/
git mv src/ict_trader/pda_engine/order_block.py    src/ict_trader/market_structure/delivery/
git mv src/ict_trader/pda_engine/breaker.py        src/ict_trader/market_structure/delivery/
git mv src/ict_trader/pda_engine/ote_zone.py      src/ict_trader/market_structure/key_level/
git mv src/ict_trader/pda_engine/htf_pda_overlap.py src/ict_trader/market_structure/key_level/
git mv src/ict_trader/pda_engine/dealing_range.py  src/ict_trader/market_structure/key_level/
git mv src/ict_trader/pda_engine/liquidity_pool.py src/ict_trader/market_structure/external_liq/
git mv src/ict_trader/pda_engine/equal_levels.py   src/ict_trader/market_structure/external_liq/
git mv src/ict_trader/pda_engine/structure_event.py src/ict_trader/market_structure/event/
git mv src/ict_trader/pda_engine/cisd.py           src/ict_trader/market_structure/event/
git mv src/ict_trader/pda_engine/liquidity_sweep.py src/ict_trader/market_structure/event/
git mv src/ict_trader/pda_engine/displacement.py   src/ict_trader/market_structure/event/
git mv src/ict_trader/pda_engine/inducement.py     src/ict_trader/market_structure/event/
git mv src/ict_trader/pda_engine/smt_divergence.py src/ict_trader/market_structure/event/
git mv src/ict_trader/pda_engine/amd_phase.py      src/ict_trader/market_structure/narrative/
git mv src/ict_trader/pda_engine/_geometry.py      src/ict_trader/market_structure/
git mv src/ict_trader/pda_engine/_swings.py        src/ict_trader/market_structure/

# 1.c 复跑校验
ls src/ict_trader/market_structure/{gap,delivery,key_level,external_liq,event,narrative}/*.py | wc -l
# 期望:18(detector 文件)
ls src/ict_trader/pda_engine/*.py | wc -l
# 期望:剩 base.py + models.py + __init__.py(3 个 — 待 Step 2 拆分)
```

### Step 2 — 拆分 mega `pda_engine/models.py`(3185 行)+ merge `base.py`

`pda_engine/models.py` 是当前最大单文件 — 内含 FVG / IFVG / BPR / OB / Breaker / OTE / CISD / Displacement / LiquiditySweep / 等多个 Pydantic schema + state machine + enum + helper type。**禁止整体 mv**(会污染所有 7 子目录 import)。

实施策略二选一(Patrick 在实施 sprint 决):

- **2.a 拆分到子目录**(推荐):按 §1.3 7 类拆 8-10 个子模块(每子目录一个 `models.py`),单 module 内 namespace by class — e.g. `market_structure/gap/models.py` 含 FVG / IFVG / BPR / OpeningGap 的 schema + enum + state machine。
- **2.b 保留 mega + 拆 namespace**(降级):`market_structure/models.py` = 现 `pda_engine/models.py` 整体 mv,只改 import path,不动 class — 风险:7 子目录 detector 全 import 同一个 mega,违反 Taxonomy v2.1 边界。**不推荐**,但作 fallback 留底。

`pda_engine/base.py`(41 行)与现有 `market_structure/base.py` merge,去重 Direction / EventStatus / EventFamily / EntityRef / PriceZone 重叠定义(若有)。

```bash
# 复跑校验(2.a 路径)
wc -l src/ict_trader/market_structure/{gap,delivery,key_level,external_liq,event,narrative}/models.py
# 期望:每子目录 models.py 行数 ≈ 200-800,总和 ≈ 3185 ± 100(允许 import / 注释开销)

ls src/ict_trader/pda_engine/*.py 2>&1
# 期望:仅 __init__.py(空 re-export + deprecation comment)
```

### Step 3 — 全 repo import 重写(`from .pda_engine` → `from .market_structure.<sub>`)

```bash
# 3.a 找全所有 pda_engine import(基线快照)
grep -rn "from .*pda_engine" src/ tests/ docs/m2/ --include="*.py" --include="*.md" > /tmp/pda_imports_before.txt
wc -l /tmp/pda_imports_before.txt
# 2026-05-07 baseline:74 行(src/ + tests/);docs/m2/ 23 行

# 3.b 按 §4 Mapping 表 sed 替换(每行 case-by-case,因子模块拆分需精确替换)
# 示例(部分):
#   from ..pda_engine.displacement   → from ..market_structure.event.displacement
#   from ..pda_engine.fvg            → from ..market_structure.gap.fvg
#   from ..pda_engine.models import FVG, IFVG → from ..market_structure.gap.models import FVG, IFVG
#   from ict_trader.pda_engine import (...) → from ict_trader.market_structure import (...)
#     (后者依赖 market_structure/__init__.py re-export 7 子目录公共名)

# 3.c 复跑校验(必须返 0)
grep -rn "from .*pda_engine" src/ tests/ docs/m2/ --include="*.py" --include="*.md" | wc -l
# 期望:0
grep -rn "import .*pda_engine" src/ tests/ docs/m2/ --include="*.py" --include="*.md" | wc -l
# 期望:0
```

### Step 4 — test path mv(`tests/unit/pda/*` → `tests/unit/market_structure/<7 类>/*`)

```bash
mkdir -p tests/unit/market_structure/{gap,delivery,key_level,external_liq,event,narrative}
touch tests/unit/market_structure/{gap,delivery,key_level,external_liq,event,narrative}/__init__.py

# 按 §4 Mapping 表 mv(每文件归到对应子目录):
git mv tests/unit/pda/test_fvg.py            tests/unit/market_structure/gap/
git mv tests/unit/pda/test_fvg_batch.py      tests/unit/market_structure/gap/
git mv tests/unit/pda/test_ifvg.py           tests/unit/market_structure/gap/
git mv tests/unit/pda/test_ifvg_batch.py     tests/unit/market_structure/gap/
git mv tests/unit/pda/test_bpr.py            tests/unit/market_structure/gap/
git mv tests/unit/pda/test_bpr_batch.py      tests/unit/market_structure/gap/
git mv tests/unit/pda/test_opening_gap.py    tests/unit/market_structure/gap/
git mv tests/unit/pda/test_opening_gap_batch.py tests/unit/market_structure/gap/
git mv tests/unit/pda/test_order_block.py    tests/unit/market_structure/delivery/
git mv tests/unit/pda/test_order_block_batch.py tests/unit/market_structure/delivery/
git mv tests/unit/pda/test_breaker.py        tests/unit/market_structure/delivery/
git mv tests/unit/pda/test_breaker_batch.py  tests/unit/market_structure/delivery/
git mv tests/unit/pda/test_ote_zone.py       tests/unit/market_structure/key_level/
git mv tests/unit/pda/test_ote_zone_batch.py tests/unit/market_structure/key_level/
git mv tests/unit/pda/test_htf_pda_overlap.py tests/unit/market_structure/key_level/
git mv tests/unit/pda/test_dealing_range.py  tests/unit/market_structure/key_level/
git mv tests/unit/pda/test_liquidity_pool.py tests/unit/market_structure/external_liq/
git mv tests/unit/pda/test_liquidity_pool_batch.py tests/unit/market_structure/external_liq/
git mv tests/unit/pda/test_equal_levels.py   tests/unit/market_structure/external_liq/
git mv tests/unit/pda/test_equal_levels_batch.py tests/unit/market_structure/external_liq/
git mv tests/unit/pda/test_structure_event.py tests/unit/market_structure/event/
git mv tests/unit/pda/test_structure_event_batch.py tests/unit/market_structure/event/
git mv tests/unit/pda/test_cisd.py           tests/unit/market_structure/event/
git mv tests/unit/pda/test_cisd_batch.py     tests/unit/market_structure/event/
git mv tests/unit/pda/test_liquidity_sweep.py tests/unit/market_structure/event/
git mv tests/unit/pda/test_liquidity_sweep_batch.py tests/unit/market_structure/event/
git mv tests/unit/pda/test_displacement.py   tests/unit/market_structure/event/
git mv tests/unit/pda/test_displacement_batch.py tests/unit/market_structure/event/
git mv tests/unit/pda/test_inducement.py     tests/unit/market_structure/event/
git mv tests/unit/pda/test_smt_divergence.py tests/unit/market_structure/event/
git mv tests/unit/pda/test_amd_phase.py      tests/unit/market_structure/narrative/

# 4.c 复跑校验
ls tests/unit/pda/*.py 2>&1
# 期望:仅 __init__.py(空)或目录已删
ls tests/unit/market_structure/{gap,delivery,key_level,external_liq,event,narrative}/test_*.py | wc -l
# 期望:31(2026-05-07 baseline test 文件总数)
```

### Step 5 — spec 引用更新(`docs/m2/*.md` 等含 `pda_engine` 引用)

```bash
# 5.a baseline
grep -rn "pda_engine" docs/ --include="*.md" 2>/dev/null | wc -l
# 2026-05-07 baseline(docs/m2/ 子集):23 行

# 5.b 替换(按 §4 Mapping 重写,逐文件 case-by-case;不要全局 sed,因 ADR-009 自身、本 spec、历史 ADR / session_breaks **必须保留** "pda_engine" 字面)
# 主要更新对象:
#   docs/m2/bias_layer_contract.md
#   docs/m2/confluence_layer_contract.md
#   docs/m2/risk_layer_contract.md
#   docs/m2/pda_vectorization_contract.md  (考虑改名 market_structure_vectorization_contract.md)
#   docs/m2/production_tech_stack.md

# 5.c 复跑校验
grep -rn "pda_engine" docs/m2/ --include="*.md" 2>/dev/null | grep -v "ADR-009\|HISTORICAL\|legacy" | wc -l
# 期望:0(只允许 ADR-009 / HISTORICAL / legacy 标记的引用保留)
```

### Step 6 — `mypy --strict` + `ruff` + 全 test 复跑

```bash
# 6.a 静态检查
mypy --strict src/ict_trader/market_structure
ruff check src/ tests/

# 6.b 全 test 复跑(对比 migration 前 baseline 不允许新增红)
pytest tests/unit/market_structure -x --tb=short
pytest tests/unit/entry_engine -x --tb=short
pytest tests/integration -x --tb=short
pytest -x --tb=short  # 全 suite

# 6.c 期望:0 fail / 0 error;若有 import error,回头查 Step 3 sed 漏网
```

---

## §6 Risk(风险评估)

### §6.1 M2 in-flight 时做 = 高风险(不推荐)

- **Import 爆炸面**:74 行(src + tests)+ 23 行(docs/m2)= 97 行 import / reference 引用同步重写;sed 错一行 → CI 红一片
- **Test red 概率高**:~30 个 test 文件 path mv + import 重写 + fixture 路径,任一 `tests/unit/entry/_fixtures.py` 漏改即 cascade red(已确认 8 个非 pda 子目录 test 引用 `pda_engine`)
- **Mega `models.py` 拆分难度**:3185 行单文件拆 7 子目录,跨 class 引用、Pydantic forward ref、Enum 复用都是 trap;实施 sprint 必须预留半天给拆 + 半天 test red 修
- **detector 实施 sprint 阻塞**:M2 wave 6+ 若有新 detector 在 `pda_engine/` 下落地,会与本 migration PR rebase 冲突
- **CI baseline 不稳**:M2 daemon / paper-live MVP 还在跑回归,本 migration 一发就破基线对比性

### §6.2 M2 done + paper-live MVP runnable 后做 = 安全

- **daemon idle**:daemon 不在跑,test red 不会触发 oncall
- **test baseline 稳**:M2 已收口,migration 前后可做 strict diff(同一 fixture / 同一断言,只差 import path)
- **detector 实施已停**:Phase 5/6/7 切到 SOP yaml + Engine py(Decision #27),不再往 `pda_engine/` 加 detector,migration 是终结性动作

### §6.3 不变量(migration 前后必须等价)

- **Decision #21**:识别 / 质量分离铁则 — class 重组不改判定逻辑
- **Decision #25**:None / UNCLASSIFIED ≠ False — Pydantic schema validator 不动
- **Decision #26**:Pine→Python 锚定不变 — 已实施的 v3 detector(FVG / IFVG / OB / Displacement)逻辑不动,只换 path
- **Decision #27**:5 层架构 + 7 类 atom — 本 ADR 即落实 src 层,与 knowledge/concepts/ 7 类对齐

---

## §7 Schedule(实施排期)

| 阶段 | 时机 | 工作量 | PR 形态 |
|---|---|---|---|
| spec(本 ADR) | 2026-05-07(已完成) | 0.5 day | 文档 PR(本次) |
| migration 实施 | M2 paper-live MVP runnable + 上线 readiness 阶段(Phase 11+) | 1-2 day | 1 大 PR(Step 1-6 单 PR;不拆,避免半红状态) |
| post-migration audit | migration PR merge 后 1 day | 0.5 day | 视觉 / 静态 / pytest 全跑 + ADR-009 status → Implemented |

**触发条件**:
- M2 acceptance done(daemon 7×24h 稳定 + paper-live 一周回测无 P0)
- Patrick 给 go-ahead(本 ADR 不自动触发实施)

**预估总成本**:1.5-2.5 day(含 buffer)

---

## §8 Non-goals(不在本 ADR scope)

1. **不删 3 空骨架**(`structure_engine/` / `liquidity_engine/` / `orderflow_engine/`):
   - Patrick 2026-05-07 决断:**保留作历史标记 + future audit 输入**
   - 未来若决处置,起独立 ADR(临时编号 ADR-010+),不在本 ADR 内决
2. **不动**已稳定 engine 目录:
   - `time_engine/`(Killzone / Macro-Window — F3 类已就位)
   - `market_state/` / `planning/` / `risk_engine/` / `confluence_engine/` / `bias_engine/` / `entry_engine/` / `setup_engine/` / `review_engine/` / `trade_manager/` / `order_engine/` / `execution_engine/`
3. **不实施 migration**(只 spec):本 ADR 是 spec-only 阶段产物,任何实际 mv / sed / pytest 跑动留 future sprint
4. **不动 `knowledge/concepts/` 7 类目录**:已按 Decision #27 重组,本 ADR 只补齐 src 同步
5. **不改 detector 逻辑 / Pydantic schema 字段 / state machine**:纯结构 rename + 重组,语义不动
6. **不 deprecate `pda_engine` 目录**:实施完成后保留空 `__init__.py` + deprecation comment,**不整体 archive**(未来若 archive,独立 ADR 决)

---

## §9 Success Criteria(机器可验证)

每条都能被 PM(或 future sprint reviewer)用 `grep` / `ls` / `pytest` 复跑。

### §9.1 Import 替换完成

```bash
grep -rn "from .*pda_engine" src/ tests/ docs/m2/ --include="*.py" --include="*.md" | wc -l
# 期望:0(本 ADR 自身、HISTORICAL session_breaks 不在 grep scope)
```

### §9.2 7 子目录骨架就位

```bash
ls -d src/ict_trader/market_structure/{gap,delivery,key_level,external_liq,event,narrative}
# 期望:6 行,每行一个目录(foundation 可选,见 §3 注)
```

### §9.3 18 detector 文件全部迁完

```bash
# 排除 __init__.py 与子目录 models.py(Step 2.a 拆分产物),只数 detector
ls src/ict_trader/market_structure/{gap,delivery,key_level,external_liq,event,narrative}/*.py \
  | grep -vE '/(__init__|models)\.py$' | wc -l
# 期望:18(per §4 Mapping)

# 等价 sanity check:逐子目录 detector 计数
for d in gap delivery key_level external_liq event narrative; do
  echo "$d: $(ls src/ict_trader/market_structure/$d/*.py 2>/dev/null \
    | grep -vE '/(__init__|models)\.py$' | wc -l)"
done
# 期望:gap: 4 / delivery: 2 / key_level: 3 / external_liq: 2 / event: 6 / narrative: 1
```

### §9.4 `pda_engine/` 仅剩 deprecation 占位

```bash
ls src/ict_trader/pda_engine/*.py 2>&1
# 期望:仅 __init__.py(空 re-export + deprecation comment 引 ADR-009)
test -f src/ict_trader/pda_engine/__init__.py && wc -l src/ict_trader/pda_engine/__init__.py
# 期望:行数 ≤ 30(纯 deprecation comment + 可选 from market_structure import * 兼容垫片)
```

### §9.5 test path mv 完成

```bash
ls tests/unit/market_structure/{gap,delivery,key_level,external_liq,event,narrative}/test_*.py | wc -l
# 期望:31(2026-05-07 baseline test 文件)
ls tests/unit/pda/test_*.py 2>&1
# 期望:无文件(目录已删或仅剩空 __init__.py)
```

### §9.6 全 test 复跑无新增红

```bash
pytest tests/unit/market_structure tests/unit/entry_engine tests/integration -x --tb=short
# 期望:0 fail / 0 error,与 migration 前 baseline 等价
```

### §9.7 mypy / ruff 静态检查清白

```bash
mypy --strict src/ict_trader/market_structure
ruff check src/ tests/
# 期望:0 error
```

### §9.8 docs/m2 spec 引用同步

```bash
grep -rn "pda_engine" docs/m2/ --include="*.md" | grep -v "ADR-009\|HISTORICAL\|legacy" | wc -l
# 期望:0(只允许 ADR-009 / HISTORICAL / legacy 标记的引用保留)
```

---

## References

- **本 ADR 直接输入**:`/tmp/codex_domain_evolution_trace.md`(全文 inline 进 §1)
- **codex 2026-05-01 lock**:`docs/session_breaks/2026-05-01-m1-architecture-pre-feishu.md`
- **Decision #27 master**:`/mnt/e/ICT Trading Workshop/Taxonomy_v2.1_Architecture_Layered.md`
- **Decision #26 master**:`/mnt/e/ICT Trading Workshop/Decision_26_Strategic_Pivot_Master.md`
- **Decision #21 / #25 / #26 / #27 entries**:`instructions/Project_Memory_and_Strategy.md`
- **架构治理 memory**:`docs/m1/architecture_lead_memory.md`
- **领域字典 / 上下文边界**:`docs/domain_dictionary.md` / `docs/bounded_contexts.md`
- **协作模型**:`docs/m1/agent_collaboration_model.md`
- **ADR 风格参考**:`docs/ADR/000-adr-template.md` / `docs/ADR/005-pine-to-python-translation-policy.md`
- **runtime swap 痕迹**:`docs/session_breaks/2026-05-05-m1-runtime-swap-...md`
- **M1 commit `fcc91cb`**:`feat: add M1 market structure projection`(2026-05-01 落 base types,detector 未迁)
