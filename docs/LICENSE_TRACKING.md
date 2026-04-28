# License Tracking — 第三方 Pine 衍生代码标识

**目的**:跟踪所有从第三方 Pine 指标翻译的 Python detector,标明 license 归属 + 商业化风险。
**触发**:Decision #26 / ADR-005 启用 Pine→Python 路径后,需显式跟踪 license 边界。
**Patrick 2026-04-29 锁**:当前项目是个人量化系统(Patrick 自营 paper / live),CC BY-NC-SA 4.0 用途合规。

---

## 项目当前 license 边界

### Patrick 项目代码(默认)
- **License**:未明确(待 Patrick 决定;暂定 "All Rights Reserved" 私有)
- **范围**:`src/ict_trader/`(detector 主模块)/ `tools/` / `scripts/` / `docs/` / `knowledge/`
- **限制**:无(Patrick 个人完全控制)

### 第三方 Pine 衍生代码(license 隔离区)
不同 Pine 源的 license 不同,**翻译后 Python 文件继承 Pine license**(SA Share-Alike 原则)。

---

## Pine 源清单与 license 映射

### LuxAlgo ICT Concepts

| 字段 | 值 |
|---|---|
| Pine URL | https://www.tradingview.com/v/ib4uqBJx/ |
| 作者 | © LuxAlgo |
| Pine License | **CC BY-NC-SA 4.0**(Attribution + Non-Commercial + Share-Alike) |
| 公开 license URL | https://creativecommons.org/licenses/by-nc-sa/4.0/ |
| 限制摘要 | BY=必须署名;NC=禁止商业;SA=衍生作品同 license |

**翻译自此源的 Python 文件清单**(每次新增 detector 在此登记):

| Python 文件 | atom | 翻译日期 | LuxAlgo Pine line range | 对齐度 | 备注 |
|---|---|---|---|---|---|
| `src/ict_trader/pda_engine/order_block.py` v3 | `ORDER_BLOCK` | 2026-04-29 | line ~750-840 | 测试 18/18 通过 | candle-based(Decision #24 悖论解除)commit 75d5068 |
| `src/ict_trader/pda_engine/breaker.py` | `BREAKER_BLOCK` | 2026-04-29 | line ~810 (element.breaker:=true) | 测试 21/21 通过 | OB 派生路径 → BROKEN ts emit BreakerBlock(direction 反色) |
| `src/ict_trader/pda_engine/_swings.py` | (shared util) | 2026-04-29 | line ~155-170 (swings function) | reused by OB + StructureEvent + LiquidityPool + OTEZone | Pine `swings(length)` 翻译,共享 swing detection 避免重复扫 |
| `src/ict_trader/pda_engine/structure_event.py` | `MSS` `BOS` | 2026-04-29 | line ~340-380 (combined dir state) | 测试 21/21 通过 | combined detector + 2 backfill API(OB.formation_type / Breaker.mss_confirmed) |
| `src/ict_trader/pda_engine/liquidity_pool.py` | `BSL` `SSL` | 2026-04-29 | reuses _swings (NOT Pine cluster) | 测试 20/20 通过 | 1:1 swing→pool mapping(Patrick lock,反 cluster);ACTIVE/SWEPT 仅 2 状态 |
| `src/ict_trader/pda_engine/ote_zone.py` | `OTE_ZONE` | 2026-04-29 | reuses _swings(无 Pine line ref;Fib 几何自构)| 测试 20/20 通过 | 1:1 swing-pair → 1 OTEZone;ICT canonical 0.62/0.705/0.79 锁(NOT LuxAlgo 6-tier)|

### 项目自构 detector(无 Pine 派生,license 项目默认)

| Python 文件 | atom | 实施日期 | 备注 |
|---|---|---|---|
| `src/ict_trader/pda_engine/bpr.py` | `BPR` | 2026-04-29 | 1:1 (bullish FVG, bearish FVG) overlap 几何;20/20 测试通过 |
| `src/ict_trader/pda_engine/opening_gap.py` | `NWOG` `NDOG` | 2026-04-29 | 共享 detector;ts gap 分类(>=24h NWOG / <24h NDOG);20/20 测试通过 |
| `src/ict_trader/pda_engine/equal_levels.py` | `EQH` `EQL` | 2026-04-29 | 在 LiquidityPool 集合上做聚类(Patrick BSL/SSL 锁:EQH/EQL 独立 atom);23/23 测试通过 |
| (TBD — Sprint 1.A.4 MSS+BOS) | `MSS` `BOS` | TBD | line ~340-380 | TBD | combined detector |
| (TBD — Sprint 1.A.5 BSL/SSL) | `BSL` `SSL` | TBD | line ~440 | TBD | swing cluster |
| (TBD — Sprint 2 BPR) | `BPR` | TBD | line ~570 | TBD | FVG bull ∩ FVG bear overlap |
| (TBD — Sprint 2 NWOG/NDOG) | `NWOG` `NDOG` | TBD | line ~620 | TBD | calendar dayofweek change |
| (TBD — Sprint 2 VI) | `VOLUME_IMBALANCE` | TBD | line ~470 | TBD | LuxAlgo 5 条 AND 严格定义 |

### twingall FVG indicator(已使用)

| 字段 | 值 |
|---|---|
| Pine URL | (workshop 内 `fvg_pine_indicator_with_ts.pinescript`) |
| 作者 | © twingall |
| Pine License | **MPL 2.0**(Mozilla Public License) |
| 限制摘要 | 弱 copyleft;允许商业;源代码必须保持 MPL |

**翻译自此源的 Python 文件**:
| Python 文件 | atom | 翻译日期 | 备注 |
|---|---|---|---|
| `src/ict_trader/pda_engine/fvg.py` v3 | `FAIR_VALUE_GAP` | 2026-04-28 | commit 585c8af |
| `src/ict_trader/pda_engine/ifvg.py` v3 | `INVERSION_FVG` | 2026-04-28 | 间接锚定(parent FVG.INVERTED 派生) |

---

## 商业化路径风险评估(Patrick 2026-04-29 lock)

### 当前用途(NC 合规):
- ✅ Patrick 个人 paper trading
- ✅ Patrick 个人 live 实盘自营
- ✅ Prop firm 评测(替自己评测,合规;若拿大额分成可能触灰色地带,需法律确认)

### 未来可能不合规用途(若项目转向):
- ❌ 出售产品给别人用
- ❌ SaaS / API 服务 / cloud 部署
- ❌ 教学课程 / 卖代码 / 公开 indicator 收费
- ❌ 用 Apache / MIT 等宽松 license 公开发布

### 隔离策略
**当前**:LuxAlgo 翻译版与项目其他代码混在 `src/ict_trader/pda_engine/`,通过文件顶部 license header + 本跟踪文档标识。

**未来商业化时**:
1. 通过本跟踪文档 grep 所有"License: CC BY-NC-SA 4.0"标记的文件
2. Rewrite 这些文件(找替代 Pine 源 / 自构 from-scratch)
3. 项目其他代码不受影响,保持 license 自由

---

## License 声明模板(每个翻译版 Python 文件顶部必加)

```python
"""<Detector name> — Pine→Python translation from LuxAlgo ICT Concepts.

Pine source URL: https://www.tradingview.com/v/ib4uqBJx/
Pine author:     © LuxAlgo (Pine Wizard)
Pine license:    CC BY-NC-SA 4.0
                 https://creativecommons.org/licenses/by-nc-sa/4.0/

This Python translation is **derivative work** under CC BY-NC-SA 4.0:
- BY (Attribution):    LuxAlgo authored the original Pine logic
- NC (Non-Commercial): For Patrick's personal quant trading system only;
                       NOT for commercial sale / SaaS / public distribution
- SA (Share-Alike):    This Python file is also CC BY-NC-SA 4.0

Adapted to project schema (Decision #21/#23/#25/#26/#27 锁定原则继承):
- Pydantic v2 model + state machine + quality flags + model_validator
- ICT canonical 偏离(若有)在 adapter 层修正,conflicts.md 留痕

If this project ever pivots to commercial use, this file MUST be rewritten
(find alternative Pine source under MIT/Apache/MPL or write from-scratch).
"""
```

---

## 版本历史

- v1 (2026-04-29):初版,Decision #26 启动 Pine→Python 路径 + Patrick 4 个 decision lock 后建立
