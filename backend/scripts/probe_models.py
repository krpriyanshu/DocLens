"""Send one tiny JSON request to each given model to see which ones the free tier allows.

Usage (from backend/):  python -m scripts.probe_models gemini:gemini-3.5-flash groq:openai/gpt-oss-120b
Each probe spends one request of that model's daily quota. Keys are never printed.
"""

from __future__ import annotations

import sys
import time

from app.config import ModelRef, get_settings
from app.llm.providers import GeminiProvider, GroqProvider, ProviderError


def main(specs: list[str]) -> None:
    s = get_settings()
    providers = {
        "gemini": GeminiProvider(s.gemini_api_key, 60),
        "groq": GroqProvider(s.groq_api_key, s.groq_base_url, 60),
    }
    for spec in specs:
        ref = ModelRef(spec)
        started = time.perf_counter()
        try:
            raw = providers[ref.provider].call(
                ref.model,
                "You reply with JSON only.",
                'Return exactly this JSON object: {"ok": true, "answer": 42}',
                [],
                True,
                1024,
                0.0,
            )
            ms = int((time.perf_counter() - started) * 1000)
            print(f"OK    {ref.key:40s} {ms:6d} ms  finish={raw.finish:6s} in={raw.input_tokens} out={raw.output_tokens}  {raw.text[:60]!r}")
        except ProviderError as exc:
            print(f"FAIL  {ref.key:40s} status={exc.status}  {str(exc)[:160]}")


if __name__ == "__main__":
    main(sys.argv[1:])
