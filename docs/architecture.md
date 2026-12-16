# Architecture

AU Saathi answers questions about AU Small Finance Bank's products and services from the bank's public pages,
in English, Hindi and Hinglish, with a citation for every answer. It never sees a customer's account.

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

## Parts

| Part | Folder | What it does |
|---|---|---|
| Crawler | `crawler/` | Reads sitemaps, fetches pages politely, extracts text and tables, keeps history of changes |
| Indexer | `indexer/` | Splits pages into passages, stores table rows as facts, builds the search index |
| Answer API | `api/` | FastAPI service: sessions, rate limits, chat over server-sent events, search, feedback, admin endpoints |
| Widget | `widget/` | Lit web component, installed with one script tag or from npm |
| Admin dashboard | `admin/` | React app for crawl status, stale pages, content gaps, feedback, benchmark scorecards and operations |
| Benchmark | `eval/` | 153 questions, LLM judge, baselines, human rating kit, load tests |

## Main design choices

- **Answers only from AU's pages.** The answer model sees numbered passages and must cite them. A sentence whose
  figure is not in the passage it cites is never shown (Numbers Guard, `api/numbers_guard.py`).
- **Code, not the model, for the risky parts.** Emergencies (lost card, fraud, shared OTP) use fixed rules and fixed replies.
  The right deposit tenure row and the highest or lowest rate are picked in code (`api/tenure.py`, `api/extremes.py`).
- **Language follows the question.** The script of the question decides English, Hindi or Hinglish, and an answer that
  starts in the wrong one is asked for again (`api/router.py`, `api/script.py`).
- **Speed.** Search and a first draft start while the router is still thinking, so the first words usually arrive in about 2 seconds.
- **No customer data.** Secrets and personal numbers are masked before logging or any model call. Questions that need the
  customer's own account go to the app, NetBanking or the helpline.
- **Replaceable models.** One client talks to any OpenAI-compatible provider (Nebius now) or AWS Bedrock (`api/llm.py`).

See [api.md](api.md), [ingestion.md](ingestion.md), [evaluation.md](evaluation.md), [threat-model.md](threat-model.md)
and [operations.md](operations.md) for details.
