# Coding Standards

> 本文档由 `IMPLEMENTATION_PLAN.md` Part 3.2 / 3.3 / 3.4 提炼。
> 任何与 IMPLEMENTATION_PLAN 的冲突以 IMPLEMENTATION_PLAN 为准。

**版本**:v1.0
**适用**:所有 `src/ict_trader/**` 代码

---

## 1. 命名约定

| 类型 | 规则 | 示例 |
|---|---|---|
| 文件 / 目录 | `snake_case` | `pda_engine/` / `order_block.py` |
| 类 | `PascalCase` | `FVGDetector` / `UnicornEntryModel` |
| 函数 / 方法 | `snake_case` | `detect_fvg()` / `compute_confluence()` |
| 常量 | `UPPER_SNAKE` | `MAX_DAILY_TRADES` |
| YAML ID | `UPPER_SNAKE` | `FAIR_VALUE_GAP` / `DAILY_BIAS_SOP` |
| 模块名 | 单数 | `pda_engine`(**不是** `pdas_engine`) |

## 2. 类型标注

**所有 public 函数必须有完整类型标注**。CI 门槛: `mypy --strict`。

```python
# Good
async def detect_fvg(
    candles: list[Candle],
    timeframe: Timeframe,
    config: FVGConfig,
) -> list[FVG]:
    ...

# Bad (会 fail mypy --strict)
async def detect_fvg(candles, timeframe, config):
    ...
```

## 3. Pydantic 强制范围

所有**跨模块**数据结构必须用 Pydantic v2 定义:

- Broker 收到的 market data
- LLM 输出(tool_use 强制 schema,或 Pydantic validator 校验)
- 写入 Redis 的状态
- 写入 SQLite / Postgres 的记录
- 各模块间的事件 payload

模块内部的临时数据结构可以用 `dataclass`,但若字段会持久化或跨模块流动,必须升级为 Pydantic。

```python
from pydantic import BaseModel, Field
from datetime import datetime
from typing import Literal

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
```

## 4. 代码质量硬线

| 检查 | 工具 | 门槛 |
|---|---|---|
| 格式 | `ruff format` | 自动 format,pre-commit 强制 |
| Lint | `ruff check` | 0 warning(E, F, W, I, N, UP, B, SIM, RUF) |
| 类型 | `mypy --strict` | 0 error |
| 测试 | `pytest` | 每个 detector / engine ≥ 20 边界测试(见 `L2_TO_L3_METHODOLOGY.md`) |
| 单函数长度 | 人工 | 通常 < 50 行,超出需拆分 |
| docstring | 人工 | 所有 public 函数必须写,说明输入输出 + 关键逻辑 |

## 5. 禁止清单

- 硬编码参数(全部从 `config/*.yaml` 或 YAML 的 `parameters` 字段读)
- 全局可变状态(detector 是纯函数 + 显式 state machine)
- 打印语句(用 `structlog` 结构化日志)
- `print(...)` / `logging.info(...)` 混用(统一 `structlog`)
- 裸 `except:`(必须指明异常类型)
- 修改 YAML 中 `locked: true` 的参数

## 6. 日志规范

- 用 `structlog` 的 JSON output
- 关键决策点有日志:PDA 识别、状态转换、bias 调用、订单下达、平仓
- Log level:`DEBUG`(开发) / `INFO`(正常运行) / `WARNING`(可恢复异常) / `ERROR`(错误) / `CRITICAL`(致命)
- 详细策略见 `IMPLEMENTATION_PLAN.md` Part 7.1

## 7. 测试要求

详见 `IMPLEMENTATION_PLAN.md` Part 8 + `L2_TO_L3_METHODOLOGY.md` Step 3。

每个 detector / engine 覆盖:
- Happy path
- Edge cases(周末断裂、数据缺失、极端 K 线、多时间框架、partial fill、order reject)
- 状态转换完整性(所有 state→state 路径)
- 确定性(同输入跑 100 次结果一致)
- 性能(单次调用 < 预算)

## 8. 依赖管理

新增依赖需评估:
1. 是否真的需要(能否用标准库 / 现有依赖)
2. License 是否兼容(非 GPL)
3. 维护活跃度(近 6 个月有 release)
4. 加入 `pyproject.toml`,不用 `requirements.txt` 单独管理

## 9. Secret 处理

- `.env` 不进 Git(`.gitignore` 已配)
- YAML 敏感字段用 `!env VAR_NAME`
- 代码中绝不出现明文 key
- pre-commit `detect-private-key` 自动检测

## 10. Git 提交规范

- 主分支: `main`
- 功能开发: `feature/<name>` 分支,完成后 rebase 到 main
- Commit message 格式: 短标题 + 必要时详细说明
- 不允许 `--no-verify` 跳过 hooks(除用户明确授权)

---

**END OF CODING STANDARDS v1.0**
