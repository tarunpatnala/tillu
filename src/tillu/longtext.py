"""Long text that a request carries, such as "Type this into the note: …".

The model would have to write all of it again, which is slow and does not fit in one reply. It gets a placeholder
instead, and the text is put back before anything else sees the step.
"""

from __future__ import annotations

import re

LONG = 200  # characters: anything shorter the model can repeat
_PLACEHOLDER = re.compile(r"\[\s*(?i:text)\s*(\d+)\s*\]|\bTEXT (\d+)\b")
_START = re.compile(r"“([^”]*)”|\"([^\"]*)\"|(?:\bsaying(?: that)?\b[:,]?|:)\s+", re.I)
# Only text that is to be typed is taken out, not text that the model has to read or to follow.
_TYPE_IT = re.compile(r"\b(?:type|typing|write|writing|paste|insert|append|add|put|enter|say|saying|reply|respond|replace"
                      r"|send)\b|\bchange\b.* to\b"
                      r"|\b(?:take|make|leave|jot|draft|compose|set|create)(?: down)? (?:an?|another|some) (?:\w+ )?"
                      r"(?:notes?|comment|reminder|e-?mail|message|letter|reply)\b"
                      r"|^\W*(?:(?:please|can you|could you) )*(?:text|message|e-?mail|tell|post)\b", re.I)
_READ_IT = re.compile(r"\b(?:translat|summar|rewrit|rephras|paraphras|shorten|correct|improv|proofread|fix|convert)\w*"
                      r"|\b(?:points?|steps?|instructions?|tasks?|questions?|details|forms?|fields|each|based on"
                      r"|(?:do|about) (?:this|these|the following))\b", re.I)
_LAST_ORDER = re.compile(r",?\s+(?:and then|and|then) (?:(?:send|save|submit|post|close) (?:it|this|that|the \w+)"
                         r"|(?:press|click|hit) [\w ]{1,20})[.!]?\s*$", re.I)
_OPENED = "\nThe page for it is open: "  # the agent adds this to a request that began with a site


def _spans(task: str) -> list[tuple[int, int, str]]:
    """Each long text to be typed, and where it starts and ends: in quotes, or after a colon or "saying"."""
    found = []
    for m in _START.finditer(task):
        start, end = m.span()
        quoted = task[start] in "“\""
        if quoted:
            text = m[1] or m[2] or ""
        else:  # up to the end, but for "and send it"
            order = _LAST_ORDER.search(task, end)
            start, end = end, order.start() if order else len(task)
            text = task[start:end]
        rest = task[:start] + task[end:]
        if len(text) <= LONG or (not quoted and text[0] in "“\"") or not _TYPE_IT.search(rest) or _READ_IT.search(rest):
            continue
        found.append((start, end, text.strip()))
        if not quoted:
            break
    return found


def take_out(request: str, said: str) -> tuple[str, list[str]]:
    """The request with [TEXT 1] and so on for each long text to be typed, and those texts as the user `said` them."""
    task, opened, page = request.partition(_OPENED)
    short, at, texts = "", 0, []
    for start, end, text in _spans(task):
        texts.append(_as_said(text, said))
        short += f"{task[at:start]}[TEXT {len(texts)}]"
        at = end
    if not texts:
        return request, texts
    hints = [f"[TEXT {n}] stands for a text of {len(t)} characters. To type it, write [TEXT {n}] and it is filled in."
             for n, t in enumerate(texts, 1)]
    return f"{short}{task[at:]}{opened}{page}\n{' '.join(hints)}", texts


def _as_said(text: str, said: str) -> str:
    """With the user's own capitals and line breaks, which are lost when a request is tidied up."""
    words = (re.escape(w).replace("'", "['’]") for w in text.split())
    found = re.search(r"\s+".join(words), said, re.I)
    return found[0] if found else text


def put_back(text: str, texts: list[str]) -> str:
    def real(m: re.Match) -> str:
        n = int(m[1] or m[2])
        return texts[n - 1] if 0 < n <= len(texts) else m[0]
    return _PLACEHOLDER.sub(real, text) if texts else text


def hide(said: str, texts: list[str]) -> str:
    """What the model is told about a step, with the placeholders it knows. A field of one line has no line breaks."""
    for n, text in enumerate(texts, 1):
        for whole in (text, " ".join(text.split())):
            said = said.replace(whole, f"[TEXT {n}]")
    return said


def brief(text: str) -> str:
    """How the user is shown a long text, so that what comes after it fits on the card too."""
    return text if len(text) <= LONG else f"{text[:120].rstrip()}…"
