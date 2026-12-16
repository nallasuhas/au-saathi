"""Extract fee schedules and policy PDFs, keeping tables as rows with headers."""
from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass, field

from .extract import Block, clean, table_markdown

_EFFECTIVE = re.compile(
    r"(?:w\.?\s*e\.?\s*f\.?|with effect from|effective(?: from| date)?)\s*[:\-]?\s*"
    r"(\d{1,2}(?:st|nd|rd|th)?[\s\-./]*(?:[A-Za-z]{3,9}|\d{1,2})[\s\-./,]*\d{2,4})",
    re.IGNORECASE,
)
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")


@dataclass
class PdfDoc:
    url: str
    title: str
    pages: int
    blocks: list[Block]
    content_hash: str
    effective_date: str | None
    lang: str
    needs_ocr: bool
    quality: float  # share of readable characters, 0 to 1
    notes: list[str] = field(default_factory=list)

    def markdown(self) -> str:
        return "\n\n".join(b.text for b in self.blocks)


def _quality(text: str) -> float:
    if not text:
        return 0.0
    readable = sum(1 for ch in text if ch.isprintable() and (ch.isalnum() or ch.isspace() or ch in ".,:;%/-()₹&'\"+*#@![]"))
    return readable / len(text)


def extract_pdf(data: bytes, url: str, title_hint: str = "") -> PdfDoc:
    import pdfplumber  # imported lazily: only the crawler needs it

    blocks: list[Block] = []
    all_text: list[str] = []
    full_text: list[str] = []
    notes: list[str] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        n_pages = len(pdf.pages)
        for page_no, page in enumerate(pdf.pages, 1):
            section = [f"Page {page_no}"]
            tables = page.find_tables()
            table_boxes = [t.bbox for t in tables]
            # Text outside tables, so table cells are not repeated as prose.
            def _outside(obj, boxes=table_boxes):
                if "x0" not in obj or "top" not in obj:
                    return True
                cx = (obj["x0"] + obj["x1"]) / 2
                cy = (obj["top"] + obj["bottom"]) / 2
                return not any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in boxes)

            outside = page.filter(_outside) if table_boxes else page
            text = clean(outside.extract_text() or "")
            full_text.append(page.extract_text() or "")
            if text:
                all_text.append(text)
                blocks.append(Block("text", text, section))
            for t in tables:
                rows = [[clean(c or "").replace("|", "/").replace("\n", " ") for c in row] for row in t.extract()]
                rows = [r for r in rows if any(r)]
                if not rows:
                    continue
                header, body = rows[0], rows[1:]
                # Carry a blank first cell down from the row above (merged cells).
                for i, r in enumerate(body):
                    if i and not r[0] and body[i - 1][0]:
                        r[0] = body[i - 1][0]
                ctx = [title_hint] if title_hint else []
                md = table_markdown(header, body, ctx)
                all_text.append(md)
                blocks.append(Block("table", md, section, context=ctx, headers=header, rows=body))
    joined = "\n".join(all_text)
    quality = _quality(joined)
    lang = "hi" if len(_DEVANAGARI.findall(joined)) > 50 else "en"
    needs_ocr = len(joined) < 200 * max(1, n_pages) * 0.2 or quality < 0.85
    if needs_ocr:
        notes.append("Low text yield or garbled characters: send to OCR fallback")
    m = _EFFECTIVE.search("\n".join(full_text)) or _EFFECTIVE.search(joined)
    return PdfDoc(
        url=url,
        title=title_hint or url.rsplit("/", 1)[-1],
        pages=n_pages,
        blocks=blocks,
        content_hash=hashlib.sha256(joined.encode("utf-8")).hexdigest(),
        effective_date=m.group(1).strip() if m else None,
        lang=lang,
        needs_ocr=needs_ocr,
        quality=round(quality, 3),
        notes=notes,
    )
