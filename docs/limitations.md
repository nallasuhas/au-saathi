# Limitations

What AU Saathi does not do yet, and what our measurements do not prove.

## Content coverage
- **The website blocks our crawler.** Cloudflare refused it on 14 and 16 Dec 2026, and we did not try to get around that. The index
  holds 303 documents saved by people (8 and 16 Dec 2026), out of 3,398 known URLs: 208 of 327 FAQs, all rate pages, the main
  savings, current account, deposit, card and app pages, and 6 fee PDFs. Most loan, insurance and investment product pages are
  still missing, so those questions get "couldn't find" and a link.
  The crawler, change tracking and refresh are built and tested, and need only permission to run.
- **Few PDFs.** 6 fee and policy PDFs are indexed. About 300 more (terms, older schedules, forms) are known but not downloaded.
- **Prices change.** Figures are as of the date shown next to each source. Until a scheduled refresh runs, a changed rate is not picked up.

## Answers
- **No personal data, by design.** It cannot see balances, transactions or application status. It sends those questions to the app,
  NetBanking or the helpline.
- **No advice.** "Which product is best for me" is politely declined. Facts such as which product has the
  highest rate or lowest fee are given.
- **Numbers Guard checks figures, not meaning.** It proves every figure in an answer is in its cited passage, but not that it is
  in the right row or that the surrounding words are right. Code picks the row only for deposit tenures and highest or lowest rates.
- **Hindi has been the weakest language in earlier runs.** In the final run the three are close (development: English 92%, Hindi 92%, Hinglish 95%), but one
  question moves a language by 2 to 3 points.
- **Three languages only:** English, Hindi and Hinglish. Other Indian languages were not tested.
- **Conversation memory is short** (the last few turns, in one process) and is lost when the API restarts.

## Speed and scale
- Answers start in about 2 seconds at the median, but that depends on the shared hosted model service. On 16 Dec it timed out for
  single questions in the morning, and with 20 simultaneous visitors 44% of questions failed. With the cap, backup model and breaker, a
  rerun on 18 Dec had no failures in 177 questions (`eval/load/results/REPORT.md`), but the provider may also have been less busy that day.
  Real traffic needs reserved model capacity.
- The usual and the backup model run on the same provider. If all of it is down, visitors get helplines and links, not answers.
- Rate limits, the answer cap, breakers, the daily spend count and conversation memory live in one process. Several API copies need a shared store such as Redis.

- The embedding service can fail too: on 20 Dec it timed out for about 4 minutes during our final benchmark. Keyword search took over, but two-part
  questions were answered less completely.

## Evaluation
- **Small benchmark.** 153 questions (122 development, 31 held back). One question is worth 3 to 8 points on the held-back set, so differences of a few points are within noise.
- **We tuned on the development set.** Its scores are optimistic. The held-back set is the fairer figure: **87%** (27 of 31; 95% range 71–95%; final build, 20 Dec). One held-back
  question (a107, a misspelt fee question) is no longer a clean test, because a general fix for misspelt account names was made after we saw it fail.
- **An AI model grades the answers** (`gpt-oss-120b`). We checked it by hand on samples and fixed its instructions twice, which
  changed some scores. We report figures under both the old and new rules where it matters ([evaluation.md](evaluation.md)).
  It still misreads some polite refusals. Human rating with two raters is prepared (`eval/human/`) but not yet done.
- **Questions were written by us**, informed by AU's FAQs, not taken from real customer traffic.
- **The load test ran on one laptop**, with the load generator and the API on the same machine.

## Security
- The injection filter matches patterns, so new phrasings can get through. Planted-passage tests and the Numbers Guard are the
  backstop. No penetration test has been done. See [threat-model.md](threat-model.md).
- Voice input uses the browser's speech recognition; Chrome may send audio to Google.
- The admin dashboard uses one shared token and needs single sign-on before production use.
