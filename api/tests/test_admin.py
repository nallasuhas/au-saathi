"""Offline tests for the dashboard endpoints. No network: the crawler talks to a fake site."""
from __future__ import annotations

import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from api import admin
from api.main import app
from crawler.config import CrawlConfig
from crawler.crawl import Crawler

TOKEN = "test-token-0123456789"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
FEES = "https://www.au.bank.in/service-fee"


def fact(url, product, label, value, legacy=False):
    return {"url": url, "context": [product, "Debit Card"], "cells": [label, value], "legacy": legacy}


def chat(message, route="info", best=0.8, dropped=0, at="2026-12-14T10:00:00+00:00", request_id="aaaaaaaaaaaa", ms=1000):
    return {"at": at, "session": "s", "message": message, "question": message, "request_id": request_id, "route": route,
            "first_words_ms": ms, "total_ms": ms * 2, "stages": {"best_similarity": best}, "figures_dropped": dropped,
            "cost_usd": 0.001, "tokens": [{"in": 10, "out": 5}], "citations": [FEES]}


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(admin, "DATA", tmp_path)
    monkeypatch.setattr(admin, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(admin, "job", admin.CrawlJob())
    monkeypatch.setattr(admin, "_wrong_tokens", admin.RateLimit(3))
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    return TestClient(app)


def get(client, path):
    r = client.get(f"/admin/v1/{path}", headers=AUTH)
    assert r.status_code == 200, r.text
    return r.json()


def test_every_call_needs_the_token(client, monkeypatch):
    paths = [r.path for r in admin.router.routes]
    assert len(paths) >= 8
    assert client.get("/admin/v1/ops").status_code == 401
    assert client.post("/admin/v1/crawl/refresh", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get("/admin/v1/ops").status_code == 401
    assert client.get("/admin/v1/ops").status_code == 429  # guessing is slowed down
    assert client.get("/admin/v1/ops", headers=AUTH).status_code == 200
    monkeypatch.setenv("ADMIN_TOKEN", "")
    assert client.get("/admin/v1/ops", headers={"Authorization": "Bearer "}).status_code == 503


def test_refresh_refuses_until_au_authorises_crawling(client, monkeypatch):
    def must_not_run(say):
        raise AssertionError("the crawler must not start")

    admin.job.make = must_not_run
    for value in (None, "", "no", "maybe"):
        if value is None:
            monkeypatch.delenv("CRAWL_AUTHORISED", raising=False)
        else:
            monkeypatch.setenv("CRAWL_AUTHORISED", value)
        r = client.post("/admin/v1/crawl/refresh", headers=AUTH)
        assert r.status_code == 403
        assert r.json()["detail"]["code"] == "crawl_not_authorised"
        assert "not authorised" in r.json()["detail"]["message"]
    assert not admin.job.running


def test_blocked_crawl_is_reported_clearly(client, tmp_path, monkeypatch):
    monkeypatch.setenv("CRAWL_AUTHORISED", "yes")

    async def no_wait(_seconds):
        return None

    monkeypatch.setattr("crawler.fetch.asyncio.sleep", no_wait)
    blocked = httpx.MockTransport(lambda request: httpx.Response(403, headers={"cf-mitigated": "challenge"}))
    cfg = CrawlConfig(data_dir=tmp_path, rate_per_sec=1000)
    admin.job.make = lambda say: Crawler(cfg, progress=say, transport=blocked)
    assert client.post("/admin/v1/crawl/refresh", headers=AUTH).status_code == 202
    for _ in range(200):
        if not admin.job.running:
            break
        time.sleep(0.05)
    seen = get(client, "crawl")
    assert not seen["running"] and seen["last_live"]["status"] in ("blocked", "error")
    assert any("blocked" in m or "403" in m for m in seen["messages"])


def test_only_one_crawl_at_a_time(client, monkeypatch):
    monkeypatch.setenv("CRAWL_AUTHORISED", "yes")
    admin.job.running = True
    assert client.post("/admin/v1/crawl/refresh", headers=AUTH).status_code == 409


def test_coverage_counts_pages_we_hold(client, tmp_path):
    state = {
        "https://x/a": {"page_type": "faq", "content_hash": "1", "status": "ok", "verified_at": "2026-12-08"},
        "https://x/b": {"page_type": "faq", "status": "known_not_fetched"},
        "https://x/c": {"page_type": "fees", "status": "failed", "last_error": "HTTP 500"},
        "https://x/d.pdf": {"kind": "pdf", "content_hash": "2", "status": "ok"}}
    (tmp_path / "state.json").write_text(json.dumps(state), encoding="utf-8")
    seen = get(client, "crawl")
    assert (seen["held"], seen["known"]) == (1, 3) and seen["failures"][0]["error"] == "HTTP 500"
    assert {"type": "faq", "known": 2, "held": 1} in seen["by_type"]


def test_conflicts_compare_documents_not_formatting():
    v = "AU Value Savings Account"
    facts = [fact(FEES, v, "Annual Fees #", "INR 1,349"), fact("https://x/old-fees", v, "Annual fees", "INR 1349 "),
             fact(FEES, v, "Replacement (lost)", "INR 200"), fact("https://x/old-fees", v, "Replacement", "INR 150"),
             fact("https://x/legacy", v, "Annual Fees", "INR 99", legacy=True)]
    found = admin.conflicts(facts)
    assert [(c["product"], c["label"], len(c["values"])) for c in found] == [(v, "Replacement", 2)]


def test_same_card_with_two_fees():
    facts = [fact(FEES, "AU Royale Savings Account", "Card #", "AU Royale Debit Card"),
             fact(FEES, "AU Royale Savings Account", "Annual Fees #", "INR 499"),
             fact(FEES, "AU Lite Savings Account", "Annual Fees #", "AU Royale Debit Card – INR 1399 <br> AU Gold Debit Card – INR 349"),
             fact(FEES, "AU Value Savings Account", "Card #", "AU Gold"), fact(FEES, "AU Value Savings Account", "Annual Fees #", "INR 349")]
    assert admin.card_fees(facts) == [{"card": "AU Royale", "fees": [
        {"fee": "INR 499", "accounts": ["AU Royale Savings Account"]}, {"fee": "INR 1399", "accounts": ["AU Lite Savings Account"]}]}]


def test_gaps_are_grouped_by_topic(client, tmp_path):
    write(tmp_path / "logs" / "chat-20261214.jsonl", [
        chat("locker rent?", "not_found"), chat("Locker rent?", "not_found"), chat("FD rate", best=0.6), chat("FD rate 1 year"),
        chat("loan fee", dropped=1), chat("cricket", "out_of_scope", best=0.2)])
    write(tmp_path / "logs" / "eval" / "chat-20261214.jsonl", [chat("benchmark", "not_found")])
    seen = get(client, "gaps")
    assert seen["total"] == 4 and seen["requests"] == 6
    assert seen["topics"][0]["topic"] == "Lockers" and seen["topics"][0]["questions"][0]["count"] == 2
    assert {t["topic"] for t in seen["topics"]} == {"Lockers", "Fixed and recurring deposits", "Loans"}


def test_feedback_can_be_marked_and_unmarked(client, tmp_path):
    write(tmp_path / "logs" / "chat-20261214.jsonl", [chat("debit card fee")])
    row = {"at": "2026-12-14T10:01:00+00:00", "request_id": "aaaaaaaaaaaa", "session": "s", "rating": "down", "comment": "wrong"}
    write(tmp_path / "feedback.jsonl", [row])
    item = get(client, "feedback")["items"][0]
    assert item["message"] == "debit card fee" and not item["reviewed"]
    for mark in (True, False, True):
        r = client.post("/admin/v1/feedback/review", headers=AUTH, json={"id": item["id"], "reviewed": mark})
        assert r.status_code == 204 and get(client, "feedback")["items"][0]["reviewed"] is mark
    missing = {"id": "bbbbbbbbbbbb@2026-12-14T10:01:00+00:00", "reviewed": True}
    assert client.post("/admin/v1/feedback/review", headers=AUTH, json=missing).status_code == 404


def test_scorecards_prefer_complete_runs_and_refuse_other_paths(client, tmp_path):
    for name, limit, at in (("answers_v1_dev_1", None, "2026-12-14"), ("answers_v1_dev_2", 5, "2026-12-15")):
        folder = tmp_path / "results" / name
        folder.mkdir(parents=True)
        (folder / "results.json").write_text(json.dumps({"split": "dev", "questions": 1, "at": at, "limit": limit, "systems": {}}))
        (folder / "scorecard.html").write_text(f"<p>{name}</p>")
    assert [r["id"] for r in get(client, "scorecards")["runs"]] == ["answers_v1_dev_1", "answers_v1_dev_2"]
    assert get(client, "scorecards/answers_v1_dev_1")["html"] == "<p>answers_v1_dev_1</p>"
    assert client.get("/admin/v1/scorecards/..%2F..%2Fstate", headers=AUTH).status_code == 404


def test_ops_figures(client, tmp_path):
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    at = lambda days: (now - timedelta(days=days)).isoformat(timespec="seconds")  # noqa: E731
    write(tmp_path / "logs" / "chat-1.jsonl", [
        chat("a", at=at(0), ms=1000), chat("b", at=at(0), ms=3000), chat("c", "error:Timeout", at=at(0), ms=9000), chat("old", at=at(30))])
    seen = get(client, "ops?days=7")
    assert (seen["requests"], seen["errors"], seen["tokens_in"]) == (3, 1, 30)
    assert seen["first_p50"] == 3000 and seen["first_p95"] == 9000 and seen["cost"] == pytest.approx(0.003)


def test_live_shows_breakers_and_answer_slots(client):
    from types import SimpleNamespace

    from api.limits import Breakers, Slots

    breakers = Breakers()
    for _ in range(3):
        breakers["glm"].record(False)
    app.state.assistant = SimpleNamespace(breakers=breakers, slots=Slots(8))
    try:
        assert get(client, "live") == {"breakers": {"glm": "open"}, "answers_now": 0, "answers_limit": 8,
                                       "spend_today": None, "spend_limit": None}
    finally:
        del app.state.assistant
