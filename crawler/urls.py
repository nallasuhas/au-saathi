"""URL normalisation and page-type classification for au.bank.in."""
from __future__ import annotations

import hashlib
import re
from urllib.parse import urljoin, urlsplit, urlunsplit

HOST = "www.au.bank.in"
_AEM_PREFIX = "/content/aubank/in/en"

# Order matters: first match wins.
_PAGE_TYPES: list[tuple[str, str]] = [
    ("/blogs", "blog"),
    ("/support/contact-us", "faq"),
    ("/interest-rate", "rates"),  # covers /interest-rate and /interest-rates
    ("/service-fee", "fees"),
    ("/fincare-service-fee", "fees"),  # legacy, see is_legacy()
    ("/content-fragmnets/pdf/service-fees", "fees"),
    ("/campaign", "campaign"),  # covers /campaign and /campaigns
    ("/offer", "campaign"),  # covers /offer and /offers
    ("/personal-banking", "product"),
    ("/business-banking", "product"),
    ("/premium-banking", "product"),
    ("/nri-banking", "product"),
    ("/investment", "product"),
    ("/apply-now", "product"),
    ("/notice-board", "policy"),
    ("/about-us", "corporate"),
    ("/investor", "corporate"),
    ("/support", "support"),
]

# Ranking weight per page type, used by retrieval later. Blogs are marketing,
# not product truth, so they rank lowest.
PAGE_TYPE_WEIGHT: dict[str, float] = {
    "rates": 1.25,
    "fees": 1.25,
    "faq": 1.15,
    "product": 1.15,
    "policy": 1.1,
    "support": 1.05,
    "corporate": 0.9,
    "other": 0.9,
    "campaign": 0.8,
    "blog": 0.7,
}


def normalize(url: str, base: str = f"https://{HOST}") -> str | None:
    """Return the canonical form of an au.bank.in URL, or None if off-site.

    - absolute https, lowercase host
    - strips the AEM /content/aubank/in/en prefix and a trailing .html
    - drops query string and fragment, trailing slash (except root)
    - keeps path case for PDFs (their servers are case-sensitive), lowercases pages
    """
    if not url:
        return None
    url = url.strip()
    if url.startswith(("mailto:", "tel:", "javascript:", "#")):
        return None
    absolute = urljoin(base + "/", url)
    parts = urlsplit(absolute)
    host = (parts.hostname or "").lower()
    if host in ("au.bank.in",):
        host = HOST
    if host != HOST:
        return None
    path = parts.path or "/"
    if path.startswith(_AEM_PREFIX):
        path = path[len(_AEM_PREFIX):] or "/"
    is_pdf = path.lower().endswith(".pdf")
    if not is_pdf:
        if path.endswith(".html"):
            path = path[: -len(".html")]
        path = path.lower()
    path = re.sub(r"/{2,}", "/", path)
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    return urlunsplit(("https", HOST, path, "", ""))


def is_pdf(url: str) -> bool:
    return urlsplit(url).path.lower().endswith(".pdf")


def page_type(url: str) -> str:
    path = urlsplit(url).path.lower()
    for prefix, kind in _PAGE_TYPES:
        if path == prefix or path.startswith(prefix):
            return kind
    if path in ("", "/"):
        return "corporate"
    return "other"


def is_legacy_pdf(url: str) -> bool:
    """Old or pre-merger (Fincare) documents: kept for conflict checks, never used to answer."""
    path = urlsplit(url).path.lower()
    return "/old/" in path or "fincare" in path or "/old-" in path


def is_legacy(url: str, title: str = "") -> bool:
    """Old or Fincare content, judged by URL or title. Kept for conflict checks, never used to answer."""
    if is_pdf(url) and is_legacy_pdf(url):
        return True
    text = re.sub(r"[-_\s]+", " ", f"{urlsplit(url).path} {title}".lower())
    return "fincare" in text or "/old/" in text or re.search(r"\bold soc\b", text) is not None


def doc_id(url: str) -> str:
    """Stable short id for a canonical URL."""
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]
