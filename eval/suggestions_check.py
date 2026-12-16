"""Every question the widget suggests must get a real answer: python -m eval.suggestions_check"""
from __future__ import annotations

import re
import sys

from api import suggestions
from api.chat import Assistant
from api.llm import LLM
from crawler.config import PROJECT_ROOT

BEFORE = {  # what the visitor asked just before, for follow-ups that depend on it
    id(suggestions._FEES): "What is the debit card annual fee on AU Value Savings Account?",
    id(suggestions._RATES): "What is the FD rate for 1 year?",
}


def main() -> int:
    from indexer.index import Searcher

    sys.stdout.reconfigure(encoding="utf-8")
    a = Assistant(Searcher(), LLM())
    bad = 0

    def ask(session: str, q: str, lang: str) -> None:
        nonlocal bad
        events = list(a.chat(session, q, lang))
        done = events[-1][1]
        text = "".join(d["text"] for e, d in events if e == "delta")
        cited = next(d for e, d in events if e == "citations")["citations"]
        ok = bool(cited) and not done["route"].startswith(("not_found", "error", "ambiguous", "out")) and not done["figures_dropped"]
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} [{done['route']}] {q}\n       {text[:230]!r}")

    source = (PROJECT_ROOT / "widget/src/strings.ts").read_text(encoding="utf-8")
    for lang, block in zip(("en", "hi", "hinglish"), re.findall(r"questions: \[(.*?)\]", source, re.DOTALL)):
        for i, q in enumerate(re.findall(r'"(.+?)"', block)):
            ask(f"start-{lang}-{i}", q, lang)
    for group in (suggestions._CARD, suggestions._FEES, suggestions._RATES, suggestions._OTHER):
        for lang, questions in group.items():
            for i, q in enumerate(questions):
                session = f"{id(group)}-{lang}-{i}"
                if id(group) in BEFORE:
                    a.sessions.add(session, BEFORE[id(group)], "")
                ask(session, q, lang)
    print(f"{bad} suggestions without a proper answer")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
