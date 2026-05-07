#!/usr/bin/env bash
# ICT Trading System — systemd install (M2 v0)
#
# Per docs/m2/systemd_and_paper_live_acceptance_contract.md §3:
#
#   step 1: create service user/group `ict-trader` (system, nologin)
#   step 2: prepare /etc/ict-trader, /opt/ict-trader/data, /var/log/ict-trader,
#           /var/lib/ict-trader with the right ownership/mode
#   step 3: install /etc/ict-trader/env from .env.example (idempotent —
#           never overwrite an existing operator-edited secret file)
#   step 4: copy systemd/ict-trader.service to /etc/systemd/system/
#   step 5: systemctl daemon-reload + enable (do NOT auto-start)
#
# Usage (as root):
#   sudo bash scripts/install_systemd.sh
#
# Optional env knob:
#   ICT_INSTALL_ROOT  Repo root override (default: dirname of this script
#                     resolved to its parent). Used by integration tests
#                     that stage the script + sibling assets in a temp dir.

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${ICT_INSTALL_ROOT:-$(cd "$HERE/.." && pwd)}"

UNIT_NAME="ict-trader.service"
UNIT_SRC="$ROOT/systemd/$UNIT_NAME"
UNIT_DST="/etc/systemd/system/$UNIT_NAME"
SERVICE_USER="ict-trader"
SERVICE_GROUP="ict-trader"
ENV_DIR="/etc/ict-trader"
ENV_FILE="$ENV_DIR/env"
ENV_TEMPLATE="$ROOT/.env.example"
INSTALL_DIR="/opt/ict-trader"
DATA_DIR="$INSTALL_DIR/data"
LOG_DIR="/var/log/ict-trader"
STATE_DIR="/var/lib/ict-trader"

# --- preflight ---
if [ "$EUID" -ne 0 ]; then
    echo "error: must run as root (sudo)" >&2
    exit 1
fi

if ! command -v systemctl >/dev/null 2>&1; then
    echo "error: systemctl not found; this script targets systemd-based Linux only" >&2
    exit 1
fi

# systemd version check (>= 247 for full hardening; spec §3.5)
SYSTEMD_VERSION="$(systemctl --version | awk 'NR==1 {print $2}')"
if ! [[ "$SYSTEMD_VERSION" =~ ^[0-9]+$ ]]; then
    echo "warning: could not parse systemd version: $SYSTEMD_VERSION" >&2
elif [ "$SYSTEMD_VERSION" -lt 247 ]; then
    echo "warning: systemd $SYSTEMD_VERSION detected; spec requires >= 247 for full hardening" >&2
    echo "warning: deployment will proceed but some hardening fields may be ignored" >&2
fi

if [ ! -f "$UNIT_SRC" ]; then
    echo "error: $UNIT_SRC not found; ensure repo is checked out at $ROOT" >&2
    exit 1
fi

# --- step 1: create service user/group (idempotent) ---
if ! getent group "$SERVICE_GROUP" >/dev/null; then
    groupadd --system "$SERVICE_GROUP"
    echo "created group: $SERVICE_GROUP"
else
    echo "group exists: $SERVICE_GROUP (skip)"
fi

if ! id "$SERVICE_USER" >/dev/null 2>&1; then
    useradd --system \
            --no-create-home \
            --shell /usr/sbin/nologin \
            --gid "$SERVICE_GROUP" \
            --comment "ICT Trading System service user" \
            "$SERVICE_USER"
    echo "created user: $SERVICE_USER"
else
    echo "user exists: $SERVICE_USER (skip)"
fi

# --- step 2: prepare directories ---
mkdir -p "$ENV_DIR"
chmod 0750 "$ENV_DIR"
chown root:"$SERVICE_GROUP" "$ENV_DIR"

mkdir -p "$DATA_DIR" "$LOG_DIR" "$STATE_DIR"
chown -R "$SERVICE_USER":"$SERVICE_GROUP" "$DATA_DIR" "$LOG_DIR" "$STATE_DIR"
chmod 0750 "$DATA_DIR" "$LOG_DIR" "$STATE_DIR"

# --- step 3: install EnvironmentFile (template, idempotent — never overwrite real secrets) ---
if [ ! -f "$ENV_FILE" ]; then
    if [ -f "$ENV_TEMPLATE" ]; then
        cp "$ENV_TEMPLATE" "$ENV_FILE"
        chmod 0640 "$ENV_FILE"
        chown root:"$SERVICE_GROUP" "$ENV_FILE"
        echo "installed env template: $ENV_FILE (mode 0640 root:$SERVICE_GROUP)"
        echo "ACTION REQUIRED: edit $ENV_FILE and fill secrets before starting daemon"
    else
        echo "error: $ENV_TEMPLATE not found" >&2
        exit 1
    fi
else
    echo "env file exists: $ENV_FILE (skip; ops manages secrets)"
fi

# --- step 4: install unit file ---
install -m 0644 -o root -g root "$UNIT_SRC" "$UNIT_DST"
echo "installed unit: $UNIT_DST"

# --- step 5: systemd daemon-reload + enable (do NOT auto-start) ---
systemctl daemon-reload
systemctl enable "$UNIT_NAME"
echo "enabled: $UNIT_NAME"
echo ""
echo "next steps (operator):"
echo "  1. edit $ENV_FILE and fill secrets (POSTGRES_PASSWORD / API keys / FEISHU_BOT_WEBHOOK)"
echo "  2. ensure /opt/ict-trader is checked out + venv built (.venv/bin/ict-trader resolvable)"
echo "  3. run: sudo -u $SERVICE_USER /opt/ict-trader/.venv/bin/ict-trader db-init --config-dir /opt/ict-trader/config"
echo "  4. start daemon: sudo systemctl start $UNIT_NAME"
echo "  5. tail logs: journalctl -u $UNIT_NAME -f"
echo "  6. check health: curl -s http://localhost:9091/health | jq ."
