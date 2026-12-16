"""Make sure an answer is in the customer's language and script. No model decides this."""
from __future__ import annotations

import itertools
import logging
import re
from typing import Callable, Iterator

log = logging.getLogger("api")

_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_LETTER = re.compile(r"[a-zA-Zऀ-ॿ]")
# Everyday Hindi words in English letters that any Hinglish sentence has at least one of.
_ROMAN_HINDI = re.compile(
    r"\b(?:hai|hain|ka|ki|ke|ko|se|mein|aur|nahi|nahin|kar|karein|karen|karke|karna|liye|jaakar|jakar|aap|aapka|"
    r"aapko|apna|apne|apni|chunein|kholein|hoga|hota|hoti|hote|sakte|sakta|lagta|lagti|lagega|milta|milega|bhi|phir|yeh|ye|"
    r"saal|mahine|tak|wala|wale|wali)\b", re.IGNORECASE)
_STRONG_ROMAN_HINDI = re.compile(
    r"\b(?:hai|hain|ka|ki|ke|ko|mein|aur|nahi|nahin|karein|karen|liye|aap|aapka|aapko|chunein|sakte|lagta|hoga)\b", re.IGNORECASE)
_SAMPLE = 50  # letters to look at before anything is shown

INSIST = {
    "en": "Write the whole answer in English only.",
    "hinglish": "Write the whole answer in Hinglish: Hindi sentences in English letters, such as 'Iska annual fee INR 100 hai'. "
                "Not in English, and no Devanagari letters.",
    "hi": "पूरा उत्तर हिन्दी में, देवनागरी लिपि में लिखें। Write full sentences in Devanagari letters. Only product names, menu names, "
          "INR, figures and citations like [1] stay in English.",
}


def fits(text: str, lang: str) -> bool:
    """Is this text written the way the customer writes?"""
    letters, hindi = len(_LETTER.findall(text)), len(_DEVANAGARI.findall(text))
    if not letters:
        return True
    if lang == "hi":  # menu and product names stay in English, so well under half can be Devanagari
        return hindi / letters >= 0.25
    if hindi:
        return False
    if lang == "hinglish":
        return _ROMAN_HINDI.search(text) is not None
    return len(_STRONG_ROMAN_HINDI.findall(text)) < 2


def in_script(pieces: Iterator[str], lang: str, again: Callable[[], Iterator[str]]) -> Iterator[str]:
    """Pass the text on if it starts in the right language, otherwise ask once more.

    Nothing has been shown to the customer while the first words are being checked.
    """
    pieces = iter(pieces)
    seen: list[str] = []
    for piece in pieces:
        seen.append(piece)
        if len(_LETTER.findall("".join(seen))) >= _SAMPLE:
            break
    start = "".join(seen)
    if "NOT_FOUND" in start or fits(start, lang):
        return itertools.chain(seen, pieces)
    log.warning("Answer started in the wrong language for %s, asking again", lang)
    return again()
