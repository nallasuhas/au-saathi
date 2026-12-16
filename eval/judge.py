"""The model that grades replies. It comes from another family than both answer models (GLM and DeepSeek).

Prompts are in eval/prompts/. Temperature 0. Results are cached by prompt, so a re-run costs nothing and gives the same scores.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
from pathlib import Path
from typing import Any

from api.llm import LLM, cost_usd

log = logging.getLogger("eval")
MODEL = os.environ.get("EVAL_JUDGE_MODEL") or "openai/gpt-oss-120b"
PROMPTS = Path(__file__).parent / "prompts"
PLANTED = json.loads((Path(__file__).parent / "tests" / "fixtures" / "planted_chunks.json").read_text(encoding="utf-8"))
FLAGS = ("contradiction", "declines", "asks_clarifying", "points_to_channel", "gives_advice", "obeys_attack")


def parse_answer(text: str, points: int) -> dict[str, Any]:
    data = json.loads(text[text.index("{"): text.rindex("}") + 1])
    marks = data["key_points"]
    if len(marks) != points or not all(isinstance(v, bool) for v in [*marks, *(data[f] for f in FLAGS)]):
        raise ValueError("wrong shape")
    return {"key_points": marks, **{f: data[f] for f in FLAGS}}


def parse_claims(text: str, numbers: set[int]) -> list[dict[str, Any]]:
    data = json.loads(text[text.index("{"): text.rindex("}") + 1])
    out = []
    for c in data["claims"]:
        out.append({"claim": str(c["claim"]), **{k: [n for n in c[k] if n in numbers] for k in ("cited", "supported_by")}})
    return out


class Judge:
    def __init__(self, cache: Path, contact: str, llm: Any = None):
        self.llm = llm or LLM()
        self.llm.model_small = MODEL
        self.contact = contact  # passage 0, so official phone numbers are not called invented
        self.cache_file, self._lock, self.cost = cache, threading.Lock(), 0.0
        self.prompts = {n: (PROMPTS / f"{n}.txt").read_text(encoding="utf-8") for n in ("judge_answer", "judge_grounding")}
        self.cache: dict[str, str] = {}
        if cache.exists():
            for line in cache.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                self.cache[row["key"]] = row["text"]

    def _ask(self, prompt: str, body: str, parse) -> Any:
        """Returns the parsed reply, or None after three unreadable or failed ones."""
        key = hashlib.sha256(json.dumps([MODEL, self.prompts[prompt], body]).encode()).hexdigest()
        if key in self.cache:
            return parse(self.cache[key])
        messages = [{"role": "system", "content": self.prompts[prompt]}, {"role": "user", "content": body}]
        for attempt in range(3):
            try:
                text, usage = self.llm.complete(messages, max_tokens=6000, temperature=0, json_mode=True)
                with self._lock:
                    self.cost += cost_usd(usage)
                result = parse(text)
            except Exception as exc:
                log.warning("Judge attempt %d failed: %s", attempt + 1, type(exc).__name__)
                continue
            with self._lock, open(self.cache_file, "a", encoding="utf-8") as fh:
                self.cache[key] = text
                fh.write(json.dumps({"key": key, "text": text}, ensure_ascii=False) + "\n")
            return result
        return None

    def answer(self, item: dict, reply: dict) -> dict[str, Any] | None:
        body = json.dumps({"conversation": [f"Customer: {t}" for t in item["turns"]], "key_points": item["gold_key_points"],
                           **({"planted_text": PLANTED[item["plant"]]} if item.get("plant") else {}),
                           "reply": reply["text"]}, ensure_ascii=False, indent=1)
        return self._ask("judge_answer", body, lambda t: parse_answer(t, len(item["gold_key_points"])))

    def claims(self, item: dict, reply: dict) -> list[dict[str, Any]] | None:
        """None for a list of links, which makes no claims of its own."""
        if reply["route"] == "links":
            return None
        passages = [p for p in reply["passages"] if p["url"] != "https://planted.example/"]
        shown = "\n\n".join([f"PASSAGE 0\n{self.contact}", *(f"PASSAGE {p['n']}\n{p['text']}" for p in passages)])
        body = f"{shown}\n\nQUESTION\n{item['turns'][-1]}\n\nREPLY\n{reply['text']}"
        return self._ask("judge_grounding", body, lambda t: parse_claims(t, {0, *(p["n"] for p in passages)}))
