"""Closing tabs: "close the YouTube tab", "close the other tabs".

⌘W closes whichever tab is in front. A model that is asked for a certain one presses it until none is left. macOS knows the
name of each tab, so which one is meant is decided here, and only that one is closed.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from . import questions
from .driver import Tab
from .web import BROWSERS, _any


@dataclass(frozen=True)
class Want:
    """Which tabs a request wants closed: those with `name`, the one at `place`, this one, or all but those."""

    name: str = ""
    place: int = 0  # 1 is the first, -1 the last
    this: bool = False
    every: bool = False  # all that fit, else exactly one
    others: bool = False  # all except the one described
    browser: str = ""
    rest: str = ""  # another request after it


_POLITE = r"(?:(?:ok|okay|hey|please|now|then|and|also|can you|could you|i want you to|just)[ ,]+)*"
_CLOSE = rf"{_POLITE}(?:close|shut|remove|get rid of|kill|exit)(?: down| out of| out)? "
_NEXT = r"(?:open|go to|close|play|search|switch|turn|show|quit|create|make|set|start)"
_IN = rf"(?: (?:in|on|of|from) (?:my |the )?(?P<browser>{_any(BROWSERS)})(?: browser)?)?"
_END = (r"(?:[ ,]+(?:for me|now|right now|please|too|as well|only|that is open|that's open|which is open))*"
        rf"(?:[ ,]+(?:and then|and|then)[ ,]+(?P<rest>{_NEXT} .+))?")
_WITH = (r"(?:(?:that is |that's |which is )?(?:with|called|named|titled|about|for|of|showing|that says|that has|which has"
         r"|where i have|playing|saying)|:)")
_THIS = r"(?:this|the current|the active|the front|that|the|my|the open)"
_ORDER = r"(?P<order>first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|last|\d+(?:st|nd|rd|th))"
_COUNT = "one two three four five six seven eight nine".split()
_SHAPES = [(kind, re.compile(shape, re.I)) for kind, shape in (
    ("others", rf"{_CLOSE}(?:all )?(?:of )?(?:the |my )?other tabs{_IN}{_END}"),
    ("others", rf"{_CLOSE}(?:all|every|everything)(?: (?:of )?(?:the |my )?(?:other )?tabs?)?{_IN}"
               rf",? (?:except|but|apart from|besides)(?: for)? (?:the )?(?P<name>.+?)(?: (?:tabs?|one))?{_END}"),
    ("this", rf"{_CLOSE}{_THIS} tab{_IN}{_END}"),
    ("place", rf"{_CLOSE}(?:the |my )?{_ORDER} tab{_IN}{_END}"),
    ("place", rf"{_CLOSE}(?:the )?tab (?:number |no\.? )?(?P<order>\d+|{'|'.join(_COUNT)}){_IN}{_END}"),
    ("every", rf"{_CLOSE}(?:all|every)(?: (?:of )?(?:the|my))?(?: open)? tabs?{_IN}{_END}"),
    ("every", rf"{_CLOSE}(?:all|every)(?: (?:of )?(?:the|my))? (?P<name>.+?) tabs?{_IN}{_END}"),
    ("every", rf"{_CLOSE}(?:all|every)(?: (?:of )?(?:the|my))? tabs? {_WITH} (?P<name>.+?){_IN}{_END}"),
    ("one", rf"{_CLOSE}(?:only |just )?(?:the |my |that |this )?tabs? {_WITH} (?:the |my )?(?P<name>.+?){_IN}{_END}"),
    ("one", rf"{_CLOSE}(?:only |just )?(?:the |my |that |this )?(?P<name>.+?)(?: (?:browser|open))? tabs?{_IN}{_END}"),
)]
_NUMBERS = {w: n for n, w in enumerate(_COUNT, 1)} | {
    w: n for n, w in enumerate("first second third fourth fifth sixth seventh eighth ninth".split(), 1)}
# These say nothing about which tab is meant.
_SMALL = frozenset("a an and app at by com for from in is my of on or page site tab tabs that the this to video web website"
                   " with www".split())
# What Chrome adds to the name of a tab.
_STATE = re.compile(r"(?: [-–—] (?:audio playing|audio muted|part of group .+|memory usage .+|high memory usage.*|pinned"
                    r"|(?:camera|microphone) recording|playing in picture-in-picture|inactive tab.*))+$", re.I)


def wanted(request: str) -> Want | None:
    """Which tabs to close. None when the request is about something else. `request` is normalised."""
    request = re.sub(r"\btap(s?)\b", r"tab\1", request) if re.match(_CLOSE, request) else request  # it sounds the same
    if not re.search(r"\btabs?\b", request):
        return None
    for kind, shape in _SHAPES:
        m = shape.fullmatch(request)
        if m is None:
            continue
        had = m.groupdict()
        name = re.sub(r"^[\"“']|[\"”']$", "", (had.get("name") or "").strip())
        if re.fullmatch(r"new|a new|private|extra", name) or kind == "one" and re.search(r"\b(?:and then|then)\b", name):
            return None
        this = kind == "this" or (
            kind == "others" and re.fullmatch(r"|(?:this|that|(?:the )?(?:current|open))(?: one)?", name) is not None)
        order = had.get("order") or ""
        place = 0 if not order else -1 if order == "last" else _NUMBERS.get(order) or int(re.sub(r"\D", "", order))
        return Want("" if this else name, place, this, kind in {"every", "others"}, kind == "others",
                    had.get("browser") or "", had.get("rest") or "")
    return None


def fitting(want: Want, tabs: list[Tab]) -> list[Tab]:
    """The tabs that are meant, from those of one browser, in the order in which they are seen."""
    if want.this:
        found = [t for t in tabs if t.shown][:1]  # of the front window, which comes first
    elif want.place:
        here = [t for t in tabs if t.window == tabs[0].window] if tabs else []
        at = want.place if want.place < 0 else want.place - 1
        found = [here[at]] if -len(here) <= at < len(here) else []
    elif want.name:
        found = named(want.name, tabs)
    else:
        return list(tabs)
    if want.others:  # of the same window, as in the browser's own menu
        return [t for t in tabs if t not in found and t.window == found[0].window] if found else []
    return found


def one_each(name: str, found: list[Tab]) -> bool:
    """Is every one of these tabs asked for? "YouTube and GitHub" with one of each needs no question."""
    parts = re.split(r"\s*,\s*(?:and )?|\s+and\s+", name)
    return len(found) == 1 or len(parts) == len(found) and all(len(named(part, found)) == 1 for part in parts)


def listed(tabs: list[Tab], most: int = 6) -> str:
    """For a question: one title on each line, with a number."""
    lines = [f"{n}. {brief(t.title)}" for n, t in enumerate(tabs[:most], 1)]
    return "\n".join([*lines, f"and {len(tabs) - most} more"] if len(tabs) > most else lines)


def named(name: str, tabs: list[Tab]) -> list[Tab]:
    """The tabs with this in their title. "YouTube and GitHub" means one of each, unless a title has both."""
    words = [w for w in _words(name) if w not in _SMALL] or _words(name)
    found = [t for t in tabs if words and (set(words) <= set(_words(t.title)) or _bare(name) in _bare(t.title))]
    parts = re.split(r"\s*,\s*(?:and )?|\s+and\s+", name)
    if not found and len(parts) > 1:
        each = [named(part, tabs) for part in parts]
        return list(dict.fromkeys(t for some in each for t in some)) if all(each) else []
    return found


def picked(answer: str, tabs: list[Tab]) -> list[Tab]:
    """Which of these tabs an answer means: "the second one", "the lofi one", "both"."""
    said = answer.lower()
    if re.search(r"\b(?:all|both|every|each)\b", said):
        return tabs
    if n := questions.number(answer, len(tabs)):
        return [tabs[n - 1]]
    return named(re.sub(r"\b(?:one|please|close|i mean|i meant)\b", " ", said).strip(), tabs)


def brief(title: str) -> str:
    title = _STATE.sub("", title).strip() or "New Tab"
    return title if len(title) <= 50 else f"{title[:47].rstrip()}…"


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", _STATE.sub("", text).lower()) if not unicodedata.combining(c))


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", _plain(text))


def _bare(text: str) -> str:
    return "".join(w for w in _words(text) if w not in {"the", "my", "a"})
