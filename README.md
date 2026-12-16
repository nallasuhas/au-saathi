# AU Saathi

AI conversational search assistant for the AU Small Finance Bank website (AUreka hackathon, UC1 AI Discovery).

- Prototype due: **20 Dec 2026, 11:59 PM IST** (team target: submit by 6 PM). Grand Finale tentatively 28 Dec, Jaipur, with live testing.
- Full plan: https://claude.ai/artifact/L7tkwAzSs6r5BMA2YE7vr5 (summary in `docs/PLAN.md`)
- Organiser brief and problem sheet: `../reference/`
- Site audit data (3,398 sitemap URLs, 221 FAQ pages): `../site-audit/`

## Layout

| Folder | Owner role | What lives here |
| --- | --- | --- |
| `crawler/` | A. Data and index | Sitemap crawl, HTML and PDF parsing, de-duplication, chunking, embeddings, daily refresh, conflict and stale detection |
| `api/` | B. Answer engine | FastAPI service: /v1/chat, /v1/search, /v1/feedback, /admin/v1/*; retrieval, guards, Numbers Guard |
| `widget/` | C. Frontend and voice | Web component, script-tag build and npm package, voice input |
| `admin/` | C. Frontend and voice | Admin dashboard: crawl status, conflict radar, content gaps, feedback queue, scorecard |
| `eval/` | D. Eval, safety and infra | Benchmark datasets, harness (`make eval`), judge, load tests, results |
| `infra/` | D. Eval, safety and infra | docker compose for local runs, AWS deployment as code, monitoring |
| `docs/` | everyone | Plan, deliverables checklist, architecture, API docs, threat model, reports |
| `data/` | A | Crawl snapshots and index dumps (not committed) |

## Stack

Python 3.11, FastAPI with server-sent events, LanceDB (vector and keyword search, versioned folders), `Qwen/Qwen3-Embedding-8B`
embeddings, GLM-5.3-Flash for routing and answers and DeepSeek-V4-Pro for comparisons (both open-weight, hosted on Nebius Token Factory),
a provider adapter for Amazon Bedrock in the finale, a Lit web component and a React admin. Details: [docs/architecture.md](docs/architecture.md).

No AU infrastructure is provided in Round 3 by default. Finalists get an AWS sandbox (USD 100 budget, ap-south-1 only, SSO credentials, decommissioned 31 Dec); see `../reference/AWS_sandbox_user_guide.pdf`. On AWS: App Runner or ECS Fargate, S3, DynamoDB on-demand, Bedrock on-demand. Avoid NAT gateways, OpenSearch Serverless and EKS.

## Getting started (Windows, from E:\AU\au-saathi)

```
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m pytest crawler/tests -q          # offline tests, no network needed
```

Model key: open `.env`, paste your Nebius key after `NEBIUS_API_KEY=`, then:

```
python -m api.llm_check --list             # lists the models your key can use
```

Pick a small and a large model from that list, put them in `LLM_MODEL_SMALL` and `LLM_MODEL_LARGE`, then run `python -m api.llm_check` for a test answer.

Crawl (about 1 hour at 1 request per second):

```
python -m crawler crawl --limit 20         # trial run first
python -m crawler crawl                    # full run: sitemaps + linked fee PDFs
python -m crawler status                   # last run summary
python -m crawler crawl --skip-fresh-hours 12   # resume after an interruption
```

The live site currently answers the crawler with a Cloudflare check (HTTP 403, seen 14 Dec). Until AU allows the crawler, load the pages saved on 8 Dec:

```
python -m crawler import-audit             # offline, reads ../site-audit
python -m crawler import-saved ../site-audit/manual   # offline: pages a person saved from a browser (Ctrl+S)
```

Those documents carry `source: audit-snapshot-2026-12-08`. The other sitemap URLs are listed in `state.json` as `known_not_fetched`.

Output lands in `data/` (raw pages, extracted documents, per-run manifests, `state.json`).

## Rules

- Never commit secrets. Copy `.env.example` to `.env` locally.
- Only authorised public au.bank.in content. Crawl politely (about 1 request per second, honour robots.txt).
- Never collect real credentials, OTPs, account or card numbers, even in tests.

## Answer API

```
python -m indexer build --model Qwen/Qwen3-Embedding-8B   # hosted search model, about 1 minute
python -m uvicorn api.main:app --port 8000
python -m eval.chat_demo                                  # 8 sample questions; or pass your own
```

- `POST /v1/session` `{site_key}` gives an allowed site a 30-minute token. The calls below need it as `Authorization: Bearer`.
- `POST /v1/chat` `{message, lang?}` streams `meta`, `delta`, `citations` and `done` events.
- `POST /v1/search` `{query, limit?}` returns ranked links without a language model.
- `POST /v1/feedback` `{request_id, rating, comment?}` saves to `data/feedback.jsonl` with secrets hidden.
- `GET /v1/health` shows the index, the models, and any fixed safety reply whose source page has changed.

Order of work: `guard.py` hides secrets, `router.py` sends urgent cases to fixed official steps, `chat.py` searches
and answers, `tenure.py` picks the deposit row, `numbers_guard.py` drops any figure that is not in the cited passage.
Logs are in `data/logs/` with secrets already hidden.

## Website widget

```
cd widget
npm install
npm run build          # dist/au-saathi.js for a script tag, dist/index.js for npm
npm test
npm run demo           # http://localhost:5173/demo/index.html (start the API first)
npm run test:browser   # checks in installed Chrome, and saves docs/screenshots/
```

The demo page shows both ways to install it. Each site must be listed in `WIDGET_ALLOWED_ORIGINS`.
Limits per minute: 15 requests per session, 60 per IP address, 20 new sessions per IP address. Counts are kept in
one process, so running several API processes needs a shared store such as Redis.
`python -m eval.suggestions_check` confirms that every question the widget suggests gets a cited answer.

## Answer benchmark

```
python -m eval.run --split dev              # ours, plain RAG and keyword search links
python -m eval.run --split hidden           # ours only; a final check, so never tune on it
python -m eval.run --split dev --limit 20   # quick look, spread over all categories
```

153 questions in English, Hindi and Hinglish (`eval/datasets/answers_v1.jsonl`), 31 of them held back. They are built only
from pages we hold, and `python -m eval.datasets.make_answers_v1` checks every expected figure and page against those pages.
A model from a different family than our answer models grades the replies; its instructions are in `eval/prompts/`.
Each run writes `results.json` and `scorecard.html` to `eval/results/`, with the method and limits written in.

Human ratings: `python -m eval.human export eval/results/<run>` writes 50 answers to `eval/human/rating_sheet.csv`. Two people
score them alone, following `eval/human/rubric.md`. `python -m eval.human score copy1.csv copy2.csv` gives averages and agreement.

## Admin dashboard

Set `ADMIN_TOKEN` in `.env` (16 characters or more; `.env.example` shows how to make one) and start the API. Then:

```
cd admin
npm install
npm run build
npm start              # http://localhost:5174
npm run test:browser   # needs ADMIN_TOKEN set in the shell too; saves docs/screenshots/admin-*.png
```

Without a token the dashboard stays off. "Refresh now" sends real requests to www.au.bank.in, so press it only once the bank has
allowed our crawler. The dashboard runs on one API process; a crawl started there stops if that process stops.

## Load test

Locust, in `eval/load/`. Results and a short report: [eval/load/results/REPORT.md](eval/load/results/REPORT.md).

```
# Fake models: tests our own stack, costs nothing. Raise the limits, because all visitors share one IP address.
$env:SAATHI_FAKE_MODELS="1"; $env:RATE_LIMIT_IP="1000000"; $env:RATE_LIMIT_START="1000000"; $env:RATE_LIMIT_SESSION="1000"
.venv\Scripts\python -m uvicorn api.main:app --port 8001
.venv\Scripts\locust -f eval/load/locustfile.py --headless -u 200 -r 5 -t 5m --host http://127.0.0.1:8001 --csv eval/load/results/fake_200

# Rate limits answer politely (start the API with default limits first)
.venv\Scripts\python -m eval.load.limits_check http://127.0.0.1:8001
```

A real-model run uses the same command without `SAATHI_FAKE_MODELS`, and set `SAATHI_LOG_DIR=data/logs/load-real` so the test
traffic stays out of the dashboard. 20 visitors for 2 minutes cost about USD 0.04.

## Documents

| Document | Covers |
| --- | --- |
| [architecture.md](docs/architecture.md) | Parts, data flow diagram, design choices |
| [ingestion.md](docs/ingestion.md) | Crawling, cleaning, chunking, refresh, stale and conflicting content |
| [api.md](docs/api.md), [openapi.json](docs/api/openapi.json) | Answer API and admin API |
| [integration.md](docs/integration.md) | Adding the widget to a site, settings, security, versioning |
| [evaluation.md](docs/evaluation.md) | Benchmark method and results |
| [threat-model.md](docs/threat-model.md) | OWASP Top 10 for LLM applications, controls, attack results |
| [operations.md](docs/operations.md) | Monitoring, logging, cost, scaling, AWS high availability and recovery |
| [third-party.md](docs/third-party.md) | Models, services and packages, with licences |
| [limitations.md](docs/limitations.md) | What it does not do yet, and what the figures do not prove |
