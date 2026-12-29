"""What the agent needs from a computer. The Mac implements it, and so does the browser used in evals."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float

    @property
    def center(self) -> tuple[float, float]:
        return self.x + self.w / 2, self.y + self.h / 2

    def contains(self, px: float, py: float) -> bool:
        return self.x <= px <= self.x + self.w and self.y <= py <= self.y + self.h

    def shared(self, other: Rect) -> float:
        """The area that both cover."""
        w = min(self.x + self.w, other.x + other.w) - max(self.x, other.x)
        h = min(self.y + self.h, other.y + other.h) - max(self.y, other.y)
        return max(w, 0) * max(h, 0)


@dataclass
class Element:
    """A control the operating system reports, in screen points."""

    role: str
    label: str
    rect: Rect
    value: str = ""
    focused: bool = False
    secure: bool = False


@dataclass
class Frame:
    """One screenshot and the part of the desktop it shows."""

    image: bytes
    bounds: Rect
    app: str = ""
    window: str = ""
    elements: list[Element] = field(default_factory=list)
    fingerprint: bytes = b""
    running: list[str] = field(default_factory=list)  # the apps that are open now, as macOS knows them

    def to_screen(self, nx: float, ny: float) -> tuple[float, float]:
        """0-1000 model grid to screen points, kept one point inside the display."""
        b = self.bounds
        x = b.x + min(max(nx, 0), 1000) / 1000 * b.w
        y = b.y + min(max(ny, 0), 1000) / 1000 * b.h
        return min(max(x, b.x + 1), b.x + b.w - 1), min(max(y, b.y + 1), b.y + b.h - 1)

    def to_grid(self, x: float, y: float) -> tuple[int, int]:
        b = self.bounds
        return round((x - b.x) / b.w * 1000), round((y - b.y) / b.h * 1000)


class NoControl(OSError):
    """macOS throws away the clicks and keys, so there is no point in going on."""


@dataclass(frozen=True)
class Tab:
    title: str
    app: str  # the browser it is in
    shown: bool = False  # is it the one in front in its window?
    window: int = 0
    element: Any = None  # what macOS calls it, for the driver


class Driver(Protocol):
    dock: bool  # may the model see and use the Dock? Its icons look the same whether an app is open or not

    def frame(self) -> Frame: ...
    # As in a frame, but looks longer for a video player's buttons, unless it has to be quick.
    def controls(self, quick: bool = False) -> list[Element]: ...
    def peek(self) -> bytes: ...  # small fingerprint of the screen, cheap enough to poll
    def click(self, x: float, y: float, button: str = "left", count: int = 1) -> None: ...
    def drag(self, x: float, y: float, to_x: float, to_y: float) -> None: ...
    def scroll(self, x: float, y: float, direction: str, amount: int) -> None: ...
    def type_text(self, text: str) -> None: ...
    def press(self, keys: list[str]) -> None: ...
    def open_app(self, name: str) -> str: ...  # returns the name opened, raises LookupError
    def quit_app(self, name: str) -> str: ...  # returns what came of it, raises LookupError when there is no such app
    def front(self) -> tuple[str, str]: ...  # the app in front and the title of its window, as in a frame
    def in_front(self, name: str) -> bool: ...  # is this app, by its name in `apps`, the one in front?
    def apps(self) -> dict[str, Path]: ...  # what is installed
    def tabs(self, browser: str = "") -> list[Tab]: ...  # of this browser, or of all with the one in front first
    def close_tab(self, tab: Tab) -> str: ...  # closes only this one. "" when it is gone, else why it is not
    def open_url(self, url: str, browser: str = "") -> None: ...
    def system(self, what: str) -> str: ...  # volume, music, lock: returns what came of it, raises LookupError if it can't
    def focus(self) -> Element | None: ...  # the text field the keyboard goes to, or None when it is not known to be one
    def selected(self) -> str | None: ...  # the text selected now, or None when that cannot be told
    def typing_blocked(self) -> str: ...  # why typing is not allowed right now, or ""


class UI(Protocol):
    def status(self, text: str) -> None: ...
    def aim(self, x: float, y: float, label: str) -> None: ...
    def marks(self, marks: list[tuple[float, float, str]], text: str) -> None: ...
    def confirm(self, question: str) -> bool: ...
    def ask(self, question: str) -> str | None: ...
    def finished(self, text: str, ok: bool) -> None: ...
