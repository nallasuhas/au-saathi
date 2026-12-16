"""Offline tests. Run: python -m pytest eval/tests -q"""
from __future__ import annotations

from collections import Counter

import json

from eval.datasets.make_retrieval_v0 import rows
from eval.retrieval_eval import DATASET, score


def hit(url, text="", kind="text"):
    return {"url": url, "text": text, "kind": kind}


def question(urls, context=None, category="faq"):
    return {"gold_urls": urls, "gold_context": context, "category": category}


def test_any_gold_page_counts_for_a_normal_question():
    s = score(question(["a", "b"]), [hit("x"), hit("b"), hit("a")])
    assert s == {"recall@1": 0.0, "recall@5": 1.0, "mrr": 0.5}
    assert score(question(["a"]), [hit("x")] * 20) == {"recall@1": 0.0, "recall@5": 0.0, "mrr": 0.0}


def test_fee_question_needs_the_right_table():
    q = question(["fee"], ["Value > Debit Card"], "fees")
    hits = [hit("fee", "Royale > Debit Card", "table"), hit("fee", "Value > Debit Card"), hit("fee", "Value > Debit Card", "table")]
    assert score(q, hits)["mrr"] == 1 / 3


def test_multi_page_recall_is_the_share_found():
    s = score(question(["a", "b"], category="multi_page"), [hit("a"), hit("x")])
    assert s == {"recall@1": 0.5, "recall@5": 0.5, "mrr": 1.0}


def test_dataset_file_matches_source_and_quotas():
    saved = [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines()]
    assert saved == rows()
    lang, cat, split = (Counter(r[k] for r in saved) for k in ("lang", "category", "split"))
    assert len(saved) >= 60 and lang["hinglish"] >= 15 and lang["hi"] >= 10
    assert cat["typo"] >= 5 and cat["fees"] + cat["rates"] >= 10
    assert 0.15 <= split["hidden"] / len(saved) <= 0.25
