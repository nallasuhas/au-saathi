"""Command line: python -m crawler <command>

  crawl     discover URLs from the sitemaps and fetch them politely
  import-audit  load the pages saved by the 8 Dec site audit (offline)
  import-saved  load pages a person saved from their browser (offline)
  status    print the last run summary
  extract   extract one saved HTML or PDF file (debugging)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

from .audit_import import import_audit
from .config import NOT_AUTHORISED, PROJECT_ROOT, CrawlConfig, crawl_authorised
from .crawl import Crawler, extract_local


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m crawler")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("crawl", help="crawl au.bank.in")
    c.add_argument("--limit", type=int, help="fetch at most N pages (and N PDFs), for a trial run")
    c.add_argument("--section", action="append", help="only paths starting with this, e.g. /service-fee (repeatable)")
    c.add_argument("--rate", type=float, help="requests per second (default from .env, 1)")
    c.add_argument("--concurrency", type=int)
    c.add_argument("--no-pdfs", action="store_true", help="skip linked PDFs")
    c.add_argument("--skip-fresh-hours", type=float, help="skip URLs fetched successfully within N hours (resume)")
    c.add_argument("--data-dir", type=Path)

    s = sub.add_parser("status", help="show the last run summary")
    s.add_argument("--data-dir", type=Path)

    i = sub.add_parser("import-audit", help="load the saved site-audit pages, no network")
    i.add_argument("--audit-dir", type=Path, default=PROJECT_ROOT.parent / "site-audit")
    i.add_argument("--data-dir", type=Path)

    m = sub.add_parser("import-saved", help="load pages a person saved from their browser, no network")
    m.add_argument("folder", type=Path)
    m.add_argument("--data-dir", type=Path)

    e = sub.add_parser("extract", help="extract a saved file")
    e.add_argument("file", type=Path)
    e.add_argument("--url", required=True)

    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    cfg = CrawlConfig()
    if getattr(args, "data_dir", None):
        cfg.data_dir = args.data_dir

    if args.cmd == "crawl":
        if not crawl_authorised():
            print(NOT_AUTHORISED, file=sys.stderr)
            return 3
        if args.rate:
            cfg.rate_per_sec = args.rate
        if args.concurrency:
            cfg.concurrency = args.concurrency
        if args.no_pdfs:
            cfg.follow_pdf_links = False
        summary = asyncio.run(Crawler(cfg).run(args.limit, args.section, args.skip_fresh_hours))
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0 if summary["status"] in ("ok", "partial") else 2
    if args.cmd == "import-saved":
        from .manual_import import import_saved
        print(json.dumps(import_saved(cfg, args.folder), indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "import-audit":
        print(json.dumps(import_audit(cfg, args.audit_dir), indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "status":
        latest = cfg.data_dir / "latest_run.txt"
        runs = sorted((cfg.data_dir / "runs").glob("*/summary.json"))
        if not runs:
            print("No crawl runs yet.")
            return 1
        print(f"Last successful run: {latest.read_text().strip() if latest.exists() else 'none'}")
        print(runs[-1].read_text(encoding="utf-8"))
        return 0
    if args.cmd == "extract":
        out = extract_local(args.file, args.url)
        sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps({k: v for k, v in out.items() if k != "markdown"}, ensure_ascii=False, indent=2))
        print(out["markdown"])
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
