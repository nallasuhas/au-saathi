"""Short-lived visitor tokens and simple rate limits for the public widget.

The site key is public: it only says which site is asking. A browser cannot fake its Origin
header, but a script can, so the rate limits are what protects the model budget.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from collections import OrderedDict, deque

TOKEN_SECONDS = 30 * 60


def _list(name: str, default: str) -> list[str]:
    return [x.strip().rstrip("/") for x in os.environ.get(name, default).split(",") if x.strip()]


def allowed_origins() -> list[str]:
    return _list("WIDGET_ALLOWED_ORIGINS", "http://localhost:5173")


def site_keys() -> list[str]:
    return _list("WIDGET_SITE_KEYS", "demo-public-key")


class Tokens:
    """Signed, not stored. Without WIDGET_SESSION_SECRET a new key is made at each start, which ends open sessions."""

    def __init__(self, secret: str | None = None):
        self._key = (secret or os.environ.get("WIDGET_SESSION_SECRET") or secrets.token_hex(32)).encode()

    def _sign(self, body: str) -> str:
        return base64.urlsafe_b64encode(hmac.new(self._key, body.encode(), hashlib.sha256).digest()).decode().rstrip("=")

    def issue(self, origin: str, now: float | None = None) -> str:
        claims = {"sid": secrets.token_urlsafe(16), "origin": origin, "exp": int((now or time.time()) + TOKEN_SECONDS)}
        body = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
        return f"{body}.{self._sign(body)}"

    def session_id(self, token: str, origin: str | None, now: float | None = None) -> str | None:
        """The session this token belongs to, or None when it is forged, expired or from another site."""
        body, _, signature = token.partition(".")
        if not hmac.compare_digest(signature.encode(), self._sign(body).encode()):
            return None
        claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if claims["exp"] < (now or time.time()) or claims["origin"] != origin:
            return None
        return claims["sid"]


class RateLimit:
    """At most `limit` requests per key in any `seconds` window. Counts live in this process only."""

    def __init__(self, limit: int, seconds: float = 60, max_keys: int = 20_000):
        self.limit, self.seconds, self._max_keys = limit, seconds, max_keys
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    def wait(self, key: str, now: float | None = None) -> int:
        """0 when the request may go ahead, otherwise the seconds to wait."""
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            self._hits.move_to_end(key)
            while len(self._hits) > self._max_keys:
                self._hits.popitem(last=False)
            while hits and hits[0] <= now - self.seconds:
                hits.popleft()
            if len(hits) >= self.limit:
                return max(1, int(hits[0] + self.seconds - now) + 1)
            hits.append(now)
            return 0
