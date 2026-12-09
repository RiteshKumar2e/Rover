"""Rover knowledge base: knowledge.md split into sections, ranked by word overlap with the question.

Only the few relevant sections go into each request, which keeps prompts small. The file is written from Rover's
own docs and code; update it together with them.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

_WORD = re.compile(r"[a-z0-9_][a-z0-9_.+-]*")
_STOP = frozenset("a an and are as at be by can do does for from how i if in is it its my of on or the to what "
                  "when where which why with you your me this that not".split())


def _words(text: str) -> set[str]:
    return {w.strip(".") for w in _WORD.findall(text.lower())} - _STOP


@lru_cache(maxsize=1)
def sections() -> list[tuple[str, str, set[str]]]:
    raw = (Path(__file__).with_name("knowledge.md")).read_text(encoding="utf-8")
    out = []
    for block in re.split(r"(?m)^# ", raw):
        if not block.strip():
            continue
        title, _, body = block.partition("\n")
        out.append((title.strip(), body.strip(), _words(title) | _words(body)))
    return out


def retrieve(question: str, limit: int = 3) -> list[tuple[str, str]]:
    """The best-matching sections; the overview is always included so the model knows what Rover is."""
    q = _words(question)
    all_sections = sections()
    scored = sorted(((len(q & words) + 3 * len(q & _words(title)), i) for i, (title, _, words)
                     in enumerate(all_sections)), reverse=True)
    picked = [i for score, i in scored if score > 0][:limit]
    if 0 not in picked:
        picked = [0, *picked][: limit + 1]
    return [(all_sections[i][0], all_sections[i][1]) for i in picked]
