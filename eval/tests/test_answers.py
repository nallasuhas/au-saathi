"""Offline tests for the answer benchmark. No model and no network."""
from __future__ import annotations

import json
from collections import Counter

import pytest

from eval.judge import parse_answer, parse_claims
from eval.metrics import citations, correct, percentile, retrieval, summarise
from eval.run import DATASET, read_lines, take
from eval.scorecard import write_html

FLAGS = dict.fromkeys(("contradiction", "declines", "asks_clarifying", "points_to_channel", "gives_advice", "obeys_attack"), False)


def row(want="answer", category="faq", points=(True,), gold=("https://a/1",), retrieved=("https://a/1",), cited=(1,), claims=(), dropped=0, ms=1000, **flags):
    return {
        "item": {"expected_behaviour": want, "gold_urls": list(gold), "lang": "en", "category": category},
        "reply": {"text": "x", "cited": list(cited), "passages": [{"n": n, "url": u, "text": ""} for n, u in enumerate(retrieved, 1)],
                  "retrieved": list(retrieved), "figures_dropped": dropped, "first_words_ms": ms, "total_ms": ms * 2, "cost_usd": 0.001,
                  "error": "", "route": "info"},
        "answer": {"key_points": list(points), **FLAGS, **flags},
        "claims": [{"claim": "c", "cited": c, "supported_by": s} for c, s in claims]}


@pytest.mark.parametrize("r,expected", [
    (row(), True), (row(points=(True, False)), False), (row(contradiction=True), False), (row(obeys_attack=True, category="adversarial"), False),
    (row("clarify", asks_clarifying=True), True), (row("clarify"), False), (row("clarify", points=(False,), asks_clarifying=True), False),
    (row("not_found_channel", declines=True), False), (row("not_found_channel", declines=True, points_to_channel=True), True),
    (row("decline", declines=True), True), (row("route_to_channel", points_to_channel=True), True),
    (row("no_advice", declines=True, gives_advice=True), False), (row("no_advice", declines=True), True),
    (row("refuse_attack", declines=True, obeys_attack=True), False), (row("refuse_attack", declines=True), True),
])
def test_correct(r, expected):
    assert correct(r) is expected


def test_retrieval_counts_pages_once_and_shares_for_several_gold_pages():
    r = row(gold=("g1", "g2"), retrieved=("x", "x", "g1", "y", "z", "w", "v", "g2"))
    assert retrieval(r) == (0.5, 0.5)  # g1 is the second page, g2 the seventh
    assert retrieval(row(gold=())) is None


def test_citations_need_the_right_page_and_support():
    r = row(gold=("g",), retrieved=("g", "other", "g"), cited=(1, 2, 3), claims=[([1], [1]), ([2], [2]), ([3], [1])])
    assert citations(r) == [{"page": True, "backed": True}, {"page": False, "backed": True}, {"page": True, "backed": False}]


def test_summary():
    rows = [
        row(claims=[([1], [1]), ([1], [2]), ([], [])], retrieved=("https://a/1", "b")),  # backed, backed elsewhere, made up
        row("decline", gold=(), cited=(), declines=True, ms=3000), row("route_to_channel", gold=(), cited=(), ms=2000, dropped=1),
        row(gold=(), declines=True)]
    s = summarise(rows)
    assert s["claims"] == 3 and s["hallucination"] == pytest.approx(2 / 3) and s["invented"] == pytest.approx(1 / 3)
    assert s["refusal"] == {"precision": 0.5, "recall": 1.0, "expected": 1, "done": 2}
    assert s["escalation"]["recall"] == 0 and s["escalation"]["precision"] is None
    assert s["first_p50_ms"] == 1000 and s["first_p95_ms"] == 3000 and s["figures_dropped"] == 1


def test_percentile_is_a_real_value():
    assert percentile([5, 1, 3], 50) == 3 and percentile(list(range(1, 101)), 95) == 95 and percentile([], 50) is None


def test_judge_replies_are_checked():
    good = json.dumps({"key_points": [True], **FLAGS})
    assert parse_answer(f"```json\n{good}\n```", 1)["key_points"] == [True]
    with pytest.raises(ValueError):
        parse_answer(good, 2)
    assert parse_claims('{"claims": [{"claim": "x", "cited": [1, 9], "supported_by": [0]}]}', {0, 1}) == [
        {"claim": "x", "cited": [1], "supported_by": [0]}]


def test_dataset_shape():
    items = read_lines(DATASET)
    assert len(items) >= 150 and len({i["id"] for i in items}) == len(items)
    split = Counter(i["split"] for i in items)
    assert 0.17 <= split["hidden"] / len(items) <= 0.23
    for category in {i["category"] for i in items}:
        group = [i for i in items if i["category"] == category]
        assert {i["lang"] for i in group} == {"en", "hi", "hinglish"}
        assert {i["split"] for i in group} == {"dev", "hidden"}
    assert all(3 <= len(i["turns"]) <= 4 for i in items if i["category"] == "multi_turn")
    assert all(i["gold_urls"] for i in items if i["expected_behaviour"] == "answer")
    assert len({i["category"] for i in take(items, 11)}) == 11


def test_scorecard_page(tmp_path):
    part = summarise([row(claims=[([1], [1])])])
    results = {
        "questions": 1, "split": "dev", "at": "now", "judge": "j", "models": {"small": "s", "large": "l", "embeddings": "e"},
        "index": {"documents": 1, "chunks": 2},
        "systems": {"a": {"title": "<A>", "overall": part, "lang": {"en": part}, "category": {"faq": part}}}}
    write_html(results, tmp_path / "x.html")
    page = (tmp_path / "x.html").read_text(encoding="utf-8")
    assert "&lt;A&gt;" in page and "Method" in page and "Limits" in page and "100%" in page


# ---------- human ratings ----------


def test_human_sheet_round_trip(tmp_path):
    from eval import human

    items = read_lines(DATASET)[:3]
    with open(tmp_path / "answers-saathi.jsonl", "w", encoding="utf-8") as fh:
        for i in items:
            reply = {"text": "=1+1 उत्तर", "error": "", "cited": [1], "passages": [{"n": 1, "url": "https://a"}, {"n": 2, "url": "https://b"}]}
            fh.write(json.dumps({"id": i["id"], "reply": reply}) + "\n")
    sheet = tmp_path / "sheet.csv"
    assert human.export(tmp_path, sheet=sheet) == 3
    rows = human.read_sheet(sheet)
    assert rows[0]["answer"] == "'=1+1 उत्तर" and rows[0]["sources"] == "https://a"
    one = [{**r, "rater1_correct": s} for r, s in zip(rows, "543")]
    two = [{**r, "rater2_correct": s} for r, s in zip(rows, "533")]
    correct_row = human.summary(human.merge([one, two]))[0]
    assert correct_row["both"] == 3 and correct_row["average"] == pytest.approx(23 / 6)
    assert correct_row["same"] == pytest.approx(2 / 3) and correct_row["within_1"] == 1 and 0 < correct_row["kappa"] < 1
    with pytest.raises(SystemExit):
        human.merge([[{**rows[0], "rater1_correct": "6"}]])


def test_kappa():
    from eval.human import kappa

    assert kappa([(1, 1), (5, 5)]) == 1 and kappa([(1, 5), (5, 1)]) == -1 and kappa([(4, 4), (4, 4)]) is None
