"""Drop a design / review document into Patrick's async sync workshop folder.

Usage::

    python scripts/send_for_review.py docs/design/fvg_detector.md
    python scripts/send_for_review.py docs/design/fvg_detector.md --notify

Target folder (Patrick 2026-04-25 直接指定): ``E:\\ICT Trading Workshop\\``
WSL path: ``/mnt/e/ICT Trading Workshop/``. Auto-created.

Older folder ``C:\\Users\\Patrick\\Desktop\\ICT_Reviews\\`` no longer used for
new docs; existing files there stay for history. See memory decision 20.

With ``--notify``, also pings Patrick's Feishu so he knows a new doc is waiting.

This is the canonical handoff for any document that needs Patrick's human review
per Memory Decision #14 (Phase 2+ design doc flow) and #20 (sync channel move).
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

# WSL path to Patrick's Windows-side async sync folder.
_REVIEW_DIR = Path("/mnt/e/ICT Trading Workshop")

# Open-id for Feishu notification (memory decision #9).
_FEISHU_TARGET = "ou_feaaa9b321e6d2df8f9d82f80d52694d"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "path",
        help="Path to the doc to ship (relative to repo root or absolute)",
    )
    parser.add_argument(
        "--notify",
        action="store_true",
        help="Also ping Patrick's Feishu that a new doc awaits review",
    )
    parser.add_argument(
        "--msg",
        default=None,
        help="Optional Feishu message body; defaults to a short auto message",
    )
    args = parser.parse_args()

    src = Path(args.path).resolve()
    if not src.exists():
        raise SystemExit(f"source not found: {src}")
    if not src.is_file():
        raise SystemExit(f"not a file: {src}")

    _REVIEW_DIR.mkdir(parents=True, exist_ok=True)
    dest = _REVIEW_DIR / src.name
    shutil.copy2(src, dest)
    size = dest.stat().st_size
    print(f"OK: {src.name} → {dest}  ({size} bytes)")

    if args.notify:
        default_msg = (
            f"待审文档已送达桌面 ICT_Reviews\\{src.name} | " f"{size} bytes | 看完回这里给 comments"
        )
        notifier = Path(__file__).parent / "notify_feishu.py"
        result = subprocess.run(
            [
                sys.executable,
                str(notifier),
                "--to",
                _FEISHU_TARGET,
                "--text",
                args.msg or default_msg,
            ],
            check=False,
        )
        if result.returncode != 0:
            print("WARN: Feishu notify failed; doc is still on disk", file=sys.stderr)
            return result.returncode

    return 0


if __name__ == "__main__":
    sys.exit(main())
