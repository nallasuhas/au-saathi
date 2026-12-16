"""Command line: python -m indexer build | search "<query>" """
from __future__ import annotations

import argparse
import json
import sys

from crawler.config import CrawlConfig

from .embed import make_embedder
from .index import Searcher, build, index_root


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m indexer")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="index data/docs as a new version and make it current")
    b.add_argument("--model", help="embedding model (default: EMBED_MODEL)")
    s = sub.add_parser("search", help="search the current version")
    s.add_argument("query", nargs="+", help="one or more queries, each in quotes")
    s.add_argument("--limit", type=int, default=8)
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    if args.cmd == "build":
        meta = build(CrawlConfig().data_dir / "docs", index_root(), make_embedder(args.model))
        print(json.dumps(meta, indent=2, ensure_ascii=False))
        return 0
    searcher = Searcher()
    for query in args.query:
        print(f"\n# {query}")
        for n, hit in enumerate(searcher.search(query, args.limit), 1):
            print(f"{n}. [{hit['score']:.4f} {hit['page_type']}/{hit['kind']}] {hit['title']}\n   {hit['url']}\n"
                  f"   {hit['section']}\n   {hit['snippet']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
