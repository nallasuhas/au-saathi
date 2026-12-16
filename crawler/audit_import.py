"""Load the pages saved by the 8 Dec 2026 site audit, without contacting the site.

Every page goes through the same extraction and storage as a live crawl. The
rest of the sitemap inventory is recorded as "known_not_fetched", so coverage
figures stay honest. A page already fetched live is never overwritten.
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import CrawlConfig
from .crawl import mark_duplicates, store_page
from .extract import extract
from .store import Store, now_iso
from .urls import doc_id, is_legacy, normalize, page_type

SNAPSHOT_DATE = "2026-12-08"
SOURCE = f"audit-snapshot-{SNAPSHOT_DATE}"
_SUCCESS_AT = f"{SNAPSHOT_DATE}T00:00:00+00:00"


def _read_csv(path: Path) -> list[dict[str, str]]:
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _saved_files(audit: Path) -> Iterator[tuple[Path, str, str]]:
    """Yield (file, requested URL, final URL). File numbers are row numbers in the audit tables."""
    raw = audit / "raw"
    sample = json.loads((audit / "sample_results.json").read_text(encoding="utf-8"))
    for folder, rows in (("pages", sample), ("faq", _read_csv(audit / "au-faq.csv"))):
        for f in sorted((raw / folder).glob("*.html")):
            row = rows[int(f.stem)]
            yield f, row["url"], row["final_url"] or row["url"]
    # extra/ has no index file: these pages name themselves in their canonical link.
    for f in sorted((raw / "extra").glob("*.html")):
        canonical = extract(f.read_text(encoding="utf-8", errors="ignore"), "").canonical
        if not canonical:
            raise ValueError(f"{f} has no canonical link, so its URL is unknown")
        yield f, canonical, canonical


def import_audit(cfg: CrawlConfig, audit: Path) -> dict[str, Any]:
    store = Store(cfg.data_dir)
    run_id, run_dir = store.new_run()
    counts: Counter = Counter()
    by_type: Counter = Counter()
    tables = 0
    pdf_links: set[str] = set()
    today = datetime.now(timezone.utc)

    inventory: dict[str, str | None] = {}
    for row in _read_csv(audit / "urls.csv"):
        url = normalize(row["url"])
        if url:
            inventory.setdefault(url, row["lastmod"] or None)
    for url, lastmod in inventory.items():
        path = url[len(cfg.base_url):]
        excluded = any(path.startswith(p) for p in cfg.exclude_prefixes)
        entry = store.state.setdefault(url, {"status": "excluded" if excluded else "known_not_fetched"})
        entry.setdefault("doc_id", doc_id(url))
        entry["page_type"] = page_type(url)
        entry.setdefault("legacy", is_legacy(url))
        entry.setdefault("first_seen", _SUCCESS_AT)
        entry.setdefault("sitemap_lastmod", lastmod)

    imported: set[str] = set()
    with open(run_dir / "manifest.jsonl", "w", encoding="utf-8") as manifest:
        for f, raw_url, raw_final in _saved_files(audit):
            url = normalize(raw_url)
            final = normalize(raw_final)
            row: dict[str, Any] = {"url": url, "doc_id": doc_id(url), "file": f.relative_to(audit).as_posix(),
                                   "final_url": raw_final, "page_type": page_type(url), "source": SOURCE,
                                   "fetched_at": SNAPSHOT_DATE}
            st = store.state.setdefault(url, {"doc_id": doc_id(url), "page_type": page_type(url),
                                              "first_seen": _SUCCESS_AT})
            if url in imported:
                row["outcome"] = "repeat_file"  # the audit saved this page twice
            elif st.get("source") == "live":
                row["outcome"] = "kept_live"
            elif final is None:
                # Same result as a live crawl: the page only forwards to a login or video service.
                row["outcome"], row["error"] = "failed", "redirects off-site"
                st.update({"status": "failed", "last_error": row["error"], "redirect_target": raw_final,
                           "source": SOURCE, "last_attempt": _SUCCESS_AT})
            elif final == cfg.base_url + "/" and url != final:
                row["outcome"] = "soft_404"
                st.update({"status": "soft_404", "source": SOURCE, "last_attempt": _SUCCESS_AT,
                           "last_success": _SUCCESS_AT})
            else:
                first = not st.get("content_hash")
                # The audit kept the final URL but not the redirect status code.
                redirects = [(None, final)] if final != url else []
                page, changed, fields = store_page(
                    store, url, f.read_bytes(), final, redirects, verified_at=SNAPSHOT_DATE,
                    last_success=_SUCCESS_AT, lastmod=st.get("sitemap_lastmod"), source=SOURCE, today=today)
                row["outcome"] = "new" if first else ("changed" if changed else "unchanged")
                st.update(fields)
                st["last_attempt"] = _SUCCESS_AT
                st.pop("last_error", None)
                by_type[row["page_type"]] += 1
                tables += sum(b.kind == "table" for b in page.blocks)
                pdf_links.update(page.pdf_links)
            imported.add(url)
            counts[row["outcome"]] += 1
            manifest.write(json.dumps(row, ensure_ascii=False) + "\n")

    summary = {
        "run_id": run_id, "kind": "audit_import", "source": SOURCE, "started_at": today.isoformat(timespec="seconds"),
        "status": "imported", "files": sum(counts.values()), "counts": dict(counts),
        "documents_by_page_type": dict(by_type.most_common()), "tables": tables,
        "pdf_links_not_fetched": len(pdf_links), "duplicates": mark_duplicates(store.state),
        "inventory_urls": len(inventory),
        "inventory_status": dict(Counter(store.state[u]["status"] for u in inventory)),
        "finished_at": now_iso(),
    }
    # Status "imported" keeps latest_run.txt pointing at the last real crawl.
    store.finish_run(run_id, run_dir, summary)
    return summary
