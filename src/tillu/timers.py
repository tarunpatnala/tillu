"""Timers: "set a timer for ten minutes". Tillu keeps them itself, because a small model sets the wrong time in Clock."""

from __future__ import annotations

import re

_NUMBERS = {w: n for n, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen"
    " eighteen nineteen".split())} | {"a": 1, "an": 1, "half an": 0.5, "half a": 0.5}
_TENS = {w: 10 * n for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_UNITS = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600}
_NUMBER = (rf"(?:\d+(?:\.\d+)?|(?:{'|'.join(_TENS)})(?:[ -](?:{'|'.join(list(_NUMBERS)[1:10])}))?"
           rf"|{'|'.join(sorted(_NUMBERS, key=len, reverse=True))})")
_PART = re.compile(rf"(?P<n>{_NUMBER})(?P<half> and a half)?[ -]?(?P<unit>second|sec|minute|min|hour)s?"
                   r"(?P<late> and a half)?")
_LENGTH = rf"{_PART.pattern}(?:,? (?:and )?{_PART.pattern})?".replace("(?P<n>", "(?:").replace("(?P<half>", "(?:").replace(
    "(?P<unit>", "(?:").replace("(?P<late>", "(?:")
_SET = r"(?:(?:set|start|create|make|give me|put on)(?: me)? )?"
_TIMER = re.compile(rf"{_SET}(?:(?:a|an|the|another|new) )*(?:timer (?:for|of|to) (?P<after>{_LENGTH})"
                    rf"|(?P<before>{_LENGTH}) timer)(?: please| for me)?")
_CANCEL = re.compile(r"(?:stop|cancel|end|turn off|clear) (?:(?:the|my|all|all the|that) )*timers?")


def seconds(request: str) -> int | None:
    """How long a timer is asked for, 0 to cancel them, None when this is not about a timer. `request` is normalised."""
    if _CANCEL.fullmatch(request):
        return 0
    m = _TIMER.fullmatch(request)
    if m is None:
        return None
    total = 0.0
    for part in _PART.finditer(m["after"] or m["before"]):
        half = 0.5 if part["half"] or part["late"] else 0
        total += (_number(part["n"]) + half) * _UNITS[part["unit"]]
    return round(total) if 1 <= total <= 24 * 3600 else None


def _number(said: str) -> float:
    if said in _NUMBERS:
        return _NUMBERS[said]
    first, _, second = said.replace("-", " ").partition(" ")
    if first in _TENS:
        return _TENS[first] + _NUMBERS.get(second, 0)
    return float(said)


def in_words(total: int) -> str:
    hours, rest = divmod(total, 3600)
    amounts = (hours, "hour"), (rest // 60, "minute"), (rest % 60, "second")
    parts = [f"{n} {unit}{'' if n == 1 else 's'}" for n, unit in amounts if n]
    return " and ".join(parts) if len(parts) < 3 else f"{parts[0]}, {parts[1]} and {parts[2]}"
