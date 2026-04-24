"""Post a plain-text message to a Feishu (Lark) chat or user.

Reads the app id / secret from ``~/.claude-to-im/config.env`` (same app as
the claude-to-im bridge, so no new credential needed).

Target auto-routes by prefix:
    oc_*  → receive_id_type=chat_id   (group / single-chat)
    ou_*  → receive_id_type=open_id   (direct message to user)

Usage::

    python scripts/notify_feishu.py --to ou_xxxx --text "Stage X report..."
    echo "multi-line body" | python scripts/notify_feishu.py --to oc_xxxx

No retry / backoff — if Lark is down the notifier fails fast and returns
non-zero so the caller can decide what to do.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import httpx


def _load_config() -> dict[str, str]:
    path = Path(os.path.expanduser("~/.claude-to-im/config.env"))
    if not path.exists():
        raise SystemExit(f"config not found: {path}")
    out: dict[str, str] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def _get_tenant_token(app_id: str, app_secret: str, domain: str) -> str:
    resp = httpx.post(
        f"{domain}/open-apis/auth/v3/tenant_access_token/internal",
        json={"app_id": app_id, "app_secret": app_secret},
        timeout=30.0,
    )
    resp.raise_for_status()
    data = resp.json()
    token = data.get("tenant_access_token")
    if not token:
        raise SystemExit(f"tenant token fetch failed: {data}")
    return str(token)


def _receive_id_type(target: str) -> str:
    if target.startswith("oc_"):
        return "chat_id"
    if target.startswith("ou_"):
        return "open_id"
    if target.startswith("on_"):
        return "union_id"
    raise SystemExit(f"unknown receive_id prefix: {target!r} (expect oc_ / ou_ / on_)")


def _send(domain: str, token: str, target: str, text: str) -> dict[str, object]:
    resp = httpx.post(
        f"{domain}/open-apis/im/v1/messages",
        params={"receive_id_type": _receive_id_type(target)},
        headers={"Authorization": f"Bearer {token}"},
        json={
            "receive_id": target,
            "msg_type": "text",
            "content": json.dumps({"text": text}, ensure_ascii=False),
        },
        timeout=30.0,
    )
    resp.raise_for_status()
    return dict(resp.json())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--to",
        dest="target",
        required=True,
        help="Feishu receive_id — oc_* (chat_id), ou_* (open_id), or on_* (union_id)",
    )
    parser.add_argument("--text", default=None, help="message text; if omitted reads from stdin")
    args = parser.parse_args()

    text = args.text if args.text is not None else sys.stdin.read()
    text = text.rstrip()
    if not text:
        raise SystemExit("empty message")

    cfg = _load_config()
    app_id = cfg.get("CTI_FEISHU_APP_ID")
    app_secret = cfg.get("CTI_FEISHU_APP_SECRET")
    domain = cfg.get("CTI_FEISHU_DOMAIN", "https://open.feishu.cn")
    if not app_id or not app_secret:
        raise SystemExit("CTI_FEISHU_APP_ID / CTI_FEISHU_APP_SECRET missing in config.env")

    token = _get_tenant_token(app_id, app_secret, domain)
    result = _send(domain, token, args.target, text)
    if result.get("code") != 0:
        print(f"FAIL: {result}", file=sys.stderr)
        return 1
    data = result.get("data")
    message_id = data.get("message_id") if isinstance(data, dict) else None
    print(f"OK (message_id={message_id})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
