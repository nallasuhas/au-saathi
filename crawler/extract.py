"""Turn an au.bank.in HTML page into clean, structured blocks.

The site runs on Adobe Experience Manager. Every page carries a large header
and footer experience fragment (about 13,000 characters of navigation), and
fee tables sit inside collapsed accordions whose only label is the accordion
title and a product slug. We drop the chrome and keep each table with the
labels that say which product and which charge it belongs to, so a figure
never travels without its condition.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from typing import Iterable

from bs4 import BeautifulSoup, Comment, NavigableString, Tag
from bs4.element import CData, Declaration, Doctype, ProcessingInstruction

_NOT_TEXT = (Comment, CData, Declaration, Doctype, ProcessingInstruction)

from .urls import is_pdf, normalize

SKIP_TAGS = {
    "script", "style", "noscript", "svg", "button", "form", "select", "option",
    "input", "textarea", "iframe", "img", "picture", "video", "audio", "template",
    "nav", "header", "footer", "link", "meta",
}
# Class fragments that mark site chrome rather than page content.
SKIP_CLASS_FRAGMENTS = (
    "cmp-experiencefragment--header",
    "cmp-experiencefragment--footer",
    "breadcrumb",
    "cookie",
    "social-share",
    "sharethis",
)
BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "table", "div", "section", "article", "li", "dl"}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
LABEL_ATTRS = ("data-service-id", "data-tab-id", "data-tab", "data-product", "data-id")
_WS = re.compile(r"[ \t\r\f\v ​]+")
_YEAR = re.compile(r"\b(20[12]\d)\b")
# Widget and button strings that carry no content.
UI_STRINGS = {
    "try saying something", "cancel", "clear all", "apply", "clear all apply",
    "no results found", "showing results for", "search", "share", "read more",
    "know more", "view all", "view less", "proceed", "try now", "click here",
    "locate us", "online", "yes", "no", "no, i need more help", "close", "submit",
}


@dataclass
class Block:
    kind: str  # heading | text | list | table
    text: str  # markdown rendering of the block
    section: list[str] = field(default_factory=list)  # heading trail
    level: int | None = None  # heading level
    context: list[str] = field(default_factory=list)  # table labels (product, accordion)
    headers: list[str] | None = None  # table header row
    rows: list[list[str]] | None = None  # table body rows


@dataclass
class Page:
    url: str
    final_url: str
    canonical: str | None
    title: str
    description: str
    lang: str
    breadcrumbs: list[str]
    blocks: list[Block]
    links: list[str]
    pdf_links: list[str]
    content_hash: str
    years_in_title: list[int]

    def markdown(self) -> str:
        return "\n\n".join(b.text for b in self.blocks)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["text_chars"] = sum(len(b.text) for b in self.blocks)
        return d


def clean(text: str) -> str:
    text = _WS.sub(" ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _cell_text(cell: Tag) -> str:
    for br in cell.find_all("br"):
        br.replace_with("\n")
    for sup in cell.find_all("sup"):
        sup.replace_with(sup.get_text(strip=True))
    text = clean(cell.get_text(" "))
    return text.replace("|", "/").replace("\n", " <br> ")


_VALUE_CELL = re.compile(
    r"^(?:(?:inr|rs\.?|₹|usd|up to|upto)?\s*[\d.,]+\s*(?:%|/-|lakhs?|crores?|p\.?a\.?)?.{0,12}"
    r"|nil|free|na|n/a|n\.a\.|yes|no|-+|not applicable|as applicable)$",
    re.IGNORECASE,
)
_HAS_VALUE = re.compile(r"\d|%|₹|\binr\b", re.IGNORECASE)
# First cells that name a column of labels, so the row is a header even above prose.
_HEADER_LABELS = {
    "feature", "features", "parameter", "parameters", "particular", "particulars", "tenure", "tenures",
    "s.no", "s.no.", "s. no.", "sr. no.", "sr no", "sr.no.",
}


def looks_like_header(first: list[str], below: list[list[str]]) -> bool:
    """Is the first row of a table without <th>/<thead> really its header?

    Every cell must be short and not itself a value (INR 100, 7.5%, Nil), and some
    column after the first must hold mostly figures below. A well-known label such
    as "Parameters" in the first cell is enough on its own.
    """
    if not below or not first or not first[0]:
        return False
    cells = [c for c in first if c]
    if len(cells) < len(first) * 0.6 or any(len(c) > 80 or _VALUE_CELL.match(c) for c in cells):
        return False
    if len(first) > 1 and len(set(cells)) == 1:
        return False  # one title spanning the whole table
    if first[0].lower().strip(" :") in _HEADER_LABELS:
        return True
    for col in range(1, len(first)):
        values = [r[col] for r in below if col < len(r) and r[col].strip(" -")]
        if values and sum(bool(_HAS_VALUE.search(v)) for v in values) * 2 > len(values):
            return True
    return False


def table_grid(table: Tag) -> tuple[list[str] | None, list[list[str]]]:
    """Expand a table, honouring rowspan and colspan, into header + rows."""
    grid: list[list[str]] = []
    header: list[str] | None = None
    pending: dict[tuple[int, int], str] = {}  # (row, col) -> text carried by rowspan
    rows = table.find_all("tr")
    for r_idx, tr in enumerate(rows):
        cells = tr.find_all(["td", "th"], recursive=False)
        out: list[str] = []
        col = 0
        for cell in cells:
            while (r_idx, col) in pending:
                out.append(pending.pop((r_idx, col)))
                col += 1
            text = _cell_text(cell)
            colspan = max(1, int(cell.get("colspan", 1) or 1)) if str(cell.get("colspan", "1")).isdigit() else 1
            rowspan = max(1, int(cell.get("rowspan", 1) or 1)) if str(cell.get("rowspan", "1")).isdigit() else 1
            for c in range(colspan):
                out.append(text)
                for r in range(1, rowspan):
                    pending[(r_idx + r, col + c)] = text
            col += colspan
        while (r_idx, col) in pending:
            out.append(pending.pop((r_idx, col)))
            col += 1
        if not any(out):
            continue
        is_header_row = all(c.name == "th" for c in cells) and cells
        if header is None and not grid and (is_header_row or tr.find_parent("thead") is not None):
            header = out
        else:
            grid.append(out)
    width = max([len(header or [])] + [len(r) for r in grid] + [0])
    if header is not None:
        header = header + [""] * (width - len(header))
    grid = [r + [""] * (width - len(r)) for r in grid]
    if header is None and grid and looks_like_header(grid[0], grid[1:]):
        header, grid = grid[0], grid[1:]
    return header, grid


def table_markdown(header: list[str] | None, rows: list[list[str]], context: list[str]) -> str:
    lines: list[str] = []
    if context:
        lines.append("Table: " + " > ".join(context))
    if not rows and not header:
        return "\n".join(lines)
    width = len(header) if header else len(rows[0])
    head = header if header else [f"Column {i + 1}" for i in range(width)]
    lines.append("| " + " | ".join(head) + " |")
    lines.append("|" + " --- |" * width)
    for r in rows:
        lines.append("| " + " | ".join(r) + " |")
    return "\n".join(lines)


def _skip(el: Tag) -> bool:
    if el.name in SKIP_TAGS:
        return True
    classes = " ".join(el.get("class") or [])
    return any(frag in classes for frag in SKIP_CLASS_FRAGMENTS)


def _option_labels(soup: BeautifulSoup) -> dict[str, str]:
    """Map slugs such as 'savings-account' to the visible label used in pickers."""
    labels: dict[str, str] = {}
    for el in soup.find_all(attrs={"value": True}):
        text = clean(el.get_text(" "))
        if text and len(text) < 80:
            labels.setdefault(str(el["value"]).strip(), text)
    for attr in ("data-value", "data-target", "data-service-id", "data-tab-id"):
        for el in soup.find_all(attrs={attr: True}):
            text = clean(el.get_text(" "))
            if text and len(text) < 80 and not el.find(["table", "div"]):
                labels.setdefault(str(el[attr]).strip(), text)
    return labels


def _slug_label(slug: str, options: dict[str, str]) -> str:
    if slug in options:
        return options[slug]
    return " ".join(w.upper() if w in {"au", "nri", "nre", "nro", "fd", "rd"} else w.capitalize() for w in slug.split("-"))


def table_context(table: Tag, root: Tag, options: dict[str, str], max_depth: int = 12) -> list[str]:
    """Labels that say what a table is about: product slug and accordion or tab titles."""
    labels: list[str] = []
    node: Tag | None = table
    depth = 0
    while node is not None and node is not root and depth < max_depth:
        parent = node.parent
        if not isinstance(parent, Tag):
            break
        for attr in LABEL_ATTRS:
            if parent.get(attr):
                labels.append(_slug_label(str(parent[attr]), options))
                break
        # A short sibling before our branch, such as an accordion header.
        for sib in node.find_previous_siblings():
            if not isinstance(sib, Tag) or _skip(sib) or sib.find("table"):
                continue
            text = " ".join(clean(sib.get_text(" ")).split())  # one line: a header can hold a drop-down's chosen value
            if 0 < len(text) <= 100:
                labels.append(text)
                break
        node = parent
        depth += 1
    labels.reverse()
    out: list[str] = []
    for lab in labels:
        if lab not in out:
            out.append(lab)
    return out


class _Walker:
    def __init__(self, root: Tag, options: dict[str, str]):
        self.root = root
        self.options = options
        self.blocks: list[Block] = []
        self.trail: list[tuple[int, str]] = []
        self._seen: set[str] = set()

    def _section(self) -> list[str]:
        return [t for _, t in self.trail]

    def _emit(self, block: Block) -> None:
        key = hashlib.md5((block.kind + "|" + " ".join(block.context) + "|" + block.text).encode()).hexdigest()
        # AEM often renders the same text twice (desktop and mobile). Short figures are
        # kept anyway: one phone number or fee can belong to two labels in a section.
        figure = block.kind == "text" and len(block.text) <= 40 and any(ch.isdigit() for ch in block.text)
        if key in self._seen and not figure:
            return
        self._seen.add(key)
        self.blocks.append(block)

    def text(self, raw: str) -> None:
        text = clean(raw)
        if len(text) < 2 or text.lower().replace("\n", " ") in UI_STRINGS:
            return
        self._emit(Block("text", text, self._section()))

    def walk(self, el: Tag) -> None:
        for child in el.children:
            if isinstance(child, NavigableString):
                if isinstance(child, _NOT_TEXT):
                    continue
                if child.strip() and child.parent is not None and child.parent.name not in SKIP_TAGS:
                    self.text(str(child))
                continue
            if not isinstance(child, Tag) or _skip(child):
                continue
            name = child.name
            if name in HEADING_TAGS:
                text = clean(child.get_text(" "))
                if not text:
                    continue
                level = int(name[1])
                while self.trail and self.trail[-1][0] >= level:
                    self.trail.pop()
                self.trail.append((level, text))
                self._emit(Block("heading", "#" * level + " " + text, self._section(), level=level))
            elif name == "table":
                header, rows = table_grid(child)
                if not rows and not header:
                    continue
                ctx = table_context(child, self.root, self.options)
                md = table_markdown(header, rows, ctx)
                self._emit(Block("table", md, self._section(), context=ctx, headers=header, rows=rows))
            elif name in ("ul", "ol"):
                items = [clean(li.get_text(" ")) for li in child.find_all("li", recursive=False)]
                items = [i for i in items if i]
                if not items:
                    continue
                if name == "ol":
                    md = "\n".join(f"{n}. {i}" for n, i in enumerate(items, 1))
                else:
                    md = "\n".join(f"- {i}" for i in items)
                self._emit(Block("list", md, self._section()))
            elif name in ("p", "dt", "dd", "blockquote"):
                if child.find("table"):
                    self.walk(child)
                else:
                    self.text(child.get_text(" "))
            elif child.find(list(BLOCK_TAGS)) is None:
                # Leaf container (AEM often uses div or span for text).
                self.text(child.get_text(" "))
            else:
                self.walk(child)


def _content_root(soup: BeautifulSoup) -> Tag:
    return soup.find("main") or soup.find(id="main-content") or soup.body or soup


def extract(html: str, url: str, final_url: str | None = None) -> Page:
    soup = BeautifulSoup(html, "lxml")
    final_url = final_url or url
    title = clean(soup.title.get_text()) if soup.title else ""
    title = re.sub(r"\s*[|–-]\s*AU Small Finance Bank\s*$", "", title)
    desc_tag = soup.find("meta", attrs={"name": "description"})
    description = clean(desc_tag.get("content", "")) if desc_tag else ""
    canon_tag = soup.find("link", rel="canonical")
    canonical = normalize(canon_tag["href"]) if canon_tag and canon_tag.get("href") else None
    lang = (soup.html.get("lang") if soup.html else None) or "en"

    breadcrumbs: list[str] = []
    crumb = soup.find(attrs={"class": re.compile("breadcrumb")})
    if crumb:
        breadcrumbs = [clean(a.get_text(" ")) for a in crumb.find_all(["a", "span", "li"]) if clean(a.get_text(" "))]
        breadcrumbs = list(dict.fromkeys(breadcrumbs))

    root = _content_root(soup)
    options = _option_labels(soup)
    walker = _Walker(root, options)
    walker.walk(root)
    blocks = walker.blocks

    links: list[str] = []
    pdf_links: list[str] = []
    for a in root.find_all("a", href=True):
        if any(p is not None and _skip(p) for p in a.parents if isinstance(p, Tag) and p is not root):
            continue
        n = normalize(a["href"], base=final_url)
        if not n:
            continue
        (pdf_links if is_pdf(n) else links).append(n)
    links = list(dict.fromkeys(links))
    pdf_links = list(dict.fromkeys(pdf_links))

    body_text = "\n".join(b.text for b in blocks)
    content_hash = hashlib.sha256(body_text.encode("utf-8")).hexdigest()
    years = sorted({int(y) for y in _YEAR.findall(title + " " + url)})
    return Page(
        url=url,
        final_url=final_url,
        canonical=canonical,
        title=title,
        description=description,
        lang=lang,
        breadcrumbs=breadcrumbs,
        blocks=blocks,
        links=links,
        pdf_links=pdf_links,
        content_hash=content_hash,
        years_in_title=years,
    )


def iter_tables(page: Page) -> Iterable[Block]:
    return (b for b in page.blocks if b.kind == "table")
