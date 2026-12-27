"""Play, pause and full screen, read from the player's own buttons.

"Pause" is there only while a video plays, and "Exit full screen" only while it fills the screen. The same button
undoes what it names, and small models press it once too often, so its name is read before it is pressed.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from .driver import Element, Rect

PLAY, FULL = "play", "full"
KEYS = {frozenset({"k"}): PLAY, frozenset({"space"}): PLAY, frozenset({"f"}): FULL, frozenset({"esc"}): FULL,
        frozenset({"ctrl", "cmd", "f"}): FULL}
SAID = {(PLAY, True): "playing", (PLAY, False): "paused",
        (FULL, True): "in full screen", (FULL, False): "out of full screen"}

_SCREEN = r"full[ -]?screen"
_HINT = r"(?: \(\w\)| keyboard shortcut \w)?"  # YouTube adds the key to the name
_NAMES = {PLAY: re.compile(rf"(?:play|(?P<on>pause))(?: video)?{_HINT}", re.I),
          FULL: re.compile(rf"(?:(?P<on>exit|leave) |enter )?{_SCREEN}{_HINT}", re.I)}
# What a model calls them: "Play button in the center of the video player".
_CALLED = {PLAY: re.compile(r"(?:the )?(?:play|pause)(?: (?:button|icon)\b.*)?", re.I),
           FULL: re.compile(rf"(?:the )?(?:(?:exit|leave|enter) )?{_SCREEN}(?: (?:button|icon|mode)\b.*)?", re.I)}

_IT = r"(?: (?:it|this|that|(?:the|this|that) (?:video|trailer|film|movie|clip|show|episode)))?"
_I_WANT = r"(?:i want to |i'd like to |let me |let's )?"
_WHOLE = [
    (re.compile(rf"(?:play|resume|unpause){_IT}(?: again)?"), {PLAY: True}),
    (re.compile(rf"{_I_WANT}(?:play|watch|resume|see){_IT}(?: in| on)? {_SCREEN}(?: mode)?"), {PLAY: True, FULL: True}),
    (re.compile(rf"pause{_IT}"), {PLAY: False}),
    (re.compile(rf"(?:(?:make|put|show|get|turn|open){_IT} |go |switch )?(?:in |on |to |into )?{_SCREEN}{_IT}(?: mode)?"),
     {FULL: True}),
    (re.compile(rf"(?:exit|leave|close|end|stop|(?:get|come|go) out of) (?:the )?{_SCREEN}(?: mode)?"),
     {FULL: False}),
]
_NOT_FULL = re.compile(rf"\b(?:exit|leave|close|end|stop|quit|turn off|out of|not in|without) (?:the )?{_SCREEN}")


def asked(request: str) -> dict[str, bool]:
    """What a whole request asks of a player and of nothing else, such as {"play": True, "full": True}."""
    return next((want for pattern, want in _WHOLE if pattern.fullmatch(request)), {})


def wanted(request: str) -> dict[str, bool]:
    """What any request wants a player to be in the end."""
    t, want = request.lower(), {}
    play, pause = re.search(r"\b(?:play|watch)(?:ing)?\b|\b(?:resume|unpause)\b", t), re.search(r"\b(?:pause|stop)\b", t)
    if bool(play) != bool(pause):
        want[PLAY] = bool(play)
    into, out = len(re.findall(_SCREEN, t)), len(_NOT_FULL.findall(t))
    if into and out in (0, into):  # not when it is asked for both ways
        want[FULL] = not out
    return want


def part(label: str, target: str) -> str | None:
    """Which of the two a click works, by the name that macOS gives the control or else by the model's."""
    return next((p for p in (PLAY, FULL) if _NAMES[p].fullmatch(label)), None) or next(
        (p for p in (PLAY, FULL) if _CALLED[p].fullmatch(target.strip(" .\"'“”"))), None)


@dataclass
class Player:
    buttons: dict[str, Element]

    def picture(self) -> Rect | None:
        """Where the picture is: above its buttons, which reach from one side to the other."""
        if len(self.buttons) < 2:
            return None
        left, right = sorted((b.rect for b in self.buttons.values()), key=lambda r: r.x)
        width = right.x + right.w - left.x
        height = width * 9 / 16
        return Rect(left.x, min(left.y, right.y) - height, width, height)

    def lacks(self, want: dict[str, bool]) -> bool:
        """This is certainly a video player, with both buttons, and it is not as it should be."""
        return len(self.buttons) == 2 and any(self.now(which) is not on for which, on in want.items())

    def now(self, which: str) -> bool | None:
        """True while it plays or fills the screen, None when it does not say."""
        button = self.buttons.get(which)
        return None if button is None else _is_on(which, button)


def _is_on(which: str, button: Element) -> bool:
    found = _NAMES[which].fullmatch(button.label)
    return bool(found and found["on"])


def player(controls: list[Element]) -> Player:
    buttons: dict[str, Element] = {}
    for e in controls:
        for which, name in _NAMES.items():
            # A page can offer to play other videos, but only the one that plays offers to pause.
            if e.role == "button" and name.fullmatch(e.label) and (which not in buttons or _is_on(which, e)):
                buttons[which] = e
    return Player(buttons)


def finder() -> Callable[[Element], bool]:
    """A test for controls as they are read, true once both buttons have gone by."""
    seen: set[str] = set()

    def both(e: Element) -> bool:
        if e.role == "button":
            seen.update(which for which, name in _NAMES.items() if name.fullmatch(e.label))
        return len(seen) == 2
    return both
