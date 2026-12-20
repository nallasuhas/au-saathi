# AU Saathi

**A website assistant for AU Small Finance Bank that answers in English, Hindi and Hinglish, only from AU's own public pages, with a
source for every sentence.** Built for AUreka 2026, UC1 AI Discovery.

**Team ABC:** Suhas N, Harsha Vardhan, Yaswanth, Sai Sankar. This is a hackathon prototype, not an official AU Small Finance Bank service.

![AU Saathi answering an FD rate question with sources](docs/screenshots/widget-desktop.png)

## Demo video and pitch deck

[Watch the demo on YouTube](https://youtu.be/kYv-WkcQsDE) (7 min 49 s), or [download the MP4](https://github.com/nallasuhas/au-saathi/releases/download/v1.0-round3/AU-Saathi-demo.mp4) (94 MB): FD rates with sources, a Hinglish question by voice, read-aloud,
a lost card, questions it declines, and an attempt to make it state a false rate.

[Pitch deck (PDF, 15 slides)](docs/AU-Saathi-pitch.pdf)

## What it does

- **Answers, not links.** "fd pe byaj kitna milega 2 sal ka senior citizen" gets "7.75% p.a., yield 7.98%" with the page it came from and the date that page was checked.
- **Never makes up a figure.** The Numbers Guard checks every rate and fee against the passage it cites; an unbacked figure is removed and the source link shown instead.
- **Stays fresh.** AU revised FD rates on 16 Dec 2026; the change was detected and the new rates were served the same day. The dashboard shows what changed, and where AU's pages disagree with each other.
- **Keeps helping under pressure.** At most 8 answers are written at once; past that, visitors get a "busy" reply. A model that keeps failing is skipped for a minute. When no model can answer, or the daily spend limit is reached, the reply still gives helplines and the best matching AU pages.
- **Knows its limits.** Not on AU's pages: says so and gives the official helpline. Account actions (lost card, fraud, transfers): the right channel, never a claim to have done it. No investment advice. Prompt injection and requests for OTPs or card numbers are refused, and such numbers are masked before anything is logged.
- **Keeps answering when the model stalls.** If the usual answer model is silent for 8 seconds or fails, a second model
  (DeepSeek-V4-Pro) answers, still checked by the Numbers Guard; if both fail, a polite message with the helpline.
- **Reads answers aloud** in an Indian English or Hindi voice, using the browser's own speech; it starts only when the visitor presses the speaker button.
- **Drops into any site** with one script tag or an npm package. About 2 seconds to first words, about USD 0.001 an answer, open-weight models only.

## Results (benchmark of 153 questions, graded against AU's pages)

AU Saathi: final build, 20 Dec 2026. The two comparison systems: 16 Dec.

| | AU Saathi | Plain RAG (same index and model) | Keyword search links |
|---|---|---|---|
| Right behaviour, development set (122) | **93%** (113 of 122; 95% range 87–96%) | 71% | 24% |
| Right behaviour, hidden set (31, run only at milestones, never tuned on) | **87%** (27 of 31; 95% range 71–95%) | | |
| Unbacked claims, development set | 2.4% | 4.0% | |
| First words, median | 2.2 s | 1.2 s | |

During the final run Nebius's embedding service timed out, so 46 of the 122 development answers were searched by keyword only. They are counted as they came.
The ranges are 95% Wilson intervals. The hidden set is small, so its range is wide: only more held-back questions would narrow it, and scoring by two human raters
would check the AI judge's grading.
Every miss is read by hand in [docs/evaluation.md](docs/evaluation.md): most are grading mistakes or places where AU's own pages
disagree. A word-for-word sample of 12 conversations is in [docs/demo-transcript.md](docs/demo-transcript.md).

## How it works

```mermaid
flowchart LR
  subgraph Offline["Offline: ingestion (crawler/, indexer/)"]
    S[Sitemaps and robots.txt] --> C[Crawler<br>1 request a second]
    C --> D[(Stored pages<br>data/docs)]
    D --> K[Chunker<br>text and table rows]
    K --> E[Embeddings<br>Qwen3-Embedding-8B]
    E --> I[(LanceDB index<br>chunks + facts.jsonl)]
  end

  subgraph Online["Online: one question (api/)"]
    W[Widget on au.bank.in<br>widget/] -->|token, then SSE| G[Input guard<br>masks OTP, PAN, card and account numbers;<br>spots prompt injection]
    G --> R{Fixed rules<br>lost card, fraud,<br>OTP shared, complaint}
    R -- urgent --> F[Fixed reply<br>from AU's own pages]
    R -- other --> RT[Router model<br>info, secure, advice,<br>off topic, unclear]
    RT --> Q[Search<br>vector + account tables]
    Q --> T[Code checks<br>tenure row, highest rate]
    T --> A[Answer model<br>streams cited text]
    A --> N[Numbers Guard<br>every figure must be in<br>the cited passage]
    N --> W
    I -.-> Q
  end

  Online --> L[(Logs<br>no raw secrets)] --> AD[Admin dashboard<br>admin/]
```

More in [docs/architecture.md](docs/architecture.md). Admin dashboard: [crawl](docs/screenshots/admin-crawl.png),
[freshness and conflicts](docs/screenshots/admin-radar.png), [content gaps](docs/screenshots/admin-gaps.png),
[feedback](docs/screenshots/admin-feedback.png), [scorecard](docs/screenshots/admin-scorecard.png), [operations](docs/screenshots/admin-ops.png).

## Honest limits

AU's website blocks automated crawling (Cloudflare), and we did not get around it. The index holds 303 documents: 245 from a
read-only site audit on 8 Dec 2026 and 58 that a person saved from a browser on 16 Dec, out of 3,398 known URLs: FAQs, all rate pages, the main savings, deposit, card and app pages, and 6 fee
PDFs. Most loan, insurance and investment pages are missing. The crawler and daily refresh are built and tested and need only AU's
permission. Full list: [docs/limitations.md](docs/limitations.md).

## Controlled testing

Nothing in the demo, the benchmark or the load tests contacts AU's website: they all run on our own machine from the saved pages
in `snapshot/`. Only the crawler fetches from AU, and it stays off until AU authorises crawling (`CRAWL_AUTHORISED=yes` in `.env`; the default
is `no`, and both the crawl command and the dashboard refuse). When on, it sends at most 1 request a second (`CRAWL_RATE_PER_SEC`), follows
`robots.txt`, stops by itself after 10 blocked responses in a row, and does not get around bot protection. Load tests target only
our own API on 127.0.0.1. Every contact we have made with AU's site, with dates:
[docs/threat-model.md](docs/threat-model.md#controlled-testing-no-load-on-aus-systems).

## Quick start: a working demo from a fresh clone (about 10 minutes)

Checked on 17 Dec 2026 from a fresh clone on Windows 11. You need **Python 3.11** (the version we test on), **Node.js 20 or later**
(we use 24), `git`, and a **Nebius Token Factory API key** (answers and embeddings run there; the whole quick start costs under USD 0.01).
AU's site blocks automated crawling, so the repository carries the 303 pages we hold, already extracted to text, in
`snapshot/au-pages-2026-12-16.tar.gz` (0.6 MB). Every command runs from the repository root unless it says `cd`.

**1. Python environment and tests**

| Windows (PowerShell) | Linux or macOS |
| --- | --- |
| `py -3.11 -m venv .venv` | `python3.11 -m venv .venv` |
| `.venv\Scripts\Activate.ps1` | `source .venv/bin/activate` |
| `pip install -r requirements.txt -c constraints.txt` | `pip install -r requirements.txt -c constraints.txt` |
| `python -m pytest -q` | `python -m pytest -q` |

`pytest` runs all 263 Python tests offline (no key, no network) in about 20 seconds. GitHub Actions
runs the same tests, the 16 widget tests and the dashboard build on every push (`.github/workflows/tests.yml`).

**2. Settings.** Copy `.env.example` to `.env` (`copy .env.example .env` on Windows, `cp .env.example .env` elsewhere) and paste your
key after `NEBIUS_API_KEY=`. The models are already filled in. `python -m api.llm_check` gives a test answer.
`.env` is in `.gitignore`; never commit it.

**3. Pages and search index**

```
tar -xzf snapshot/au-pages-2026-12-16.tar.gz      # writes data/docs/ (303 pages); tar is built into Windows 10 and later
python -m indexer build --model Qwen/Qwen3-Embedding-8B   # about 90 seconds, about 380,000 embedding tokens
```

**4. API and widget.** In one terminal (with the venv active):

```
python -m uvicorn api.main:app --port 8000
```

In a second terminal:

```
cd widget
npm install
npm run build
npm test
npm run demo           # open http://localhost:5173/demo/index.html
```

Click **Ask AU Saathi** in the corner and pick "What is the FD rate for 1 year?". The answer streams with numbered sources.
`http://localhost:8000/v1/health` should show 303 documents. Stop both terminals with Ctrl+C. Without a browser:
`python -m eval.chat_demo "What is the FD rate for 1 year?"`.

The admin dashboard, the benchmark and the load test are optional and described below. With only the snapshot the dashboard's crawl
page is empty, because crawl history (`data/state.json`) is not in the repository.

**Rebuilding the snapshot ourselves.** The 303 pages came from a read-only site audit on 8 Dec (`python -m crawler import-audit
--audit-dir <folder>`) and from pages a person saved with Ctrl+S on 16 Dec (`python -m crawler import-saved <folder>`). Those raw
folders (about 480 MB) stay outside the repository; the snapshot is their extracted text. A judge does not need them.

## Project notes

- Prototype due: **20 Dec 2026, 11:59 PM IST**. Grand Finale tentatively 28 Dec, Jaipur, with live testing.
- Submission checklist, deliverable by deliverable: [docs/SUBMISSION.md](docs/SUBMISSION.md).
- The organiser brief and the raw site audit lived beside this repository on the team's machine (`../reference/`, `../site-audit/`) and are not in it.
- Demo: `python -m eval.demo.run_demo` (12 scenes, real models). Screenshots: `node eval/demo/screens.mjs`.

## Third-party content

`snapshot/au-pages-2026-12-16.tar.gz`, the saved benchmark results (`eval/results/`) and the crawler test pages
(`crawler/tests/fixtures/`) contain text from AU Small Finance Bank's public website (www.au.bank.in), © AU Small Finance Bank.

- It is included only so the judges can rebuild the search index and reproduce the evaluation.
- It is not part of this repository's own code, and nothing here gives permission to reuse it.
- It was taken from AU's public pages: 245 in a read-only visit on 8 Dec 2026, and 58 saved by hand in a browser on 16 Dec 2026.
- We will remove it if AU asks.

## Layout

| Folder | Owner role | What lives here |
| --- | --- | --- |
| `crawler/` | A. Data and index | Sitemap crawl, HTML and PDF parsing, de-duplication, chunking, embeddings, daily refresh, conflict and stale detection |
| `api/` | B. Answer engine | FastAPI service: /v1/chat, /v1/search, /v1/feedback, /admin/v1/*; retrieval, guards, Numbers Guard |
| `widget/` | C. Frontend and voice | Web component, script-tag build and npm package, voice input |
| `admin/` | C. Frontend and voice | Admin dashboard: crawl status, conflict radar, content gaps, feedback queue, scorecard |
| `eval/` | D. Eval, safety and infra | Benchmark datasets, harness (`python -m eval.run`), judge, load tests, results |
| `docs/` | everyone | Submission checklist, architecture, API docs, threat model, reports |
| `data/` | A | Crawl output, extracted pages and the search index (not committed; rebuilt by the quick start) |
| `infra/` | D. Eval, safety and infra | Dockerfiles and the API start script; `docker-compose.yml` is at the root |
| `snapshot/` | A | The 303 extracted pages we hold, 0.6 MB, so a fresh clone can build the index |

## Stack

Python 3.11, FastAPI with server-sent events, LanceDB (vector and keyword search, versioned folders), `Qwen/Qwen3-Embedding-8B`
embeddings, GLM-5.3-Flash for routing and answers and DeepSeek-V4-Pro for comparisons (both open-weight, hosted on Nebius Token Factory),
a provider adapter for Amazon Bedrock in the finale, a Lit web component and a React admin. Details: [docs/architecture.md](docs/architecture.md).

No AU infrastructure is provided in Round 3 by default. Finalists get an AWS sandbox (USD 100 budget, ap-south-1 only, SSO credentials, decommissioned 31 Dec); see the organiser's AWS sandbox guide. The containers below run the same way on a laptop or a cloud VM; the AWS design (ECS Fargate or App Runner from the same API image) is a written plan in [docs/operations.md](docs/operations.md#high-availability-and-disaster-recovery-plan-for-the-aws-finale) and is the next step. On AWS: App Runner or ECS Fargate, S3, DynamoDB on-demand, Bedrock on-demand. Avoid NAT gateways, OpenSearch Serverless and EKS.

## Run it in containers (Docker)

The same demo with no Python or Node on the machine, only Docker (tested with Docker Desktop 29.5 on Windows, 17 Dec 2026):

```
copy .env.example .env        # cp on Linux or macOS; then add NEBIUS_API_KEY
docker compose up --build -d
docker compose logs -f api    # first start only: unpacks the snapshot and builds the index, about 2 minutes
```

Open `http://localhost:5173/demo/index.html` once `http://localhost:8000/v1/health` answers. `docker compose down` stops both;
add `-v` to delete the index volume as well.

- `infra/Dockerfile.api`: Python 3.11 slim, runtime packages only (`requirements-api.txt`, no PyTorch), the code and the page snapshot.
  Runs as a non-root user with a health check on `/v1/health`. Image about 260 MB compressed.
- `infra/start-api.sh`: on first start, unpacks the snapshot and builds the index into the `saathi-data` volume; later starts reuse it.
- `infra/Dockerfile.widget`: builds the widget and serves `demo/` and `dist/` with nginx.
- Settings and keys come from `.env` at run time (`env_file`); `.dockerignore` keeps `.env`, `data/` and `node_modules/` out of the
  build, so no key is in any image layer. Both ports are bound to 127.0.0.1 only.

## Models and crawling (beyond the quick start)

`python -m api.llm_check --list` lists the models your key can use. To try others, change `LLM_MODEL_SMALL` and `LLM_MODEL_LARGE`
in `.env`, then run `python -m api.llm_check` for a test answer. Changing `EMBED_MODEL` needs an index rebuild.

Crawl (about 1 hour at 1 request per second). Only once AU allows it: set `CRAWL_AUTHORISED=yes` in `.env` first, otherwise
the command refuses and sends nothing:

```
python -m crawler crawl --limit 20         # trial run first
python -m crawler crawl                    # full run: sitemaps + linked fee PDFs
python -m crawler status                   # last run summary
python -m crawler crawl --skip-fresh-hours 12   # resume after an interruption
```

The live site currently answers the crawler with a Cloudflare check (HTTP 403, seen 14 Dec). Until AU allows the crawler, the index
is built from saved pages: the snapshot in the quick start, or, on the team's machine, the raw saves:

```
python -m crawler import-audit             # offline, reads ../site-audit (not in this repository)
python -m crawler import-saved ../site-audit/manual   # offline: pages a person saved from a browser (Ctrl+S)
```

Those documents carry `source: audit-snapshot-2026-12-08` or `manual-save-2026-12-16`. The other sitemap URLs are listed in
`state.json` as `known_not_fetched`. Output lands in `data/` (raw pages, extracted documents, per-run manifests, `state.json`).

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

Without a token the dashboard stays off. "Refresh now" sends real requests to www.au.bank.in, so it refuses unless
`CRAWL_AUTHORISED=yes` is set, which should happen only once the bank has allowed our crawler. The dashboard runs on one API process; a crawl started there stops if that process stops.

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
| [SUBMISSION.md](docs/SUBMISSION.md) | The 15 required deliverables, where each one is, and the gaps |
