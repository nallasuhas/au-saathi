"""Numbers Guard v1: a figure reaches the customer only if the cited passage contains it.

Known limit: it proves the figure is in the cited passage, not that it sits in the right
row. A fee passage carries one account's table, which keeps that risk small.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable, Iterator

_HINDI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_SCALE = {
    "lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000, "लाख": 100_000,
    "crore": 10_000_000, "crores": 10_000_000, "cr": 10_000_000, "करोड़": 10_000_000, "करोड": 10_000_000,
    "thousand": 1000, "hazar": 1000, "hazaar": 1000, "हज़ार": 1000, "हजार": 1000,
}
_SCALE_RE = "|".join(sorted(_SCALE, key=len, reverse=True))
_FIGURE = re.compile(
    rf"(?P<money>(?:₹|\binr|\brs\.?|रु\.?|रुपये)\s*)?(?<![\d.])(?P<number>\d+(?:,\d+)*(?:\.\d+)?)"
    rf"(?:\s*(?P<scale>{_SCALE_RE})(?![a-zऀ-ॿ]))?"
    rf"(?P<percent>\s*(?:%|percent\b|per cent\b|प्रतिशत|फीसदी))?"
    rf"(?P<rupees>\s*(?:/-|rupees|rupaye|rupay\b|रुपये|रुपए))?",
    re.IGNORECASE)
CITATION = re.compile(r"\s*\[(\d{1,2})\]")
# Names that happen to contain digits. "Form 121" and the like are checked as normal figures.
_NAMES = re.compile(r"\bau\s*0101\b|\b24\s*[x*×/]\s*7\b", re.IGNORECASE)
_LIST_MARK = re.compile(r"^\s*(?:\d{1,2}[.)]|[-•*])\s+")


@dataclass(frozen=True)
class Figure:
    value: Decimal
    percent: bool
    money: bool


# "IMPS of Rs 50,000" or "50,000 ka transfer": the customer's own amount, and not "a fee of Rs 50,000".
_AMOUNT_BEFORE = re.compile(
    r"(?<!fee )(?<!fees )(?<!charge )(?<!charges )(?<!rate )(?<!cost )(?<!penalty )(?<!balance )(?<!limit )(?<!minimum )(?<!maximum )"
    r"\b(?:of|for|sending|transferring|depositing)\s*$", re.IGNORECASE)
_AMOUNT_AFTER = re.compile(r"^\s*(?:(?:ka|ke|ki|का|के|की)\s+)?(?:imps|neft|rtgs|upi|transfer|ट्रांसफर)", re.IGNORECASE)


def figures(text: str) -> list[Figure]:
    return [f for f, _, _ in _scan(text)]


def _scan(text: str) -> list[tuple[Figure, str, str]]:
    """Each figure with the text before and after it."""
    text = _NAMES.sub(" ", CITATION.sub(" ", text.translate(_HINDI_DIGITS)))
    out = []
    for m in _FIGURE.finditer(text):
        value = Decimal(m["number"].replace(",", "")) * _SCALE.get((m["scale"] or "").lower(), 1)
        figure = Figure(value.normalize(), bool(m["percent"]), bool(m["money"] or m["rupees"]))
        out.append((figure, text[:m.start()], text[m.end():]))
    return out


def cited(sentence: str) -> list[int]:
    return [int(n) for n in CITATION.findall(sentence)]


def supported(sentence: str, passages: dict[int, str], question: str = "") -> bool:
    """True when every figure in the sentence is in a passage the sentence cites.

    A figure the customer used ("for 2 years") may be repeated, unless it is presented
    as an amount or a rate. Their own amount ("IMPS of Rs 50,000") may be repeated next to
    an amount the passage does contain.
    """
    claimed = _scan(_LIST_MARK.sub("", sentence))
    if not claimed:
        return True
    evidence = [f for n in cited(sentence) if n in passages for f in figures(passages[n])]
    rates = {f.value for f in evidence if f.percent}
    values = {f.value for f in evidence if not f.percent}
    asked = {f.value for f in figures(question)}
    answered = any(f.money and f.value in values for f, _, _ in claimed)

    def fine(f: Figure, before: str, after: str) -> bool:
        if f.percent:
            return f.value in rates
        if f.value in values:
            return True
        theirs = bool(_AMOUNT_BEFORE.search(before) or _AMOUNT_AFTER.search(after))
        return f.value in asked and (not f.money or (answered and theirs))

    return all(fine(*c) for c in claimed)


_TABLE = re.compile(r"^Table: (.+) > [^>\n]+$", re.MULTILINE)


def _subject(passage: str) -> str | None:
    """What a table passage is about, such as "... > AU Value Savings Account", without its last part ("Debit Card")."""
    m = _TABLE.search(passage)
    return m[1].strip() if m else None


def recite(sentence: str, passages: dict[int, str], question: str = "") -> str | None:
    """A sentence whose figures are not in the passage it cites, cited instead to one that has them all.

    Only a passage from the same table group as a cited one qualifies (the same account's tables, say), so a figure
    is never moved to another product. None when no such passage exists: the sentence is then dropped.
    """
    marks = [n for n in cited(sentence) if n in passages]
    subjects = {_subject(passages[n]) for n in marks} - {None}
    for n, text in passages.items():
        if subjects and n not in marks and _subject(text) in subjects:
            candidate = _with_marks(sentence, [n])
            if supported(candidate, passages, question):
                return candidate
    return None


def _with_marks(sentence: str, marks: list[int]) -> str:
    """The sentence cited to these passages instead, marks placed before its full stop."""
    bare = CITATION.sub("", sentence).rstrip()
    tags = "".join(f" [{n}]" for n in marks)
    body = (bare[:-1] + tags + bare[-1]) if re.search(r"[.!?।]$", bare) else bare + tags
    return body + sentence[len(sentence.rstrip()):]


def lend_citations(sentences: Iterable[str], passages: dict[int, str], question: str = "",
                   hold: int = 6) -> Iterator[str]:
    """Steps of a numbered list often carry one citation at the end ("3. Tap the 3 dots. ... Download [1]."). A sentence
    with a figure but no citation waits for the next cited sentence and borrows its citations, if those passages
    hold every figure. Otherwise it passes on unchanged, and the Numbers Guard drops it. Order is kept."""
    waiting: list[str] = []
    for sentence in sentences:
        marks = [n for n in cited(sentence) if n in passages]
        if marks and waiting:
            for w in waiting:
                lent = _with_marks(w, marks) if figures(_LIST_MARK.sub("", w)) else w
                yield lent if supported(lent, passages, question) else w
            waiting = []
        if not marks and (waiting or figures(_LIST_MARK.sub("", sentence))) and len(waiting) < hold:
            waiting.append(sentence)
            continue
        yield from waiting
        waiting = []
        yield sentence
    yield from waiting


_ABBREVIATION = re.compile(
    r"(?:\b(?:rs|no|nos|vs|w\.e\.f|e\.g|i\.e|min|max|approx|a\.m|p\.m|p\.a|st|dr|mr|mrs)|^\s*\d{1,2})\.$", re.IGNORECASE)
_BREAK = re.compile(
    r"\n+|[.!?।](?:\s*\[\d{1,2}\])*[ \t]+(?=[^\s\[])|(?<=\])[ \t]+(?=[A-Zऀ-ॿ])")


class Sentences:
    """Collects streamed text and gives back whole sentences, citations included."""

    def __init__(self) -> None:
        self._buffer = ""

    def feed(self, piece: str) -> list[str]:
        self._buffer += piece
        out, start = [], 0
        for m in _BREAK.finditer(self._buffer):
            if m.group()[0] == "." and _ABBREVIATION.search(self._buffer[start:m.start() + 1]):
                continue
            out.append(self._buffer[start:m.end()])
            start = m.end()
        self._buffer = self._buffer[start:]
        return [s for s in out if s.strip()]

    def flush(self) -> list[str]:
        rest, self._buffer = self._buffer, ""
        return [rest] if rest.strip() else []
