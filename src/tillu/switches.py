"""Is a switch as the request wants it? Read from what macOS reports, because a model can say "done" too early.

"Turn on X" is understood only when X is the name of a switch that is on the screen. Anything unclear is left alone.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from .driver import Element

_VERB = re.compile(r"\b(?:(?:turn|(?<!the )switch|set|put|leave|keep|make sure)(?: back)?(?: (?P<way>on|off))?"
                   r"|(?P<on>enable|activate|tick)|(?P<off>disable|deactivate|untick|uncheck))\b")
_UNSURE = re.compile(r"(?:\b(?:not|never|without|if|when|unless|until|before|after)|n't)(?: \w+){0,2} $")
_BETWEEN = re.compile(r"(?:(?:the|my|both|also|then|just|that|(?:switch|checkbox|box|setting|option)(?: for| called)?) )*")
_AFTER = re.compile(r"(?: (?:switch|checkbox|setting|option|feature))?(?: (?:is|to|back)\b)*(?: (?P<way>on|off)\b)?"
                    r"(?= *(?:$|[^\w\s]|(?:and|but|then|too|also|as well|instead|please|now|again|in|on|for)\b))")
_AND_BACK = re.compile(r"\b(?:turn|switch|set|put) (?:it|them|that|this)\b")


def _wanted(request: str, name: str) -> bool | None:
    """True for on, False for off, None when the request does not say so plainly."""
    found = set()
    for m in re.finditer(rf"\b{name}\b", request):
        before, after = request[:m.start()], request[m.end():]
        verb, end = next(reversed(list(_VERB.finditer(before))), None), _AFTER.match(after)
        if verb is None or end is None or _UNSURE.search(before[:verb.start()]) or _AND_BACK.search(after):
            return None
        between = re.split(r",|\band\b|&", before[verb.end():])[-1].lstrip()  # "turn on Bluetooth and Wi-Fi"
        way = "on" if verb["on"] else "off" if verb["off"] else verb["way"] or end["way"]
        if way is None or not _BETWEEN.fullmatch(between):
            return None
        found.add(way == "on")
    return found.pop() if len(found) == 1 else None


_ONLY = re.compile(r"(?:(?:please|can you|could you|now|also|and) )*"
                   r"(?:(?:turn|switch) (?P<way>on|off)|(?P<on>enable)|(?P<off>disable)) (?P<names>.+?)"
                   r"(?: (?:switch|checkbox|setting|option)e?s?)?(?: (?:please|for me|now|too|as well))*")


def settled(request: str, look: Callable[[], list[Element]], known: dict[str, Element]) -> str:
    """What to tell the user when switches are all that the request is about and they are as it wants. "" when not.

    `known` keeps those that were seen before, because two of them can be on different pages.
    """
    m = _ONLY.fullmatch(" ".join(re.sub(r"[\"“”‘’'.!?]", "", request.lower()).split()))
    if m is None:
        return ""
    way = m["way"] or ("on" if m["on"] else "off")
    names = [re.sub(r"^(?:the|my) ", "", n.strip()) for n in re.split(r",\s*(?:and )?| and ", m["names"])]
    shown = [e for e in look() if e.role in {"checkbox", "switch"} and e.label]
    known |= {e.label.lower(): e for e in shown}
    for name in names:
        if sum(e.label.lower() == name for e in shown) > 1:  # which of them is meant?
            known.pop(name)
        if name not in known or known[name].value != way:
            return ""
    said = [known[name].label for name in names]
    return f"{' and '.join(said)} {'is' if len(said) == 1 else 'are'} {way}."


def wrong(request: str, controls: list[Element]) -> list[Element]:
    """The switches that the request names and that are the other way round."""
    said = " ".join(re.sub(r"[\"“”‘]", " ", request.lower().replace("’", "'").replace("\n", " . ")).split())
    names = [(e, r"[\W_]*".join(re.findall(r"\w+", e.label.lower())))
             for e in controls if e.role in {"checkbox", "switch"} and e.value in {"on", "off"}]
    every = [name for _, name in names]
    return [e for e, name in names if len(name) > 2 and every.count(name) == 1
            and _wanted(said, name) is (e.value == "off")]
