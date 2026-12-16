"""Offline tests, no model download. Run: python -m pytest indexer/tests -q"""
from __future__ import annotations

import json
import re

import numpy as np

from indexer.chunking import CONTACT_TITLE, MAX_CHARS, TABLE_MAX_CHARS, build_chunks, chunk_doc, table_facts
from indexer.embed import Embedder
from indexer.index import Searcher, build
from indexer.ranking import Ranking, Reranker, fuse, keyword_weight
from indexer.rewrite import Rewriter

BASE = "https://www.au.bank.in"


def block(kind, text, section=("Page",), **extra):
    return {"kind": kind, "text": text, "section": list(section), **extra}


def table(rows, headers=("Service", "Charge"), context=("AU Value Savings Account", "Debit Card")):
    return block("table", "unused", ("Fees",), rows=rows, headers=list(headers), context=list(context))


def doc(n, blocks, page_type="faq", **extra):
    return {"doc_id": f"d{n}", "url": f"{BASE}/{page_type}/{n}", "title": f"Title {n}", "page_type": page_type,
            "lang": "en", "verified_at": "2026-12-08", "source": "test", "legacy": False, "freshness_flags": [],
            "blocks": blocks, **extra}


def test_sections_are_merged_then_split_with_title_and_trail():
    blocks = []
    for i in range(6):
        trail = ("Page", f"Part {i}")
        blocks += [block("heading", f"## Part {i}", trail), block("text", f"word{i} " * 100, trail)]
    chunks = chunk_doc(doc(1, blocks))
    assert len(chunks) > 1
    assert all(c["text"].startswith("Title 1\nPage") and len(c["text"]) <= MAX_CHARS for c in chunks)
    body = " ".join(c["text"] for c in chunks)
    assert [body.count(f"word{i}") for i in range(6)] == [100] * 6  # nothing lost, nothing repeated
    assert not any(c["text"].rstrip().splitlines()[-1].startswith("## ") for c in chunks)


def test_long_block_is_split_without_losing_words():
    words = [f"w{i}." for i in range(1500)]
    chunks = chunk_doc(doc(1, [block("list", " ".join(words))]))
    assert all(len(c["text"]) <= MAX_CHARS for c in chunks)
    assert set(re.findall(r"w\d+", " ".join(c["text"] for c in chunks))) == {w[:-1] for w in words}


def test_table_parts_repeat_header_and_labels_and_keep_rows_whole():
    short = chunk_doc(doc(1, [table([["Annual fee", "INR 349"]])], "fees"))
    assert len(short) == 1 and short[0]["kind"] == "table" and short[0]["weight"] == 1.25
    rows = [[f"Service {i} " + "x" * 80, f"INR {i}"] for i in range(60)]
    rows[30][0] = "Very long " + "y" * 3000  # longer than a chunk: kept whole, on its own
    chunks = chunk_doc(doc(1, [table(rows)], "fees"))
    assert len(chunks) > 3
    for c in chunks:
        assert "Table: AU Value Savings Account > Debit Card" in c["text"] and "| Service | Charge |" in c["text"]
        assert len(c["text"]) <= TABLE_MAX_CHARS or "Very long" in c["text"]
    joined = "\n".join(c["text"] for c in chunks).splitlines()
    assert all(joined.count(f"| {a} | {b} |") == 1 for a, b in rows)


def test_facts_cover_every_row():
    facts = table_facts(doc(1, [table([["Annual fee", "INR 349"], ["Reissue", "INR 200"]])], "fees", legacy=True))
    assert [f["cells"] for f in facts] == [["Annual fee", "INR 349"], ["Reissue", "INR 200"]]
    assert facts[0]["context"] == ["AU Value Savings Account", "Debit Card"]
    assert facts[0]["headers"] == ["Service", "Charge"] and facts[0]["legacy"]


def _faq(n):
    contact = ("Q", "Couldn’t find what you’re looking for?")
    return doc(n, [
        block("heading", f"# Question {n}"), block("text", f"Answer number {n}."),
        block("heading", "## Couldn’t find what you’re looking for?", contact), block("text", "Wait time: 4 min", contact),
        block("text", "Banking Services", contact), block("text", "1800 1200 1200", contact),
        block("text", "Forex Card", contact), block("text", "1800 1200 1200", contact),
        block("text", "Customer Care", contact), block("text", "[email protected]", contact),
    ])


def test_boilerplate_is_removed_and_kept_once_as_contact_channels():
    docs = [_faq(n) for n in range(6)] + [doc(9, [block("text", "The only fees page.")], "fees")]
    chunks, _, stats = build_chunks(docs)
    faq = [c for c in chunks if c["page_type"] == "faq"]
    assert len(faq) == 6 and all("Answer number" in c["text"] and "1800" not in c["text"] for c in faq)
    contact = [c for c in chunks if c["title"] == CONTACT_TITLE]
    assert len(contact) == 1 and contact[0]["page_type"] == "support"
    assert "Banking Services\n1800 1200 1200\nForex Card\n1800 1200 1200" in contact[0]["text"]
    assert not any(x in contact[0]["text"] for x in ("Wait time", "protected", "Customer Care"))
    # a single page of its type is never all "boilerplate"
    assert any("The only fees page." in c["text"] for c in chunks) and stats["documents_without_chunks"] == []


def test_fusion_uses_ranks_and_weight():
    hit = lambda cid, weight: {"chunk_id": cid, "weight": weight}
    fused = fuse([hit("blog", 0.7), hit("faq", 1.15)], [hit("blog", 0.7), hit("fee", 1.25)], 2)
    assert [h["chunk_id"] for h in fused] == ["blog", "fee"]


class FakeEmbedder:
    name = "fake"

    def _vec(self, text):
        v = np.array([text.lower().count(w) + 0.01 for w in ("fee", "locker", "balance")], dtype="float32")
        return v / np.linalg.norm(v)

    def passages(self, texts, progress=False):
        return np.stack([self._vec(t) for t in texts])

    def query(self, text):
        return self._vec(text)

    def truncated(self, texts):
        return 0


def test_build_and_search_exclude_legacy_and_keep_old_versions(tmp_path):
    docs_dir, root = tmp_path / "docs", tmp_path / "index"
    docs_dir.mkdir()
    for d in (doc(1, [table([["Debit card annual fee", "INR 349"]])], "fees"),
              doc(2, [table([["Debit card annual fee", "INR 100"]])], "fees", legacy=True),
              doc(3, [block("text", "How to book a locker")])):
        (docs_dir / f"{d['doc_id']}.json").write_text(json.dumps(d), encoding="utf-8")
    (root / "older").mkdir(parents=True)
    meta = build(docs_dir, root, FakeEmbedder())
    assert (root / "CURRENT").read_text() == meta["version"] and (root / "older").exists()
    assert len((root / meta["version"] / "facts.jsonl").read_text(encoding="utf-8").splitlines()) == 2
    searcher = Searcher(root, FakeEmbedder(), Ranking())
    hits = searcher.search("debit card annual fee")
    assert hits[0]["url"].endswith("/fees/1") and "INR 349" in hits[0]["snippet"]
    assert not any(h["url"].endswith("/fees/2") for h in hits)
    searcher.search('locker "what?" (50%) AND: *')  # punctuation from users must not break the search
    searcher.search("डेबिट कार्ड")

    def broken(question):
        raise RuntimeError("model is down")

    searcher._rewriter = broken
    assert searcher.search("debit card annual fee", ranking=Ranking(rewrite=True))[0]["url"].endswith("/fees/1")


def test_e5_models_get_query_and_passage_prefixes(monkeypatch):
    import sys
    import types

    seen = []

    class FakeModel:
        def __init__(self, name, **kwargs):
            pass

        def encode(self, text, **kwargs):
            seen.append(text)

    monkeypatch.setitem(sys.modules, "sentence_transformers", types.SimpleNamespace(SentenceTransformer=FakeModel))
    e5 = Embedder("intfloat/multilingual-e5-base")
    e5.query("locker")
    e5.passages(["A locker page"])
    Embedder("BAAI/bge-m3").query("locker")
    assert seen == ["query: locker", ["passage: A locker page"], "locker"]


def test_weighted_fusion_favours_keywords_for_money_questions():
    assert keyword_weight("debit card annual fee on my value savings account") == 2.0
    assert keyword_weight("एफडी पर कितना ब्याज मिलता है") == 2.0
    assert keyword_weight("lost debit card") == 1.5
    assert keyword_weight("how do I add a new person to send money to") == 1.0
    hit = lambda cid: {"chunk_id": cid, "doc_id": cid, "weight": 1.0}
    assert fuse([hit("v")], [hit("k")], 2, "annual fee")[0]["chunk_id"] == "k"
    part = lambda cid, did: {"chunk_id": cid, "doc_id": did, "weight": 1.0}
    fused = fuse([part("a", "other"), part("b1", "both")], [part("z", "z"), part("b2", "both")], 4, "tell me how this thing works please")
    assert {h["chunk_id"] for h in fused[:2]} == {"b1", "b2"}


def test_reranker_order_and_blend():
    r = Reranker.__new__(Reranker)
    r.model = type("M", (), {"predict": lambda self, pairs, **kw: [len(t) for _, t in pairs]})()
    hits = [{"text": "a"}, {"text": "bbb"}, {"text": "cc"}]
    assert [h["text"] for h in r.order("q", hits, blend=False)] == ["bbb", "cc", "a"]
    assert [h["text"] for h in r.order("q", hits, blend=True)][0] == "bbb"
    assert r.order("q", [], blend=True) == []


def test_rewrites_are_cached_on_disk_and_bad_replies_ignored(tmp_path):
    calls = []

    def model(messages):
        calls.append(messages[-1]["content"])
        return "block lost debit card" if "kho" in messages[-1]["content"] else ""

    cache = tmp_path / "c" / "rewrites.json"
    rewrite = Rewriter(cache, model, "m")
    assert rewrite("card kho gaya") == rewrite("card kho gaya") == "block lost debit card"
    assert rewrite("NACH kya hai") == "NACH kya hai"
    assert Rewriter(cache, model, "m")("card kho gaya") == "block lost debit card"
    assert len(calls) == 2


def _hosted(embed):
    from concurrent.futures import ThreadPoolExecutor

    from indexer.embed import HostedEmbedder

    h = HostedEmbedder.__new__(HostedEmbedder)
    h.name, h._llm, h._pool, h._cache = "m", type("L", (), {"embed": staticmethod(embed)}), ThreadPoolExecutor(8), {}
    return h


def test_late_embedding_request_is_repeated_and_cached():
    import time

    calls = []

    def embed(texts, model, timeout):
        calls.append(texts)
        if len(calls) <= 2:
            time.sleep(1.5)
        return [[2.0, 0.0]] * len(texts)

    h = _hosted(embed)
    start = time.monotonic()
    assert h.query("locker").tolist() == [1.0, 0.0]
    assert len(calls) == 3 and time.monotonic() - start < 1.4
    h.queries(["locker", "locker"])
    assert len(calls) == 3


def test_failing_embedding_api_raises():
    import pytest

    def embed(texts, model, timeout):
        raise ConnectionError

    with pytest.raises(ConnectionError):
        _hosted(embed).query("locker")


def test_misspelt_account_names():
    from indexer.index import misspelt_product

    names = ["AU Salary Account - Value", "AU Royale Savings Account", "AU Value Savings Account", "AU NRO Savings Account"]
    assert misspelt_product("vlaue savings acount ka debit card charge", names) == "AU Value Savings Account"
    assert misspelt_product("royal acount fees", names) == "AU Royale Savings Account"
    assert misspelt_product("value of my FD", names) is None  # no word for an account
    assert misspelt_product("nro acount fees", names) is None  # short names need the exact spelling
