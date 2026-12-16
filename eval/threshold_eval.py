"""Choose MIN_SIMILARITY in api/chat.py: python -m eval.threshold_eval

Compares the best similarity of dev questions that have an answer in the index with
questions that do not. The gap is where "I couldn't find this" should start.
"""
from __future__ import annotations

import json
import sys

from .retrieval_eval import DATASET

# Checked against the 247 documents of the 8 Dec snapshot: none of these is answered there.
UNANSWERABLE = [
    "gold loan interest rate today", "home loan ka processing fee kitna hai", "AU bank share price kya hai",
    "which branch is open in Guwahati on Saturday", "education loan for studying in Canada", "PPF account kaise khole",
    "कृषि ट्रैक्टर लोन की ब्याज दर", "does AU give a demat account fee waiver for students", "sukanya samriddhi account opening",
    "who won the cricket match yesterday", "best biryani recipe", "how to renew my passport",
    "weather in Jaipur tomorrow", "python code to sort a list",
]


def main() -> int:
    from indexer.index import Searcher

    sys.stdout.reconfigure(encoding="utf-8")
    s = Searcher()
    rows = [r for r in map(json.loads, DATASET.read_text(encoding="utf-8").splitlines()) if r["split"] == "dev"]
    groups = {"answerable": [r["question"] for r in rows], "unanswerable": UNANSWERABLE}
    scores = {}
    for name, questions in groups.items():
        vectors = s.embedder.queries(questions)
        scores[name] = sorted((s.vector_hits(v, 1)[0]["score"], q) for v, q in zip(vectors, questions))
        print(f"\n{name}: lowest {scores[name][0][0]:.3f}, highest {scores[name][-1][0]:.3f}")
        for value, q in (scores[name][:8] if name == "answerable" else scores[name]):
            print(f"  {value:.3f}  {q}")
    for t in (0.40, 0.45, 0.50, 0.55, 0.60, 0.65):
        lost = sum(v < t for v, _ in scores["answerable"])
        caught = sum(v < t for v, _ in scores["unanswerable"])
        print(f"threshold {t:.2f}: {lost} of {len(rows)} answerable lost, {caught} of {len(UNANSWERABLE)} unanswerable caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
