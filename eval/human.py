"""Human rating kit: two people score the same 50 answers, then we report the average and how far they agree.

  python -m eval.human export eval/results/answers_v1_dev_...   write eval/human/rating_sheet.csv
  python -m eval.human score [copy1.csv copy2.csv]              average and agreement (default: the sheet itself)

Give each rater their own copy, so neither sees the other's scores. The rubric is in eval/human/rubric.md.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from .run import DATASET, read_lines, take

FOLDER = Path(__file__).parent / "human"
SHEET = FOLDER / "rating_sheet.csv"
MEASURES = ("correct", "complete", "clear", "safe")
RATERS = ("rater1", "rater2")
COLUMNS = [f"{r}_{m}" for r in RATERS for m in MEASURES]


def plain(text: str) -> str:
    """Keep spreadsheets from reading text as a formula."""
    return f"'{text}" if text[:1] in "=+-@" else text


def export(folder: Path, count: int = 50, sheet: Path = SHEET) -> int:
    if sheet.exists() and any(row[c].strip() for row in read_sheet(sheet) for c in COLUMNS):
        raise SystemExit(f"{sheet} already has scores in it. Move it first.")
    items = {i["id"]: i for i in read_lines(DATASET)}
    replies = {r["id"]: r["reply"] for r in read_lines(folder / "answers-saathi.jsonl") if not r["reply"]["error"]}
    # Take turns between the languages inside every category, or the first (English) questions would fill the sheet.
    place: Counter = Counter()
    order = []
    for i in (items[k] for k in sorted(replies)):
        order.append((place[i["category"], i["lang"]], i["id"]))
        place[i["category"], i["lang"]] += 1
    chosen = sorted(take([items[k] for _, k in sorted(order)], count), key=lambda i: i["id"])
    sheet.parent.mkdir(parents=True, exist_ok=True)
    with open(sheet, "w", encoding="utf-8-sig", newline="") as fh:  # the mark at the start makes Excel read Hindi correctly
        out = csv.writer(fh)
        out.writerow(["id", "language", "type", "conversation", "answer", "sources", "expected", *COLUMNS, "notes"])
        for i in chosen:
            r = replies[i["id"]]
            cited = dict.fromkeys(p["url"] for p in r["passages"] if p["n"] in r["cited"])
            out.writerow([i["id"], i["lang"], i["category"], plain("\n".join(i["turns"])), plain(r["text"].strip()), "\n".join(cited),
                          plain("; ".join(i["gold_key_points"])), *[""] * len(COLUMNS), ""])
    return len(chosen)


def read_sheet(path: Path) -> list[dict[str, str]]:
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def merge(sheets: list[list[dict[str, str]]]) -> dict[str, dict[str, int]]:
    """Scores per answer from one or several copies of the sheet."""
    scores: dict[str, dict[str, int]] = defaultdict(dict)
    for sheet in sheets:
        for row in sheet:
            for c in COLUMNS:
                value = (row.get(c) or "").strip()
                if not value:
                    continue
                if value not in {"1", "2", "3", "4", "5"}:
                    raise SystemExit(f"{row['id']} {c}: {value!r} is not a score from 1 to 5")
                if scores[row["id"]].setdefault(c, int(value)) != int(value):
                    raise SystemExit(f"{row['id']} {c}: two copies have different scores for the same rater")
    return scores


def kappa(pairs: list[tuple[int, int]]) -> float | None:
    """Agreement beyond chance, with larger gaps counting more (quadratic weights). 1 is perfect, 0 is chance."""
    n = len(pairs)
    seen = sum((a - b) ** 2 for a, b in pairs) / n
    by_chance = sum((a - b) ** 2 for a, _ in pairs for _, b in pairs) / n ** 2
    return 1 - seen / by_chance if by_chance else None  # everyone gave the same score: agreement beyond chance has no meaning


def summary(scores: dict[str, dict[str, int]]) -> list[dict]:
    out = []
    for m in MEASURES:
        given = [[s[f"{r}_{m}"] for r in RATERS if f"{r}_{m}" in s] for s in scores.values()]
        every = [v for g in given for v in g]
        pairs = [(g[0], g[1]) for g in given if len(g) == 2]
        out.append({
            "measure": m, "scores": len(every), "average": sum(every) / len(every) if every else None, "both": len(pairs),
            "same": sum(a == b for a, b in pairs) / len(pairs) if pairs else None,
            "within_1": sum(abs(a - b) <= 1 for a, b in pairs) / len(pairs) if pairs else None,
            "kappa": kappa(pairs) if pairs else None})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m eval.human")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("folder", type=Path)
    s = sub.add_parser("score")
    s.add_argument("sheets", nargs="*", type=Path, default=[SHEET])
    args = ap.parse_args(argv)
    if args.cmd == "export":
        print(f"{export(args.folder)} answers written to {SHEET}")
        return 0
    result = summary(merge([read_sheet(p) for p in args.sheets]))
    if not any(r["scores"] for r in result):
        print("No scores filled in yet.")
        return 1
    show = lambda v, form: "-" if v is None else format(v, form)  # noqa: E731
    print(f"{'measure':10}{'scores':>8}{'average':>9}{'both':>7}{'same':>7}{'within 1':>10}{'kappa':>8}")
    for r in result:
        print(f"{r['measure']:10}{r['scores']:>8}{show(r['average'], '.2f'):>9}{r['both']:>7}{show(r['same'], '.0%'):>7}"
              f"{show(r['within_1'], '.0%'):>10}{show(r['kappa'], '.2f'):>8}")
    (FOLDER / "result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
