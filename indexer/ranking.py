"""How candidates from vector and keyword search become one ranked list."""
from __future__ import annotations

import re
from dataclasses import dataclass

RRF_K = 60
CANDIDATES = 30  # taken from each of the two searches
RERANK_MODEL = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"

# Questions about money are answered by exact words and figures, so keywords count for more.
_MONEY = re.compile(
    r"\d|\b(?:fees?|charges?|rates?|interest|penalty|minimum|cost|byaj|kitn[aei])\b|शुल्क|फीस|ब्याज|चार्ज|कितन", re.IGNORECASE)


@dataclass(frozen=True)
class Ranking:
    fusion: str = "rrf"  # rrf | weighted | vector (no keyword search)
    rerank: str = "none"  # none | only (reranker order) | blend (reranker and fusion ranks together)
    rerank_pool: int = 15  # candidates the reranker reads; 30 scored the same and took twice the work
    rerank_max_tokens: int = 160
    rewrite: bool = False
    rerank_on: str = "question"  # question (customer's words) | rewrite


def keyword_weight(query: str) -> float:
    if _MONEY.search(query):
        return 2.0
    return 1.5 if len(query.split()) <= 4 else 1.0


def fuse(vector_hits: list[dict], keyword_hits: list[dict], limit: int, query: str | None = None) -> list[dict]:
    """Reciprocal rank fusion times the page-type weight.

    With a query, keyword ranks are weighted by question type, and documents found by
    both searches get a bonus even when the two searches matched different parts of them.
    """
    scores: dict[str, float] = {}
    rows: dict[str, dict] = {}
    for hits, weight in ((vector_hits, 1.0), (keyword_hits, keyword_weight(query) if query else 1.0)):
        for rank, hit in enumerate(hits, 1):
            rows[hit["chunk_id"]] = hit
            scores[hit["chunk_id"]] = scores.get(hit["chunk_id"], 0.0) + weight / (RRF_K + rank)
    both = {h["doc_id"] for h in vector_hits} & {h["doc_id"] for h in keyword_hits} if query else set()

    def final(row: dict) -> float:
        return scores[row["chunk_id"]] * row["weight"] * (1.15 if row.get("doc_id") in both else 1.0)

    ranked = sorted(rows.values(), key=lambda r: (-final(r), r["chunk_id"]))
    return [{**r, "score": final(r)} for r in ranked[:limit]]


# Best on the dev split of eval/datasets/retrieval_v0.jsonl, 15 Dec 2026, for each kind of embedding.
DEFAULT = Ranking("vector")  # hosted
DEFAULT_LOCAL = Ranking(rerank="only", rewrite=True, rerank_on="rewrite")  # local e5


class Reranker:
    def __init__(self, name: str = RERANK_MODEL):
        from sentence_transformers import CrossEncoder

        # Full precision on purpose: laptop CPUs emulate bfloat16, which made this 20 times slower.
        self.model = CrossEncoder(name, device="cpu")

    def order(self, query: str, hits: list[dict], blend: bool, max_tokens: int = 160) -> list[dict]:
        if not hits:
            return hits
        self.model.max_length = max_tokens
        scores = self.model.predict([(query, h["text"]) for h in hits], batch_size=4, show_progress_bar=False)
        position = sorted(range(len(hits)), key=lambda i: -scores[i])
        if blend:
            place = {i: n for n, i in enumerate(position, 1)}
            value = {i: 1 / (RRF_K + i + 1) + 1 / (RRF_K + place[i]) for i in place}
            position = sorted(place, key=lambda i: -value[i])
            return [{**hits[i], "score": value[i]} for i in position]
        return [{**hits[i], "score": float(scores[i])} for i in position]
