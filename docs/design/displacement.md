# Design: Displacement Detector (Phase 3)

**Status**: Draft v1 — Day 1 Phase 3 OB 启动产物
**Date**: 2026-04-26
**Scope**: Phase 3 任务 #2(从 Phase 4 提前,见 IMPLEMENTATION_PLAN v1.4 + Decision #23)
**L2 source**: `knowledge/concepts/structure/displacement.yaml` v1.2
**Conflict refs**: #022 lock(纯几何 close-through-anchor-open),#006 (Displacement vs MSS 区分)

---

## 0. 这个 detector 服务谁

Displacement 是一个**通用的、被多 detector 消费的事件流**。它不是终端产物,也不是给用户看的入场信号 — 它是 OB / MSS / CISD / Phase 6 Entry Model / Phase 5 Confluence 共同需要的"机构脚印事件"。

**当前直接消费方**(Phase 3):
- `OrderBlockDetector`:用 `find_after(cluster_last_K_ts, anchor_resolver=lambda: cluster_last_K.open)` 验证 OB 形成第 3 部分

**未来消费方**(Phase 4-6):
- `MSSDetector`(Phase 4):MSS 5 步 step 2 = displacement
- `CISDDetector`(Phase 4):CISD step 4 = body close through
- `UnicornEntryModel`(Phase 6):用 `find_validated(window)` 作 entry 触发条件之一
- `Confluence Engine`(Phase 5):订阅 `DISPLACEMENT_DETECTED` 事件加 confluence 分

不是给本身写 SOP 的(没有 `DisplacementEntrySOP`),它只是 building block。

---

## 1. L2 YAML 权威性

`displacement.yaml` v1.2 已锁定:
- 判据 = 纯几何 close-through-anchor-open(冲突 #022 lock)
- 不抽 ATR / body 比率 / size 阈值(违反 Decision #21)
- detector 化 + (II) anchor-parametrized 接口(Patrick 2026-04-26 复议)

本 design doc **不 override yaml**,只是把 yaml 翻译成代码结构。

---

## 2. 数据结构(Pydantic)

```python
from enum import StrEnum
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4
from pydantic import BaseModel, Field


class Direction(StrEnum):
    BULLISH = "bullish"
    BEARISH = "bearish"


class DisplacementState(StrEnum):
    DETECTED  = "detected"   # close-through-anchor 几何成立, 后续延续未确认
    VALIDATED = "validated"  # 后续 N 根 bar 沿同方向继续 (Phase 3 默认 N=3)
    FADED     = "faded"      # 后续 N 根 bar 反向回落 (Judas Swing)


class Displacement(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    symbol: str
    timeframe: Timeframe
    direction: Direction

    anchor_ts: datetime              # anchor candle 的 ts (调用方上下文)
    anchor_open: Decimal             # anchor candle 的 open

    displacement_bar_ts: datetime    # 触发 close-through 的 bar
    displacement_bar_close: Decimal

    state: DisplacementState = DisplacementState.DETECTED
    state_history: list[tuple[DisplacementState, datetime]] = []

    # Quality flags (不影响 emit, 后续 detector / engine 填)
    in_killzone: bool | None = None
    htf_aligned: bool | None = None
    left_fvg: bool | None = None
    bar_size_atr_multiple: Decimal | None = None  # 信息性, 不下限


class DisplacementCandidate(BaseModel):
    """全量 scan 时不绑 anchor 的候选事件 (Phase 5 Confluence 用)."""
    bar_ts: datetime
    direction: Direction
    bar_close: Decimal
    prev_bar_open: Decimal           # 默认 anchor = 前一根 K 的 open
```

---

## 3. 检测算法

### 3.1 核心几何判据

```python
def crosses_candle_open(
    bar: Candle, anchor_open: Decimal, direction: Direction
) -> bool:
    """Pure geometric: bar.close 穿过 anchor.open."""
    if direction == Direction.BULLISH:
        return bar.close > anchor_open
    return bar.close < anchor_open
```

抽到 `pda_engine/_geometry.py`,被 displacement detector + (Phase 4) MSS / CISD detector 共享。

### 3.2 主 detector 接口(II anchor-parametrized)

```python
class DisplacementDetector:
    def __init__(
        self,
        validation_lookahead: int = 3,
        validation_min_continuation_pct: Decimal = Decimal("0.5"),
    ):
        """
        Args:
            validation_lookahead: 多少根后续 bar 决定 validated/faded
            validation_min_continuation_pct:
                后续 bar 在同方向延续 ≥ 此比例 → validated;否则 faded
                (取 anchor.open 与 displacement.close 的距离作 baseline)
        """

    def find_after(
        self,
        bars: list[Candle],
        start_ts: datetime,
        anchor_resolver: Callable[[list[Candle], int], tuple[datetime, Decimal]],
        direction: Direction,
        max_lookahead: int = 10,
    ) -> Displacement | None:
        """OB / MSS / CISD 主用接口.

        从 start_ts 之后扫描 max_lookahead 根 bar, 找到第一根满足
        crosses_candle_open(bar, anchor_open, direction) 的 displacement.

        anchor_resolver(bars, start_idx) -> (anchor_ts, anchor_open):
            调用方给定 — OB 用 cluster_last_K, MSS 用 swing_break_K, etc.

        Returns:
            Displacement | None.
            返回前会检查 validation_lookahead 根 bar 决定 state =
            DETECTED / VALIDATED / FADED.
        """

    def scan(self, bars: list[Candle]) -> list[DisplacementCandidate]:
        """全量扫描, anchor = 前一根 K 的 open (default).

        Phase 5 Confluence 用. 不绑 detector context, 提供 raw candidate 列表.
        """

    def find_validated(
        self,
        bars: list[Candle],
        window: timedelta,
        end_ts: datetime | None = None,
    ) -> list[Displacement]:
        """Entry Model 用: 查询 window 内已 VALIDATED 的 displacement.

        Phase 6 Unicorn / 2022 / OTE entry trigger 直接调用.
        """
```

### 3.3 状态机

```
DETECTED ──后续 N 根 bar 同方向延续──> VALIDATED  (终态 — 真 displacement)
DETECTED ──后续 N 根 bar 反向回落──> FADED       (终态 — Judas Swing)
```

**进入 DETECTED**:`crosses_candle_open` 成立的瞬间。
**转 VALIDATED**:在 `validation_lookahead` 根 bar 内,继续在 displacement 方向上至少推进 `validation_min_continuation_pct`(默认 50%)的距离。
**转 FADED**:在 `validation_lookahead` 根 bar 内,价格回到 anchor.open 反向(price 重新跨过 anchor)。

数据窗末尾的 displacement 没跑够 `validation_lookahead` 时,保持 `DETECTED`,等下一次 scan 推进。

### 3.4 Quality flags 计算

| Flag | 谁填 | 何时填 |
|---|---|---|
| `in_killzone` | Phase 5 时间引擎 | scan 时若有 KillzoneDetector 注入 |
| `htf_aligned` | Phase 7 Bias 引擎 | 异步回填 |
| `left_fvg` | 同帧 FVG detector 调用 | scan 时检查 displacement_bar 触发的 FVG |
| `bar_size_atr_multiple` | inline | 直接用 ATR14 算,信息性 |

Phase 3 PILOT 全部填 `None` 或 `bar_size_atr_multiple` 唯一(用 FVG 已有 ATR 计算),其他后续 phase 注入。

---

## 4. Edge cases 清单(15 条,驱动单测)

1. anchor 在数据窗外 → raise `PDAInputError`
2. start_ts 之后没 bar → return None
3. start_ts 与 anchor_ts 同时间 → 允许(anchor = 自身那根)
4. displacement bar 是数据窗最后一根 → emit `DETECTED`,等下一次 scan
5. 有多根 candidate → 返回第一根满足 close-through 的(early return)
6. anchor 是 dōji(open == close)→ 仍按 open 判,几何成立即可
7. displacement 被 wick 触及但 close 没穿 → 不触发(close-through 严格)
8. close 等于 anchor.open → 不触发(严格 `>` / `<`)
9. cross-session-break 跨过 anchor → emit DETECTED 但 quality flag `cross_session=True`(信息性,不影响 emit)
10. validation 窗口期满,价格还在 anchor 附近震荡 → 转 `FADED`(没确认)
11. validation 期间反向 close-through 回到 anchor 反方向 → `FADED`
12. validation 期间继续单边推进 ≥ continuation_pct → `VALIDATED`
13. 数据窗只有 1 根 bar → return None(无法形成 close-through)
14. anchor_resolver 返回 None → 视为没 anchor,return None
15. 同一个 anchor 多次调用 find_after → 幂等(返回相同 Displacement)

---

## 5. 模块布局

```
src/ict_trader/pda_engine/
  _geometry.py          # 共享 utility: crosses_candle_open()
  displacement.py       # DisplacementDetector + Displacement / DisplacementCandidate
  models.py             # 已有, 可加 Direction enum (如未在 base)
```

`Direction` 如果已经在某个公共 enum 里(可能在 `models.py` FVGDirection),那 displacement 复用同一个 — 不重复定义。

---

## 6. 测试矩阵

### 6.1 Unit(目标 15 case,对应 §4)

每条 edge case 一个测试。重点:
- anchor 跨数据窗
- close-through 严格 `>` / `<`
- validation 三态转换(DETECTED → VALIDATED / FADED)
- (II) 接口三个方法各 1-2 case

### 6.2 Pine benchmark

Displacement 单独的 Pine 基准**不需要**(没有专门的 displacement Pine 指标);其正确性通过 OB Pine benchmark **间接验证**(LuxAlgo SMC OB 对齐≥70% 隐含 displacement 判据正确)。

### 6.3 Sanity check

L4 demo 输出每个 displacement 事件 + state,人眼 spot check:
- 每根 displacement bar 是不是图上看着"一拳打透"的形态
- VALIDATED / FADED 比例(若全 FADED 说明 validation 阈值过严)

---

## 7. 性能预算

- `find_after` 单次调用 < 1ms(小 lookahead 窗口)
- `scan(500 bars)` < 50ms
- `find_validated(window)` O(log N) lookup(events 按时间排序索引)

---

## 8. Out-of-bounds(Phase 3 不做)

- ❌ 三种 ICT displacement 形态分类(REVERSAL / EXPANSION / RETURN_TO_FV)— Phase 4 加
- ❌ MSS 5 步整体 detector(只用 displacement 做 step 2 building block)— Phase 4
- ❌ Phase 5 Event 化(detector 是纯函数,SOP 包装在 Phase 5)
- ❌ Killzone / HTF flag 填充(Phase 5/7 backfill)
- ❌ Pine benchmark 自身(借 OB benchmark 间接验证)

---

## 9. Acceptance(Phase 3 子 DoD)

- 15+ unit tests 100% pass
- mypy --strict 无 error
- ruff check 无 warning
- (II) anchor-parametrized 接口三方法都有 case
- 集成测试:OB detector 调用 displacement detector 的链路跑通(在 OB design doc §6 集成测试段定义)
- L4 demo 能 emit displacement 表 + state 分布

---

## 10. 决策点清单(开发前 final check)

| # | 决策 | 当前定 |
|---|---|---|
| D1 | `validation_lookahead` 默认值 | **3 根**(经验起始,可调)|
| D2 | `validation_min_continuation_pct` 默认 | **0.5**(50% 延续视为 validated)|
| D3 | DisplacementCandidate 是否单独 BaseModel | **是**(scan 接口返回不绑 anchor)|
| D4 | anchor_resolver 签名 | `Callable[[list[Candle], int], tuple[datetime, Decimal]]` |
| D5 | scan() 默认 anchor | **前一根 K 的 open**(无 context 时的 fallback)|
| D6 | Direction enum 复用 | **是**,与 `FVGDirection` 共用或抽到 `pda_engine/base.py` |

D1/D2 默认值会在 OB Pine benchmark + L4 demo 时校准。

---

## 11. 实施顺序(Day 2 干活)

1. `pda_engine/_geometry.py` + `crosses_candle_open()` + 2 测试
2. `pda_engine/displacement.py` Pydantic 模型 + state machine 转换
3. `DisplacementDetector` 三个公开方法实现
4. 15 unit tests
5. 集成验证:OB detector 调它跑通(Day 3 OB 实现时验)

---

## 版本历史

- v1 (2026-04-26): 初版,Day 1 Phase 3 OB 启动产物


---

## ⚠️ Decision #26 战略 pivot 收口注 (2026-04-28)

**本设计文档作为 from-scratch 路径的历史产物保留**(canonical reference)。

**Decision #26 / ADR-005 后,detector 内部判据将走 Pine→Python 翻译路径**:
- 本文档定义的 schema(Pydantic / state machine / quality flags / model_validator / None convention)**保留作 Pine 翻译版的 adapter wrap 模板**
- 测试套作 black-box behavioral specs 保留
- detector 内部判据 Sprint 1.A v3 redo via Pine 翻译

**新方法论**:见 `docs/PINE_TO_PYTHON_METHODOLOGY.md` + `docs/PINE_INDICATOR_INVENTORY.md`

**ICT canon primacy 仍是最高约束**(Decision #26.H):Pine 翻译版与 ICT canon 偏离时 → adapter 层修正 + `conflicts.md` 留痕。
