# Load test, 16 Dec 2026

Locust 2.48 (`eval/load/locustfile.py`). All runs on one Windows laptop (12 logical CPUs), with the API as a single uvicorn
process on the same machine. Simulated visitors open a session, then ask a question every 5 to 15 seconds from a mix of
English, Hindi and Hinglish questions. "First words" and "full answer" are timed by the client, from sending the question.

## 1. Our own stack, with fake models (no model calls, nothing billed)
Started with `SAATHI_FAKE_MODELS=1` (`api/fake.py`). The fake models wait about as long as the real ones did in the
benchmark: routing 0.9 s, embedding 0.25 s, first token 0.7 s. Rate limits were raised for these runs because all
visitors share one IP address. Search, guards, the Numbers Guard and streaming all run for real.

| Visitors | Questions answered | Questions a second | Errors | First words, median / 95th | Full answer, median / 95th |
|---|---|---|---|---|---|
| 5 (light load) | 33 | 0.4 | 0 | 2.8 s / 4.0 s | 3.1 s / 4.3 s |
| 200 (ramped 5 a second, 5 minutes) | 3,995 | 13.4 | 0 | 3.1 s / 4.8 s | 4.0 s / 5.8 s |

At 200 visitors, our own work adds about 0.3 s at the median and 0.8 s at the 95th percentile compared with light load.
Most of the time in both rows is the simulated model wait. One in four questions is Hindi or Hinglish, and the fake answer is
in English, so those are asked twice: that is why even light-load times are above the 1.85 s of simulated waits.
Files: `fake_200_*`, `fake_5_*`.

## 2. Rate limits (default settings)
`python -m eval.load.limits_check` (`limits_check.json`): one visitor got 15 answers, and the 16th question got HTTP 429 with
`Retry-After: 58` and the message "You're sending messages very quickly. Please wait 58 seconds and try again", in English,
Hindi and Hinglish. New sessions from one address stopped at 20 a minute, also with 429.

## 3. Real models: 20 visitors for 2 minutes
Real Nebius models (GLM-5.3-Flash, DeepSeek-V4-Pro, Qwen3-Embedding-8B). Model cost of both runs: about USD 0.08.

| Run | Questions | Failed | First words, median / 95th |
|---|---|---|---|
| Before the fix | 96 | 94 (98%) | 13 s / 21 s |
| After the fix | 117 | 51 (44%) | 9.2 s / 13 s |

**What we found.** When a model call is slow, the API starts a second and third copy of it ("hedging"). With one visitor
that cuts waiting. With 20 at once it multiplied the calls to an already slow provider and, most likely, filled our 64-thread pool, so nearly every answer
timed out. Fix (`api/hedge.py`): at most 8 extra copies in flight across all requests, and a 256-thread pool. Tested in `api/tests`.

**What remains: the model provider.** During the second run, Nebius's GLM model took 4.9 s at the median and 33 s at the
95th percentile per call, against 1.4 s and 3.4 s when the benchmark asked one question at a time. It also returned
server errors (HTTP 5xx). The same shared endpoint was timing out for single questions earlier the same day. At about one
question a second, the hosted model service is the limit, not our server.

**What we would do for the finale (AWS):** reserved model capacity (for example provisioned throughput on Amazon Bedrock,
a provider `api/llm.py` already supports), a second provider as fallback, and a queue that tells visitors when the assistant is busy
instead of letting their requests time out.

## 4. Rerun on 18 Dec, with the cap, circuit breaker and backup model
Same test: 20 visitors, 2 minutes, real models (`real_20_v2*`). Model cost about USD 0.29.

| Run | Questions | Answered | By the backup model | Busy reply | Failed | First words, median / 95th |
|---|---|---|---|---|---|---|
| 16 Dec, after the fix | 117 | 66 | not built | not built | 51 (44%) | 9.2 s / 13 s |
| 18 Dec | 177 | 175 | 2 of the 175 | 2 | **0** | **2.9 s / 6.7 s** |

The provider may also have been less busy on 18 Dec, so not all of the gain is ours. On the same day, with no cap, 10 of 48 answers failed
at 24 at once.

How the cap of 8 was chosen (real models, 18 Dec, no cap, 8 to 48 answers at each level):

| At once | Failed | Backup used | First words, median / 95th |
|---|---|---|---|
| 2 | 0 of 8 | 0 | 3.5 s / 4.0 s |
| 4 | 0 of 8 | 0 | 3.4 s / 4.1 s |
| **8** | 0 of 16 | 0 | 4.1 s / 6.9 s |
| 12 | 0 of 24 | 6 | 4.8 s / 10.2 s |
| 16 | 0 of 32 | 11 | 6.1 s / 13.7 s |
| 24 | 10 of 48 | 3 | 8.8 s / 16.3 s |

## Limits of this test
- One laptop ran both the load generator and the API, so they competed for CPU.
- One API process. Rate-limit counts live in that process; several processes would need a shared store such as Redis.
- Fake answers are short and cite one passage, so real answers do somewhat more Numbers Guard work.
