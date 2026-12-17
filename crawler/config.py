"""Crawler settings, read from environment variables (see ../.env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader so the crawler has no extra dependency for it."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


PROJECT_ROOT = Path(__file__).resolve().parent.parent
_load_dotenv(PROJECT_ROOT / ".env")

NOT_AUTHORISED = (
    "Crawling is off: AU Small Finance Bank has not authorised crawling www.au.bank.in. "
    "Nothing was sent to the website. Once AU allows it, set CRAWL_AUTHORISED=yes in .env and restart."
)


def crawl_authorised() -> bool:
    """Off unless CRAWL_AUTHORISED is set to yes. Guards every way of starting a live crawl (CLI and dashboard)."""
    return os.environ.get("CRAWL_AUTHORISED", "").strip().lower() in ("yes", "true", "1")


@dataclass
class CrawlConfig:
    base_url: str = "https://www.au.bank.in"
    user_agent: str = os.environ.get(
        "CRAWL_USER_AGENT", "AUSaathiHackathonBot/0.1 (AUreka hackathon prototype)"
    )
    rate_per_sec: float = float(os.environ.get("CRAWL_RATE_PER_SEC", "1"))
    concurrency: int = int(os.environ.get("CRAWL_CONCURRENCY", "2"))
    timeout_s: float = 30.0
    max_retries: int = 3
    data_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("CRAWL_DATA_DIR", PROJECT_ROOT / "data"))
    )
    # Stop the whole crawl after this many consecutive blocked responses (403/429),
    # so we never hammer a site that is telling us to back off.
    max_consecutive_blocks: int = 10
    follow_pdf_links: bool = True
    # Path prefixes we never index (robots disallows or not customer content).
    exclude_prefixes: tuple[str, ...] = ("/sample-homepage", "/content/dam/", "/search")
