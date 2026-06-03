# ICT Trading System

基于 ICT(Inner Circle Trader)方法论的全自动期货交易系统。

## Status

In development — Phase 0(环境搭建)

## Quick Start

```bash
# 1. Clone
git clone <repo>
cd ict-trading-system

# 2. Setup environment
./scripts/setup_local.sh

# 3. Configure
cp .env.example .env
# 编辑 .env 填入 API keys

# 4. Run tests
pytest tests/

# 5. (coming soon) Start system
python -m ict_trader
```

## Documentation

- `docs/IMPLEMENTATION_PLAN.md` — 实施计划(baseline)
- `docs/L2_TO_L3_METHODOLOGY.md` — 代码翻译方法论
- `docs/CODING_STANDARDS.md` — 编码规范
- `docs/ADR/` — 架构决策记录
- `knowledge/` — L1/L2 知识库(34 concepts + 30 SOPs + events.yaml)
- `CLAUDE.md` — Agent 工作说明

## Tech Stack

- Python 3.11+
- Anthropic Claude API + Google Gemini(抽象双 provider)
- Redis(状态 / 缓存)
- SQLite → PostgreSQL(持久化,上云时切换)
- TradingView Paper Trader → Tradovate(broker adapter)
- 飞书 Bot(通知)

## License

MIT (project code). Some Pine-derived detectors inherit CC BY-NC-SA 4.0 — see `docs/LICENSE_TRACKING.md`.
