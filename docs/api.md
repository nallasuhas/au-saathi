# Answer API

FastAPI service in `api/`. Start it with `python -m uvicorn api.main:app --port 8000`.
The full machine-readable description is [api/openapi.json](api/openapi.json). Regenerate it with:

```powershell
.venv\Scripts\python -c "import json; from api.main import app; json.dump(app.openapi(), open('docs/api/openapi.json', 'w'), indent=1)"
```

## Public endpoints (used by the widget)

| Method and path | Purpose |
|---|---|
| `POST /v1/session` | `{site_key}` with an allowed `Origin`. Returns `{token, expires_in}`, a signed 30-minute token |
| `POST /v1/chat` | `{message, lang?}` with `Authorization: Bearer <token>`. Streams the answer as server-sent events |
| `POST /v1/search` | `{query, limit?}`. Ranked links with snippets, one per page. No language model writes anything |
| `POST /v1/feedback` | `{request_id, rating: "up" or "down", comment?}`. Secrets in the comment are masked before storing |
| `GET /v1/health` | Index version, models in use, and fixed replies whose source page changed |

### Chat events
`POST /v1/chat` returns `text/event-stream` with these events, in order:

| Event | Data |
|---|---|
| `meta` | `{route, lang}`. `route` is `info`, `secure`, `advice`, `out_of_scope`, `ambiguous`, `not_found`, `blocked`, or a fixed rule such as `lost_debit_card`, `fraud`, `otp_shared`, `failed_transaction`, `complaint` |
| `delta` | `{text}`, a piece of the answer. Only whole sentences that passed the Numbers Guard are sent |
| `citations` | `{citations: [{n, title, url, section, verified_at, source}]}`. `n` matches the `[n]` marks in the text |
| `done` | `{request_id, route, lang, first_words_ms, total_ms, figures_dropped, fallback_used, cost_usd, follow_ups}` (`fallback_used`: the backup model wrote this answer) |

Example:

```
event: meta
data: {"route": "info", "lang": "en"}

event: delta
data: {"text": "The AU Value Savings Account debit card (AU Gold) has an annual fee of INR 349 [1]. "}

event: citations
data: {"citations": [{"n": 1, "title": "Service Fees, Charges & Bank Tarrifs Details", "url": "https://www.au.bank.in/service-fee", ...}]}

event: done
data: {"request_id": "b96549d46b4a", "route": "info", "first_words_ms": 2062, ...}
```

### Errors
| Status | Code | When |
|---|---|---|
| 401 | `session_expired` | Token missing, forged, expired or from another site. The widget starts a new session |
| 403 | `site_not_allowed` | Unknown site key or origin |
| 422 | | Message empty or longer than 1,000 characters |
| 413 | `too_large` | Request body over 16 KB |
| 429 | `too_many_requests` | Rate limit. Has `Retry-After` and a message in English, Hindi and Hinglish |

If a model fails during an answer, the stream still ends normally with an apology and the bank's helpline numbers, and `route` is `error:<kind>`.

## Admin endpoints

All under `/admin/v1/`. They need `Authorization: Bearer <ADMIN_TOKEN>`. The token must be at least 16 characters.
Without one the endpoints answer 503 `admin_off`, a wrong token gets 401, and repeated wrong tokens get 429.

| Method and path | Returns |
|---|---|
| `GET crawl` | Crawl status, coverage by page type, failures, last runs, progress of a running refresh |
| `POST crawl/refresh` | Starts a crawl in the background (202), or 409 if one is running. It contacts www.au.bank.in |
| `GET radar` | Legacy and old pages, past-year campaigns, fee conflicts, cards with different fees |
| `GET gaps` | Questions with no answer or a weak match, grouped by topic |
| `GET feedback`, `POST feedback/review` | Feedback queue, and marking an item as reviewed |
| `GET scorecards`, `GET scorecards/{run}` | Benchmark runs and their HTML scorecard |
| `GET live` | Breaker states, answers being written and their limit, model cost today and its limit |
| `GET ops?days=7` | Requests, latency percentiles, error rate, tokens and cost |
