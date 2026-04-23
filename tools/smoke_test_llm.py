"""Minimal smoke test: call Anthropic API once.

Usage:
    ANTHROPIC_API_KEY=sk-ant-... python -m tools.smoke_test_llm

Phase 0 note: this file is in place but not run during Phase 0 setup
(per Patrick's decision — runs after .env has a real key).
"""
import os

from anthropic import Anthropic


def main() -> None:
    """Call Anthropic once and print the response."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key or api_key.startswith("sk-ant-...") or api_key == "":
        raise SystemExit(
            "ANTHROPIC_API_KEY not set (or still the placeholder). "
            "Edit .env and export, then re-run."
        )

    client = Anthropic(api_key=api_key)
    resp = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=50,
        messages=[{"role": "user", "content": "Say 'ok' and nothing else."}],
    )
    # resp.content is a list of content blocks; first block is TextBlock with .text
    block = resp.content[0]
    text = getattr(block, "text", "")
    print(text)


if __name__ == "__main__":
    main()
