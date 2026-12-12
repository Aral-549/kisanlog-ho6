"""P0 Spike (a): Verify Prune OpenAI-compatible gateway, headers, metadata, and cache hit."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI


def main() -> int:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    api_key = os.environ.get("PRUNE_API_KEY", "").strip()
    base_url = os.environ.get("PRUNE_BASE_URL", "https://api.withprune.com/v1").strip()
    model = os.environ.get("PRUNE_MODEL_FAST", "").strip()

    if not api_key or not model:
        print("Missing PRUNE_API_KEY or PRUNE_MODEL_FAST in .env", file=sys.stderr)
        return 1

    client = OpenAI(base_url=base_url, api_key=api_key)
    messages = [
        {
            "role": "system",
            "content": "You are a concise security assistant. Return valid JSON only.",
        },
        {
            "role": "user",
            "content": 'Respond with {"status":"ok","note":"prune spike"} and nothing else.',
        },
    ]

    for attempt in (1, 2):
        print(f"\n=== Prune call #{attempt} ===")
        raw = client.chat.completions.with_raw_response.create(
            model=model,
            messages=messages,
            temperature=0,
            max_tokens=120,
            extra_headers={
                "X-Prune-Feature-Id": "narrate",
                "X-Prune-Customer-Id": "spike-demo",
            },
        )
        prune_headers = {
            k: v for k, v in raw.headers.items() if k.lower().startswith("x-prune-")
        }
        parsed = raw.parse()
        dumped = parsed.model_dump()
        print("Headers:", json.dumps(prune_headers, indent=2))
        print("prune_metadata:", json.dumps(dumped.get("prune_metadata"), indent=2))
        print("content:", parsed.choices[0].message.content)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
