# systemd Install Runbook (M2 v0)

12-step operator cheat sheet for installing, starting, observing, and
recovering the `ict-trader.service` paper-run daemon on a single Linux
host.

Authoritative spec: `docs/m2/systemd_and_paper_live_acceptance_contract.md`

- Unit file shape lock: §2 (any field change requires CCR — see §14).
- Install script: §3 (idempotent; never auto-starts the daemon).
- Runbook source of truth (full 16 sub-sections): §8.
- 5 acceptance scenarios + metrics: §6 / §7 (owned by SD2 QA, not this
  document).

Every command below assumes the repo is checked out at `/opt/ict-trader`
with `.venv/bin/ict-trader` resolvable; deploy automation (e.g. Ansible
playbook) is responsible for delivering that layout — this runbook
covers what happens once the binary is on the host.

---

## Step 1 — first-time install (one-shot)

```bash
sudo bash /opt/ict-trader/scripts/install_systemd.sh
```

Side effects (all idempotent — re-running is safe):

- creates the `ict-trader` system user/group (`/usr/sbin/nologin`,
  `useradd --system --no-create-home`);
- prepares `/etc/ict-trader/` (mode `0750 root:ict-trader`);
- copies `.env.example` → `/etc/ict-trader/env` (mode `0640
  root:ict-trader`) **only if it does not already exist** — operator-
  edited secrets are never overwritten;
- prepares `/var/log/ict-trader`, `/var/lib/ict-trader`,
  `/opt/ict-trader/data` (mode `0750 ict-trader:ict-trader`);
- copies `systemd/ict-trader.service` → `/etc/systemd/system/`;
- runs `systemctl daemon-reload && systemctl enable ict-trader.service`;
- **does not run `systemctl start`** — that is step 4 below.

Hardening note: the install script warns (does not fail) when host
systemd is older than 247 — some hardening directives are silently
ignored on older releases. See spec §3.5.

## Step 2 — fill in the EnvironmentFile

```bash
sudo $EDITOR /etc/ict-trader/env
```

Required keys (per `.env.example` + cli spec §5.2):

- `POSTGRES_PASSWORD`, optionally `DATABASE_URL`
- `ANTHROPIC_API_KEY` (+ `ANTHROPIC_BACKUP_API_KEY`), `GEMINI_API_KEY`,
  `DEEPSEEK_API_KEY`
- `FEISHU_BOT_WEBHOOK`
- runtime ports / format if overriding defaults: `ICT_METRICS_PORT=9090`,
  `ICT_HEALTH_PORT=9091`, `ICT_LOG_FORMAT=json`
- deploy build metadata: `ICT_GIT_COMMIT`, `ICT_BUILD_TIME`

The unit's `EnvironmentFile=/etc/ict-trader/env` line consumes them at
start; secrets must never be added via `Environment=KEY=value` directly
in the unit (per spec §0.1 / §3.3).

## Step 3 — initialize the database

```bash
sudo -u ict-trader /opt/ict-trader/.venv/bin/ict-trader db-init \
    --config-dir /opt/ict-trader/config
```

Runs alembic upgrade + extension creation under the service user so
ownership of created objects matches the runtime user. Re-run after
every code upgrade that ships migrations (step 10).

## Step 4 — start the daemon

```bash
sudo systemctl start ict-trader.service
```

The unit is `Type=simple` (v0); systemd considers `ExecStart` ready
immediately. The 5–10 s race window where systemd reports healthy
before FastAPI binds is documented in spec §0.3 and closed by the
v0.1 `Type=notify` upgrade path (spec §2.4 / §5.3, separate PR).

## Step 5 — verify status

```bash
sudo systemctl status ict-trader.service --no-pager
```

Expected first run:

- `Loaded: ... ; enabled; preset: ...`
- `Active: active (running)` after a fresh start
- `Main PID: <pid> (ict-trader)`

If `Active: failed` or `activating (auto-restart)`: skip to step 11.

## Step 6 — tail journald logs

```bash
journalctl -u ict-trader.service -f
```

The daemon emits one JSON event per line (structlog `JSONRenderer`).
Common queries:

```bash
journalctl -u ict-trader.service --since "1 hour ago"
journalctl -u ict-trader.service -p err              # err and worse
journalctl -u ict-trader.service --grep "dead_man_triggered"
journalctl -u ict-trader.service --grep "correlation_id.*<uuid-prefix>"
journalctl -u ict-trader.service -b -1               # previous boot
```

Full cheat sheet: spec §4.3.

## Step 7 — probe health and metrics

```bash
curl -s http://localhost:9091/health | jq .
curl -s http://localhost:9091/version | jq .
curl -s http://localhost:9090/metrics | grep -E \
    "scheduler_jobs_total|notification_queue_depth|setup_decisions_total"
```

`/health` returns HTTP 200 even when `status="degraded"` (spec §5.1) —
that lets external probes distinguish "partial down" (200 + degraded)
from "full down" (connection refused / timeout). `Restart=on-failure`
is **not** triggered by degrade.

## Step 8 — graceful stop

```bash
sudo systemctl stop ict-trader.service
```

systemd sends `SIGTERM`; the daemon's CLI honors a 5 s budget for
graceful shutdown (cli spec §3.3); systemd's `TimeoutStopSec=30s`
backstops the budget before `SIGKILL` is delivered. Acceptance scenario
1 (spec §6.1.4 F) requires SIGTERM-to-exit < 5 s.

## Step 9 — last-resort kill

```bash
sudo systemctl kill --signal=SIGKILL ict-trader.service
```

Use **only** when `systemctl stop` has hung past 30 s — at that point
the daemon already missed its graceful shutdown budget; a follow-up PR
must investigate which shutdown step blocked. See spec §8.10.

## Step 10 — upgrade

```bash
sudo systemctl stop ict-trader.service
cd /opt/ict-trader
sudo -u ict-trader git pull
sudo -u ict-trader .venv/bin/pip install -e .
sudo -u ict-trader .venv/bin/ict-trader db-init   # re-run alembic
sudo systemctl start ict-trader.service
curl -s http://localhost:9091/version | jq .
```

The unit file path layout (`/opt/ict-trader/.venv/bin/ict-trader`,
`/opt/ict-trader/config/`) is locked by spec §2.2; upgrades that change
the venv path require a unit-file edit + `daemon-reload`, which is a
CCR per §14.

## Step 11 — rollback

```bash
sudo systemctl stop ict-trader.service
cd /opt/ict-trader
sudo -u ict-trader git checkout <old-commit-sha>
sudo -u ict-trader .venv/bin/pip install -e .
sudo -u ict-trader .venv/bin/alembic downgrade <old-revision>   # if needed
sudo systemctl start ict-trader.service
```

If the new release shipped a destructive schema change and rows were
already written under the new schema, restore from the most recent
backup before downgrade — see step 12.

## Step 12 — backup / restore drill

```bash
# nightly backup (cron `07 3 * * *` Asia/Shanghai per storage spec §6.2)
sudo -u ict-trader bash /opt/ict-trader/scripts/db_backup.sh

# restore from a specific dump (spec §10.2 wrapper)
sudo systemctl stop ict-trader.service
sudo -u ict-trader bash /opt/ict-trader/scripts/db_restore.sh \
    /opt/ict-trader/data/pg_backups/ict_trader_YYYYMMDD_HHMMSS.dump
sudo -u ict-trader /opt/ict-trader/.venv/bin/ict-trader db-init   # verify alembic head
sudo systemctl start ict-trader.service
```

Run a full backup → drop → restore drill once per month against the
staging DB (spec §8.16) to keep the recovery path warm.

---

## Where to look when something goes wrong

| Symptom | First place to look |
| --- | --- |
| Daemon will not start | `journalctl -u ict-trader.service -b 0 -p err` |
| `Active: failed` after auto-restart loop | `systemctl status` for `start-limit-hit` (spec §1.3.4: `StartLimitBurst=5/600s`) |
| `/health.status="degraded"` | `database`, `scheduler`, `bar_pipeline`, `notification_worker` sub-objects in the JSON response |
| `dead_man_triggered` in journal | spec §8.7 emergency runbook (audit_log, manual clear vs restart decision) |
| DLQ depth grows | spec §8.8 (notification worker / Feishu webhook health) |
| journald using too much disk | `sudo journalctl --vacuum-time=2d` (only when disk full) |
| SIGTERM hangs > 30 s | spec §8.10 last-resort `systemctl kill --signal=SIGKILL` + PR follow-up |

For the full 16-section runbook (DLQ replay, OOM response, multi-host
cron, etc.) refer to `docs/m2/systemd_and_paper_live_acceptance_contract.md`
§8 — this 12-step file is intentionally a smaller install-focused subset.
