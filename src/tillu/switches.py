"""Is a switch as the request wants it? Read from what macOS reports, because a model can say "done" too early.

"Turn on X" is understood only when X is the name of a switch that is on the screen. Anything unclear is left alone.
"""

from __future__ import annotations

import re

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


def wrong(request: str, controls: list[Element]) -> list[Element]:
    """The switches that the request names and that are the other way round."""
    said = " ".join(re.sub(r"[\"“”‘]", " ", request.lower().replace("’", "'").replace("\n", " . ")).split())
    names = [(e, r"[\W_]*".join(re.findall(r"\w+", e.label.lower())))
             for e in controls if e.role in {"checkbox", "switch"} and e.value in {"on", "off"}]
    every = [name for _, name in names]
    return [e for e, name in names if len(name) > 2 and every.count(name) == 1
            and _wanted(said, name) is (e.value == "off")]
