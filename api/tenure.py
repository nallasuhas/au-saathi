"""Pick the deposit tenure row in code, so the model cannot choose its neighbour.

"2 years" belongs to "18 months 1 day to 24 months", not to "24 Months 1 Day to 30 Months".
A small model gets such edges wrong some of the time, and both rates are real, so the
Numbers Guard would let either through. Rows for other tenures are removed before the model
and the guard see the passage.
"""
from __future__ import annotations

import re
from typing import Any

_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10, "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4,
    "paanch": 5, "panch": 5, "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "दस": 10,
}
_HALVES = {"dedh": 18, "डेढ़": 18, "dhai": 30, "ढाई": 30}  # dedh saal, dhai saal
_YEAR = r"(?:years?|yrs?|saal|sal|साल|वर्ष)"
_MONTH = r"(?:months?|mahin[ea]|महीने|महीना|माह)"
_DAY = r"(?:days?|din|दिन)"
_ASKED = re.compile(
    rf"(?<![\w.,])(\d+(?:\.\d+)?|{'|'.join(_WORDS)})[\s-]*(?:({_YEAR})|({_MONTH})|({_DAY}))(?![a-z])(?!\s*(?:old|ki umar|ke hain|of age))",
    re.IGNORECASE)
_HALF = re.compile(rf"({'|'.join(_HALVES)})\s*{_YEAR}", re.IGNORECASE)
_HINDI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_PART = r"(?:(\d+)\s*years?)?\s*(?:(\d+)\s*months?)?\s*(?:(\d+)\s*days?)?"
_RANGE = re.compile(rf"^\s*{_PART}\s*(?:to|-|–)\s*(less than|<)?\s*{_PART}\s*$", re.IGNORECASE)

Tenure = tuple[int, int]  # months, days


def _from_days(days: int) -> Tenure:
    if days % 365 == 0:
        return days // 365 * 12, 0
    return int(days / 30.4375), round(days % 30.4375)


def asked(text: str) -> list[Tenure]:
    """Tenures named in a question. Long "years" are ages, because deposits run to 10 years."""
    text = text.translate(_HINDI_DIGITS)
    out = [(_HALVES[m[1].lower()], 0) for m in _HALF.finditer(text)]
    for m in _ASKED.finditer(text):
        n = float(_WORDS.get(m[1].lower(), 0) or m[1])
        if m[2] and n <= 10:
            out.append((round(n * 12), 0))
        elif m[3]:
            out.append((int(n), 0))
        elif m[4]:
            out.append(_from_days(int(n)))
    return out


def in_row(label: str, tenure: Tenure) -> bool | None:
    """Whether a row such as "6 Months 1 Day to 12 Months" covers the tenure. None when it is not a tenure range."""
    m = _RANGE.match(label)
    if not m or not any(m.group(1, 2, 3)) or not any(m.group(5, 6, 7)):
        return None
    y1, m1, d1, below, y2, m2, d2 = m.groups()
    low = int(y1 or 0) * 12 + int(m1 or 0), int(d1 or 0)
    high = int(y2 or 0) * 12 + int(m2 or 0), int(d2 or 0)
    return low <= tenure and (tenure < high if below else tenure <= high)


def keep_rows(passage: str, tenures: list[Tenure], fits_elsewhere: bool = False) -> str:
    """The passage without rows for other tenures.

    Unchanged when no row fits, so nothing is hidden by mistake, unless the right row is in another
    passage: a long table can be split over two.
    """
    if not tenures:
        return passage
    lines, kept, removed = [], 0, 0
    for line in passage.splitlines():
        cells = line.split("|")
        covers = [in_row(cells[1], t) for t in tenures] if line.startswith("|") and len(cells) > 2 else [None]
        if covers[0] is None or any(covers):
            lines.append(line)
            kept += covers[0] is not None
        else:
            removed += 1
    if not removed or not (kept or fits_elsewhere):
        return passage
    return "\n".join(lines) + "\n(Only the row for the tenure the customer asked about is shown.)"


def focus(hits: list[dict[str, Any]], question: str) -> list[dict[str, Any]]:
    tenures = asked(question)
    if not tenures:
        return hits
    fits = any(keep_rows(h["text"], tenures) != h["text"] for h in hits)
    return [{**h, "text": keep_rows(h["text"], tenures, fits)} for h in hits]
