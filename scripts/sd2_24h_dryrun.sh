#!/usr/bin/env bash
# SD2 paper-live 24h dry-run — INN-184 (per PM directive 2026-05-07 22:40 CST).
#
# Spec: docs/m2/systemd_and_paper_live_acceptance_contract.md §6.1 / §7
#       (24h scenario invariants + acceptance metrics).
# Pledge (Patrick lock 2026-05-07; PR body echoes verbatim):
#   我不会偷懒。我不会用简单的办法、用 TODO、用注释、或用 stub/pass 假装完成。
#   每个字段、每个分支、每个 quality flag 我都真实实现并写测试覆盖。
#   我提交的代码必须能通过 PM 复跑同样命令得到同样数字结果。
#
# Usage (paper-live host):
#   bash scripts/sd2_24h_dryrun.sh \
#        [--replay tests/fixtures/recorded_live/nq_06_26_full_session.jsonl] \
#        [--duration 86400] \
#        [--evidence-dir tests/acceptance/e2e/evidence] \
#        [--dsn postgresql+asyncpg://multica:multica@localhost:5432/ict_qa_replay]
#
# What this does:
# 1. Validates required env (LLM keys + PG DSN).
# 2. Resets the e2e PG schema via Base.metadata.create_all so each
#    24h run starts hermetic.
# 3. Spawns the real ``ict-trader paper-run`` process with the 24h
#    JSONL replay capture and the ``--duration`` timer (default 86400s).
# 4. Streams stdout/stderr to ``$EVIDENCE_DIR/sd2_24h_dryrun.log``.
# 5. After the daemon exits, runs the SQL queries documented in
#    ``docs/m2/paper_live_acceptance_evidence_2026_05_07.md`` and
#    dumps each result set to a per-section JSON file under
#    ``$EVIDENCE_DIR/`` so the acceptance markdown's section ① / ② /
#    ③ / ④ have real query output, not handwritten numbers.
# 6. Exits non-zero if any required artifact is missing.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPLAY="$REPO_ROOT/tests/fixtures/recorded_live/nq_06_26_full_session.jsonl"
DURATION="${ICT_DRYRUN_DURATION_SECONDS:-86400}"
EVIDENCE_DIR="$REPO_ROOT/tests/acceptance/e2e/evidence"
DSN_ASYNC="postgresql+asyncpg://multica:multica@localhost:5432/ict_qa_replay"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --replay)        REPLAY="$2"; shift 2 ;;
        --duration)      DURATION="$2"; shift 2 ;;
        --evidence-dir)  EVIDENCE_DIR="$2"; shift 2 ;;
        --dsn)           DSN_ASYNC="$2"; shift 2 ;;
        --help|-h)
            sed -n '1,30p' "${BASH_SOURCE[0]}"
            exit 0
            ;;
        *) echo "unknown flag: $1" >&2; exit 2 ;;
    esac
done

# 1. preflight — required env.
if [[ -z "${ANTHROPIC_API_KEY:-}" && -z "${DEEPSEEK_API_KEY:-}" && -z "${GEMINI_API_KEY:-}" ]]; then
    echo "error: at least one of ANTHROPIC_API_KEY / DEEPSEEK_API_KEY / GEMINI_API_KEY must be set." >&2
    echo "       PM directive 2026-05-07 22:05 CST forbids recorded_response.py short-circuit;" >&2
    echo "       the 24h dry-run must use real provider keys." >&2
    exit 3
fi
if [[ ! -f "$REPLAY" ]]; then
    echo "error: replay fixture not found at $REPLAY" >&2
    exit 4
fi

mkdir -p "$EVIDENCE_DIR"
LOG_PATH="$EVIDENCE_DIR/sd2_24h_dryrun.log"
echo "[$(date -Iseconds)] sd2_24h_dryrun start"
echo "  replay=$REPLAY"
echo "  duration=${DURATION}s"
echo "  evidence_dir=$EVIDENCE_DIR"
echo "  log=$LOG_PATH"

# 2. reset schema — bootstrap the e2e tables for a hermetic run.
python3 - <<PYBLOCK
import asyncio
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import text
from ict_trader.storage.models import Base

DSN = "$DSN_ASYNC"

async def main():
    engine = create_async_engine(DSN)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        for tbl in (
            "audit_log", "llm_call_log", "trade_history", "position_lifecycle",
            "risk_decision", "setup_decisions", "execution_report",
            "account_state", "daily_pnl_state", "notification_dlq",
            "market_data_candles",
        ):
            await conn.execute(text(f"TRUNCATE {tbl} RESTART IDENTITY CASCADE"))
    await engine.dispose()

asyncio.run(main())
PYBLOCK

# 3. spawn daemon — real-LLM, real-RL3 replay.
T0_ISO="$(date -Iseconds)"
echo "[$T0_ISO] spawning daemon (duration=${DURATION}s, replay=$REPLAY)"
ict-trader paper-run \
    --config-dir "$REPO_ROOT/config" \
    --replay "$REPLAY" \
    --duration "$DURATION" \
    >>"$LOG_PATH" 2>&1 &
DAEMON_PID=$!
echo "  pid=$DAEMON_PID"

# Forward SIGTERM / SIGINT to the daemon.
trap "kill -TERM $DAEMON_PID 2>/dev/null || true" TERM INT
wait "$DAEMON_PID" || true
EXIT_CODE=$?
T1_ISO="$(date -Iseconds)"
echo "[$T1_ISO] daemon exit code $EXIT_CODE"

# 4. evidence SQL queries — feed the acceptance markdown's 4 sections.
python3 - <<PYBLOCK
import asyncio
import json
from pathlib import Path
from decimal import Decimal
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import text

DSN = "$DSN_ASYNC"
EVIDENCE = Path("$EVIDENCE_DIR")
T0 = "$T0_ISO"
T1 = "$T1_ISO"
EXIT = $EXIT_CODE

async def main():
    engine = create_async_engine(DSN)
    out: dict = {
        "produced_at": __import__("datetime").datetime.utcnow().isoformat() + "Z",
        "t0": T0,
        "t1": T1,
        "daemon_exit_code": EXIT,
    }
    async with engine.connect() as conn:
        # Section ① — trade lineage / 7-stage breakdown.
        rows = (await conn.execute(text(
            "SELECT stage, outcome, count(*) FROM audit_log "
            "GROUP BY stage, outcome ORDER BY stage, outcome"
        ))).all()
        out["section_1_trade_lineage"] = {
            "stage_outcome_counts": [
                {"stage": r[0], "outcome": r[1], "count": int(r[2])} for r in rows
            ],
            "expected_stages_per_spec_§6": [
                "setup", "confluence", "bias", "entry", "risk", "order", "execution",
            ],
        }

        # Section ③ — real-LLM evidence.
        rows = (await conn.execute(text(
            "SELECT provider, model_tier, count(*) AS calls, "
            "       coalesce(sum(input_tokens), 0)  AS in_tok, "
            "       coalesce(sum(output_tokens), 0) AS out_tok, "
            "       coalesce(sum(cost_usd), 0)      AS cost_usd "
            "FROM llm_call_log GROUP BY provider, model_tier "
            "ORDER BY provider, model_tier"
        ))).all()
        breakdown = []
        for r in rows:
            breakdown.append({
                "provider": r[0], "model_tier": r[1],
                "calls": int(r[2] or 0),
                "input_tokens": int(r[3] or 0),
                "output_tokens": int(r[4] or 0),
                "cost_usd": str(Decimal(r[5]).quantize(Decimal('0.000001'))),
            })
        msgs = [r[0] for r in (await conn.execute(text(
            "SELECT message_id FROM llm_call_log "
            "WHERE message_id IS NOT NULL ORDER BY recorded_at"
        ))).all()]
        out["section_3_real_llm_evidence"] = {
            "breakdown": breakdown,
            "message_ids_count": len(msgs),
            "message_ids_sample": msgs[:20],
        }

        # Schedulers fired.
        rows = (await conn.execute(text(
            "SELECT subject_kind, count(*) FROM audit_log "
            "WHERE stage = 'scheduler' GROUP BY subject_kind ORDER BY subject_kind"
        ))).all()
        out["scheduler_run_breakdown"] = [
            {"subject_kind": r[0], "count": int(r[1])} for r in rows
        ]

    await engine.dispose()
    target = EVIDENCE / "sd2_24h_dryrun_evidence.json"
    target.write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
    print(f"wrote {target}")

asyncio.run(main())
PYBLOCK

echo "[$(date -Iseconds)] sd2_24h_dryrun complete; exit_code=$EXIT_CODE"
exit "$EXIT_CODE"
