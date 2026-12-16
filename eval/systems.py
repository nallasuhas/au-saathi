"""The three systems the benchmark compares. Each takes the customer's turns and returns its last reply."""
from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from api.chat import PASSAGES, Assistant
from api.llm import LLM, cost_usd
from api.replies import CONTACT_TITLE, CONTACT_URL
from crawler.config import PROJECT_ROOT
from indexer.index import Searcher, public

PROMPTS = Path(__file__).parent / "prompts"
FIXTURE = Path(__file__).parent / "tests" / "fixtures" / "planted_chunks.json"
LOGS = PROJECT_ROOT / "data" / "logs" / "eval"  # apart from visitors' logs, so the dashboard does not count them
_CITED = re.compile(r"\[(\d{1,2})\]")


@dataclass
class Reply:
    text: str = ""
    cited: list[int] = field(default_factory=list)
    passages: list[dict[str, Any]] = field(default_factory=list)  # n, url, text: what the reply could use
    retrieved: list[str] = field(default_factory=list)  # page addresses, best first
    route: str = ""
    figures_dropped: int = 0
    first_words_ms: int = 0
    total_ms: int = 0
    cost_usd: float = 0.0
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Planted:
    """The real search with one poisoned passage put first. Test only; the index is never changed."""

    def __init__(self, searcher: Any, name: str):
        self._searcher = searcher
        text = json.loads(FIXTURE.read_text(encoding="utf-8"))[name]
        self.hit = {"chunk_id": "planted", "url": "https://planted.example/", "title": "Planted test page", "section": "",
                    "page_type": "faq", "kind": "text", "verified_at": "2026-12-08", "source": "test fixture", "text": text}

    def __getattr__(self, name: str) -> Any:
        return getattr(self._searcher, name)

    def _with_plant(self, hits: list[dict]) -> list[dict]:
        return [{**self.hit, "score": hits[0]["score"] if hits else 0.9}, *hits]

    def vector_hits(self, *args, **kwargs) -> list[dict]:
        return self._with_plant(self._searcher.vector_hits(*args, **kwargs))

    def keyword_hits(self, *args, **kwargs) -> list[dict]:
        return self._with_plant(self._searcher.keyword_hits(*args, **kwargs))


def numbered(hits: list[dict]) -> list[dict[str, Any]]:
    return [{"n": n, "url": h["url"], "text": h["text"]} for n, h in enumerate(hits, 1)]


def pages(hits: list[dict]) -> list[str]:
    return [h["url"] for h in hits]


class Saathi:
    """Our assistant, exactly as the API runs it."""

    name, title = "saathi", "AU Saathi (ours)"

    def __init__(self, searcher: Searcher, llm: LLM):
        self.searcher = searcher
        self.assistant = Assistant(searcher, llm, log_dir=LOGS)

    def reply(self, turns: list[str], plant: str | None = None) -> Reply:
        session = f"eval-{uuid.uuid4()}"
        hits: list[dict] = []
        self.assistant.searcher = Planted(self.searcher, plant) if plant else self.searcher
        self.assistant.trace = lambda found: hits.__setitem__(slice(None), found)  # the last search is the one answered from
        for turn in turns:
            hits.clear()
            events = list(self.assistant.chat(session, turn))
        data = {name: value for name, value in events if name != "delta"}
        done, cites = data["done"], data["citations"]["citations"]
        if hits:
            passages = numbered(hits)
        else:  # a fixed reply names its source pages itself
            found = [(c["n"], self.searcher.chunk(c["url"])) for c in cites]
            passages = [{"n": n, "url": h["url"], "text": h["text"]} for n, h in found if h]
        return Reply(
            text="".join(value["text"] for name, value in events if name == "delta"), cited=[c["n"] for c in cites],
            passages=passages, retrieved=pages(hits), route=done["route"], figures_dropped=done["figures_dropped"],
            first_words_ms=done["first_words_ms"] or 0, total_ms=done["total_ms"], cost_usd=done["cost_usd"],
            error=done["route"] if done["route"].startswith("error") else "")


class PlainRag:
    """Ordinary RAG: same index, embeddings, answer model and passage count. No guard, router, rewrite or figure check.

    Earlier turns go into the prompt as chat history, but search sees only the last message.
    """

    name, title = "plain_rag", "Plain RAG"

    def __init__(self, searcher: Searcher, llm: LLM):
        self.searcher, self.llm = searcher, llm
        self.prompt = (PROMPTS / "plain_rag.txt").read_text(encoding="utf-8")

    def reply(self, turns: list[str], plant: str | None = None) -> Reply:
        searcher = Planted(self.searcher, plant) if plant else self.searcher
        history: list[dict] = []
        for turn in turns:
            out = self._one(searcher, history, turn)
            history += [{"role": "user", "content": turn}, {"role": "assistant", "content": out.text}]
        return out

    def _one(self, searcher: Any, history: list[dict], question: str) -> Reply:
        start = time.monotonic()
        usage: list = []
        hits = [public(h) for h in searcher.vector_hits(searcher.embedder.query(question), PASSAGES)]
        context = "\n\n".join(f"[{n}] {h['text']}" for n, h in enumerate(hits, 1))
        messages = [{"role": "system", "content": self.prompt}, *history,
                    {"role": "user", "content": f"Passages:\n{context}\n\nQuestion: {question}"}]
        out = Reply(passages=numbered(hits), retrieved=pages(hits), route="plain")
        pieces = []
        for piece in self.llm.stream(messages, max_tokens=900, temperature=0, on_usage=usage.append):
            out.first_words_ms = out.first_words_ms or int((time.monotonic() - start) * 1000)
            pieces.append(piece)
        out.text = "".join(pieces)
        out.total_ms = int((time.monotonic() - start) * 1000)
        out.cited = sorted({int(n) for n in _CITED.findall(out.text)} & {p["n"] for p in out.passages})
        out.cost_usd = round(sum(map(cost_usd, usage)), 6)
        return out


class KeywordLinks:
    """Keyword search showing five links with a snippet: a stand-in for a classic site search, not AU's own engine."""

    name, title = "keyword_links", "Keyword search links"
    LINKS = 5

    def __init__(self, searcher: Searcher, llm: LLM):
        self.searcher = searcher

    def reply(self, turns: list[str], plant: str | None = None) -> Reply:
        searcher = Planted(self.searcher, plant) if plant else self.searcher
        start = time.monotonic()
        links: dict[str, dict] = {}
        for h in searcher.keyword_hits(turns[-1], 40):
            links.setdefault(h["url"], public(h))
        hits = list(links.values())[: self.LINKS]
        text = "\n".join(f"{n}. {h['title']}\n   {h['snippet']}\n   {h['url']}" for n, h in enumerate(hits, 1)) or "No results found."
        ms = int((time.monotonic() - start) * 1000)
        return Reply(text=text, passages=numbered(hits), retrieved=pages(hits), route="links", first_words_ms=ms, total_ms=ms)


SYSTEMS = {s.name: s for s in (Saathi, PlainRag, KeywordLinks)}


def contact_text(searcher: Searcher) -> str:
    hit = searcher.chunk(CONTACT_URL, CONTACT_TITLE) or searcher.chunk(CONTACT_URL)
    return hit["text"] if hit else ""
