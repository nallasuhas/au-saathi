"""Endpoints for the bank team's dashboard, under /admin/v1.

Every call needs "Authorization: Bearer <ADMIN_TOKEN>". Without ADMIN_TOKEN in the environment the dashboard is off.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import math
import os
import re
import threading
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Any, Callable

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from crawler.config import NOT_AUTHORISED, PROJECT_ROOT, CrawlConfig, crawl_authorised
from crawler.crawl import Crawler, freshness_flags

from .session import RateLimit

log = logging.getLogger("api")
DATA = PROJECT_ROOT / "data"
RESULTS = PROJECT_ROOT / "eval" / "results"
MIN_TOKEN = 16
LOW_CONFIDENCE = 0.65  # best similarity below this: the passages only loosely match the question
_wrong_tokens = RateLimit(10)


def admin(request: Request, authorization: Annotated[str, Header()] = "") -> None:
    expected = os.environ.get("ADMIN_TOKEN", "")
    if len(expected) < MIN_TOKEN:
        raise HTTPException(503, {"code": "admin_off", "message": f"Set ADMIN_TOKEN in .env, {MIN_TOKEN} characters or more."})
    if not hmac.compare_digest(authorization.removeprefix("Bearer ").encode(), expected.encode()):
        seconds = _wrong_tokens.wait(request.client.host if request.client else "unknown")
        if seconds:
            raise HTTPException(429, {"code": "too_many_requests"}, {"Retry-After": str(seconds)})
        raise HTTPException(401, {"code": "wrong_token"})


router = APIRouter(prefix="/admin/v1", dependencies=[Depends(admin)])


def read_lines(path: Path) -> list[dict[str, Any]]:
    """JSON lines. A half-written last line is skipped."""
    out = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                log.warning("Skipped a broken line in %s", path.name)
    return out


def read_json(path: Path, default: Any) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def chats() -> list[dict[str, Any]]:
    """Every logged chat turn, oldest first. Benchmark runs are in data/logs/eval and are not counted."""
    return [row for path in sorted((DATA / "logs").glob("chat-*.jsonl")) for row in read_lines(path)]


# ---------- crawl ----------


class CrawlJob:
    """At most one crawl at a time, in a background thread."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.running = False
        self.started_at: str | None = None
        self.messages: list[str] = []
        self.make: Callable[[Callable[[str], None]], Any] = lambda say: Crawler(CrawlConfig(), progress=say)

    def say(self, message: str) -> None:
        self.messages = [*self.messages, message][-20:]

    def start(self) -> bool:
        with self._lock:
            if self.running:
                return False
            self.running = True
            self.started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self.messages = ["Reading robots.txt and the sitemaps"]
        threading.Thread(target=self._run, daemon=True).start()
        return True

    def _run(self) -> None:
        try:
            summary = asyncio.run(self.make(self.say).run())
            if summary["status"] in ("ok", "partial"):
                self.say("Crawl finished. Rebuild the index to use the new pages: python -m indexer build")
            elif summary["status"] == "blocked":
                self.say("The website blocked the crawler. Answers still use the pages we already hold.")
        except Exception as exc:
            log.exception("Crawl failed")
            self.say(f"Crawl failed: {type(exc).__name__}: {exc}"[:300])
        finally:
            self.running = False


job = CrawlJob()


@router.get("/crawl")
def crawl() -> dict[str, Any]:
    state = read_json(DATA / "state.json", {})
    runs = [read_json(p, {}) for p in sorted((DATA / "runs").glob("*/summary.json"))]
    live = [r for r in runs if r.get("kind") != "audit_import"]
    good = [r for r in runs if r.get("status") in ("ok", "partial", "imported")]
    pages = {u: s for u, s in state.items() if s.get("kind") != "pdf"}
    held = {u for u, s in pages.items() if s.get("content_hash")}
    known = Counter(s.get("page_type", "other") for s in pages.values())
    have = Counter(pages[u].get("page_type", "other") for u in held)
    return {
        "running": job.running, "started_at": job.started_at, "messages": job.messages,
        "last_success": good[-1] if good else None, "last_live": live[-1] if live else None,
        "known": len(pages), "held": len(held),
        "by_type": [{"type": t, "known": n, "held": have[t]} for t, n in known.most_common()],
        "verified": dict(Counter(s.get("verified_at", "")[:10] for u, s in pages.items() if u in held)),
        "sources": dict(Counter(s.get("source", "") for u, s in pages.items() if u in held)),
        "failures": [{"url": u, "status": s["status"], "error": s.get("last_error", "")}
                     for u, s in pages.items() if s.get("status") in ("failed", "removed", "soft_404")],
    }


@router.post("/crawl/refresh", status_code=202)
def refresh() -> dict[str, Any]:
    if not crawl_authorised():
        raise HTTPException(403, {"code": "crawl_not_authorised", "message": NOT_AUTHORISED})
    if not job.start():
        raise HTTPException(409, {"code": "already_running"})
    return {"running": True}


# ---------- freshness and conflicts ----------

_ACCOUNT = re.compile(r"(?:AU|101) .*\b(?:Account|Program)\b")
_FIGURE = re.compile(r"\d[\d,]*(?:\.\d+)?%?")
_CARD_FEE = re.compile(r"([A-Z][\w ]*?Debit Card)\s*[–-]\s*INR\s*([\d,]+)")


def figures(text: str) -> tuple[str, ...]:
    return tuple(sorted(x.replace(",", "") for x in _FIGURE.findall(text)))


def conflicts(facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The same product and charge label with different figures in different documents."""
    groups: dict[tuple[str, str], dict[str, dict]] = defaultdict(dict)
    for f in facts:
        product = next((c.strip() for c in reversed(f["context"]) if _ACCOUNT.fullmatch(c.strip())), None)
        if product and len(f["cells"]) > 1 and not f["legacy"]:
            label = re.sub(r"\W+", " ", re.sub(r"\(.*", "", f["cells"][0])).strip()
            groups[product, label.lower()].setdefault(f["url"], {"url": f["url"], "label": label, "value": " | ".join(f["cells"][1:])})
    return [{"product": product, "label": next(iter(docs.values()))["label"], "values": list(docs.values())}
            for (product, _), docs in sorted(groups.items())
            if len({figures(d["value"]) for d in docs.values()}) > 1]


def card_fees(facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The same debit card with a different annual fee on different accounts. Often meant, sometimes a mistake."""
    tables: dict[tuple[str, str], dict[str, str]] = defaultdict(dict)
    for f in facts:
        account = next((c.strip() for c in reversed(f["context"]) if _ACCOUNT.fullmatch(c.strip())), None)
        if account and len(f["cells"]) == 2 and not f["legacy"]:
            tables[f["url"], account][re.sub(r"\W+$", "", f["cells"][0]).strip().lower()] = f["cells"][1]
    fees: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for (_, account), rows in tables.items():
        fee = rows.get("annual fees", "")
        named = _CARD_FEE.findall(fee)
        if not named and (card := rows.get("card")) and re.fullmatch(r"INR [\d,]+", fee.strip()):
            named = [(card, fee.strip()[4:])]
        for card, amount in named:
            name = re.sub(r"\s*Debit Card$", "", re.sub(r"\s+", " ", card)).strip()
            fees[name][f"INR {amount}"].append(account)
    return [{"card": card, "fees": [{"fee": fee, "accounts": accounts} for fee, accounts in by_fee.items()]}
            for card, by_fee in sorted(fees.items()) if len(by_fee) > 1]


@router.get("/radar")
def radar() -> dict[str, Any]:
    state = read_json(DATA / "state.json", {})
    now = datetime.now(timezone.utc)
    flagged, campaigns = [], []
    for url, s in state.items():
        held = bool(s.get("content_hash"))
        flags = s.get("freshness_flags") or freshness_flags(url, s.get("title") or "", [], s.get("page_type", ""), now)
        row = {"url": url, "title": s.get("title") or "", "flags": [*flags, *(["legacy"] if s.get("legacy") else [])], "held": held}
        if any(f.startswith("campaign_from") for f in flags):
            campaigns.append({**row, "year": next(f.split(":")[1] for f in flags if f.startswith("campaign_from"))})
        elif row["flags"]:
            flagged.append(row)
    index = DATA / "index"
    version = (index / "CURRENT").read_text(encoding="utf-8").strip() if (index / "CURRENT").exists() else ""
    facts = read_lines(index / version / "facts.jsonl") if version else []
    fee_pages = {f["url"] for f in facts if any(_ACCOUNT.fullmatch(c.strip()) for c in f["context"])}
    return {"flagged": flagged, "campaigns": sorted(campaigns, key=lambda c: (c["year"], c["url"])),
            "conflicts": conflicts(facts), "card_fees": card_fees(facts), "facts": len(facts), "fee_pages": sorted(fee_pages)}


# ---------- content gaps ----------

TOPICS = [(name, re.compile(pattern, re.IGNORECASE)) for name, pattern in (
    ("FASTag", r"fas+t? ?tag|toll|फास्टैग"), ("Fixed and recurring deposits", r"\b(?:fd|rd)s?\b|deposit|एफडी|एफ़डी|जमा"),
    ("Credit cards", r"credit card|क्रेडिट कार्ड"), ("Debit cards and ATM", r"debit card|\batm\b|डेबिट कार्ड"), ("Lockers", r"locker|लॉकर"),
    ("Loans", r"\bloans?\b|\bemi\b|mortgage|लोन|ऋण"), ("Payments and transfers", r"\b(?:upi|neft|rtgs|imps|transfer|payment|payee|cheque)\b"),
    ("Investments and insurance", r"fund|invest|share|stock|bond|insurance|\bipo\b|\bppf\b|demat|dividend"),
    ("KYC and profile", r"\bkyc\b|\bpan\b|aadhaar|address|nominee"), ("App and login", r"\bapp\b|login|log in|mpin|\botp\b|net ?banking"),
    ("Accounts and balances", r"account|balance|statement|खात|बैलेंस"))]


def topic(question: str) -> str:
    return next((name for name, pattern in TOPICS if pattern.search(question)), "Other")


def gap_reason(row: dict[str, Any]) -> str | None:
    if row["route"] == "not_found":
        return "not_found"
    if row["route"].startswith("error"):
        return "error"
    if row["route"] in ("info", "secure"):
        if row.get("figures_dropped"):
            return "figure_stopped"
        best = row.get("stages", {}).get("best_similarity")
        if best is not None and best < LOW_CONFIDENCE:
            return "low_match"
    return None


@router.get("/gaps")
def gaps() -> dict[str, Any]:
    groups: dict[str, dict[str, dict]] = defaultdict(dict)
    total = 0
    for row in chats():
        if reason := gap_reason(row):
            total += 1
            entry = groups[topic(row["question"])].setdefault(
                row["message"].lower(), {"message": row["message"], "question": row["question"], "reasons": [], "count": 0})
            entry["count"] += 1
            entry["last"] = row["at"]
            entry["reasons"] = sorted({*entry["reasons"], reason})
    topics = [{"topic": name, "count": sum(e["count"] for e in found.values()),
               "questions": sorted(found.values(), key=lambda e: (-e["count"], e["message"]))} for name, found in groups.items()]
    return {"total": total, "requests": len(chats()), "topics": sorted(topics, key=lambda t: -t["count"])}


# ---------- feedback ----------


class Review(BaseModel):
    id: str = Field(pattern=r"^[0-9a-f]{12}@[0-9T:+.-]{10,40}$")
    reviewed: bool


_review_lock = threading.Lock()


def feedback_id(row: dict[str, Any]) -> str:
    return f"{row['request_id']}@{row['at']}"


@router.get("/feedback")
def feedback() -> dict[str, Any]:
    reviewed = {r["id"]: r["reviewed"] for r in read_lines(DATA / "feedback_reviews.jsonl")}  # the last mark counts
    turns = {r.get("request_id"): r for r in chats()}
    items = []
    for row in reversed(read_lines(DATA / "feedback.jsonl")):
        turn = turns.get(row["request_id"], {})
        items.append({"id": feedback_id(row), "at": row["at"], "rating": row["rating"], "comment": row["comment"],
                      "message": turn.get("message", ""), "route": turn.get("route", ""), "citations": turn.get("citations", []),
                      "reviewed": reviewed.get(feedback_id(row), False)})
    return {"items": items}


@router.post("/feedback/review", status_code=204)
def review(body: Review) -> None:
    """Marks go to their own file, so the visitors' feedback is never rewritten."""
    if body.id not in {feedback_id(r) for r in read_lines(DATA / "feedback.jsonl")}:
        raise HTTPException(404, {"code": "not_found"})
    row = {"id": body.id, "reviewed": body.reviewed, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    with _review_lock, open(DATA / "feedback_reviews.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")


# ---------- scorecard ----------


@router.get("/scorecards")
def scorecards() -> dict[str, Any]:
    """Newest first. Small trial runs are listed after complete ones."""
    runs = []
    for path in RESULTS.glob("answers_v1_*/results.json"):
        if (path.parent / "scorecard.html").exists():
            r = read_json(path, {})
            runs.append({"id": path.parent.name, "split": r["split"], "questions": r["questions"], "at": r["at"],
                         "systems": len(r["systems"]), "trial": bool(r.get("limit"))})
    runs.sort(key=lambda r: r["at"], reverse=True)
    return {"runs": sorted(runs, key=lambda r: (r["trial"], -r["systems"]))}


@router.get("/scorecards/{run}")
def scorecard(run: str) -> dict[str, str]:
    if run not in {r["id"] for r in scorecards()["runs"]}:  # also keeps paths such as ../ out
        raise HTTPException(404, {"code": "not_found"})
    return {"html": (RESULTS / run / "scorecard.html").read_text(encoding="utf-8")}


# ---------- operations ----------


def percentile(values: list[float], p: float) -> float | None:
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * p / 100) - 1)] if ordered else None


def timings(rows: list[dict[str, Any]]) -> dict[str, Any]:
    first = [r["first_words_ms"] for r in rows if r.get("first_words_ms") is not None]
    total = [r["total_ms"] for r in rows]
    return {"requests": len(rows), "first_p50": percentile(first, 50), "first_p95": percentile(first, 95),
            "total_p50": percentile(total, 50), "total_p95": percentile(total, 95),
            "errors": sum(r["route"].startswith("error") for r in rows)}


@router.get("/live")
def live(request: Request) -> dict[str, Any]:
    """What this API process is doing right now."""
    a = getattr(request.app.state, "assistant", None)
    slots, spend = getattr(a, "slots", None), getattr(a, "spend", None)
    return {"breakers": a.breakers.states() if a else {},
            "answers_now": slots.used if slots else 0, "answers_limit": slots.limit if slots else None,
            "spend_today": spend.today if spend else None, "spend_limit": spend.limit if spend else None}


@router.get("/ops")
def ops(days: int = 7) -> dict[str, Any]:
    since = datetime.now(timezone.utc) - timedelta(days=min(max(days, 1), 90))
    rows = [r for r in chats() if datetime.fromisoformat(r["at"]) >= since]
    routes: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        routes[r["route"]].append(r)
    by_hour = len({r["at"][:10] for r in rows}) <= 2
    buckets = Counter(r["at"][: 13 if by_hour else 10] for r in rows)
    tokens = [t for r in rows for t in r["tokens"]]
    return {
        **timings(rows), "days": days,
        "tokens_in": sum(t["in"] for t in tokens), "tokens_out": sum(t["out"] for t in tokens),
        "cost": sum(r["cost_usd"] for r in rows), "sessions": len({r["session"] for r in rows}),
        "figures_dropped": sum(r["figures_dropped"] for r in rows),
        "fallbacks": sum(1 for r in rows if r.get("fallback_used")),
        "busy": len(routes.get("busy", [])),
        "by_route": [{"route": name, **timings(group), "cost": sum(r["cost_usd"] for r in group)}
                     for name, group in sorted(routes.items(), key=lambda g: -len(g[1]))],
        "bucket": "hour" if by_hour else "day", "over_time": [{"at": k, "requests": n} for k, n in sorted(buckets.items())],
    }
