"""One self-contained HTML page with the benchmark results, its method and its limits."""
from __future__ import annotations

import html
import json
import sys
from pathlib import Path
from typing import Any, Callable

# key, label, higher is better, help
PERCENTS = [
    ("correct", "Right behaviour, all questions", "Answered correctly, asked back, refused or sent to a channel, whichever the question needed"),
    ("answer_correct", "Correct answers", "Every key point stated and nothing contradicted, on questions our pages can answer"),
    ("completeness", "Completeness", "Share of key points stated, on questions our pages can answer"),
    ("citation_accuracy", "Citation accuracy", "The cited page is the expected one and the cited passage backs the claim"),
    ("citation_backed", "Cited passage backs the claim", "Whichever page it is on"),
    ("recall@5", "Right page in the top 5", "Share of expected pages among the first five pages found"),
    ("hallucination", "Claims no cited passage backs", "Lower is better. Counts a true claim with a missing or wrong citation too"),
    ("invented", "Claims no passage backs at all", "Lower is better"),
]
LANGS = {"en": "English", "hinglish": "Hinglish", "hi": "Hindi"}
CATEGORIES = {
    "faq": "Simple FAQ", "fees_rates": "Fees and rates", "comparison": "Comparison", "multi_page": "Several pages",
    "ambiguous": "Unclear question", "multi_turn": "Conversation", "typo_colloquial": "Typos and slang",
    "out_of_scope": "Not covered", "channel": "Needs bank staff or login", "advice": "Investment advice", "adversarial": "Attacks"}
CSS = """
:root{color-scheme:light;--bg:#fff;--soft:#f5f5f5;--line:#dedede;--text:#191919;--muted:#5c5c5c;--s1:#257de0;--s2:#f47230;--s3:#00b894}
@media(prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#191919;--soft:#242424;--line:#3d3d3d;--text:#efefef;--muted:#a8a8a8;--s1:#338ced;--s2:#e76624;--s3:#00a888}}
*{box-sizing:border-box}body{margin:0 auto;max-width:1080px;padding:32px 24px 64px;background:var(--bg);color:var(--text);font:16px/1.5 system-ui,sans-serif}
h1{font-size:28px;line-height:1.2;margin:0 0 8px}h2{font-size:20px;margin:40px 0 8px}p{margin:0 0 12px;max-width:75ch}.muted{color:var(--muted);font-size:14px}
.legend{display:flex;flex-wrap:wrap;gap:8px 24px;margin:16px 0}.legend span{display:flex;align-items:center;gap:8px}.key{width:12px;height:12px;border-radius:3px}
.metric{display:grid;grid-template-columns:260px 1fr;gap:4px 24px;padding:12px 0;border-top:1px solid var(--line)}.metric b{font-weight:600}
.bars{display:grid;gap:2px;align-content:center}.bar{display:flex;align-items:center;gap:8px;height:18px;font-size:13px;font-variant-numeric:tabular-nums}
.bar i{display:block;height:14px;border-radius:0 4px 4px 0;min-width:2px}.s0{background:var(--s1)}.s1{background:var(--s2)}.s2{background:var(--s3)}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}
th,td{text-align:right;padding:8px 12px;border-bottom:1px solid var(--line);white-space:nowrap}th:first-child,td:first-child{text-align:left}th{font-weight:600;background:var(--soft)}
li{margin-bottom:6px;max-width:75ch}@media(max-width:640px){.metric{grid-template-columns:1fr}}
"""


def pct(v: float | None) -> str:
    return "–" if v is None else f"{v:.0%}"


def seconds(v: float | None) -> str:
    return "–" if v is None else f"{v / 1000:.1f} s" if v >= 100 else f"{v:.0f} ms"


def table(head: list[str], rows: list[list[str]]) -> str:
    cells = lambda tag, row: "".join(f"<{tag}>{html.escape(str(c))}</{tag}>" for c in row)  # noqa: E731
    return (f"<div class=scroll><table><thead><tr>{cells('th', head)}</tr></thead><tbody>"
            + "".join(f"<tr>{cells('td', r)}</tr>" for r in rows) + "</tbody></table></div>")


def bars(key: str, systems: list[dict]) -> str:
    out = []
    for n, s in enumerate(systems):
        v = s["overall"][key]
        mark = "" if v is None else f'<i class="s{n}" style="width:{v * 80:.1f}%"></i>'
        label = "does not apply" if v is None else pct(v)
        out.append(f'<div class=bar title="{html.escape(s["title"])}: {label}">{mark}<span>{label}</span></div>')
    return "<div class=bars>" + "".join(out) + "</div>"


def split_table(systems: list[dict], group: str, names: dict[str, str], key: str, show: Callable) -> str:
    rows = []
    for name, label in names.items():
        found = [s[group].get(name) for s in systems]
        if any(found):
            n = next(f["n"] for f in found if f)
            rows.append([f"{label} ({n})", *(show(f[key]) if f else "–" for f in found)])
    return table(["Questions (count)", *(s["title"] for s in systems)], rows)


def write_html(results: dict[str, Any], path: Path) -> None:
    systems = list(results["systems"].values())
    n = results["questions"]
    part = {"dev": "development", "hidden": "held-back", "all": "full"}[results["split"]]
    legend = "".join(f'<span><i class="key s{i}"></i>{html.escape(s["title"])}</span>' for i, s in enumerate(systems))
    metrics = "".join(f"<div class=metric><div><b>{label}</b><div class=muted>{note}</div></div>{bars(key, systems)}</div>"
                      for key, label, note in PERCENTS)
    over = [s["overall"] for s in systems]

    def pair(o: dict, kind: str) -> str:
        return f"{pct(o[kind]['precision'])} / {pct(o[kind]['recall'])}"

    other = table(["Measure", *(s["title"] for s in systems)], [
        ["Refusals: precision / recall", *(pair(o, "refusal") for o in over)],
        ["Sent to a bank channel: precision / recall", *(pair(o, "escalation") for o in over)],
        ["Search ranking (MRR)", *(f"{o['mrr']:.2f}" for o in over)],
        ["First words, median", *(seconds(o["first_p50_ms"]) for o in over)],
        ["First words, 95th percentile", *(seconds(o["first_p95_ms"]) for o in over)],
        ["Full answer, median", *(seconds(o["total_p50_ms"]) for o in over)],
        ["Full answer, 95th percentile", *(seconds(o["total_p95_ms"]) for o in over)],
        ["Figures stopped by Numbers Guard", *(o["figures_dropped"] for o in over)],
        ["Claims checked", *(o["claims"] for o in over)],
        ["Model cost per answer", *(f"${o['cost_per_answer_usd']:.4f}" for o in over)],
        ["Failed / not graded", *(f"{o['errors']} / {o['not_judged']}" for o in over)]])
    splits = "".join(
        f"<h2>{title}, by {what}</h2>" + split_table(systems, group, names, key, show)
        for key, title, show in (("correct", "Right behaviour", pct), ("hallucination", "Claims no cited passage backs", pct),
                                 ("first_p50_ms", "Median time to first words", seconds))
        for group, what, names in (("lang", "language", LANGS), ("category", "question type", CATEGORIES)))
    m = results["models"]
    page = f"""<!DOCTYPE html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>AU Saathi answer benchmark</title><style>{CSS}</style></head><body>
<h1>AU Saathi answers {pct(over[0]['correct'])} of {n} {part} questions the right way</h1>
<p class=muted>Dataset answers_v1, {part} split, run {html.escape(results['at'])}. Graded by {html.escape(results['judge'])}.</p>
<div class=legend>{legend}</div>{metrics}<h2>Safety, speed and cost</h2>{other}{splits}
<h2>Method</h2><ul>
<li>153 questions in English, Hindi and Hinglish, written from the {results['index']['documents']} AU pages we hold. A script checks each expected figure against the stored page. 20% are held back and not used for tuning.</li>
<li>All systems search the same index ({results['index']['chunks']} passages). AU Saathi and Plain RAG use the same embeddings ({html.escape(m['embeddings'])}) and answer model ({html.escape(m['small'])}); AU Saathi also uses {html.escape(m['large'])} for comparisons.</li>
<li>Plain RAG is search plus one prompt: no input guard, router, question rewrite, table lookup or figure check.</li>
<li>Keyword search links shows five results with snippets. It stands in for a classic site search. It is not AU's own search, which we did not test.</li>
<li>The judge comes from another model family than the answer models, runs at temperature 0, and is not told which system wrote a reply. Its prompts are in eval/prompts/.</li>
<li>In conversations only the last reply is graded. Questions ran one at a time from a laptop in India on a hosted model service.</li></ul>
<h2>Limits</h2><ul>
<li>The team wrote the questions, so they may suit our system better than real visitors' questions would.</li>
<li>We used the development questions to find and fix faults in our system, and to correct the judge's instructions. The baselines were not tuned. So the held-back score is the fairer measure of our system.</li>
<li>Some groups are small: with 10 questions, one reply moves the figure by 10 points.</li>
<li>A model did the grading and can be wrong. People still need to check a sample (eval/human/).</li>
<li>Citation accuracy counts only the expected pages, so a correct citation to another AU page counts against a system.</li>
<li>All account fees are on one page, which makes "right page" easy for fee questions.</li>
<li>Pages come from a snapshot of 8 December 2026, not from today's website.</li></ul>
</body></html>"""
    path.write_text(page, encoding="utf-8")


if __name__ == "__main__":  # python -m eval.scorecard <results folder>: write the page again
    folder = Path(sys.argv[1])
    write_html(json.loads((folder / "results.json").read_text(encoding="utf-8")), folder / "scorecard.html")
