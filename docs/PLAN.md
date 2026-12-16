# AU Saathi build plan (summary)

Full plan with diagrams: https://claude.ai/artifact/L7tkwAzSs6r5BMA2YE7vr5

## Scoring (organiser brief, section 8)

| Area | Weight |
| --- | --- |
| Answer quality, grounding, citation accuracy | 30% |
| Customer experience, accessibility, innovation | 20% |
| Security, privacy, responsible AI | 15% |
| Scalability, reliability, cloud architecture | 15% |
| Ease of website integration | 10% |
| Evaluation rigour and evidence | 5% |
| Cost efficiency and maintainability | 5% |

The bank may also apply minimum thresholds for security, accuracy, compliance and completeness.

## Schedule (IST)

| Day | Gate at end of day |
| --- | --- |
| Mon 14 Dec (tonight) | Roles assigned; API contract and chunk format agreed; LLM API key chosen; Round 3 infrastructure request sent; full crawl running from the laptop |
| Tue 15 Dec | Index built; question typed in the widget gets a cited answer from the deployed API |
| Wed 16 Dec | Follow-ups, Hindi and Hinglish, can't-find, basic guards, crawl dashboard; first full eval run. **Every must-have works in a basic form.** |
| Thu 17 Dec | Numbers Guard, conflict radar, intent router, voice; full 600-question set, hidden split locked |
| Fri 18 Dec | Fixes driven by eval failures; load test; human eval; widget npm package |
| Sat 19 Dec | **Feature freeze 6 PM**; final hidden-split run; demo video; reports |
| Sun 20 Dec | Docs, deck, submission done by 6 PM (deadline 11:59 PM) |
| 21 to 27 Dec | If shortlisted: daily red-team, demo rehearsal, keep deployment up |
| 28 Dec | Grand Finale, Jaipur |

## Roles

| Role | Owns |
| --- | --- |
| A. Data and index | crawler/, data/ |
| B. Answer engine | api/ |
| C. Frontend and voice | widget/, admin/ |
| D. Eval, safety and infra | eval/, infra/, most of docs/ |

## Tonight's first tasks

- [ ] Everyone: pick roles, agree the API contract (`docs/api-contract.md`) and chunk schema
- [ ] D: decide the answer-model API key for this round; send the infrastructure request to support@hackerearth.com
- [ ] A: start the polite full crawl of the 3,398 sitemap URLs plus linked fee PDFs; save raw HTML/PDF to `data/raw/`
- [ ] B: FastAPI skeleton with a stub /v1/chat that streams a fixed cited answer
- [ ] C: widget skeleton that renders the stub stream on a local test page
- [ ] D: turn `../site-audit/au-faq.csv` (207 usable Q&A pairs) into `eval/datasets/faq_seed.jsonl`
