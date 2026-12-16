"""Check the model key works: python -m api.llm_check [--list]

Lists available models, then asks the configured small model one Hinglish
question and prints the reply, token counts and latency.
"""
from __future__ import annotations

import argparse
import sys

from .llm import LLM


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true", help="only list models")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    llm = LLM()
    models = llm.list_models()
    print(f"{llm.provider}: {len(models)} models available")
    for m in models:
        print("  ", m)
    if args.list:
        return 0
    text, usage = llm.complete([
        {"role": "system", "content": "You are a helpful bank website assistant. Reply in the user's language and script, in two sentences."},
        {"role": "user", "content": "FD jaldi todne par kya hota hai?"},
    ], max_tokens=150)
    print("\nReply:", text)
    print(f"Model {usage.model}: {usage.input_tokens} in, {usage.output_tokens} out, {usage.latency_ms} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
