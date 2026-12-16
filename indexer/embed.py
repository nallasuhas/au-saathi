"""Embeddings: a hosted model, or a local one on CPU (works offline).

On the dev questions the hosted model alone found a correct page in the top 5 for 96%,
against 89% for local e5 with question rewriting and a reranker, and it needs no laptop memory.
"""
from __future__ import annotations

import os
import time
from concurrent import futures

import crawler.config  # noqa: F401  (loads .env into the environment)

DEFAULT_MODEL = "intfloat/multilingual-e5-base"
HOSTED_MODEL = "Qwen/Qwen3-Embedding-8B"
HOSTED_DIMENSIONS = 1024  # the model is trained so that its first dimensions work alone
_HOSTED_TASK = "Instruct: Given a bank customer question, retrieve the website passage that answers it\nQuery: "


def model_name() -> str:
    return os.environ.get("EMBED_MODEL") or DEFAULT_MODEL


class Embedder:
    def __init__(self, name: str | None = None):
        from sentence_transformers import SentenceTransformer  # slow import, only when needed

        self.name = name or model_name()
        # Half precision halves memory (about 0.6 GB instead of 1.1 GB for e5-base).
        self.model = SentenceTransformer(self.name, device="cpu", model_kwargs={"dtype": "bfloat16"})
        # E5 models are trained with these markers and lose accuracy without them.
        e5 = "e5" in self.name.lower()
        self._query, self._passage = ("query: ", "passage: ") if e5 else ("", "")

    def passages(self, texts: list[str], progress: bool = False):
        return self.model.encode([self._passage + t for t in texts], batch_size=8, normalize_embeddings=True,
                                 show_progress_bar=progress)

    def query(self, text: str):
        return self.model.encode(self._query + text, normalize_embeddings=True)

    def queries(self, texts: list[str]):
        return [self.query(t) for t in texts]

    def truncated(self, texts: list[str]) -> int:
        """How many passages are longer than the model can read."""
        limit = self.model.max_seq_length
        ids = self.model.tokenizer([self._passage + t for t in texts], truncation=False, verbose=False)["input_ids"]
        return sum(len(i) > limit for i in ids)


class HostedEmbedder:
    def __init__(self, name: str = HOSTED_MODEL):
        from api.llm import LLM

        self.name = name
        self._llm = LLM()
        self._pool = futures.ThreadPoolExecutor(max_workers=48)
        self._cache: dict = {}

    def _embed(self, texts: list[str], timeout: float):
        import numpy as np

        v = np.asarray(self._llm.embed(texts, self.name, timeout), dtype="float32")[:, :HOSTED_DIMENSIONS]
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    def passages(self, texts: list[str], progress: bool = False):
        import numpy as np

        return np.vstack([self._embed(texts[i:i + 32], 60) for i in range(0, len(texts), 32)])

    def queries(self, texts: list[str]):
        """Vectors for customer questions. Repeated questions come from memory."""
        import numpy as np

        missing = [t for t in dict.fromkeys(texts) if t not in self._cache]
        if missing:
            vectors = dict(zip(missing, self._fastest([_HOSTED_TASK + t for t in missing])))
            if len(self._cache) > 2000:
                self._cache.clear()
            self._cache.update(vectors)
            return np.vstack([vectors[t] if t in vectors else self._cache[t] for t in texts])
        return np.vstack([self._cache[t] for t in texts])

    def _fastest(self, prompts: list[str]):
        """The same call takes 0.3 to 11 seconds on Nebius, and a customer is waiting.

        So send it twice, repeat it every 0.4 s, and use the first reply. Measured on 12 questions:
        median 0.37 s, slowest 1.1 s. One call costs about a millionth of a dollar.
        """
        calls = [self._pool.submit(self._embed, prompts, 6)]
        error: BaseException | None = None
        for wait in (0.4, 0.4, 0.4, 0.4, 2.0):
            calls.append(self._pool.submit(self._embed, prompts, 6))
            end = time.monotonic() + wait
            while calls:
                done, _ = futures.wait(calls, max(0.0, end - time.monotonic()), futures.FIRST_COMPLETED)
                if not done:
                    break  # late: ask again
                for call in done:
                    error = call.exception()
                    if error is None:
                        return call.result()
                    calls.remove(call)
        raise error or TimeoutError("embedding API is too slow")

    def query(self, text: str):
        return self.queries([text])[0]

    def truncated(self, texts: list[str]) -> int:
        return 0  # reads about 40,000 tokens, far more than any chunk


def make_embedder(name: str | None = None) -> Embedder | HostedEmbedder:
    name = name or model_name()
    return HostedEmbedder(name) if name.startswith("Qwen/Qwen3-Embedding") else Embedder(name)
