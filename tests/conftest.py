import io
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image

from tillu import sight
from tillu.config import Config
from tillu.driver import Element, Frame, Rect


def png(color="white"):
    out = io.BytesIO()
    Image.new("RGB", (64, 40), color).save(out, "PNG")
    return out.getvalue()


class FakeDriver:
    """A 1000 by 500 point display at (100, 50), so grid and screen numbers can't be confused."""

    def __init__(self, app="Notes", elements=()):
        self.app, self.elements, self.calls, self.secure = app, list(elements), [], ""
        self.color, self.changes, self.selection, self.dock = 0, True, None, False
        self.field, self.takes_text, self.marked = None, True, False

    def _print(self):
        return sight.fingerprint(Image.new("RGB", (64, 40), (self.color,) * 3))

    def frame(self):
        return Frame(png(), Rect(100, 50, 1000, 500), self.app, "Window", self.elements, self._print())

    def controls(self, quick=False):
        return self.elements

    def peek(self):
        return self._print()

    def _did(self, *call):
        self.calls.append(call)
        if self.changes:
            self.color = (self.color + 40) % 250

    def click(self, x, y, button="left", count=1):
        self._did("click", round(x), round(y), button, count)
        self.marked = count == 3

    def drag(self, *a): self._did("drag", *a)
    def scroll(self, x, y, direction, amount): self._did("scroll", direction)

    def type_text(self, text):
        self._did("type", text)
        if self.field is not None and self.takes_text:
            self.field = replace(self.field, value=text if self.marked else self.field.value + text)
            self.marked = False

    def press(self, keys): self._did("press", *keys)

    def open_app(self, name):
        if name.lower() == "nothing":
            raise LookupError("no app called “nothing” is installed")
        self._did("open_app", name)
        self.app = name
        return name.title()

    def front(self): return self.app, "Window"
    def in_front(self, name): return self.app.lower() == name.lower()

    def quit_app(self, name):
        if name.lower() == "nothing":
            raise LookupError("no app called “nothing” is installed")
        self._did("quit_app", name)
        return f"Closed {name.title()}."

    def apps(self): return {n: Path(f"/Applications/{n}.app") for n in ("Google Chrome", "Obsidian", "Notes", "Mail")}
    def focus(self): return self.field
    def selected(self): return self.selection
    def tabs(self, browser=""): return []
    def close_tab(self, tab): raise AssertionError("there are no tabs")
    def open_url(self, url, browser=""): self._did("open_url", url, *([browser] if browser else []))
    def typing_blocked(self): return self.secure

    def system(self, what):
        self._did("system", what)
        return f"Did {what}."


class FakeModel:
    model = "fake"
    last_stats = {}

    def __init__(self, *replies):
        self.replies, self.prompts, self.woken = list(replies), [], 0
        self.picks, self.picked = [], ""

    def get_ready(self): self.woken += 1

    def chat(self, system, user, image, schema, cancelled=lambda: False, on_text=lambda t: None):
        if "app" in schema.get("properties", {}):  # which app is it for? The one in front, unless a test says otherwise
            self.picks.append(user)
            return {"app": self.picked or user.split("\n")[0].removeprefix("Open now: ").split(",")[0]}
        self.prompts.append(user)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class FakeUI:
    def __init__(self, yes=True, answer="the blue one"):
        self.yes, self.answer, self.questions, self.marked, self.end = yes, answer, [], [], None

    def status(self, text): ...
    def aim(self, x, y, label): ...
    def marks(self, marks, text): self.marked = marks

    def confirm(self, question):
        self.questions.append(question)
        return self.yes

    def ask(self, question):
        self.questions.append(question)
        return self.answer

    def finished(self, text, ok): self.end = (text, ok)


@pytest.fixture
def cfg():
    return Config()


@pytest.fixture
def button():
    return lambda label, x, y, w=80, h=30, **k: Element(k.pop("role", "button"), label, Rect(x, y, w, h), **k)
