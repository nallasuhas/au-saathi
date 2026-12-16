"""Stand-in models for load tests: SAATHI_FAKE_MODELS=1. No request leaves the machine and nothing is billed.

They wait about as long as the real hosted models did in the benchmark, so the test measures our own
server (routing, search, guards, streaming) under load, not the model provider.
"""
from __future__ import annotations

import json
import os
import random
import re
import time
from typing import Callable, Iterator

from .llm import Usage

ROUTER_S = float(os.environ.get("FAKE_ROUTER_S", "0.9"))  # median routing call in the benchmark
EMBED_S = float(os.environ.get("FAKE_EMBED_S", "0.25"))
FIRST_TOKEN_S = float(os.environ.get("FAKE_FIRST_TOKEN_S", "0.7"))
TOKEN_GAP_S = float(os.environ.get("FAKE_TOKEN_GAP_S", "0.03"))


def enabled() -> bool:
    return os.environ.get("SAATHI_FAKE_MODELS") == "1"


def _wait(seconds: float) -> None:
    time.sleep(seconds * random.uniform(0.7, 1.3))


class FakeLLM:
    provider = "fake"

    def model(self, large: bool = False) -> str:
        return "fake-large" if large else "fake-small"

    def complete(self, messages: list[dict], large: bool = False, max_tokens: int = 700, temperature: float = 0,
                 json_mode: bool = False, **_) -> tuple[str, Usage]:
        """Routing: every message is a plain question, rewritten as itself."""
        _wait(ROUTER_S)
        message = re.search(r"<message>\n(.*)\n</message>", messages[-1]["content"], re.S)
        reply = json.dumps({"route": "info", "question": message[1] if message else "", "parts": []})
        return reply, Usage(self.model(large), 300, 40, int(ROUTER_S * 1000))

    def stream(self, messages: list[dict], large: bool = False, max_tokens: int = 700, temperature: float = 0,
               on_usage: Callable[[Usage], None] | None = None, **_) -> Iterator[str]:
        """A short answer that cites passage 1 and states no figure, so the Numbers Guard lets it through."""
        _wait(FIRST_TOKEN_S)
        text = "AU's page explains this step by step, so please follow the steps given there [1]. " * 2
        for i in range(0, len(text), 8):
            yield text[i:i + 8]
            time.sleep(TOKEN_GAP_S)
        if on_usage:
            on_usage(Usage(self.model(large), 2500, 60, 0))


class FakeEmbedder:
    """Returns stored vectors from the index, so vector search does real work."""

    def __init__(self, table) -> None:
        rows = table.search().select(["vector"]).limit(200).to_list()
        self._vectors = [r["vector"] for r in rows]

    def queries(self, texts: list[str]) -> list:
        _wait(EMBED_S)
        return [random.choice(self._vectors) for _ in texts]

    def query(self, text: str):
        return self.queries([text])[0]
