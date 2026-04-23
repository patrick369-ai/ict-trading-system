# ICT System Knowledge Base

> InnerCircleTrader 准实时交易分析系统的**L2 知识层**。本目录是 Python 加载器 (pandas / Pydantic / Redis) 与 LLM prompt (Anthropic API + prompt caching) 的共享真值源。

- **当前阶段**: Phase 4 — 文档三件套 + 事件清单 + MINOR 修复已就绪,可供 Phase 3 (SOP 实现) / Phase 5 (Python 脚手架) 消费
- **约法四条** (collaboration rules 见 `memory/feedback_collaboration_rules.md`):
  1. 中文交流 (ICT 术语保留英文)
  2. 绝不擅自编纂 (ICT 概念以用户语料为唯一依据)
  3. 严谨但简洁
  4. 严肃的 ICT 理论实践者立场

---

## 目录结构

```
ict_system_knowledge/
├── README.md               # ← 你在这里
├── GLOSSARY.md             # 64 个顶层 ID 的术语索引 (中英别名 + 一句话定义 + 文件路径)
├── COVERAGE.md             # Phase 1 inventory ↔ Phase 2 交付的覆盖矩阵,含 tier2 延后列表
├── events.yaml             # 18 个运行时事件名的统一注册
├── phase2_review_report.md # Phase 2 自查报告 (97.6% 评分,READY_FOR_PHASE_4)
├── concepts_inventory.md   # Phase 1: 135 个概念候选
├── sops_inventory.md       # Phase 1: 60 个 SOP 候选
├── conflicts.md            # Phase 1: 25 条冲突 + 6 条 out-of-scope
├── concepts/               # L2 概念层 (34 YAMLs)
│   ├── pda/                #   9 — FVG / OB / Breaker / PB / Unicorn / IFVG / MT / OTE / CE
│   ├── liquidity/          #   7 — BSL / SSL / DOL / HTF_KEY_LEVELS / EQH-EQL / LV / Sweep
│   ├── structure/          #  11 — CISD / MSS / Displacement / DR / PD / PO3 / IPDA / MMXM/BM/SM / WRP
│   ├── time/               #   4 — Killzone / Macro / NWOG / NDOG
│   └── meta/               #   3 — SMT / DXY / Intermarket
└── sops/                   # L2 SOP 层 (30 YAMLs)
    ├── bias/               #   5 — Monthly / Weekly / Daily / Session / Intraday Profile
    ├── analysis/           #  12 — IPDA / KeyLevel / Wick / HTF-PDA / Sweep / MSS / CISD / Displacement / MMxM / DXY / SMT / EconCal
    ├── entry/              #   8 — ICT_2022 / Unicorn / OTE / Silver Bullet / Turtle Soup / IFVG / Venom / OSOK
    ├── management/         #   3 — Risk Gate / Position Sizing / Trade Management
    └── review/             #   2 — Post-Trade / Daily
```

---

## 快速入门

### 我要找某个 ICT 概念 / SOP

→ 打开 `GLOSSARY.md`,按类别表格或 Ctrl+F 搜索 ID / 中文名 / 别名。每行给出文件路径。

### 我要知道 MVP 里没有什么 / 为什么没有

→ 打开 `COVERAGE.md`,第 2.2 节是 tier2 延后列表,第 6 节是明确跳过的项目。

### 我要实现 Phase 4 的 Python 加载器

```python
# 建议骨架
import yaml
from pathlib import Path
from pydantic import BaseModel

ROOT = Path("ict_system_knowledge")

def load_all() -> dict:
    registry = {"concepts": {}, "sops": {}, "events": None}
    for f in (ROOT / "concepts").rglob("*.yaml"):
        data = yaml.safe_load(f.read_text())
        registry["concepts"][data["id"]] = data
    for f in (ROOT / "sops").rglob("*.yaml"):
        data = yaml.safe_load(f.read_text())
        registry["sops"][data["id"]] = data
    registry["events"] = yaml.safe_load((ROOT / "events.yaml").read_text())
    return registry

def build_alias_map(registry) -> dict:
    # SILVER_BULLET → SILVER_BULLET_SOP, TURTLE_SOUP → TURTLE_SOUP_ENTRY_SOP
    return {
        "SILVER_BULLET": "SILVER_BULLET_SOP",
        "TURTLE_SOUP": "TURTLE_SOUP_ENTRY_SOP",
    }

def validate_cross_refs(registry, alias_map):
    # See "Cross-reference rules" below
    ...
```

### 我要为 LLM prompt 注入 concept / SOP

```python
# Anthropic API + prompt caching 建议
system_prompt = open("ict_system_knowledge/GLOSSARY.md").read()
# GLOSSARY.md 大约 300 行,适合 cache_control
relevant_concept = registry["concepts"]["PROPULSION_BLOCK"]
yaml_str = yaml.dump(relevant_concept, allow_unicode=True)
# 把 yaml_str 嵌入 system prompt 的具体 sections
```

---

## Cross-reference 校验规则 (Phase 4 加载器必须实现)

### 合法引用 (应放行)
1. **顶层 ID**: 在 `concepts/` 或 `sops/` 的任一 YAML 的顶层 `id:` 字段中
2. **父文件内部 variant/zone/state ID**: 在父文件的 `variants / zones / states / substages / stages / tracks / categories` 字段中
3. **事件名**: 在 `events.yaml` 中注册
4. **别名映射**: `SILVER_BULLET → SILVER_BULLET_SOP`, `TURTLE_SOUP → TURTLE_SOUP_ENTRY_SOP`
5. **通配符**: `ALL_ENTRY_SOPS` 展开为 8 个 Entry SOP IDs (见 `trade_management.yaml`)
6. **tier2 标注**: 带 `# tier2, deferred` 注释的引用属于 known-forward-reference,不算错误

### 非法引用 (应报错)
- 引用了未注册 ID 且不在 1-6 任何一种合法形式中
- 引用了内部 ID 但父文件不含该 ID (typo)
- 引用了事件名但未在 `events.yaml` 注册

### 加载时建议的警告
- 某 tier2 引用的目标在未来 Phase 实际生成时,需同时去掉 `# tier2, deferred` 注释 — Phase 4 可提供 linter

---

## 冲突锁定项 (不可被消费端覆盖)

| 参数 | 锁定值 | 冲突 # |
|---|---|---|
| `PROPULSION_BLOCK.mean_threshold` | `0.5` (body 50%,不是 0.8) | #002 |
| `PROPULSION_BLOCK.mt_body_only` | `true` | #002 |
| `OTE_ZONE.ote_bounds` | `[0.62, 0.79]` + sweet_spot `0.705` | #024 |
| `WEEKLY_RANGE_PROFILE.variants count` | `12` | #012 |
| `DISPLACEMENT.atr_multiple.default` | `1.5` (可调,但需显式传参) | #022 |
| `RISK_GATE_SOP.max_risk_per_trade_pct` | `0.02` (2% rule) | - |

YAML 中以 `locked: true` 字段标注。Phase 4 加载器**必须拒绝** `locked: true` 参数在运行时的 override。

---

## 设计原则复盘

### 合并规则 (Phase 2 §2 合并)
- `zones` — 同父概念的空间分区 (PREMIUM_DISCOUNT)
- `variants` — 方向 / 时间分级 / 行为变体 (FVG BISI/SIBI)
- `composed_of` — 父概念由多个独立子文件组合 (MMXM = MMBM + MMSM)
- **内嵌策略** — TRADE_MANAGEMENT 吸收 PARTIAL / RUNNING_DOWN / TRAILING / INVALIDATION 为 `strategies` + `global_invalidation`

### 执行器模式
- `code_primary` — 纯代码,无 LLM 调用 (如 DISPLACEMENT_DETECTION_SOP)
- `llm_primary` — LLM prompt 主导,代码只准备 context (如 DAILY_BIAS_SOP)
- `hybrid` — 代码做数据 + 结构化,LLM 做叙事 / 模式识别 (如 POST_TRADE_REVIEW_SOP)

### 触发模式
- `continuous` — 每 tick / bar 持续运行 (TRADE_MANAGEMENT)
- `event` — 指定事件驱动 (ENTRY SOPs)
- `scheduled` — cron-like (Bias SOPs)

---

## 相关文档

- **Phase 1**: `concepts_inventory.md` / `sops_inventory.md` / `conflicts.md` — 候选清单与冲突识别
- **Phase 2**: 本目录的 YAML 文件 + `phase2_review_report.md`
- **Phase 4**: 本 README + `GLOSSARY.md` + `COVERAGE.md` + `events.yaml`
- **Phase 3 / Phase 5**: 待开发 — SOP 实现与 Python 运行时

## 上游语料位置

- `docs/reading-reports/*.md` — 11 位 ICT 研究者的精读报告 (Drevax / 2016-17 ICT Mentorship / 2024 Lecs / Advanced Concepts / PD Arrays / Charter Models / etc.)
- `docs_extraction/*.md` — 用户自维护的提炼 (ICT Trading Playbook / PD Arrays / Entry Models / Execution Rules / Liquidity Structure / etc.)
- 所有 YAML 的 `source_refs` 字段指向具体 .md + section,可追溯到原始 ICT 出处

---

## 约束清单 (做事之前请读)

1. **不要 fabricate**: 若某 concept 的 variant / parameter 在上游语料中没有依据,**不要**凭推理添加。开 issue 讨论。
2. **locked 参数不可动**: 见上方表。
3. **新增 concept / SOP**: 先在 `concepts_inventory.md` / `sops_inventory.md` 登记,再生成 YAML,保持 tier 分级清晰。
4. **新增事件名**: 必须先在 `events.yaml` 注册。
5. **冲突解决**: 优先查 `conflicts.md` 是否已裁决过类似问题;若是新冲突,追加到 `conflicts.md` 再处理。
6. **Chinese notes + English IDs**: 中文讲解在 `notes` / `description` / `cn` 字段;ID / field_name 保持大写下划线英文。
