"""Closing apps, and believing macOS that they are closed instead of the icon in the Dock. And the Bin."""

import pytest
from conftest import FakeModel, FakeUI
from test_apps import DONE, HAVE, Mac, click

from tillu import apps, prompt, quick
from tillu.agent import Agent
from tillu.config import Config

CHROME = "Google Chrome"


class Desk(Mac):
    """Chrome is open. When an app is closed, the one that was used before comes to the front."""

    def __init__(self, front="Claude", saved=True, bin_="full"):
        super().__init__(front)
        self.open, self.saved, self.bin = ["Claude", CHROME, "Safari"], saved, bin_

    def open_app(self, name):
        found = super().open_app(name)
        self.open = [*dict.fromkeys([*self.open, found])]
        return found

    def quit_app(self, name):
        found = apps.find(name, HAVE)[0]
        self._did("quit_app", found)
        if found not in self.open:
            return f"{found} isn't open."
        if not self.saved:
            return f"{found} is still open. It may be asking about unsaved work."
        self.open.remove(found)
        self.app = "Claude"
        return f"Closed {found}."

    def system(self, what):
        if what == "bin look":
            return self.bin
        self._did("system", what)
        self.bin = "empty"
        return "The Bin is empty."


class SeesTheDock(FakeModel):
    """Closes Chrome, and again and again, because its icon is still there."""

    def __init__(self, again):
        super().__init__()
        self.again = again

    def chat(self, system, user, image, schema, *a, **k):
        if "app" in schema.get("properties", {}):  # which app is this for?
            return {"app": CHROME}
        self.prompts.append(user)
        return self.again if len(self.prompts) > 1 else {"thought": "t", "action": "quit_app", "name": "Chrome"}


def run(request, model=None, driver=None, ui=None):
    d, m, ui = driver or Desk(), model or FakeModel(), ui or FakeUI()
    return Agent(d, m, ui, Config(), settle=0.02).run(request), d, m, ui


@pytest.mark.parametrize("request_", [
    "Close Chrome", "close chrome for me", "Close the Chrome browser.", "Close Chrome now, please", "Can you close Chrome?",
    "close down chrome", "close my chrome", "Close Chrome completely", "close all Chrome windows", "exit out of chrome",
    "I want you to close Google Chrome", "Kill Chrome", "Turn off Chrome", "and close chrome too"])
def test_chrome_is_closed_once_however_it_is_said(request_):
    r, d, m, ui = run(request_)
    assert r.ok and r.text == "Closed Google Chrome." and d.calls == [("quit_app", CHROME)]
    assert not m.prompts and not m.picks and not ui.questions


@pytest.mark.parametrize("request_, closed, rest", [
    ("Close Chrome, Safari and Notes", [CHROME, "Safari", "Notes"], ""), ("Close Whats app", ["WhatsApp"], ""),
    ("Close Chrome and open Safari", [CHROME], "open Safari"),
    ("Quit Safari, then empty the bin", ["Safari"], "empty the bin"),
    ("Close Chrome for me and open Notes", [CHROME], "open Notes"),
    ("Close this tab", [], ""), ("Close the window", [], ""), ("Close the popup", [], ""), ("Turn off the music", [], ""),
    ("Close the Chrome window", [], ""), ("Close Figma", [], ""), ("Shut down", [], ""), ("Close the tab in Chrome", [], ""),
    ("Close messages from Priya", [], ""), ("Open Chrome", [], "")])
def test_what_is_to_be_closed(request_, closed, rest):
    assert apps.to_close(request_, HAVE) == (closed, rest)


def test_what_comes_after_is_done_as_well():
    r, d, *_ = run("Close Chrome and open Safari")
    assert r.ok and d.calls == [("quit_app", CHROME), ("open_app", "Safari")]
    assert r.text == "Closed Google Chrome. Open Safari"


def test_an_app_that_was_not_open():
    r, d, *_ = run("Close Notes")
    assert r.ok and r.text == "Notes isn't open."


def test_an_app_that_asks_about_unsaved_work_is_not_called_closed():
    r, *_ = run("Close Chrome for me and open Notes", driver=Desk(saved=False))
    assert not r.ok and "still open" in r.text


@pytest.mark.parametrize("again", [
    {"thought": "t", "action": "quit_app", "name": "Google Chrome"},
    {"thought": "t", "action": "open_app", "name": "Chrome"},
    click("Google Chrome"), click("Chrome", x=300, y=980)])
def test_the_icon_in_the_dock_does_not_start_it_over(again):
    """The report: Chrome was closed, and Tillu kept closing it, or opened it again to do so."""
    r, d, m, _ = run("Get my browser Chrome out of the way", SeesTheDock(again))
    assert r.ok and r.text == "Google Chrome is closed."
    assert [c for c in d.calls if c[0] == "quit_app"] == [("quit_app", CHROME)] and CHROME not in d.open
    assert "even if its icon is still in the Dock" in m.prompts[2] and len(m.prompts) == 3


def test_an_app_can_be_opened_again_when_that_is_asked():
    replies = [{"thought": "t", "action": what, "name": "Chrome"} for what in ("quit_app", "open_app")]
    r, d, *_ = run("Restart my browser Chrome", FakeModel(*replies, DONE))
    assert r.ok and CHROME in d.open


def test_going_back_and_forth_is_noticed():
    ui = FakeUI(answer="yes, it is done")
    r, d, *_ = run("Sort this list here", FakeModel(*[click("Name", x=100), click("Date", x=800)] * 5), ui=ui)
    assert r.ok and len(d.calls) == 4 and ui.questions[0].startswith("I keep going back and forth")


@pytest.mark.parametrize("request_, dock", [("Close this list here", False), ("Click the second icon in the dock", True)])
def test_the_model_sees_the_dock_only_when_it_is_about_the_dock(request_, dock):
    d = Desk()
    run(request_, FakeModel(DONE), driver=d)
    assert d.dock is dock


def test_the_model_is_told_what_is_open():
    frame = Desk().frame()
    frame.running = ["Finder", "Claude"]
    assert "Open apps: Finder, Claude. All others are closed." in prompt.user_message("t", frame, [], [])


@pytest.mark.parametrize("request_", [
    "Empty the bin", "empty the trash", "Empty bin.", "Empty my trash can", "Please empty the recycle bin now",
    "Clear the trash", "Empty the bin on my desktop", "Delete everything in the bin", "clean out the bin"])
def test_the_bin_is_emptied_after_one_question(request_):
    r, d, m, ui = run(request_)
    assert r.ok and r.text == "The Bin is empty." and d.calls == [("system", "bin empty")] and not m.prompts
    assert ui.questions == ["Empty the Bin?\nWhat is in it is gone for good."]


def test_the_bin_stays_when_you_say_no():
    r, d, *_ = run("Empty the bin", ui=FakeUI(yes=False))
    assert not r.ok and d.calls == [] and "stays as it is" in r.text


def test_an_empty_bin_needs_no_question():
    r, d, _, ui = run("Empty the bin", driver=Desk(bin_="empty"))
    assert r.ok and r.text == "The Bin is empty already." and d.calls == [] and not ui.questions


@pytest.mark.parametrize("request_, what", [
    ("Open the bin", "folder .Trash"), ("Show me the trash", "folder .Trash"), ("What's in the bin?", "folder .Trash"),
    ("Close this window", "window close"), ("Close the front window", "window close")])
def test_the_bin_and_windows_open_and_close_at_once(request_, what):
    assert quick.match(request_).text == what
    r, d, m, _ = run(request_)
    assert r.ok and d.calls == [("system", what)] and not m.prompts


def test_one_window_of_an_app():
    r, d, *_ = run("Close the Chrome window")
    assert d.calls == [("open_app", CHROME), ("system", "window close")]
