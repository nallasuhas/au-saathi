# Operations

## Monitoring and dashboards
The admin dashboard (`admin/`, see the README) reads the same files the API writes:

| Tab | Shows |
|---|---|
| Crawl | Last successful update, last run, failures, coverage (303 of 3,398 known pages), a refresh button with live progress, and a clear notice when the website blocks the crawler |
| Freshness and conflicts | Legacy and old pages, past-year campaigns, fee conflicts between documents, cards with different fees |
| Content gaps | Questions answered "couldn't find" or from weak matches, grouped by topic |
| Feedback | Thumbs up or down with comments, with a review queue |
| Scorecard | The latest benchmark results |
| Operations | Questions, first-words and full-answer latency (median and 95th percentile), error rate, tokens and cost per answer, by kind of reply |

`GET /v1/health` returns the index version, the models in use, and any fixed reply whose source page has changed since it was written.

## Logging
- One JSON line per question in `data/logs/chat-<date>.jsonl`: time, a hashed session id, the masked question and its
  English rewrite, route, language, latency of each stage, tokens and cost per model call, citations, and how many figures the Numbers Guard stopped.
- OTPs, PINs, card, account, Aadhaar, PAN, phone numbers and e-mail addresses are masked **before** anything is logged.
  Raw answers are not logged, only their citations.
- Model usage (token counts only) goes to `data/llm_usage.jsonl` for cost tracking.
- Benchmark and load-test traffic is logged separately (`data/logs/eval/`, `data/logs/load*/`), so it never mixes with real figures.

## Alerting (planned for AWS, not built)
| Alert | Threshold |
|---|---|
| Error replies | above 2% of questions over 10 minutes |
| First words, 95th percentile | above 6 s over 10 minutes |
| Model provider errors or timeouts | above 5% over 5 minutes |
| Crawl | no successful refresh for 3 days, or a "blocked" run |
| Spend | daily model cost above budget |
| Fixed replies out of date | any, from `/v1/health` |

## Cost per answer
Measured on the 122 development questions, asked one at a time: **about USD 0.0009 per answer** in model costs. The routing
and answer models cost USD 0.15 per million input tokens and 0.50 per million output tokens (GLM-5.3-Flash), and comparisons use
DeepSeek-V4-Pro (1.32 and 3.96). An answer uses about 2,600 tokens, mostly passages. Embeddings add less than USD 0.00002.
At 10,000 questions a day that is about USD 9 a day in model costs. Fixed replies (lost card, fraud, OTP shared) cost nothing.

## Scaling
- The API keeps no state apart from rate-limit counters and short conversation memory, so it can run as several copies
  behind a load balancer once those move to a shared store (DynamoDB or Redis).
- **Load test** (`eval/load/results/REPORT.md`): with fake models, one process served 200 simulated visitors (13 questions a second)
  with no errors, adding about 0.3 s at the median. With the real hosted models, 20 visitors made the shared model service slow
  down sharply and return errors. **The model provider is the bottleneck**, so the finale needs a less shared model endpoint.
- **When the model provider stalls,** the answer is handed to a backup model after 8 seconds of silence (`ANSWER_FALLBACK_MODEL`,
  `FALLBACK_WAIT_S`). Each use is logged (`fallback_used` in the chat log) and counted on the dashboard's Operations tab
  ("Backup model used"). Tested on 17 Dec 2026 with the usual model switched off: cited answers from the backup, first words in about 5 s.
- The search index (LanceDB, about 750 passages) is a local folder and is read-only while serving, so each copy can have its own.

## High availability and disaster recovery (plan for the AWS finale)
Finalists get an AWS sandbox in ap-south-1 with a USD 100 budget, so the plan uses on-demand, pay-per-use services and avoids
NAT gateways, OpenSearch and Kubernetes. It is a plan: nothing is deployed on AWS yet.

**What exists today:** container images for the API (`infra/Dockerfile.api`) and the widget demo (`infra/Dockerfile.widget`),
run together by `docker-compose.yml` (README, "Run it in containers"). Tested locally on 17 Dec 2026: build, first start with index
build, a cited answer through the widget, restart reusing the index. The AWS steps below deploy the same API image; what is still
to write is the deployment code (task definition, load balancer, S3 index sync) and the move of state out of the container.

- **Compute:** API containers on ECS Fargate (or App Runner) in two availability zones of ap-south-1 (Mumbai), behind a load balancer
  that handles TLS, health checks (`/v1/health`) and server-sent events.
- **Models:** Amazon Bedrock on demand in the same region (`LLM_PROVIDER=bedrock`, already in `api/llm.py`), with a second provider
  as fallback. Provisioned throughput would remove the slowdown we measured under load, but costs far more than the sandbox budget. If every model fails, the API already ends the answer with the helplines instead of an error page.
- **Index and pages:** built offline, stored in S3 with versioning. Each container loads a version at start, and rollback means
  pointing to the previous version. (Locally the container builds the index on first start into a volume instead.)
- **State:** rate limits and conversation memory in DynamoDB on demand (or Redis). Logs and feedback to CloudWatch Logs and S3.
- **Widget:** static files on CloudFront in pinned version folders, so a bad release is rolled back by changing the version in the script tag.
- **Targets:** recovery time under 30 minutes by redeploying from the container image and the S3 index. Data loss: at most
  the logs of the last few minutes. Nothing customer-specific is stored.
- **Secrets:** AWS Secrets Manager instead of `.env`.
