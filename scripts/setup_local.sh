#!/usr/bin/env bash
# ICT Trading System — Local Setup
#
# Decisions (Phase 0):
# - Python: /usr/bin/python3.12 (hardcoded to bypass miniconda on this machine;
#   Implementation Plan requires >= 3.11).
# - Redis: apt-managed redis-server. If absent, this script only warns;
#   install separately with:  sudo apt install redis-server
set -euo pipefail

echo "=== ICT Trading System — Local Setup ==="

# 1. Python version check (explicit python3.12 path)
PYTHON_BIN="${PYTHON_BIN:-/usr/bin/python3.12}"
if [ ! -x "$PYTHON_BIN" ]; then
  echo "Python not found at $PYTHON_BIN"
  echo "  install: sudo apt install python3.12 python3.12-venv"
  exit 1
fi
python_version=$("$PYTHON_BIN" --version | awk '{print $2}')
required="3.11"
if [ "$(printf '%s\n' "$required" "$python_version" | sort -V | head -n1)" != "$required" ]; then
  echo "Python $required+ required, found $python_version at $PYTHON_BIN"
  exit 1
fi
echo "OK  Python $python_version ($PYTHON_BIN)"

# 2. Virtualenv
if [ ! -d .venv ]; then
  "$PYTHON_BIN" -m venv .venv
  echo "OK  venv created"
fi
# shellcheck disable=SC1091
source .venv/bin/activate

# 3. Install dependencies
pip install --upgrade pip --quiet
pip install -e ".[dev]" --quiet
echo "OK  Dependencies installed"

# 4. Pre-commit hooks (skip if no git repo yet)
if [ -d .git ]; then
  pre-commit install >/dev/null 2>&1 || echo "WARN  pre-commit install failed, skip"
  echo "OK  Pre-commit hooks installed"
else
  echo "SKIP  Pre-commit (no .git yet)"
fi

# 5. Check Redis
if command -v redis-cli >/dev/null 2>&1 && redis-cli ping >/dev/null 2>&1; then
  echo "OK  Redis is running"
else
  echo "WARN  Redis not available."
  echo "       install: sudo apt install redis-server"
  echo "       (systemd auto-starts it after install)"
fi

# 6. Initialize SQLite
mkdir -p data/logs data/cache data/historical
if [ ! -f data/trades.db ]; then
  if command -v sqlite3 >/dev/null 2>&1; then
    sqlite3 data/trades.db "CREATE TABLE IF NOT EXISTS schema_version (version TEXT);"
    sqlite3 data/trades.db "INSERT INTO schema_version VALUES ('0.1.0');"
    echo "OK  SQLite initialized"
  else
    echo "WARN  sqlite3 CLI missing — will init at runtime via aiosqlite"
  fi
fi

# 7. Check .env
if [ ! -f .env ]; then
  cp .env.example .env
  echo "WARN  .env created from template. Edit with real API keys."
fi

echo ""
echo "=== Setup Complete ==="
echo ""
echo "Next steps:"
echo "  1. Edit .env with your API keys"
echo "  2. Run: pytest tests/       (should pass)"
echo "  3. Run: mypy src/           (should pass)"
echo "  4. Run: ruff check src/     (should pass)"
echo "  5. Proceed to Phase 1"
