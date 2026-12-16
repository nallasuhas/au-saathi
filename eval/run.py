"""Answer-quality benchmark.

  python -m eval.run --split dev                 our system and both baselines
  python -m eval.run --split hidden              our system only: a final check, never tune on it
  python -m eval.run --split dev --limit 20      a quick look, taken evenly from every category
  python -m eval.run --resume eval/results/...   score again, asking only what is missing

Writes answers-<system>.jsonl, results.json and scorecard.html to eval/results/answers_v1_<split>_<time>/.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from api.llm import LLM
from crawler.config import PROJECT_ROOT
from indexer.index import Searcher

from . import judge as judging
from .metrics import correct, grouped
from .scorecard import write_html
from .systems import SYSTEMS, Reply, contact_text

DATASET = Path(__file__).parent / "datasets" / "answers_v1.jsonl"
RESULTS = Path(__file__).parent / "results"
CACHE = PROJECT_ROOT / "data" / "cache" / "judge.jsonl"


def read_lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def take(items: list[dict], limit: int | None) -> list[dict]:
    """The first few of every category in turn, so a small run still covers everything."""
    if not limit or limit >= len(items):
        return items
    groups: dict[str, list[dict]] = defaultdict(list)
    for i in items:
        groups[i["category"]].append(i)
    order = [(place, n, item) for n, group in enumerate(groups.values()) for place, item in enumerate(group)]
    chosen = {item["id"] for _, _, item in sorted(order, key=lambda o: o[:2])[:limit]}
    return [i for i in items if i["id"] in chosen]


def collect(system, items: list[dict], path: Path) -> dict[str, dict]:
    """Ask one question at a time, so the times are those of a single visitor."""
    replies = {r["id"]: r["reply"] for r in read_lines(path) if not r["reply"]["error"]}
    todo = [i for i in items if i["id"] not in replies]
    for n, item in enumerate(todo, 1):
        try:
            reply = system.reply(item["turns"], item.get("plant"))
        except Exception as exc:
            logging.warning("%s failed on %s: %s", system.name, item["id"], type(exc).__name__)
            reply = Reply(error=type(exc).__name__)
        replies[item["id"]] = reply.to_dict()
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"id": item["id"], "reply": reply.to_dict()}, ensure_ascii=False) + "\n")
        if n % 10 == 0 or n == len(todo):
            print(f"  {system.name}: {n} of {len(todo)} answered", flush=True)
    return replies


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m eval.run")
    ap.add_argument("--split", choices=("dev", "hidden", "all"), default="dev")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--systems", nargs="+", choices=list(SYSTEMS), help="default: all three on dev, ours alone otherwise")
    ap.add_argument("--resume", type=Path, help="an earlier results folder")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING, format="%(message)s")

    if args.resume:
        saved = json.loads((args.resume / "run.json").read_text(encoding="utf-8"))
        args.split, args.limit, args.systems, folder = saved["split"], saved["limit"], args.systems or saved["systems"], args.resume
    else:
        args.systems = args.systems or (list(SYSTEMS) if args.split == "dev" else ["saathi"])
        folder = RESULTS / f"answers_v1_{args.split}_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
        folder.mkdir(parents=True)
        (folder / "run.json").write_text(json.dumps({"split": args.split, "limit": args.limit, "systems": args.systems}), encoding="utf-8")

    items = take([i for i in read_lines(DATASET) if args.split in ("all", i["split"])], args.limit)
    searcher, llm = Searcher(), LLM()
    judge = judging.Judge(CACHE, contact_text(searcher))
    print(f"{len(items)} questions, {args.split} split, judge {judging.MODEL}", flush=True)
    results: dict = {
        "dataset": "answers_v1", "split": args.split, "limit": args.limit, "questions": len(items),
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "judge": judging.MODEL,
        "models": {"small": llm.model(), "large": llm.model(large=True), "embeddings": searcher.meta["embed_model"]},
        "index": {k: searcher.meta[k] for k in ("version", "documents", "chunks")}, "systems": {}}
    for name in args.systems:
        system = SYSTEMS[name](searcher, llm)
        replies = collect(system, items, folder / f"answers-{name}.jsonl")
        with ThreadPoolExecutor(8) as pool:
            answers = pool.map(lambda i: judge.answer(i, replies[i["id"]]) if replies[i["id"]]["text"] else None, items)
            claims = pool.map(lambda i: judge.claims(i, replies[i["id"]]) if replies[i["id"]]["text"] else None, items)
            rows = [{"item": i, "reply": replies[i["id"]], "answer": a, "claims": c} for i, a, c in zip(items, answers, claims)]
        results["systems"][name] = {"title": system.title, **grouped(rows)}
        with open(folder / f"judged-{name}.jsonl", "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps({
                    "id": r["item"]["id"], "category": r["item"]["category"], "lang": r["item"]["lang"], "turns": r["item"]["turns"],
                    "correct": correct(r), "route": r["reply"]["route"], "text": r["reply"]["text"], "answer": r["answer"],
                    "claims": r["claims"]}, ensure_ascii=False) + "\n")
        o = results["systems"][name]["overall"]
        print(f"{system.title:22} right {o['correct']:.0%}  first words p50 {o['first_p50_ms']} ms", flush=True)
    results["judge_cost_usd"] = round(judge.cost, 4)
    (folder / "results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    write_html(results, folder / "scorecard.html")
    print(f"Judge cost this time: ${judge.cost:.3f}\n{folder / 'scorecard.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
