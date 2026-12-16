# Third-party models, data, services and libraries

Checked on 16 Dec 2026. Model licences come from each model's Hugging Face page (card and metadata). Library licences come
from the installed package metadata (`importlib.metadata` for Python, each package's `package.json` for npm).
Versions are the ones installed on the development laptop.

## Models

| Model | Used for | Where it runs | Licence (as stated on its card) |
|---|---|---|---|
| zai-org/GLM-5.3-Flash | Routing, question rewrite, answers | Nebius Token Factory | MIT |
| deepseek-ai/DeepSeek-V4-Pro-0813 | Answers to comparison questions | Nebius Token Factory | MIT |
| Qwen/Qwen3-Embedding-8B | Search embeddings (default) | Nebius Token Factory | Apache-2.0 |
| openai/gpt-oss-120b | Grading the benchmark only, never answers customers | Nebius Token Factory | Apache-2.0 |
| intfloat/multilingual-e5-base | Offline embedding option | Local | MIT |
| cross-encoder/mmarco-mMiniLMv2-L12-H384-v1 | Re-ranking, offline option only (off in the default setup) | Local | Apache-2.0 |

The re-ranker was trained on mMARCO (`unicamp-dl/mmarco`, which states Apache-2.0). mMARCO is a translation of MS MARCO,
which has its own terms of use. We have not checked those, and the re-ranker is not used in the default setup.

## Data and services

| Item | Use | Terms |
|---|---|---|
| www.au.bank.in public pages (saved 8 and 16 Dec 2026, 303 documents) | The only source of answers | AU Small Finance Bank's content, used for the AUreka hackathon. Pages saved by people from a browser while Cloudflare blocks our crawler (which runs at about 1 request per second, following robots.txt). Not redistributed: the `data/` folder is not in the repository |
| Nebius Token Factory | Hosted model API | Nebius terms of service. Prompts contain the customer's question and public AU passages. Secrets are masked before any model call |
| Chrome speech recognition (Web Speech API) | Optional voice input in the widget | Provided by the browser. Chrome may send the audio to Google's servers for recognition. See threat-model.md |

## Python libraries (requirements.txt)

| Package | Version | Licence |
|---|---|---|
| httpx | 0.29.0 | BSD-3-Clause |
| beautifulsoup4 | 4.15.0 | MIT |
| lxml | 6.2.1 | BSD-3-Clause |
| pdfplumber | 0.11.11 | MIT |
| openai (client library) | 3.69.0 | Apache-2.0 |
| fastapi | 0.168.1 | MIT |
| uvicorn | 0.57.0 | BSD-3-Clause |
| sentence-transformers | 6.3.0 | Apache-2.0 |
| lancedb | 0.42.1 | Apache-2.0 |
| pyarrow | 26.0.1 | Apache-2.0 |
| pytest (tests) | 9.2.0 | MIT |
| reportlab (test fixtures) | 5.1.3 | BSD |
| locust (load tests) | 2.48.0 | MIT |

Their own dependencies are installed by pip and are not listed here.

## npm packages

| Package | Version | Licence | Used in |
|---|---|---|---|
| lit | 3.3.3 | BSD-3-Clause | widget (shipped to the browser) |
| react, react-dom | 19.3.1 | MIT | admin dashboard (shipped to the browser) |
| vite | 8.4.3 | MIT | build, widget and dashboard |
| typescript | 7.0.2 | Apache-2.0 | build |
| vitest | 5.1.2 | MIT | widget tests |
| happy-dom | 21.0.4 | MIT | widget tests |
| playwright-core | 1.66.0 | Apache-2.0 | browser tests |
| axe-core | 4.14.1 | MPL-2.0 | accessibility checks in tests, not shipped |
| @types/react, @types/react-dom, @types/node | 19.3.4, 19.3.0, 26.6.12 | MIT | type checking |

Only lit, react and react-dom reach visitors' browsers. Everything else is used for building and testing.
