"""Crawl orchestration: sitemap discovery, polite fetch, extraction, change and freshness tracking."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from .config import CrawlConfig
from .extract import Page, extract
from .fetch import BlockedError, Fetcher, FetchResult
from .pdf import extract_pdf
from .sitemap import parse_robots, parse_sitemap
from .store import Store, now_iso
from .urls import doc_id, is_legacy, is_pdf, normalize, page_type

log = logging.getLogger("crawler")
_PATH_YEAR = re.compile(r"/(?:20)?(2[0-9])(?:/|$)|/(20[12]\d)[/-]")


@dataclass
class Target:
    url: str
    lastmod: str | None = None
    source: str = "sitemap"


def freshness_flags(url: str, title: str, years_in_title: list[int], kind: str, today: datetime) -> list[str]:
    flags: list[str] = []
    if years_in_title and max(years_in_title) < today.year - 1:
        flags.append(f"mentions_old_year:{max(years_in_title)}")
    if kind == "campaign":
        m = _PATH_YEAR.search(url.lower())
        if m:
            year = int(m.group(2) or ("20" + m.group(1)))
            if year < today.year:
                flags.append(f"campaign_from:{year}")
    if kind == "blog" and re.search(r"covid|golden-globe|binge|movies", url.lower()):
        flags.append("off_topic")
    return flags


async def discover(fetcher: Fetcher, cfg: CrawlConfig) -> tuple[list[Target], Any, dict[str, Any]]:
    robots_url = cfg.base_url + "/robots.txt"
    res = await fetcher.get(robots_url)
    if res.status != 200:
        raise RuntimeError(f"robots.txt returned HTTP {res.status} {res.error or ''}")
    robots, sitemaps = parse_robots(res.content.decode("utf-8", "ignore"), robots_url)
    queue = list(dict.fromkeys(sitemaps or [cfg.base_url + "/sitemap.xml"]))
    seen_maps: set[str] = set()
    targets: dict[str, Target] = {}
    info: dict[str, Any] = {"sitemaps": {}, "excluded": Counter()}
    while queue:
        sm = queue.pop(0)
        if sm in seen_maps:
            continue
        seen_maps.add(sm)
        r = await fetcher.get(sm)
        if r.status != 200 or not r.content:
            info["sitemaps"][sm] = f"HTTP {r.status} {r.error or ''}".strip()
            continue
        children, pages = parse_sitemap(r.content)
        queue.extend(children)
        info["sitemaps"][sm] = len(pages)
        for raw_url, lastmod in pages:
            url = normalize(raw_url)
            if not url:
                info["excluded"]["off_site"] += 1
                continue
            path = url[len(cfg.base_url):] or "/"
            if any(path.startswith(p) for p in cfg.exclude_prefixes):
                info["excluded"]["excluded_prefix"] += 1
                continue
            if not robots.can_fetch(cfg.user_agent, raw_url):
                info["excluded"]["robots"] += 1
                continue
            targets.setdefault(url, Target(url, lastmod, sm.rsplit("/", 1)[-1]))
    info["excluded"] = dict(info["excluded"])
    return list(targets.values()), robots, info


def store_page(store: Store, url: str, content: bytes, final_url: str, redirects: list, verified_at: str,
               last_success: str, lastmod: str | None, source: str, today: datetime) -> tuple[Page, bool, dict[str, Any]]:
    """Extract one HTML page and save it. Shared by the live crawl and the audit import.

    Returns the page, whether its text changed, and the fields to merge into its state entry.
    """
    did, kind = doc_id(url), page_type(url)
    page = extract(content.decode("utf-8", "ignore"), url, final_url)
    changed = page.content_hash != store.state.get(url, {}).get("content_hash")
    flags = freshness_flags(url, page.title, page.years_in_title, kind, today)
    doc = page.to_dict()
    doc.update({
        "doc_id": did, "kind": "html", "page_type": kind, "sitemap_lastmod": lastmod, "source": source,
        "verified_at": verified_at, "redirects": redirects, "freshness_flags": flags,
        "legacy": is_legacy(url, page.title),
    })
    store.save_raw(did, content, pdf=False)
    store.save_doc(did, doc)
    fields = {
        "status": "ok", "title": page.title, "content_hash": page.content_hash, "source": source,
        "verified_at": verified_at, "last_success": last_success, "freshness_flags": flags,
        "canonical": page.canonical, "text_chars": doc["text_chars"], "legacy": doc["legacy"],
    }
    if changed:
        fields["last_changed"] = last_success
    return page, changed, fields


class Crawler:
    def __init__(self, cfg: CrawlConfig, progress: Callable[[str], None] | None = None, transport=None):
        self.cfg = cfg
        self.transport = transport
        self.store = Store(cfg.data_dir)
        self.progress = progress or (lambda msg: log.info(msg))
        self.today = datetime.now(timezone.utc)

    def _record(self, manifest, row: dict[str, Any]) -> None:
        manifest.write(json.dumps(row, ensure_ascii=False) + "\n")

    def _is_fresh(self, url: str, cutoff: str) -> bool:
        return (self.store.state.get(url, {}).get("last_success") or "") >= cutoff

    def _add_stored_pdf_links(self, url: str, pdf_found: dict[str, str]) -> None:
        """Pages we did not download again still link to PDFs: take the links from the stored document."""
        doc = self.store.load_doc(doc_id(url)) or {}
        for p in doc.get("pdf_links", []):
            pdf_found.setdefault(p, url)

    async def _handle_page(self, fetcher: Fetcher, t: Target, manifest, counts: Counter, pdf_found: dict[str, str]) -> None:
        did = doc_id(t.url)
        prev = self.store.state.get(t.url, {})
        # Only ask "has it changed?" when we still hold the extracted document.
        have = self.store.has_doc(did)
        res: FetchResult = await fetcher.get(
            t.url, prev.get("etag") if have else None, prev.get("last_modified") if have else None)
        row: dict[str, Any] = {
            "url": t.url, "doc_id": did, "status": res.status, "final_url": res.final_url,
            "redirects": res.redirects, "elapsed_ms": res.elapsed_ms, "fetched_at": now_iso(),
            "sitemap_lastmod": t.lastmod, "page_type": page_type(t.url),
        }
        st = dict(prev)
        st.update({"doc_id": did, "page_type": row["page_type"], "sitemap_lastmod": t.lastmod, "last_attempt": row["fetched_at"]})
        st.setdefault("first_seen", row["fetched_at"])

        if res.not_modified:
            row["outcome"] = "unchanged"
            st["last_success"] = st["verified_at"] = row["fetched_at"]
            self._add_stored_pdf_links(t.url, pdf_found)
        elif res.error or res.status >= 400 or res.status == 0:
            row["outcome"] = "removed" if res.status in (404, 410) else "failed"
            row["error"] = res.error or f"HTTP {res.status}"
            st["last_error"] = row["error"]
            st["status"] = row["outcome"]
        elif res.redirects and normalize(res.final_url) in (self.cfg.base_url, self.cfg.base_url + "/") and t.url != self.cfg.base_url:
            row["outcome"] = "soft_404"
            st["status"] = "soft_404"
            st["last_success"] = row["fetched_at"]
        else:
            page, changed, fields = store_page(
                self.store, t.url, res.content, res.final_url, res.redirects, verified_at=row["fetched_at"],
                last_success=row["fetched_at"], lastmod=t.lastmod, source="live", today=self.today)
            row["outcome"] = "new" if not prev.get("content_hash") else ("changed" if changed else "unchanged")
            for p in page.pdf_links:
                pdf_found.setdefault(p, t.url)
            st.update(fields)
            st.update({"etag": res.etag, "last_modified": res.last_modified})
            st.pop("last_error", None)
        counts[row["outcome"]] += 1
        self.store.state[t.url] = st
        self._record(manifest, row)

    async def _handle_pdf(self, fetcher: Fetcher, url: str, found_on: str, manifest, counts: Counter) -> None:
        did = doc_id(url)
        prev = self.store.state.get(url, {})
        res = await fetcher.get(url, prev.get("etag"), prev.get("last_modified"))
        row: dict[str, Any] = {"url": url, "doc_id": did, "status": res.status, "found_on": found_on,
                               "fetched_at": now_iso(), "page_type": page_type(url), "kind": "pdf"}
        st = dict(prev)
        st.update({"doc_id": did, "kind": "pdf", "page_type": row["page_type"], "found_on": found_on,
                   "legacy": is_legacy(url), "last_attempt": row["fetched_at"]})
        st.setdefault("first_seen", row["fetched_at"])
        if res.not_modified:
            row["outcome"] = "unchanged"
            st["last_success"] = row["fetched_at"]
        elif res.error or res.status >= 400 or not res.content:
            row["outcome"] = "removed" if res.status in (404, 410) else "failed"
            row["error"] = res.error or f"HTTP {res.status}"
            st["status"], st["last_error"] = row["outcome"], row["error"]
        elif not res.content.startswith(b"%PDF"):
            row["outcome"] = "failed"
            row["error"] = f"not a PDF ({res.content_type})"
            st["status"], st["last_error"] = "failed", row["error"]
        else:
            try:
                pdf = extract_pdf(res.content, url, title_hint=url.rsplit("/", 1)[-1].rsplit(".", 1)[0].replace("-", " "))
            except Exception as exc:  # malformed PDFs must not stop the crawl
                row["outcome"] = "failed"
                row["error"] = f"parse error: {exc}"
                st["status"], st["last_error"] = "failed", row["error"]
            else:
                changed = pdf.content_hash != prev.get("content_hash")
                row["outcome"] = "new" if not prev.get("content_hash") else ("changed" if changed else "unchanged")
                doc = {
                    "doc_id": did, "kind": "pdf", "url": url, "final_url": res.final_url, "title": pdf.title,
                    "page_type": row["page_type"], "lang": pdf.lang, "pages": pdf.pages,
                    "blocks": [b.__dict__ for b in pdf.blocks], "content_hash": pdf.content_hash,
                    "effective_date": pdf.effective_date, "needs_ocr": pdf.needs_ocr, "quality": pdf.quality,
                    "legacy": is_legacy(url), "found_on": found_on, "verified_at": row["fetched_at"],
                    "notes": pdf.notes,
                }
                self.store.save_raw(did, res.content, pdf=True)
                self.store.save_doc(did, doc)
                st.update({"status": "ok", "title": pdf.title, "content_hash": pdf.content_hash, "etag": res.etag,
                           "last_modified": res.last_modified, "last_success": row["fetched_at"],
                           "effective_date": pdf.effective_date, "needs_ocr": pdf.needs_ocr})
                if changed:
                    st["last_changed"] = row["fetched_at"]
                st.pop("last_error", None)
                if pdf.needs_ocr:
                    counts["pdf_needs_ocr"] += 1
        counts["pdf_" + row["outcome"]] += 1
        self.store.state[url] = st
        self._record(manifest, row)

    async def run(self, limit: int | None = None, sections: list[str] | None = None,
                  skip_fresh_hours: float | None = None) -> dict[str, Any]:
        run_id, run_dir = self.store.new_run()
        started = time.monotonic()
        summary: dict[str, Any] = {"run_id": run_id, "started_at": now_iso(), "status": "running",
                                   "config": {"rate_per_sec": self.cfg.rate_per_sec, "concurrency": self.cfg.concurrency,
                                              "user_agent": self.cfg.user_agent}}
        counts: Counter = Counter()
        pdf_found: dict[str, str] = {}
        fetcher = Fetcher(self.cfg, self.transport)
        try:
            targets, _robots, info = await discover(fetcher, self.cfg)
            summary["discovery"] = {"sitemap_urls": len(targets), **info}
            sitemap_set = {t.url for t in targets}
            if sections:
                targets = [t for t in targets if any(t.url[len(self.cfg.base_url):].startswith(s) for s in sections)]
            if skip_fresh_hours:
                cutoff = (datetime.now(timezone.utc) - timedelta(hours=skip_fresh_hours)).isoformat()
                fresh = [t for t in targets if self._is_fresh(t.url, cutoff)]
                targets = [t for t in targets if not self._is_fresh(t.url, cutoff)]
                for t in fresh:
                    self._add_stored_pdf_links(t.url, pdf_found)
                summary["skipped_fresh"] = len(fresh)
            if limit:
                targets = targets[:limit]
            summary["planned"] = len(targets)
            self.progress(f"Discovered {len(sitemap_set)} sitemap URLs; fetching {len(targets)} pages")

            with open(run_dir / "manifest.jsonl", "a", encoding="utf-8") as manifest:
                queue: asyncio.Queue[Target] = asyncio.Queue()
                for t in targets:
                    queue.put_nowait(t)
                done = 0

                async def worker() -> None:
                    nonlocal done
                    while True:
                        try:
                            t = queue.get_nowait()
                        except asyncio.QueueEmpty:
                            return
                        await self._handle_page(fetcher, t, manifest, counts, pdf_found)
                        done += 1
                        if done % 25 == 0:
                            manifest.flush()
                            self.store.checkpoint()
                            self.progress(f"{done}/{len(targets)} pages  {dict(counts)}")

                await asyncio.gather(*(worker() for _ in range(self.cfg.concurrency)))

                if self.cfg.follow_pdf_links and pdf_found:
                    pdf_urls = sorted(pdf_found)
                    if skip_fresh_hours:
                        pdf_urls = [u for u in pdf_urls if not self._is_fresh(u, cutoff)]
                    if limit:
                        pdf_urls = pdf_urls[:limit]
                    self.progress(f"Fetching {len(pdf_urls)} linked PDFs")
                    pq: asyncio.Queue[str] = asyncio.Queue()
                    for u in pdf_urls:
                        pq.put_nowait(u)

                    async def pdf_worker() -> None:
                        while True:
                            try:
                                u = pq.get_nowait()
                            except asyncio.QueueEmpty:
                                return
                            await self._handle_pdf(fetcher, u, pdf_found[u], manifest, counts)

                    await asyncio.gather(*(pdf_worker() for _ in range(self.cfg.concurrency)))

            if not sections and not limit:
                for url, st in self.store.state.items():
                    if st.get("kind") != "pdf" and url not in sitemap_set and st.get("status") != "gone_from_sitemap":
                        st["status"] = "gone_from_sitemap"
                        counts["gone_from_sitemap"] += 1

            summary["duplicates"] = mark_duplicates(self.store.state)
            summary["status"] = "ok" if counts.get("failed", 0) == 0 else "partial"
        except BlockedError as exc:
            summary["status"] = "blocked"
            summary["error"] = str(exc)
            self.progress(f"STOPPED: {exc}. The site is refusing the crawler; try later, lower the rate, or use the browser fetcher.")
        except Exception as exc:
            summary["status"] = "error"
            summary["error"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            await fetcher.close()
            summary["counts"] = dict(counts)
            summary["finished_at"] = now_iso()
            summary["duration_s"] = round(time.monotonic() - started, 1)
            self.store.finish_run(run_id, run_dir, summary)
        return summary


def mark_duplicates(state: dict[str, dict[str, Any]]) -> dict[str, Any]:
    groups: dict[str, list[str]] = defaultdict(list)
    for url, st in state.items():
        if st.get("status") == "ok" and st.get("content_hash"):
            groups[st["content_hash"]].append(url)
    dup_count = 0
    for urls in groups.values():
        if len(urls) < 2:
            for u in urls:
                state[u].pop("duplicate_of", None)
            continue
        canonical_hint = {state[u].get("canonical") for u in urls} & set(urls)
        keep = sorted(canonical_hint)[0] if canonical_hint else min(urls, key=lambda u: (len(u), u))
        for u in urls:
            if u == keep:
                state[u].pop("duplicate_of", None)
            else:
                state[u]["duplicate_of"] = keep
                dup_count += 1
    return {"duplicate_urls": dup_count, "groups": sum(1 for g in groups.values() if len(g) > 1)}


def extract_local(path: Path, url: str) -> dict[str, Any]:
    """Debug helper: extract a saved HTML or PDF file without fetching."""
    data = path.read_bytes()
    if is_pdf(url) or data.startswith(b"%PDF"):
        pdf = extract_pdf(data, url)
        return {"kind": "pdf", "title": pdf.title, "pages": pdf.pages, "effective_date": pdf.effective_date,
                "needs_ocr": pdf.needs_ocr, "markdown": pdf.markdown()}
    page = extract(data.decode("utf-8", "ignore"), url)
    return {"kind": "html", "title": page.title, "canonical": page.canonical, "pdf_links": page.pdf_links,
            "markdown": page.markdown()}
