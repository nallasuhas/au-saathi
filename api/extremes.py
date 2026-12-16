"""Answer "which FD has the highest rate?" from the stored table rows, in code.

A model reading a rate table picks the wrong maximum now and then, and every rate it could
pick is real, so the Numbers Guard lets it through. Here the highest (or lowest) row of each
rate table is found from the full table, and given to the model as an extra passage.
"""
from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from .tenure import asked

_I = re.IGNORECASE
_HIGH = re.compile(
    r"\b(?:highest|maximum|max|best|top|most|higher|biggest)\b|sabse\s+(?:zyada|jyada|jada|adhik|uncha|achha|acha|badhiya)"
    r"|सबसे\s*(?:ज़्यादा|ज्यादा|अधिक|ऊंच|ऊँच|अच्छ|बढ़िया)|अधिकतम", _I)
_LOW = re.compile(r"\b(?:lowest|minimum|min|least)\b|sabse\s+kam|सबसे\s*कम|न्यूनतम", _I)
_RATE = re.compile(r"\b(?:rates?|interest|byaj|byaaj|biyaj|return|returns)\b|ब्याज|बियाज|दर|रिटर्न", _I)
_DEPOSIT = re.compile(r"\b(?:fd|fds|fixed deposits?|deposits?|recurring)\b|एफडी|एफ़डी|जमा", _I)
_PERCENT = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*%\s*$")


def wanted(question: str) -> str | None:
    """"max" or "min" when the question asks for the highest or lowest deposit rate, else None.

    A named tenure ("highest rate for 2 years") is left to the tenure rows.
    """
    if not (_RATE.search(question) and _DEPOSIT.search(question)) or asked(question):
        return None
    if _LOW.search(question):
        return "min"
    return "max" if _HIGH.search(question) else None


def _plain(text: str) -> str:
    return " ".join(re.sub(r"<br\s*/?>", " ", text).split())


def rate(cell: str) -> Decimal | None:
    m = _PERCENT.match(cell)
    try:
        return Decimal(m[1]) if m else None
    except InvalidOperation:
        return None


def load(path: Path | None) -> list[dict[str, Any]]:
    """Rows of interest rate tables from the index's facts.jsonl."""
    if not path or not (path / "facts.jsonl").exists():
        return []
    rows = []
    with open(path / "facts.jsonl", encoding="utf-8") as fh:
        for line in fh:
            f = json.loads(line)
            if f["page_type"] == "rates" and not f["legacy"] and len(f["cells"]) > 1 and rate(f["cells"][1]) is not None:
                rows.append(f)
    return rows


def passage(rows: list[dict[str, Any]], kind: str) -> dict[str, Any] | None:
    """One passage: the highest (or lowest) rate row of every deposit rate table, ties included."""
    tables: dict[tuple, list[dict]] = {}
    for f in rows:
        if _DEPOSIT.search(" ".join([f["url"], *f["section"]])):
            tables.setdefault((f["url"], *f["section"]), []).append(f)
    if not tables:
        return None
    word = "highest" if kind == "max" else "lowest"
    lines = [f"The {word} interest rate in each rate table, worked out from every row of that table:"]
    for (url, *section), table in tables.items():
        pick = max if kind == "max" else min
        best = pick(rate(f["cells"][1]) for f in table)
        for f in table:
            if rate(f["cells"][1]) == best:
                cells = "; ".join(f"{_plain(h)}: {c}" for h, c in zip(f["headers"], f["cells"]) if c.strip() not in ("", "-"))
                lines.append(f"- {section[-1] if section else 'Rates'} ({len(table)} rows): {cells}")
    first = next(iter(tables.values()))[0]
    return {"chunk_id": f"{kind}-rates", "url": first["url"], "title": first["title"], "section": "", "page_type": "rates",
            "kind": "table", "verified_at": first["verified_at"], "source": first.get("source", "page"),
            "text": "\n".join(lines), "score": 1.0, "snippet": lines[1][2:]}


def add(hits: list[dict[str, Any]], rows: list[dict[str, Any]], question: str) -> list[dict[str, Any]]:
    """Put the worked-out passage first when the question asks for the highest or lowest rate."""
    kind = wanted(question)
    extra = passage(rows, kind) if kind else None
    return [extra, *hits] if extra else hits
