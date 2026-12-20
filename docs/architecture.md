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
- **A backup model.** The answer model is asked again twice if it is slow (`api/hedge.py`). If it has said nothing after
  8 seconds, or every attempt failed, `ANSWER_FALLBACK_MODEL` (DeepSeek-V4-Pro, a different model family) answers, through the
  same Numbers Guard. If that fails too, the customer gets a short apology with the helplines in their language, never an
  error page or a half-checked answer. The router already falls back to rules in code when its model fails (`router.fallback`).
- **Rate questions without a tenure** ("What is the FD rate?") get the best regular and senior citizen rates with their
  tenures and the full range, worked out in code from every row of AU's rate tables (`api/extremes.py`), then one question
  back: which tenure, and is the customer a senior citizen. A question that names a tenure gets that tenure's row.

## What is AI and what is code

We use a model where language is messy (Hinglish, typos, follow-ups, writing the answer) and plain code where a mistake would
be costly and a rule can be exact (secrets, emergencies, table lookups, checking figures). Each part is measured on the
153-question benchmark ([evaluation.md](evaluation.md)) against two baselines: **keyword links**, a rules-only site search with
no model, and **plain RAG**, the same index and answer model with none of our code checks.

| Step | Model or code | Why | How it is measured |
|---|---|---|---|
| **Answer path** | | | |
| Input guard: mask OTP, PAN, card and account numbers; spot prompt injection (`api/guard.py`) | Code (patterns) | Must work every time and before any model sees the text | `api/tests`; attack questions in the benchmark ([threat-model.md](threat-model.md#adversarial-test-results)) |
| Urgent cases: lost card, fraud, shared OTP, complaint (`api/router.py`, fixed replies in `api/replies.py`) | Code (rules), replies quoted from AU's pages | No wait for a model and the same official steps every time | Secure-channel questions (10) in the benchmark |
| Router: what kind of message, the question in full, the parts of a comparison (`api/chat.py`, `api/router.py`) | Model (GLM-5.3-Flash) | Hinglish, typos and follow-ups do not fit rules. If the model fails or is slow, a code fallback routes it | Ambiguous, advice, out-of-scope and follow-up questions; plain RAG has no router |
| Answer language and script (`api/script.py`) | Code | The question's script decides; a reply in the wrong one is asked for again | Results by language in [evaluation.md](evaluation.md) |
| Search (`indexer/`) | Model (Qwen3-Embedding-8B vectors) plus code (product tables, keyword fallback) | Meaning-based search finds Hindi and Hinglish questions that keywords miss | Retrieval benchmark: Recall@5 0.97, against 0.71 for our first keyword-plus-local-vector version |
| Deposit tenure row, highest or lowest rate, and the best-rates summary when no tenure is given (`api/tenure.py`, `api/extremes.py`) | Code (table lookup) | Picking a row and comparing numbers is exact in code and error-prone in a model | Fees-and-rates questions (30) |
| Writing the answer with citations (`api/chat.py`) | Model (GLM-5.3-Flash; DeepSeek-V4-Pro for comparisons and multi-page answers, and as the backup when GLM stalls) | Natural answers in three languages from several passages | Answer-correct and citation accuracy, against plain RAG |
| Numbers Guard (`api/numbers_guard.py`) | Code | A figure is shown only if the cited passage contains it | Unbacked claims 2.4%, against 4.0% for plain RAG; planted fake passages resisted 3 of 3, against 2 of 3 |
| **Content pipeline** | | | |
| Fetching, HTML and PDF extraction, de-duplication (`crawler/`) | Code | Exact, repeatable, polite | `crawler/tests` |
| Passages and table facts (`indexer/chunking.py`) | Code | Keeps each table row with its headings so figures stay findable | `indexer/tests`; retrieval benchmark |
| Stale and conflicting content (`crawler/crawl.py` `freshness_flags`, `api/admin.py` `conflicts`) | Code | Dates and figures compared exactly; every flag shows the pages behind it | `api/tests/test_admin.py`; the dashboard's freshness page |
| **Grading** | | | |
| Judge (`eval/judge.py`) | Model (`openai/gpt-oss-120b`, a different family from our answer models) | Grades 153 answers in three languages the same way each time | Every miss read by hand in [evaluation.md](evaluation.md); the judge is not perfectly stable, and a two-person rating kit is in `eval/human/` |

**Overall:** right behaviour 93% for AU Saathi, 71% for plain RAG and 24% for keyword links (development set, 122 questions).
On the 31 held-back questions, which we never tuned on, AU Saathi scored 87%. That is the fairer figure, because we tuned on
the development set. Where we are unsure, the assistant says so: "couldn't find" with the official helpline, instead of a guess.

See [api.md](api.md), [ingestion.md](ingestion.md), [evaluation.md](evaluation.md), [threat-model.md](threat-model.md)
and [operations.md](operations.md) for details.
