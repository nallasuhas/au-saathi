"""Load test for the answer API: visitors who open the widget and ask questions.

  Our own stack, with fake models (start the API with SAATHI_FAKE_MODELS=1 and raised RATE_LIMIT_* values):
    locust -f eval/load/locustfile.py --headless -u 200 -r 10 -t 4m --host http://127.0.0.1:8000 --csv eval/load/results/fake
  Real models, small:
    locust -f eval/load/locustfile.py --headless -u 20 -r 2 -t 2m --host http://127.0.0.1:8000 --csv eval/load/results/real

"first words" and "full answer" are timed from the request until the first text and until the end of the stream.
"""
from __future__ import annotations

import json
import os
import random
import time

from locust import HttpUser, between, events, task

ORIGIN = os.environ.get("LOAD_ORIGIN", "http://localhost:5173")
SITE_KEY = os.environ.get("LOAD_SITE_KEY", "demo-public-key")
QUESTIONS = [
    "What is the minimum balance for AU Value Savings Account?",
    "How do I reset my mPIN?",
    "What is the FD rate for 2 years?",
    "debit card annual fee kitna hai AU Digital Savings Account mein?",
    "NEFT ki timing kya hai?",
    "क्रेडिट कार्ड का बिल कैसे भरें?",
    "How do I download my account statement?",
    "Which FD has the highest interest rate?",
]


def record(name: str, started: float, error: Exception | None = None, length: int = 0) -> None:
    events.request.fire(request_type="SSE", name=name, response_time=(time.perf_counter() - started) * 1000,
                        response_length=length, exception=error, context={})


class Visitor(HttpUser):
    wait_time = between(5, 15)  # reading the answer before the next question

    def on_start(self) -> None:
        r = self.client.post("/v1/session", json={"site_key": SITE_KEY}, headers={"Origin": ORIGIN}, name="/v1/session")
        self.token = r.json()["token"] if r.status_code == 200 else None

    @task
    def ask(self) -> None:
        if not self.token:
            self.on_start()
            return
        started = time.perf_counter()
        headers = {"Origin": ORIGIN, "Authorization": f"Bearer {self.token}"}
        with self.client.post("/v1/chat", json={"message": random.choice(QUESTIONS)}, headers=headers, stream=True,
                              name="/v1/chat (headers)", catch_response=True) as r:
            if r.status_code == 429:
                polite = r.headers.get("Retry-After") and "message" in r.json().get("detail", {})
                r.success() if polite else r.failure("429 without Retry-After or message")
                record("chat: rate limited", started)
                return
            if r.status_code != 200:
                r.failure(f"HTTP {r.status_code}")
                return
            r.success()
            first, size, event, route = None, 0, "", ""
            try:
                for line in r.iter_lines(decode_unicode=True):
                    size += len(line or "")
                    if line.startswith("event: "):
                        event = line[7:]
                    elif line.startswith("data: ") and event == "delta" and first is None:
                        first = time.perf_counter()
                        record("chat: first words", started)
                    elif line.startswith("data: ") and event == "done":
                        route = json.loads(line[6:]).get("route", "")
            except Exception as exc:  # the stream broke off
                record("chat: full answer", started, exc)
                return
            failed = RuntimeError(f"route {route}") if route.startswith("error") or first is None else None
            record("chat: full answer", started, failed, size)
