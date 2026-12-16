"""Versioned LanceDB index.

data/index/
  CURRENT                 version in use; point it at an older one to roll back
  <UTC timestamp>/
    chunks.lance/         chunks with vector and full-text indexes
    facts.jsonl           one line per table row
    meta.json             embedding model and build figures
"""
from __future__ import annotations

import json
import logging
import re
import math
import os
import time
from datetime import datetime, timezone
from functools import cached_property
from pathlib import Path
from typing import Any

from crawler.config import PROJECT_ROOT

from .chunking import build_chunks
from .embed import Embedder, HostedEmbedder, make_embedder
from .rewrite import Rewriter
from .ranking import CANDIDATES, DEFAULT, DEFAULT_LOCAL, Ranking, Reranker, fuse

TABLE = "chunks"
log = logging.getLogger("indexer")
_FD = re.compile(r"\bfds?\b|fixed deposit|एफडी|एफ़डी|फिक्स्ड डिपॉज़?िट", re.IGNORECASE)
_FD_RATE = re.compile(r"\brates?\b|interest|byaj|return|ब्याज|दर|रेट", re.IGNORECASE)
_LIVE = "legacy = false"  # applied before ranking, so old fees never take a slot


def index_root() -> Path:
    return PROJECT_ROOT / os.environ.get("INDEX_PATH", "data/index")


def build(docs_dir: Path, root: Path, embedder: Embedder) -> dict[str, Any]:
    import lancedb
    import pyarrow as pa
    from lancedb.index import FTS, IvfFlat

    started = time.monotonic()
    docs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(docs_dir.glob("*.json"))]
    if not docs:
        raise SystemExit(f"No documents in {docs_dir}. Run a crawl or import-audit first.")
    chunks, facts, stats = build_chunks(docs)

    texts = [c["text"] for c in chunks]
    vectors = embedder.passages(texts, progress=True)
    version = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = root / version
    path.mkdir(parents=True)
    with open(path / "facts.jsonl", "w", encoding="utf-8", newline="\n") as fh:
        for f in facts:
            fh.write(json.dumps(f, ensure_ascii=False) + "\n")

    string = pa.string()
    schema = pa.schema([
        *((name, string) for name in ("chunk_id", "doc_id", "url", "title", "page_type")), ("weight", pa.float32()),
        *((name, string) for name in ("section", "kind", "text", "lang", "verified_at", "source")),
        ("legacy", pa.bool_()), ("freshness_flags", pa.list_(string)),
        ("vector", pa.list_(pa.float32(), vectors.shape[1])),
    ])
    table = lancedb.connect(path).create_table(
        TABLE, [{**c, "vector": v.tolist()} for c, v in zip(chunks, vectors)], schema=schema)
    partitions = max(1, int(math.sqrt(len(chunks)) / 2))
    table.create_index("vector", config=IvfFlat(distance_type="cosine", num_partitions=partitions))
    table.create_index("text", config=FTS(stem=True, remove_stop_words=True, ascii_folding=True))

    meta = {
        "version": version, "embed_model": embedder.name, "dimensions": int(vectors.shape[1]),
        "partitions": partitions, "chunks": len(chunks), "table_chunks": sum(c["kind"] == "table" for c in chunks),
        "legacy_chunks": sum(c["legacy"] for c in chunks), "facts": len(facts), **stats,
        "chunks_longer_than_model_input": embedder.truncated(texts),
        "build_seconds": round(time.monotonic() - started, 1),
        "size_mb": round(sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1e6, 1),
    }
    (path / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    # Last step, so CURRENT never names a half-built index.
    tmp = root / "CURRENT.tmp"
    tmp.write_text(version, encoding="utf-8")
    os.replace(tmp, root / "CURRENT")
    return meta


class Searcher:
    def __init__(self, root: Path | None = None, embedder: Embedder | HostedEmbedder | None = None,
                 ranking: Ranking | None = None):
        import lancedb

        root = root or index_root()
        current = root / "CURRENT"
        if not current.exists():
            raise SystemExit("No index yet. Run: python -m indexer build")
        self.path = root / current.read_text(encoding="utf-8").strip()
        self.meta = json.loads((self.path / "meta.json").read_text(encoding="utf-8"))
        self.table = lancedb.connect(self.path).open_table(TABLE)
        # Queries must use the model the index was built with, whatever .env says now.
        self.embedder = embedder or make_embedder(self.meta["embed_model"])
        self.ranking = ranking or (DEFAULT if isinstance(self.embedder, HostedEmbedder) else DEFAULT_LOCAL)
        self._reranker: Reranker | None = None
        self._rewriter: Rewriter | None = None

    def _rewrite(self, query: str) -> str:
        """English search terms, or the customer's own words when the model is missing or down."""
        try:
            if self._rewriter is None:
                self._rewriter = Rewriter(index_root().parent / "cache" / "rewrites.json")
            return self._rewriter(query)
        except Exception as exc:  # search must keep working without the model
            log.warning("Question rewrite skipped: %s", type(exc).__name__)
            return query

    @cached_property
    def products(self) -> list[str]:
        """Account names that have their own tables, longest first."""
        names = set()
        for row in self.table.search().where("kind = 'table'").select(["text"]).limit(100_000).to_list():
            for line in row["text"].splitlines():
                if line.startswith("Table: "):
                    names.update(p.strip() for p in line[7:].split(" > ") if re.match(r"AU .*\bAccount\b", p.strip()))
        return sorted(names, key=len, reverse=True)

    def product_hits(self, query: str, vector, limit: int) -> list[dict]:
        """Passages from the tables the query is clearly about: one account's fees, or FD rates.

        These tables look alike, so similarity alone often returns a neighbour. Works without a vector too.
        """
        name = next((p for p in self.products if p.lower() in query.lower()), None) or misspelt_product(query, self.products)
        if name:
            name = name.replace("'", "''")
            where = f"(text LIKE '%Table: {name} >%' OR text LIKE '% > {name} >%')"
        elif _FD.search(query) and _FD_RATE.search(query):
            where = "(url LIKE '%/fixed-deposit-interest-rates' AND kind = 'table')"
        else:
            return []
        if vector is not None:
            return self.vector_hits(vector, limit, where)
        rows = self.table.search().where(f"{_LIVE} AND {where}").limit(limit).to_list()
        return [{**r, "score": 1.0} for r in rows]

    def vector_hits(self, vector, limit: int = CANDIDATES, where: str = "") -> list[dict]:
        hits = (self.table.search(vector, query_type="vector").distance_type("cosine")
                .nprobes(self.meta["partitions"]).where(f"{_LIVE} AND {where}" if where else _LIVE, prefilter=True).limit(limit).to_list())
        return [{**h, "score": 1 - h["_distance"]} for h in hits]

    def keyword_hits(self, query: str, limit: int = CANDIDATES) -> list[dict]:
        from lancedb.query import MatchQuery

        hits = (self.table.search(MatchQuery(query, "text"), query_type="fts")
                .where(_LIVE, prefilter=True).limit(limit).to_list())
        return [{**h, "score": h["_score"]} for h in hits]

    def search(self, query: str, limit: int = 8, ranking: Ranking | None = None) -> list[dict[str, Any]]:
        ranking = ranking or self.ranking
        question = query
        if ranking.rewrite:
            query = self._rewrite(query)
        vector_hits = self.vector_hits(self.embedder.query(query))
        pool = max(limit, ranking.rerank_pool) if ranking.rerank != "none" else limit
        if ranking.fusion == "vector":
            hits = vector_hits[:pool]
        else:
            hits = fuse(vector_hits, self.keyword_hits(query), pool, query if ranking.fusion == "weighted" else None)
        if ranking.rerank != "none":
            self._reranker = self._reranker or Reranker()
            hits = self._reranker.order(question if ranking.rerank_on == "question" else query, hits,
                                        blend=ranking.rerank == "blend", max_tokens=ranking.rerank_max_tokens)
        return [public(h) for h in hits[:limit]]

    def chunk(self, url: str, title: str | None = None) -> dict[str, Any] | None:
        """The first chunk of one known page, for fixed replies."""
        where = f"url = '{url}'" + (f" AND title = '{title}'" if title else "")
        rows = self.table.search().where(where).limit(50).to_list()
        return public({**min(rows, key=lambda r: r["chunk_id"]), "score": 1.0}) if rows else None


_ACCOUNT_WORD = re.compile(r"\b(?:accounts?|acc?ou?nts?|acnt|a/c|savings?|khata|khaata)\b|खाता|खाते|अकाउंट", re.IGNORECASE)
_GENERIC = {"au", "savings", "saving", "account", "accounts"}


def misspelt_product(query: str, products: list[str]) -> str | None:
    """"vlaue savings acount" means "AU Value Savings Account". Needs a word for an account in the query.

    Every distinctive word of the name must be in the query, or one with a small typo (similarity 0.8 or more).
    """
    from difflib import SequenceMatcher

    if not _ACCOUNT_WORD.search(query):
        return None
    words = [w for w in re.findall(r"[a-z]+", query.lower()) if len(w) >= 4]
    for name in products:
        own = [w for w in re.findall(r"[a-z]+", name.lower()) if w not in _GENERIC]
        if own and all(len(o) >= 4 and any(SequenceMatcher(None, o, w).ratio() >= 0.8 for w in words) for o in own):
            return name
    return None


def public(r: dict[str, Any]) -> dict[str, Any]:
    keys = ("chunk_id", "url", "title", "section", "page_type", "kind", "verified_at", "source", "text")
    return {**{k: r[k] for k in keys}, "score": round(r["score"], 5), "snippet": snippet(r)}


def snippet(row: dict[str, Any], length: int = 240) -> str:
    body = " ".join(row["text"].split("\n\n", 1)[-1].split())  # skip the title and trail prefix
    return body if len(body) <= length else body[:length].rsplit(" ", 1)[0] + "…"
