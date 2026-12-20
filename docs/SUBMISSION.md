# Submission checklist

**Team ABC:** Suhas N, Harsha Vardhan, Yaswanth, Sai Sankar

Each of the 15 deliverables in the organiser brief (section 7), and where it is in this repository. Checked against a fresh clone
on 17 Dec 2026: following the [README quick start](../README.md#quick-start-a-working-demo-from-a-fresh-clone-about-10-minutes),
the tests pass, the index builds from `snapshot/`, and the widget demo answers with sources.

**Status:** Done = in the repository and checked. **Partial** = some of it is here; the gap is written out. **Gap** = not in the
repository yet.

| # | Deliverable (brief, section 7) | Where it is | Status |
| --- | --- | --- | --- |
| 1 | Working prototype in a demonstration environment | Runs locally from the [quick start](../README.md#quick-start-a-working-demo-from-a-fresh-clone-about-10-minutes): `python -m uvicorn api.main:app --port 8000`, then `npm run demo` in `widget/` and open `http://localhost:5173/demo/index.html` | **Partial.** Local only: there is no hosted demo address yet. AWS (finalist sandbox) is planned, not deployed |
| 2 | Source code with setup and deployment instructions | This repository; setup in [README.md](../README.md) (Windows and Linux/macOS); `.env.example` for settings; `snapshot/au-pages-2026-12-16.tar.gz` for the pages. Containers: `docker-compose.yml`, `infra/Dockerfile.api`, `infra/Dockerfile.widget`, `infra/start-api.sh` ([README](../README.md#run-it-in-containers-docker)) | **Mostly done.** Local setup and the Docker setup are both checked (17 Dec). Cloud deployment is still a plan: the AWS steps in [operations.md](operations.md#high-availability-and-disaster-recovery-plan-for-the-aws-finale) reuse the API image, but there is no AWS deployment code yet |
| 3 | Embeddable widget, SDK or npm package | `widget/` (Lit web component). Script tag: `widget/dist/au-saathi.js` after `npm run build`. npm package `au-saathi-widget`: `npm pack` in `widget/`. Guide: [integration.md](integration.md). Live example: `widget/demo/index.html` | Done. Not on the public npm registry; installed from the packed file |
| 4 | Architecture and data-flow diagrams | [README.md](../README.md#how-it-works) (Mermaid flow), [architecture.md](architecture.md) | Done |
| 5 | Technology stack, with third-party models, APIs, frameworks and licences | [README.md](../README.md#stack), [third-party.md](third-party.md) | Done |
| 6 | Content-ingestion and refresh approach | [ingestion.md](ingestion.md); code in `crawler/` and `indexer/`; `python -m crawler crawl`, `python -m indexer build` | Done. The live crawl is blocked by AU's Cloudflare check, so the index holds 303 saved pages of 3,398 known URLs ([limitations.md](limitations.md)) |
| 7 | API and integration documentation | [api.md](api.md), [api/openapi.json](api/openapi.json), [integration.md](integration.md) | Done |
| 8 | Evaluation dataset and test methodology | `eval/datasets/answers_v1.jsonl` (153 questions: 122 development, 31 hidden; English, Hindi, Hinglish); judge instructions in `eval/prompts/`; method in [evaluation.md](evaluation.md#method); `python -m eval.run --split dev` | Done |
| 9 | Accuracy, safety, latency, scalability and cost results | Accuracy and latency: [evaluation.md](evaluation.md#final-build-20-dec-2026-the-headline-figures) (final build, 20 Dec) and the run folders in `eval/results/` (each has `scorecard.html`). Safety: [threat-model.md](threat-model.md#adversarial-test-results). Scalability: [eval/load/results/REPORT.md](../eval/load/results/REPORT.md). Cost: [operations.md](operations.md#cost-per-answer) | Done. Human ratings (`eval/human/`) are set up but two-person scoring is not in the repository |
| 10 | Load-testing and concurrent-user results | [eval/load/results/REPORT.md](../eval/load/results/REPORT.md) and its CSV files; `eval/load/locustfile.py` | Done. 200 visitors with fake models, 20 with real models, all on one laptop: not a cloud test |
| 11 | Security threat model and adversarial-testing report | [threat-model.md](threat-model.md) (OWASP Top 10 for LLM applications, controls, attack results) | Done |
| 12 | Monitoring and operational approach | [operations.md](operations.md); admin dashboard in `admin/` ([screenshot](screenshots/admin-ops.png)) | Done. Alerting is planned for AWS, not built |
| 13 | Known limitations and recommended improvements | [limitations.md](limitations.md), [README.md](../README.md#honest-limits) | Done |
| 14 | Recorded demonstration | [Demo video on YouTube, 7 min 49 s](https://youtu.be/kYv-WkcQsDE); [MP4](https://github.com/nallasuhas/au-saathi/releases/download/v1.0-round3/AU-Saathi-demo.mp4) in the GitHub release `v1.0-round3`. In writing: [demo-transcript.md](demo-transcript.md) (12 conversations, word for word, from `python -m eval.demo.run_demo`) and `docs/screenshots/` | Done |
| 15 | Final presentation and live demonstration | Pitch deck: [AU-Saathi-pitch.pdf](AU-Saathi-pitch.pdf) (15 slides); live demo follows the quick start | Deck done; live demo at the finale |

**Controlled testing (organisers' guidance, 17 Dec):** no demo, benchmark or load test contacts AU's site, and the crawler is
off until AU authorises it (`CRAWL_AUTHORISED`, enforced in the crawl command and the dashboard, with tests); when on it is
rate-limited, follows robots.txt and stops when blocked. Details and the dated list of every contact with AU's site:
[threat-model.md](threat-model.md#controlled-testing-no-load-on-aus-systems). Which parts are AI and which are rules, and how each
is measured: [architecture.md](architecture.md#what-is-ai-and-what-is-code).

## Gaps to close before 20 Dec

1. **Hosted demo (1) and AWS deployment code (2):** either deploy the API image to the AWS sandbox and add the deployment files, or say plainly
   in the deck that the demo runs locally and the AWS design is a plan.

## Reproducing it

Python 3.11, Node.js 20 or later, and a Nebius Token Factory key; or only Docker and the key (`docker compose up --build`). The quick start takes about 10 minutes and under USD 0.01 of model
use. Nothing in it contacts au.bank.in.
