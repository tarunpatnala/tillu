"""Going to the app that a request is for, and staying in it, whatever else is open."""

from pathlib import Path

import pytest
from conftest import FakeDriver, FakeModel, FakeUI

from tillu import apps
from tillu.agent import Agent
from tillu.config import Config

HAVE = {n: Path(f"/Applications/{n}.app") for n in (
    "Activity Monitor", "Calculator", "Calendar", "Claude", "Clock", "Finder", "Google Chrome", "Mail", "Messages",
    "Microsoft Word", "Music", "Notes", "Obsidian", "Photo Booth", "Photos", "QuickTime Player", "Reminders", "Safari",
    "Stickies", "System Settings", "Terminal", "TextEdit", "Uninstall Thing", "Visual Studio Code", "WhatsApp", "zoom.us")}


class Mac(FakeDriver):
    """Claude is in front, as it was when "open sticky notes" went wrong."""

    def __init__(self, app="Claude", slow=0, **k):
        super().__init__(app, **k)
        self.slow = slow  # how often an app must be opened until it comes to the front

    def apps(self): return HAVE

    def open_app(self, name):
        found = apps.find(name, HAVE)[0]
        self._did("open_app", found)
        self.slow -= 1
        if self.slow < 0:
            self.app = found
        return found


def click(target="Next", **k):
    return {"thought": "t", "action": "click", "target": target, "x": 500, "y": 500, **k}


DONE = {"thought": "t", "action": "done", "answer": "All done."}


def run(request, *replies, driver=None, picked=""):
    d, m = driver or Mac(), FakeModel(*replies)
    m.picked = picked
    return Agent(d, m, FakeUI(), Config(), settle=0.05).run(request), d, m


@pytest.mark.parametrize("said, app", [
    ("sticky notes", "Stickies"), ("sticky note", "Stickies"), ("the sticky notes app", "Stickies"), ("notes", "Notes"),
    ("my notes", "Notes"), ("apple notes", "Notes"), ("whats app", "WhatsApp"), ("text edit", "TextEdit"),
    ("quick time", "QuickTime Player"), ("photo", "Photos"), ("camera", "Photo Booth"), ("files", "Finder"),
    ("task manager", "Activity Monitor"), ("vs code", "Visual Studio Code"), ("word", "Microsoft Word"), ("zoom", "zoom.us"),
    ("my email", "Mail"), ("calender", "Calendar"), ("preferences", "System Settings"), ("claude", "Claude")])
def test_everyday_names(said, app):
    assert apps.find(said, HAVE)[0] == app


@pytest.mark.parametrize("said, app", [("crome", "Google Chrome"), ("obsidien", "Obsidian"), ("safar", "Safari")])
def test_a_name_that_was_misheard(said, app):
    assert apps.find(said, HAVE)[0] == app


@pytest.mark.parametrize("said", ["figma", "photoshop", "notion", "the first result", "discord"])
def test_an_app_that_is_not_there_is_not_taken_for_another(said):
    with pytest.raises(LookupError):
        apps.find(said, HAVE)


def test_open_sticky_notes_needs_no_model():
    r, d, m = run("Open sticky notes.")
    assert r.ok and d.calls == [("open_app", "Stickies")] and not m.prompts and not m.picks


@pytest.mark.parametrize("request_, app", [
    ("Open sticky notes and write call the plumber", "Stickies"), ("Create a sticky note saying buy milk", "Stickies"),
    ("Open Notes and create a new note called Shopping", "Notes"), ("Go to Notes, create a new note", "Notes"),
    ("In Notes create a new note", "Notes"), ("Remind me to buy milk", "Reminders"),
    ("What's on my calendar today", "Calendar"), ("Show me my calendar", "Calendar"),
    ("Set a timer for ten minutes", "Clock"), ("Change the title to Today in Obsidian", "Obsidian")])
def test_it_goes_to_the_app_before_the_model_sees_the_screen(request_, app):
    r, d, m = run(request_, DONE)
    assert r.ok and d.calls == [("open_app", app)] and not m.picks
    assert f"App in front: {app}" in m.prompts[0] and "Claude" not in m.prompts[0]


def test_the_model_chooses_the_app_when_the_request_does_not_say():
    r, d, m = run("Write an email to Sam about the meeting", DONE, picked="Mail")
    assert r.ok and d.calls == [("open_app", "Mail")] and "App in front: Mail" in m.prompts[0]
    assert m.picks == ["Open now: Claude, window “Window”\nRequest: Write an email to Sam about the meeting"]


@pytest.mark.parametrize("request_", [
    "Click on the first video", "Scroll to the comments", "Summarise this page", "Send it", "Reply and say thanks",
    "Change the title to Today", "Add a line that says hello", "Delete the second line", "Turn on subtitles",
    "Open the first link"])
def test_what_is_on_the_screen_stays_in_the_app_in_front(request_):
    _, d, m = run(request_, DONE, driver=Mac("Safari"), picked="Mail")
    assert d.calls == [] and not m.picks


def test_the_browser_that_is_open_will_do():
    _, d, _ = run("Look up flights to Hyderabad", DONE, driver=Mac("Google Chrome"), picked="Safari")
    assert d.calls == []


def test_an_app_that_is_not_there_is_said_and_nothing_is_clicked(button):
    r, d, m = run("Open Figma", driver=Mac(elements=[button("New chat", 200, 100)]))
    assert not r.ok and "can't find an app called “figma”" in r.text and d.calls == [] and not m.prompts


def test_unless_there_is_something_of_that_name_on_the_screen(button):
    r, d, _ = run("Open trending", click("Trending"), DONE, driver=Mac("Safari", elements=[button("Trending", 600, 300)]))
    assert r.ok and d.calls[0][0] == "click"


def test_it_comes_back_when_another_app_gets_in_front_while_the_model_thinks():
    d, m = Mac(), FakeModel(click("A"), click("B"), click("B"), DONE)
    think = m.chat

    def chat(*a, **k):
        if len(m.prompts) == 1:
            d.app = "Claude"
        return think(*a, **k)

    m.chat = chat
    r = Agent(d, m, FakeUI(), Config(), settle=0.05).run("Create a sticky note saying buy milk")
    assert r.ok and [c[0] for c in d.calls] == ["open_app", "click", "open_app", "click"] and d.app == "Stickies"
    assert "App in front: Stickies" in m.prompts[2]


def test_a_link_may_lead_to_another_app():
    d = Mac()
    real = d.click

    def follow(*a, **k):
        real(*a, **k)
        d.app = "Safari"

    d.click = follow
    r, *_ = run("In Mail open the link from Sam", click("Open"), DONE, driver=d)
    assert r.ok and [c for c in d.calls if c[0] == "open_app"] == [("open_app", "Mail")] and d.app == "Safari"


def test_an_app_that_never_comes_to_the_front_ends_the_task():
    r, d, m = run("Create a sticky note saying buy milk", click(), DONE, driver=Mac(slow=99))
    assert not r.ok and "Stickies does not come to the front" in r.text and not m.prompts
    assert not any(c[0] == "click" for c in d.calls)


def test_an_app_that_does_not_open_is_said():
    d = Mac()

    def refuse(name):
        raise LookupError("macOS could not open Stickies")

    d.open_app = refuse
    r, *_ = run("Create a sticky note saying buy milk", DONE, driver=d)
    assert not r.ok and r.text == "Not done: macOS could not open Stickies."


def test_copying_from_here_to_another_app_starts_here():
    _, d, m = run("Copy this and paste it in Notes", DONE, driver=Mac("Safari"))
    assert d.calls == [] and "App in front: Safari" in m.prompts[0]
