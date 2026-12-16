"""Polite HTTP fetching: one shared rate limit, retries, redirect tracking, block detection."""
from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass, field

import httpx

from .config import CrawlConfig
from .urls import normalize


class BlockedError(RuntimeError):
    """The site keeps refusing us (for example a Cloudflare challenge). Stop crawling."""


@dataclass
class FetchResult:
    url: str
    status: int
    final_url: str
    redirects: list[tuple[int, str]] = field(default_factory=list)
    content: bytes = b""
    content_type: str = ""
    etag: str | None = None
    last_modified: str | None = None
    not_modified: bool = False
    error: str | None = None
    elapsed_ms: int = 0
    blocked: bool = False


class RateLimiter:
    def __init__(self, rate_per_sec: float):
        self.interval = 1.0 / max(rate_per_sec, 0.01)
        self._lock = asyncio.Lock()
        self._next = 0.0

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            if self._next > now:
                await asyncio.sleep(self._next - now)
            self._next = max(now, self._next) + self.interval


def _looks_blocked(resp: httpx.Response) -> bool:
    if resp.status_code not in (403, 429, 503):
        return False
    server = resp.headers.get("server", "").lower()
    return resp.status_code == 429 or "cloudflare" in server or "cf-ray" in resp.headers or "akamai" in server


class Fetcher:
    def __init__(self, cfg: CrawlConfig, transport: httpx.AsyncBaseTransport | None = None):
        self.cfg = cfg
        self.limiter = RateLimiter(cfg.rate_per_sec)
        self.consecutive_blocks = 0
        self.client = httpx.AsyncClient(
            headers={
                "User-Agent": cfg.user_agent,
                "Accept": "text/html,application/xhtml+xml,application/pdf,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-IN,en;q=0.9,hi;q=0.8",
            },
            timeout=cfg.timeout_s,
            follow_redirects=False,
            http2=False,
            transport=transport,
        )

    async def close(self) -> None:
        await self.client.aclose()

    async def get(self, url: str, etag: str | None = None, last_modified: str | None = None) -> FetchResult:
        result = FetchResult(url=url, status=0, final_url=url)
        current = url
        headers: dict[str, str] = {}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        start = time.monotonic()
        for attempt in range(self.cfg.max_retries + 1):
            try:
                for _hop in range(6):
                    await self.limiter.wait()
                    resp = await self.client.get(current, headers=headers)
                    if resp.status_code in (301, 302, 303, 307, 308) and "location" in resp.headers:
                        target = normalize(resp.headers["location"], base=current) or str(
                            httpx.URL(current).join(resp.headers["location"])
                        )
                        result.redirects.append((resp.status_code, target))
                        if target == current:
                            break
                        current = target
                        headers = {}  # conditional headers apply to the first URL only
                        if not target.startswith(self.cfg.base_url):
                            result.status = resp.status_code
                            result.final_url = target
                            result.error = "redirects off-site"
                            return result
                        continue
                    break
                result.status = resp.status_code
                result.final_url = current
                result.elapsed_ms = int((time.monotonic() - start) * 1000)
                if _looks_blocked(resp):
                    result.blocked = True
                    self.consecutive_blocks += 1
                    if self.consecutive_blocks >= self.cfg.max_consecutive_blocks:
                        raise BlockedError(
                            f"{self.consecutive_blocks} blocked responses in a row (last HTTP {resp.status_code} on {url})"
                        )
                    # Back off hard before retrying: the site is asking us to slow down.
                    await asyncio.sleep(min(60, 5 * (2 ** attempt)) + random.random())
                    continue
                self.consecutive_blocks = 0
                if resp.status_code == 304:
                    result.not_modified = True
                    return result
                if resp.status_code >= 500 and attempt < self.cfg.max_retries:
                    await asyncio.sleep(2 ** attempt + random.random())
                    continue
                result.content = resp.content
                result.content_type = resp.headers.get("content-type", "")
                result.etag = resp.headers.get("etag")
                result.last_modified = resp.headers.get("last-modified")
                return result
            except BlockedError:
                raise
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                result.error = f"{type(exc).__name__}: {exc}"
                if attempt < self.cfg.max_retries:
                    await asyncio.sleep(2 ** attempt + random.random())
                    continue
                return result
        result.error = result.error or f"gave up after {self.cfg.max_retries + 1} attempts (HTTP {result.status})"
        return result
