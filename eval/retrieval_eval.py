"""Score search against eval/datasets/retrieval_v0.jsonl.

  python -m eval.retrieval_eval                          default ranking, dev split
  python -m eval.retrieval_eval --compare                every ranking option, dev split
  python -m eval.retrieval_eval --split hidden           final check only: do not tune on it

A result counts as correct when it comes from a gold page. If the question names gold
table labels, it must be that table: the right fee page with the wrong account is a miss.
For multi_page questions recall is the share of gold pages (or tables) found.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

DATASET = Path(__file__).parent / "datasets" / "retrieval_v0.jsonl"
DEPTH = 10  # MRR looks at the first 10 results

Score = dict[str, float]


def matches(hit: dict, url: str | None, context: str | None, gold_urls: list[str]) -> bool:
    if context is not None:
        return hit["url"] in gold_urls and hit["kind"] == "table" and context in hit["text"]
    return hit["url"] == url


def score(row: dict, hits: list[dict]) -> Score:
    if row["gold_context"]:
        targets = [(None, c) for c in row["gold_context"]]
    else:
        targets = [(u, None) for u in row["gold_urls"]]
    ranks = []
    for url, context in targets:
        rank = next((n for n, h in enumerate(hits[:DEPTH], 1) if matches(h, url, context, row["gold_urls"])), None)
        ranks.append(rank)
    found = [r for r in ranks if r]
    best = min(found, default=None)

    def recall(k: int) -> float:
        if row["category"] == "multi_page":
            return sum(r <= k for r in found) / len(targets)
        return float(best is not None and best <= k)

    return {"recall@1": recall(1), "recall@5": recall(5), "mrr": 1 / best if best else 0.0}


def mean(scores: list[Score]) -> Score:
    return {k: sum(s[k] for s in scores) / len(scores) for k in scores[0]}


def evaluate(searcher, rows: list[dict], ranking) -> dict:
    searcher.search("warm up", DEPTH, ranking)  # model loading is not query time
    scores, times = [], []
    for row in rows:
        start = time.perf_counter()
        hits = searcher.search(row["question"], DEPTH, ranking)
        times.append((time.perf_counter() - start) * 1000)
        scores.append(score(row, hits))
    groups: dict[str, list[Score]] = defaultdict(list)
    for row, s in zip(rows, scores):
        groups[f"lang:{row['lang']}"].append(s)
        groups[f"category:{row['category']}"].append(s)
    return {
        "overall": mean(scores), "groups": {k: {**mean(v), "n": len(v)} for k, v in sorted(groups.items())},
        "median_ms": statistics.median(times), "max_ms": max(times),
        "misses": [r["id"] for r, s in zip(rows, scores) if s["recall@5"] == 0],
    }


def main(argv: list[str] | None = None) -> int:
    from indexer.index import Searcher
    from indexer.ranking import Ranking

    ap = argparse.ArgumentParser(prog="python -m eval.retrieval_eval")
    ap.add_argument("--split", choices=("dev", "hidden"), default="dev")
    ap.add_argument("--compare", action="store_true", help="run every ranking option (dev split only)")
    ap.add_argument("--rewrite", action="store_true", help="include the model-based question rewrite (uses the API)")
    ap.add_argument("--only", nargs="+", help="with --compare: option letters, such as a d c+d")
    ap.add_argument("--brief", action="store_true", help="overall line only")
    args = ap.parse_args(argv)
    if args.compare and args.split == "hidden":
        ap.error("--compare would tune on the hidden split")
    sys.stdout.reconfigure(encoding="utf-8")

    rows = [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines()]
    rows = [r for r in rows if r["split"] == args.split]
    searcher = Searcher()
    options = {"default": searcher.ranking}
    if args.compare:
        options = {
            "a) plain RRF": Ranking(),
            "b) weighted": Ranking("weighted"),
            "c) reranker only": Ranking(rerank="only"),
            "c) reranker blended": Ranking(rerank="blend"),
            "c) reranker only, 30 candidates": Ranking(rerank="only", rerank_pool=30),
        }
        if args.rewrite:
            options |= {
                "d) rewrite": Ranking(rewrite=True),
                "b+d) weighted, rewrite": Ranking("weighted", rewrite=True),
                "c+d) blended, rewrite": Ranking(rerank="blend", rewrite=True),
                "c+d) blended on rewrite": Ranking(rerank="blend", rewrite=True, rerank_on="rewrite"),
                "c+d) only, on rewrite": Ranking(rerank="only", rewrite=True, rerank_on="rewrite"),
                "b+c+d) blended on rewrite": Ranking("weighted", "blend", rewrite=True, rerank_on="rewrite"),
            }
        if args.only:
            options = {k: v for k, v in options.items() if any(k.startswith(o + ")") for o in args.only)}
    print(f"{len(rows)} questions, {args.split} split, index {searcher.meta['version']}")
    for name, ranking in options.items():
        res = evaluate(searcher, rows, ranking)
        o = res["overall"]
        print(f"\n{name:34} R@1 {o['recall@1']:.2f}  R@5 {o['recall@5']:.2f}  MRR {o['mrr']:.3f}  "
              f"median {res['median_ms']:.0f} ms  max {res['max_ms']:.0f} ms", flush=True)
        if args.brief:
            continue
        for g, s in res["groups"].items():
            print(f"    {g:22} n={s['n']:2}  R@1 {s['recall@1']:.2f}  R@5 {s['recall@5']:.2f}  MRR {s['mrr']:.3f}")
        print("    nothing correct in top 5:", " ".join(res["misses"]) or "none", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
