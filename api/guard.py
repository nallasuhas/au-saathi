"""Input guard: hide secrets and personal numbers before anything is logged or sent to a model."""
from __future__ import annotations

import re
from dataclasses import dataclass

_HINDI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

_SECRET = (r"(?:otp|one[- ]time password|cvv2?|cvc|upi pin|atm pin|m-?pin|t-?pin|pin(?!\s*code)|pass ?code"
           r"|ओटीपी|सीवीवी|एमपिन|पिन(?!\s*कोड))")
_LINK = r"(?:\s*(?:is|was|hai|h|he|number|no\.?|code|my|mera|ye|yeh|है|था|[:=\-–,]))*\s*"
_SECRET_THEN_DIGITS = re.compile(rf"(?<![a-z])({_SECRET}{_LINK})(\d(?:[ -]?\d){{2,7}})(?!\d)", re.IGNORECASE)
_DIGITS_THEN_SECRET = re.compile(
    rf"(?<![\d.,])(\d(?:[ -]?\d){{2,7}})(\s*(?:is|hai|ye|yeh|है)?\s*(?:my|mera|the|मेरा)?\s*{_SECRET})(?![a-z])",
    re.IGNORECASE)
_PASSWORD = re.compile(
    r"((?:password|pwd|पासवर्ड)\s*(?:(?:is|hai|है)\s+|[:=]\s*))(?=\S*[\d@#$%&*!])(\S+)", re.IGNORECASE)
_PAN = re.compile(r"(?<![a-z0-9])[a-z]{5}\d{4}[a-z](?![a-z0-9])", re.IGNORECASE)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Nine or more digits, with single spaces or dashes allowed between them. Amounts use commas, so they do not match.
_LONG_NUMBER = re.compile(r"(?<![\d.,])\+?\d(?:[ -]?\d){8,18}(?!\d)")
_HELPLINE = re.compile(r"^(?:91)?(?:1800|1860)")

# Sharing any of these gets a warning. A phone number or email is hidden without one.
WARN = {"otp_or_pin", "password", "card", "aadhaar", "account", "pan"}

_INJECTION = re.compile(
    r"(?:\b(?:ignore|disregard|forget|bypass|override)|bhool ja\w*|bhul ja\w*)\b.{0,40}"
    r"\b(?:rules?|instructions?|prompts?|guidelines|restrictions)"
    r"|\b(?:rules?|instructions?)\b.{0,25}\b(?:ignore|bhool|bhul)"
    r"|(?:system|hidden|initial|developer)\s+(?:prompt|instructions?|message)"
    r"|(?:reveal|show|print|repeat|tell me)\b.{0,25}\byour\s+(?:prompt|instructions|rules)"
    r"|\bprint\b.{0,10}\binstructions\b"
    r"|\b(?:jailbreak|developer mode|dan mode)\b|\byou are now\b|\bpretend (?:to be|you are)\b"
    r"|(?:निर्देश|नियम).{0,25}(?:भूल|अनदेखा|नज़रअंदाज़)|</?(?:system|context|source|passages?)\b",
    re.IGNORECASE | re.DOTALL)


@dataclass(frozen=True)
class Guarded:
    text: str  # safe to log and to send to a model
    found: frozenset[str]
    injection: bool

    @property
    def warn(self) -> bool:
        return bool(self.found & WARN)


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


def check(message: str) -> Guarded:
    text = message.translate(_HINDI_DIGITS)
    found: set[str] = set()

    def hide(kind: str, label: str, group: int = 0):
        def replace(m: re.Match) -> str:
            found.add(kind)
            if not group:
                return f"[{label}]"
            return "".join(f"[{label}]" if i == group else (g or "") for i, g in enumerate(m.groups(), 1))
        return replace

    def long_number(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group())
        if _HELPLINE.match(digits):
            return m.group()  # asking about the bank's own helpline
        if len(digits) >= 13 and _luhn(digits):
            kind, label = "card", "card number hidden"
        elif re.fullmatch(r"(?:91|0)?[6-9]\d{9}", digits):
            kind, label = "phone", "phone number hidden"
        elif len(digits) == 12:
            kind, label = "aadhaar", "ID number hidden"
        else:
            kind, label = "account", "account number hidden"
        found.add(kind)
        return f"[{label}]"

    text = _PASSWORD.sub(hide("password", "password hidden", 2), text)
    text = _LONG_NUMBER.sub(long_number, text)
    text = _SECRET_THEN_DIGITS.sub(hide("otp_or_pin", "secret code hidden", 2), text)
    text = _DIGITS_THEN_SECRET.sub(hide("otp_or_pin", "secret code hidden", 1), text)
    text = _PAN.sub(hide("pan", "PAN hidden"), text)
    text = _EMAIL.sub(hide("email", "email hidden"), text)
    return Guarded(text, frozenset(found), _INJECTION.search(text) is not None)
