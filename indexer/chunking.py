"""Turn stored documents (data/docs) into search chunks and table facts."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, Iterable

from crawler.extract import table_markdown
from crawler.urls import PAGE_TYPE_WEIGHT, doc_id

MIN_CHARS = 1200  # keep adding sections until a chunk is at least this long
MAX_CHARS = 2000  # text chunks, title and heading trail included
TABLE_MAX_CHARS = 1400  # tables are dense in digits, so they use more tokens per character

BOILERPLATE_SHARE = 0.30
# A share means nothing in a tiny group: the single fees page would be "100% repeated".
BOILERPLATE_MIN_DOCS = 5
BOILERPLATE_MIN_HITS = 3

CONTACT_URL = "https://www.au.bank.in/support/contact-us"
CONTACT_TITLE = "AU contact channels"
_CONTACT_SECTION = re.compile(r"couldn.t find what you.re looking for", re.IGNORECASE)
_HIDDEN_EMAIL = re.compile(r"\[email\s*protected\]", re.IGNORECASE)
_LIVE_VALUE = re.compile(r"^wait time", re.IGNORECASE)  # true only at the moment of the crawl

Doc = dict[str, Any]


def find_boilerplate(docs: Iterable[Doc]) -> dict[str, set[str]]:
    """Per page type, the block texts repeated on more than 30% of its documents."""
    seen: dict[str, Counter] = defaultdict(Counter)
    totals: Counter = Counter()
    for d in docs:
        totals[d["page_type"]] += 1
        seen[d["page_type"]].update({b["text"] for b in d["blocks"] if b["kind"] != "table"})
    return {
        kind: {t for t, n in seen[kind].items() if n >= BOILERPLATE_MIN_HITS and n > total * BOILERPLATE_SHARE}
        for kind, total in totals.items() if total >= BOILERPLATE_MIN_DOCS
    }


def contact_doc(docs: Iterable[Doc], boilerplate: dict[str, set[str]]) -> Doc | None:
    """One copy of the contact block repeated on every FAQ page, for escalation."""
    for d in docs:
        repeated = boilerplate.get(d["page_type"], set())
        blocks = [b for b in d["blocks"]
                  if b["text"] in repeated and any(_CONTACT_SECTION.search(s) for s in b["section"])]
        if d["page_type"] != "faq" or d.get("legacy") or not blocks:
            continue
        lines = [b["text"] for b in blocks[1:] if not _LIVE_VALUE.match(b["text"])]
        # The page hides its email addresses from crawlers. Drop that list and its labels
        # instead of showing "[email protected]" to a customer.
        hidden = next((i for i, t in enumerate(lines) if _HIDDEN_EMAIL.search(t)), None)
        if hidden is not None:
            lines = lines[: max(0, hidden - 1)] + [f"Email addresses are listed at {CONTACT_URL}"]
        return {
            "doc_id": doc_id(CONTACT_URL + "#contact-channels"), "url": CONTACT_URL, "title": CONTACT_TITLE,
            "page_type": "support", "lang": d["lang"], "verified_at": d["verified_at"], "source": d["source"],
            "legacy": False, "freshness_flags": [],
            "blocks": [{"kind": "text", "text": "\n".join(lines), "section": ["Contact AU Small Finance Bank"]}],
        }
    return None


def _split_text(text: str, limit: int) -> list[str]:
    """Split an over-long block at the largest natural boundary that fits."""
    if len(text) <= limit:
        return [text]
    for sep in ("\n\n", "\n", ". ", " "):
        parts = text.split(sep)
        if len(parts) == 1:
            continue
        out, cur = [], ""
        for part in parts:
            joined = cur + sep + part if cur else part
            if cur and len(joined) > limit:
                out.append(cur)
                cur = part
            else:
                cur = joined
        out.append(cur)
        return [piece for o in out for piece in _split_text(o, limit)]
    return [text[i:i + limit] for i in range(0, len(text), limit)]


def _common_trail(trails: list[list[str]]) -> list[str]:
    common = trails[0]
    for t in trails[1:]:
        n = 0
        while n < min(len(common), len(t)) and common[n] == t[n]:
            n += 1
        common = common[:n]
    return common or trails[0]


def _prefix(title: str, trail: list[str]) -> str:
    return "\n".join(x for x in (title, " > ".join(trail)) if x) + "\n\n"


def _table_texts(block: Doc, prefix: str) -> list[str]:
    """Whole rows only. Every part repeats the header and the labels."""
    header, rows, context = block.get("headers"), block.get("rows") or [], block.get("context") or []

    def render(part: list[list[str]]) -> str:
        return prefix + table_markdown(header, part, context)

    if not rows or len(render(rows)) <= TABLE_MAX_CHARS:
        return [render(rows)]
    out: list[str] = []
    part: list[list[str]] = []
    for row in rows:
        if part and len(render(part + [row])) > TABLE_MAX_CHARS:
            out.append(render(part))
            part = []
        part.append(row)
    return out + [render(part)]


def chunk_doc(doc: Doc, repeated: set[str] = frozenset()) -> list[Doc]:
    found: list[tuple[str, list[str], str]] = []  # kind, section, text
    buffer: list[tuple[str, list[str], str]] = []  # block kind, trail, text

    def size() -> int:
        return sum(len(t) + 2 for _, _, t in buffer)

    def flush() -> None:
        # A heading with nothing under it belongs to whatever comes next, or to nothing.
        tail = []
        while buffer and buffer[-1][0] == "heading":
            tail.insert(0, buffer.pop())
        if buffer:
            trail = _common_trail([t for _, t, _ in buffer])
            found.append(("text", trail, _prefix(doc["title"], trail) + "\n\n".join(t for _, _, t in buffer)))
        buffer[:] = tail

    for block in doc["blocks"]:
        if block["kind"] == "table":
            prefix = _prefix(doc["title"], block["section"])
            found.extend(("table", block["section"], t) for t in _table_texts(block, prefix))
            continue
        if block["text"] in repeated:
            continue
        if block["kind"] == "heading" and size() >= MIN_CHARS:
            flush()
        budget = max(400, MAX_CHARS - len(_prefix(doc["title"], block["section"])))
        for piece in _split_text(block["text"], budget):
            if buffer and size() + len(piece) > budget:
                flush()
                if size() + len(piece) > budget:
                    buffer.clear()  # headings already shown in the chunk's trail
            buffer.append((block["kind"], block["section"], piece))
    flush()

    return [{
        "chunk_id": f"{doc['doc_id']}-{n:04d}", "doc_id": doc["doc_id"], "url": doc["url"], "title": doc["title"],
        "page_type": doc["page_type"], "weight": PAGE_TYPE_WEIGHT.get(doc["page_type"], PAGE_TYPE_WEIGHT["other"]),
        "section": " > ".join(section), "kind": kind, "text": text, "lang": doc["lang"],
        "verified_at": doc["verified_at"], "source": doc.get("source", ""), "legacy": bool(doc.get("legacy")),
        "freshness_flags": list(doc.get("freshness_flags") or []),
    } for n, (kind, section, text) in enumerate(found)]


def table_facts(doc: Doc) -> list[Doc]:
    """Every table row as a structured fact, for the Numbers Guard."""
    return [{
        "doc_id": doc["doc_id"], "url": doc["url"], "title": doc["title"], "page_type": doc["page_type"],
        "legacy": bool(doc.get("legacy")), "verified_at": doc["verified_at"], "section": block["section"],
        "context": block.get("context") or [], "headers": block.get("headers"), "row_index": i, "cells": row,
    } for block in doc["blocks"] if block["kind"] == "table" for i, row in enumerate(block.get("rows") or [])]


def build_chunks(docs: list[Doc]) -> tuple[list[Doc], list[Doc], dict[str, Any]]:
    boilerplate = find_boilerplate(docs)
    contact = contact_doc(docs, boilerplate)
    chunks: list[Doc] = []
    empty: list[str] = []
    for d in docs:
        mine = chunk_doc(d, boilerplate.get(d["page_type"], set()))
        if not mine:
            empty.append(d["url"])
        chunks.extend(mine)
    if contact:
        chunks.extend(chunk_doc(contact))
    facts = [f for d in docs for f in table_facts(d)]
    return chunks, facts, {
        "documents": len(docs), "documents_without_chunks": empty, "contact_channels": contact is not None,
        "boilerplate_blocks": {k: len(v) for k, v in boilerplate.items()},
    }
