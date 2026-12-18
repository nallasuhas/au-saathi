"""HTTP API. Run: python -m uvicorn api.main:app --port 8000"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Annotated, Iterator, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from crawler.config import PROJECT_ROOT

from . import admin, fake
from .chat import Assistant
from .guard import check
from .limits import BodyLimit, DailySpend, Slots
from .llm import LLM
from .session import TOKEN_SECONDS, RateLimit, Tokens, allowed_origins, site_keys

FEEDBACK_FILE = PROJECT_ROOT / "data" / "feedback.jsonl"
_feedback_lock = threading.Lock()


@asynccontextmanager
async def lifespan(app: FastAPI):
    from indexer.index import Searcher

    slots = Slots(int(os.environ.get("MAX_CONCURRENT_ANSWERS") or 8))
    if fake.enabled():  # load tests only: no model calls, nothing billed
        searcher = Searcher()
        searcher.embedder = fake.FakeEmbedder(searcher.table)
        app.state.assistant = Assistant(searcher, fake.FakeLLM(), log_dir=PROJECT_ROOT / "data" / "logs" / "load", slots=slots)
    else:
        log_dir = os.environ.get("SAATHI_LOG_DIR")  # keeps test traffic out of the dashboard's figures
        spend = DailySpend(float(os.environ.get("DAILY_SPEND_LIMIT_USD") or 3), PROJECT_ROOT / "data" / "live_spend.json")
        searcher, llm = Searcher(), LLM()
        for client in (llm, getattr(searcher.embedder, "_llm", None)):
            if client:
                client.on_spend = spend.add
        app.state.assistant = Assistant(searcher, llm, log_dir=PROJECT_ROOT / log_dir if log_dir else None,
                                         slots=slots, spend=spend)
    yield


app = FastAPI(title="AU Saathi", version="0.2", lifespan=lifespan)
app.add_middleware(BodyLimit)  # inside CORS, so the widget can read the refusal
app.add_middleware(
    CORSMiddleware, allow_origins=allowed_origins(), allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"], expose_headers=["Retry-After"])
app.include_router(admin.router)
app.state.tokens = Tokens()
app.state.limits = {
    # Per minute. The variables exist for load tests from one machine; keep the defaults in production.
    "start": RateLimit(int(os.environ.get("RATE_LIMIT_START", 20))),  # new sessions, per IP
    "ip": RateLimit(int(os.environ.get("RATE_LIMIT_IP", 60))),  # an office or a mobile network can share one address
    "session": RateLimit(int(os.environ.get("RATE_LIMIT_SESSION", 15))),
}

Lang = Literal["en", "hinglish", "hi"]
TOO_MANY = {
    "en": "You're sending messages very quickly. Please wait {} seconds and try again.",
    "hinglish": "Aap bahut jaldi messages bhej rahe hain. Kripya {} second ruk kar phir try karein.",
    "hi": "आप बहुत जल्दी संदेश भेज रहे हैं। कृपया {} सेकंड रुककर फिर कोशिश करें।",
}


class SessionRequest(BaseModel):
    site_key: str = Field(max_length=100)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    lang: Lang | None = None


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=300)
    limit: int = Field(default=8, ge=1, le=20)


class FeedbackRequest(BaseModel):
    request_id: str = Field(pattern=r"^[0-9a-f]{12}$")
    rating: Literal["up", "down"]
    comment: str = Field(default="", max_length=1000)


def _limit(request: Request, name: str, key: str) -> None:
    seconds = request.app.state.limits[name].wait(key)
    if seconds:
        detail = {"code": "too_many_requests", "message": {k: v.format(seconds) for k, v in TOO_MANY.items()}}
        raise HTTPException(429, detail, {"Retry-After": str(seconds)})


def _ip(request: Request) -> str:
    # Behind a load balancer, run uvicorn with --forwarded-allow-ips so this is the visitor and not the balancer.
    return request.client.host if request.client else "unknown"


def visitor(request: Request, origin: Annotated[str | None, Header()] = None,
            authorization: Annotated[str, Header()] = "") -> str:
    """The session id from a valid token, within the rate limits."""
    _limit(request, "ip", _ip(request))
    session_id = request.app.state.tokens.session_id(authorization.removeprefix("Bearer "), origin)
    if session_id is None:
        raise HTTPException(401, {"code": "session_expired"})
    _limit(request, "session", session_id)
    return session_id


Visitor = Annotated[str, Depends(visitor)]


def sse(events: Iterator[tuple[str, dict]]) -> Iterator[str]:
    for name, data in events:
        yield f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/v1/session")
def start_session(body: SessionRequest, request: Request, origin: Annotated[str | None, Header()] = None) -> dict:
    _limit(request, "start", _ip(request))
    if body.site_key not in site_keys() or origin not in allowed_origins():
        raise HTTPException(403, {"code": "site_not_allowed"})
    return {"token": request.app.state.tokens.issue(origin), "expires_in": TOKEN_SECONDS}


@app.post("/v1/chat")
def chat(body: ChatRequest, request: Request, session_id: Visitor) -> StreamingResponse:
    events = request.app.state.assistant.chat(session_id, body.message, body.lang)
    return StreamingResponse(sse(events), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.post("/v1/search")
def search(body: SearchRequest, request: Request, session_id: Visitor) -> dict:
    """Ranked links, one per page. No language model writes anything here."""
    query = check(body.query).text
    hits, _ = request.app.state.assistant.retrieve([query], 40)
    pages: dict[str, dict] = {}
    for h in hits:
        pages.setdefault(h["url"], {
            **{k: h[k] for k in ("title", "url", "section", "page_type", "verified_at")},
            "snippet": re.sub(r"\s*<br>\s*|\s*\|[\s|-]*", " ", h["snippet"]).strip()})
    return {"query": query, "results": list(pages.values())[: body.limit]}


@app.post("/v1/feedback", status_code=204)
def feedback(body: FeedbackRequest, session_id: Visitor) -> None:
    """Joined to the chat log by request_id. Secrets in the comment are hidden first."""
    row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "request_id": body.request_id,
           "session": hashlib.sha256(session_id.encode()).hexdigest()[:12], "rating": body.rating,
           "comment": check(body.comment).text}
    with _feedback_lock, open(FEEDBACK_FILE, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


@app.get("/v1/health")
def health(request: Request) -> dict:
    a = request.app.state.assistant
    meta = a.searcher.meta
    return {
        "status": "ok", "index": {k: meta[k] for k in ("version", "embed_model", "documents", "chunks", "facts")},
        "models": {"small": a.llm.model(), "large": a.llm.model(large=True)},
        "fixed_replies_out_of_date": a.fixed.changed,
    }
