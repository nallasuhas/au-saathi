"""Load pages that a person saved from their own browser (Ctrl+S), without contacting the site.

Used while Cloudflare blocks the crawler. Every page goes through the same extraction and storage as a live crawl.
An HTML page names its own address in its canonical link. A saved PDF does not, so `manual_pdfs.json` says where
each one comes from; a PDF not listed there is skipped, so nothing is cited to an address we cannot show.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import CrawlConfig
from .crawl import mark_duplicates, store_page
from .extract import extract
from .pdf import extract_pdf
from .store import Store, now_iso
from .urls import doc_id, is_legacy, normalize, page_type

PDF_MAP = Path(__file__).with_name("manual_pdfs.json")
_SAVED_FROM = re.compile(rb"saved from url=\(\d+\)(\S+)")


def _address(content: bytes) -> str | None:
    """The page's own address: its canonical link, else the browser's "saved from" note."""
    canonical = extract(content.decode("utf-8", "ignore"), "").canonical
    if canonical:
        return normalize(canonical)
    m = _SAVED_FROM.search(content[:2000])
    return normalize(m[1].decode("ascii", "ignore").split("?")[0]) if m else None


def import_saved(cfg: CrawlConfig, folder: Path, pdf_map: Path = PDF_MAP) -> dict[str, Any]:
    store = Store(cfg.data_dir)
    run_id, run_dir = store.new_run()
    today = datetime.now(timezone.utc)
    pdfs: dict[str, dict[str, str]] = json.loads(pdf_map.read_text(encoding="utf-8")) if pdf_map.exists() else {}
    counts: Counter = Counter()
    by_type: Counter = Counter()
    seen: set[str] = set()

    with open(run_dir / "manifest.jsonl", "w", encoding="utf-8") as manifest:
        for f in sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in (".html", ".htm", ".pdf")):
            if any(part.endswith("_files") for part in f.relative_to(folder).parts):
                continue  # the images and scripts a browser saves next to each page
            saved_at = datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")
            source = f"manual-save-{saved_at[:10]}"
            row: dict[str, Any] = {"file": f.relative_to(folder).as_posix(), "source": source, "saved_at": saved_at}
            content = f.read_bytes()
            if f.suffix.lower() == ".pdf":
                entry = pdfs.get(f.stem)
                if not entry or not entry.get("url"):
                    row["outcome"], row["reason"] = "skipped", (entry or {}).get("skip", "address unknown")
                else:
                    url = entry["url"]
                    pdf = extract_pdf(content, url, title_hint=entry.get("title", ""))
                    did = doc_id(url)
                    doc = {"doc_id": did, "kind": "pdf", "url": url, "final_url": url, "title": entry.get("title") or pdf.title,
                           "page_type": entry.get("page_type") or page_type(url), "lang": pdf.lang, "pages": pdf.pages,
                           "blocks": [b.__dict__ for b in pdf.blocks], "content_hash": pdf.content_hash,
                           "effective_date": pdf.effective_date, "needs_ocr": pdf.needs_ocr, "quality": pdf.quality,
                           "legacy": is_legacy(url), "found_on": entry.get("found_on"), "verified_at": saved_at[:10],
                           "source": source, "notes": pdf.notes}
                    store.save_raw(did, content, pdf=True)
                    store.save_doc(did, doc)
                    st = store.state.setdefault(url, {"doc_id": did, "first_seen": saved_at})
                    row.update(url=url, outcome="pdf_needs_ocr" if pdf.needs_ocr else "pdf")
                    st.update({"kind": "pdf", "status": "ok", "title": doc["title"], "content_hash": pdf.content_hash,
                               "page_type": doc["page_type"], "source": source, "verified_at": saved_at[:10],
                               "last_success": saved_at, "effective_date": pdf.effective_date, "needs_ocr": pdf.needs_ocr})
                    by_type[doc["page_type"]] += 1
            else:
                url = _address(content)
                if not url:
                    row["outcome"], row["reason"] = "skipped", "no address in the file"
                elif url in seen:
                    row.update(url=url, outcome="repeat_file")
                else:
                    st = store.state.setdefault(url, {"doc_id": doc_id(url), "first_seen": saved_at})
                    first = not st.get("content_hash")
                    _, changed, fields = store_page(store, url, content, url, [], verified_at=saved_at[:10],
                                                    last_success=saved_at, lastmod=st.get("sitemap_lastmod"),
                                                    source=source, today=today)
                    st.update(fields)
                    st.update({"page_type": page_type(url), "last_attempt": saved_at})
                    st.pop("last_error", None)
                    row.update(url=url, outcome="new" if first else ("changed" if changed else "unchanged"))
                    by_type[page_type(url)] += 1
                    seen.add(url)
            counts[row["outcome"]] += 1
            manifest.write(json.dumps(row, ensure_ascii=False) + "\n")

    summary = {"run_id": run_id, "kind": "manual_import", "status": "imported", "folder": folder.name,
               "started_at": today.isoformat(timespec="seconds"), "counts": dict(counts),
               "documents_by_page_type": dict(by_type.most_common()), "duplicates": mark_duplicates(store.state),
               "finished_at": now_iso()}
    store.finish_run(run_id, run_dir, summary)  # also saves the state
    return summary
