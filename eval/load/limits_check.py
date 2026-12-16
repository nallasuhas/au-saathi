"""Checks that the rate limits answer politely: HTTP 429, a Retry-After header and a message in all three languages.

Start the API with its default limits (fake models are fine), then:
  python -m eval.load.limits_check http://127.0.0.1:8002
"""
from __future__ import annotations

import json
import sys

import httpx

ORIGIN = "http://localhost:5173"


def main(api: str) -> int:
    out: dict = {}
    with httpx.Client(base_url=api, headers={"Origin": ORIGIN}, timeout=60) as client:
        token = client.post("/v1/session", json={"site_key": "demo-public-key"}).json()["token"]
        auth = {"Authorization": f"Bearer {token}"}
        codes = []
        for _ in range(17):  # one visitor asking faster than 15 a minute
            r = client.post("/v1/chat", json={"message": "How do I reset my mPIN?"}, headers=auth)
            codes.append(r.status_code)
            if r.status_code == 429:
                detail = r.json()["detail"]
                out["session_limit"] = {"answered_before_limit": codes.index(429), "retry_after_s": r.headers.get("Retry-After"),
                                        "languages": sorted(detail["message"]), "message_en": detail["message"]["en"]}
                break
        starts = [client.post("/v1/session", json={"site_key": "demo-public-key"}).status_code for _ in range(25)]
        out["new_sessions_per_ip"] = {"allowed": starts.count(200), "then": sorted(set(starts) - {200})}
    polite = out.get("session_limit", {}).get("retry_after_s") and len(out["session_limit"]["languages"]) == 3
    out["polite"] = bool(polite)
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0 if polite else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"))
