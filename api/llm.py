"""One adapter for every answer-model provider.

Round 3 runs on Nebius Token Factory (OpenAI-compatible, open-weight models).
The finale swaps in Amazon Bedrock by changing LLM_PROVIDER in .env; no code
elsewhere should import a provider SDK directly.

Settings (.env):
  LLM_PROVIDER      nebius | openai | gemini | ollama | bedrock
  LLM_MODEL_SMALL   default answer model
  LLM_MODEL_LARGE   comparisons and multi-page answers
  ANSWER_FALLBACK_MODEL  answers when the usual model stalls or fails before its first words
  NEBIUS_API_KEY / OPENAI_API_KEY / GEMINI_API_KEY
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Callable, Iterator

from crawler.config import PROJECT_ROOT, _load_dotenv  # reuse the tiny .env loader

_load_dotenv(PROJECT_ROOT / ".env")

OPENAI_COMPATIBLE = {
    "nebius": ("https://api.tokenfactory.nebius.com/v1/", "NEBIUS_API_KEY"),
    "openai": ("https://api.openai.com/v1/", "OPENAI_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY"),
    "ollama": ("http://localhost:11434/v1/", None),
}


@dataclass
class Usage:
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    first_token_ms: int | None = None
    fallback: bool = False  # answered by ANSWER_FALLBACK_MODEL because the usual model stalled


# These models think before answering unless told otherwise, which costs seconds and can use up
# the whole token limit, leaving an empty reply. Checked on Nebius on 14 Dec 2026.
_FAST_REPLY = {
    "deepseek": {"chat_template_kwargs": {"enable_thinking": False, "thinking": False}},
    "glm-5.3-flash": {"reasoning_effort": "low"},  # the "off" switches do nothing for this one
}


def fast_reply_options(model: str) -> dict:
    return next((o for name, o in _FAST_REPLY.items() if name in model.lower()), {})


# USD per million tokens (input, output), Nebius price list of 14 Dec 2026.
PRICES = {
    "zai-org/GLM-5.3-Flash": (0.15, 0.50),
    "deepseek-ai/DeepSeek-V4-Pro-0813": (1.32, 3.96),
    "Qwen/Qwen3-Embedding-8B": (0.01, 0.0),
    "openai/gpt-oss-120b": (0.15, 0.60),  # grades the benchmark, never answers customers
}


def cost_usd(usage: Usage) -> float:
    price_in, price_out = PRICES.get(usage.model, (0.0, 0.0))
    return (usage.input_tokens * price_in + usage.output_tokens * price_out) / 1e6


USAGE_LOG = PROJECT_ROOT / "data" / "llm_usage.jsonl"


def log_usage(usage: Usage) -> None:
    """Token counts only, never prompts or replies, so spend on the free credit can be tracked."""
    USAGE_LOG.parent.mkdir(parents=True, exist_ok=True)
    row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **asdict(usage)}
    with open(USAGE_LOG, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")


class LLM:
    def __init__(self, provider: str | None = None):
        self.on_spend: Callable[[float], None] | None = None  # the live API counts its daily cost here
        self.provider = (provider or os.environ.get("LLM_PROVIDER") or "nebius").lower()
        self.model_small = os.environ.get("LLM_MODEL_SMALL", "")
        self.model_large = os.environ.get("LLM_MODEL_LARGE", "") or self.model_small
        self.model_fallback = os.environ.get("ANSWER_FALLBACK_MODEL", "")
        if self.provider in OPENAI_COMPATIBLE:
            from openai import OpenAI

            base_url, key_env = OPENAI_COMPATIBLE[self.provider]
            api_key = os.environ.get(key_env, "") if key_env else "ollama"
            if not api_key:
                raise RuntimeError(f"{key_env} is not set. Add it to .env (never commit it).")
            self._client = OpenAI(base_url=os.environ.get("LLM_BASE_URL", base_url), api_key=api_key, timeout=60, max_retries=2)
        elif self.provider == "bedrock":
            import boto3  # finale only

            self._client = boto3.client("bedrock-runtime", region_name=os.environ.get("AWS_REGION", "ap-south-1"))
        else:
            raise ValueError(f"Unknown LLM_PROVIDER {self.provider}")

    def _log(self, usage: Usage) -> None:
        log_usage(usage)
        if self.on_spend:
            self.on_spend(cost_usd(usage))

    def model(self, large: bool = False) -> str:
        m = self.model_large if large else self.model_small
        if not m:
            raise RuntimeError("Set LLM_MODEL_SMALL (and optionally LLM_MODEL_LARGE) in .env")
        return m

    def fallback_for(self, large: bool = False) -> str | None:
        """The model to try when the usual one stalls: a different one, so one outage does not stop both."""
        usual = self.model(large)
        for m in (self.model_fallback, self.model_small, self.model_large):
            if m and m != usual:
                return m
        return None

    def list_models(self) -> list[str]:
        if self.provider == "bedrock":
            import boto3

            b = boto3.client("bedrock", region_name=os.environ.get("AWS_REGION", "ap-south-1"))
            return [m["modelId"] for m in b.list_foundation_models()["modelSummaries"]]
        return sorted(m.id for m in self._client.models.list().data)

    def complete(self, messages: list[dict], large: bool = False, max_tokens: int = 700,
                 temperature: float = 0.1, json_mode: bool = False, model: str | None = None) -> tuple[str, Usage]:
        model = model or self.model(large)
        start = time.monotonic()
        if self.provider == "bedrock":
            system = [{"text": m["content"]} for m in messages if m["role"] == "system"]
            convo = [{"role": m["role"], "content": [{"text": m["content"]}]} for m in messages if m["role"] != "system"]
            resp = self._client.converse(modelId=model, system=system, messages=convo,
                                         inferenceConfig={"maxTokens": max_tokens, "temperature": temperature})
            text = "".join(c.get("text", "") for c in resp["output"]["message"]["content"])
            u = resp.get("usage", {})
            usage = Usage(model, u.get("inputTokens", 0), u.get("outputTokens", 0), int((time.monotonic() - start) * 1000))
            self._log(usage)
            return text, usage
        kwargs = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature}
        if extra := fast_reply_options(model):
            kwargs["extra_body"] = extra
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        resp = self._client.chat.completions.create(**kwargs)
        text = resp.choices[0].message.content or ""
        u = resp.usage
        usage = Usage(model, getattr(u, "prompt_tokens", 0) or 0, getattr(u, "completion_tokens", 0) or 0,
                      int((time.monotonic() - start) * 1000))
        self._log(usage)
        return text, usage

    def stream(self, messages: list[dict], large: bool = False, max_tokens: int = 700,
               temperature: float = 0.1, on_usage: Callable[[Usage], None] | None = None,
               model: str | None = None) -> Iterator[str]:
        """Yield text pieces as they arrive (the answer engine buffers sentences with figures)."""
        model = model or self.model(large)
        start = time.monotonic()
        first: int | None = None
        tokens = (0, 0)

        def finish() -> None:
            usage = Usage(model, *tokens, int((time.monotonic() - start) * 1000), first)
            self._log(usage)
            if on_usage:
                on_usage(usage)

        if self.provider == "bedrock":
            resp = self._client.converse_stream(
                modelId=model,
                system=[{"text": m["content"]} for m in messages if m["role"] == "system"],
                messages=[{"role": m["role"], "content": [{"text": m["content"]}]} for m in messages if m["role"] != "system"],
                inferenceConfig={"maxTokens": max_tokens, "temperature": temperature},
            )
            for event in resp["stream"]:
                if u := event.get("metadata", {}).get("usage"):
                    tokens = (u.get("inputTokens", 0), u.get("outputTokens", 0))
                delta = event.get("contentBlockDelta", {}).get("delta", {}).get("text")
                if delta:
                    first = first or int((time.monotonic() - start) * 1000)
                    yield delta
            finish()
            return
        chunks = self._client.chat.completions.create(
            model=model, messages=messages, max_tokens=max_tokens, temperature=temperature, stream=True,
            stream_options={"include_usage": True}, extra_body=fast_reply_options(model) or None)
        done = False
        try:
            for chunk in chunks:
                if chunk.usage:
                    tokens = (chunk.usage.prompt_tokens or 0, chunk.usage.completion_tokens or 0)
                if chunk.choices and chunk.choices[0].delta.content:
                    first = first or int((time.monotonic() - start) * 1000)
                    yield chunk.choices[0].delta.content
            done = True
        finally:
            if not done and self.on_spend:
                # A slower copy that was stopped reports no tokens but its prompt is still billed: about 4 characters a token.
                self.on_spend(cost_usd(Usage(model, sum(len(m["content"]) for m in messages) // 4, 0, 0)))
        finish()

    def embed(self, texts: list[str], model: str, timeout: float = 30) -> list[list[float]]:
        start = time.monotonic()
        resp = self._client.with_options(timeout=timeout, max_retries=1 if timeout > 10 else 0).embeddings.create(model=model, input=texts)
        self._log(Usage(model, resp.usage.prompt_tokens, 0, int((time.monotonic() - start) * 1000)))
        return [d.embedding for d in resp.data]
