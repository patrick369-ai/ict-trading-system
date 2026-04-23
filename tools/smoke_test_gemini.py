"""Minimal smoke test: call Gemini API once.

Usage:
    GEMINI_API_KEY=... python -m tools.smoke_test_gemini

Uses the modern `google-genai` SDK (the older `google-generativeai`
package is officially deprecated).
"""

import os

from google import genai


def main() -> None:
    """Call Gemini once and print the response."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key or api_key.startswith("...") or api_key == "":
        raise SystemExit(
            "GEMINI_API_KEY not set (or still the placeholder). "
            "Edit .env and export, then re-run."
        )

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model="gemini-2.5-pro",
        contents="Say 'ok' and nothing else.",
    )
    print(response.text)


if __name__ == "__main__":
    main()
