"""Closing the tab that was asked for, once, and no other one."""

import pytest
from conftest import FakeDriver, FakeModel, FakeUI

from tillu import apps, quick, tabs
from tillu.agent import Agent
from tillu.config import Config
from tillu.driver import Element, Rect, Tab
from tillu.tabs import wanted

CHROME = "Google Chrome"
TITLES = ["Inbox (3) - me@example.com - Gmail", "lofi beats - YouTube - Audio playing", "GitHub",
          "Doomsday trailer - YouTube"]


class Browser(FakeDriver):
    """A browser with tabs. ⌘W closes the one in front, and the window with the last one."""

    def __init__(self, titles=TITLES, shown="GitHub", app=CHROME, readable=True):
        super().__init__(app)
        self.open, self.shown, self.readable, self.stays = list(titles), shown, readable, ""
        self.closed, self.looks = [], 0

    def quit_app(self, name):
        apps.find(name, self.apps())  # raises LookupError
        return super().quit_app(name)

    def tabs(self, browser=""):
        if not self.readable or browser not in "google chrome":
            return []
        return [Tab(t, CHROME, t == self.shown, 0, n) for n, t in enumerate(self.open)]

    def close_tab(self, tab):
        if tab.title == self.stays:
            return "it may be asking whether to leave the page"
        self._shut(tab.title)
        return ""

    def _shut(self, title):
        self.open.remove(title)
        self.closed.append(title)
        if title == self.shown:
            self.shown = next(iter(self.open), "")

    def press(self, keys):
        super().press(keys)
        if tuple(keys) == ("cmd", "w") and self.shown:
            self._shut(self.shown)

    def frame(self):
        frame = super().frame()
        frame.window = f"{self.shown} - Google Chrome"
        return frame


class PressesOn(FakeModel):
    """Presses ⌘W for as long as anybody asks what to do next, as the 4B model did."""

    def chat(self, system, user, image, schema, *a, **k):
        if "app" in schema.get("properties", {}):
            return {"app": CHROME}
        self.prompts.append(user)
        return {"thought": "The tab has to be closed.", "action": "press", "keys": "cmd+w"}


class Answers(FakeUI):
    def __init__(self, *answers):
        super().__init__()
        self.answers = list(answers)

    def ask(self, question):
        self.questions.append(question)
        return self.answers.pop(0) if self.answers else None


def run(request, driver=None, answers=(), model=None):
    d, ui, m = driver or Browser(), Answers(*answers), model or PressesOn()
    result = Agent(d, m, ui, Config(max_steps=12), settle=0).run(request)
    return d, ui, m, result


@pytest.mark.parametrize("request_,closed", [
    ("close the GitHub tab", "GitHub"), ("Close the tab with Gmail", TITLES[0]), ("close the lofi tab in Chrome", TITLES[1]),
    ("close the git hub tab", "GitHub"), ("close the GitHub tap", "GitHub"),
    ("close the tab called doomsday trailer", TITLES[3]),
    ("close the second tab", TITLES[1]), ("close the last tab for me", TITLES[3]), ("close tab 3", "GitHub"),
    ("can you close the tab where I have Gmail please", TITLES[0]), ("close my inbox tab", TITLES[0]),
])
def test_only_the_tab_that_was_named(request_, closed):
    d, ui, m, result = run(request_)
    assert result.ok and d.closed == [closed] and len(d.open) == 3
    assert not m.prompts and not ui.questions and "Closed the tab" in result.text


@pytest.mark.parametrize("answer,closed", [
    ("the second one", [TITLES[3]]), ("lofi", [TITLES[1]]), ("the doomsday one", [TITLES[3]]),
    ("both", [TITLES[1], TITLES[3]]), (None, []), ("no", []), ("none of them", [])])
def test_it_asks_when_two_tabs_fit(answer, closed):
    d, ui, _, result = run("close the YouTube tab", answers=[answer])
    assert ui.questions == ["I see 2 tabs with youtube. Which one?\n1. lofi beats - YouTube\n2. Doomsday trailer - YouTube"]
    assert d.closed == closed and result.ok == bool(closed)


def test_a_tab_that_is_not_there():
    d, ui, m, result = run("close the Netflix tab", answers=["GitHub"])
    assert "I don't see a tab called netflix" in ui.questions[0] and "3. GitHub" in ui.questions[0]
    assert d.closed == ["GitHub"] and not m.prompts
    d, _, _, result = run("close the Netflix tab")
    assert not d.closed and not result.ok


def test_a_tab_that_is_not_there_with_another_app_in_front():
    d = Browser(app="Notes")
    _, ui, m, _ = run("close the Netflix tab", d)
    assert len(ui.questions) == 1 and not m.prompts and not d.closed
    d.elements = [Element("text", "Netflix ideas", Rect(300, 60, 90, 20))]  # a note in a tab of its own
    d.frame = lambda: FakeDriver.frame(d)
    _, ui, m, _ = run("close the Netflix tab", d)
    assert m.prompts and not ui.questions


def test_a_tab_is_closed_while_another_app_stays_in_front():
    d = Browser(app="Notes")
    assert run("close the GitHub tab", d)[0].closed == ["GitHub"] and d.app == "Notes"


def test_several_at_once():
    assert run("close all YouTube tabs")[0].closed == [TITLES[1], TITLES[3]]
    assert run("close the Gmail and GitHub tabs")[0].closed == [TITLES[0], "GitHub"]
    d, ui, _, _ = run("close the other tabs")
    assert d.open == ["GitHub"] and not ui.questions
    assert run("close all tabs except Gmail")[0].open == [TITLES[0]]
    assert run("close everything but the Netflix tab")[0].closed == []


def test_many_tabs_at_once_only_after_a_yes():
    assert run("close all tabs")[0].closed == []
    d, ui, _, _ = run("close all my tabs", answers=["yes"])
    assert not d.open and "Close 4 tabs?" in ui.questions[0]


def test_the_others_of_another_window_stay():
    here = [Tab("a", CHROME, True, 0), Tab("b", CHROME, False, 0), Tab("c", CHROME, True, 1)]
    assert [t.title for t in tabs.fitting(wanted("close the other tabs"), here)] == ["b"]


def test_a_tab_that_stays_open_is_told_and_not_tried_again():
    d = Browser()
    d.stays = "GitHub"
    _, _, m, result = run("close the GitHub tab", d)
    assert not result.ok and "“GitHub” is still open" in result.text and not d.closed and not m.prompts


def test_the_rest_of_the_request_is_done_after_it():
    d, _, _, result = run("close the GitHub tab and open Notes")
    assert d.closed == ["GitHub"] and ("open_app", "notes") in [(c[0], str(c[1]).lower()) for c in d.calls]
    assert result.text.startswith("Closed the tab “GitHub”.")


@pytest.mark.parametrize("request_", ["close tab", "close this tab", "close the tab", "close the current tab"])
def test_this_tab_is_the_one_in_front(request_):
    d, _, m, _ = run(request_)
    assert d.closed == ["GitHub"] and not m.prompts


# --- when macOS does not tell the tabs, the model has to look, and must not go on for ever ---

def test_the_model_cannot_close_one_tab_after_the_other():
    d, _, m, result = run("close the GitHub tab", Browser(readable=False))
    assert d.closed == ["GitHub"] and result.ok and len(m.prompts) == 1


def test_the_model_cannot_close_a_tab_that_was_not_asked_for():
    d, _, m, result = run("close the Gmail tab", Browser(readable=False))
    assert d.closed == [] and not result.ok and "The tab in front is “GitHub" in result.text
    assert "Click the tab that was asked for" in m.prompts[1]


@pytest.mark.parametrize("how", [{"action": "press", "keys": "cmd+q"}, {"action": "press", "keys": "cmd+shift+w"},
                                 {"action": "quit_app", "name": "Google Chrome"}])
def test_the_model_cannot_close_the_whole_browser_for_one_tab(how):
    d = Browser(readable=False)
    m = FakeModel(*[{"thought": "t", **how}] * 3)
    m.picked = CHROME
    _, _, _, result = run("close the GitHub tab", d, model=m)
    assert not result.ok and "closes all tabs" in result.text and not d.calls and len(d.open) == 4


def test_close_youtube_without_the_word_tab():
    d, ui, m, _ = run("close YouTube", answers=["the first one"])
    assert d.closed == [TITLES[1]] and len(ui.questions) == 1 and not m.prompts
    assert run("close Gmail")[0].closed == [TITLES[0]]
    d, _, _, result = run("close Gmail", Browser(readable=False))
    assert not d.closed and "The tab in front is “GitHub" in result.text
    assert not [c for c in d.calls if c[0] == "quit_app"]  # Mail sounds almost the same


def test_closing_an_app_is_not_about_tabs():
    d, _, _, _ = run("close Chrome")
    assert not d.closed and ("quit_app", CHROME) in d.calls


def test_one_window_only():
    d, _, _, _ = run("close the window with the video in it", Browser(readable=False))
    assert len(d.closed) == 1


def test_going_on_does_not_close_another_one():
    d = Browser(readable=False)
    a = Agent(d, PressesOn(), Answers(), Config(max_steps=1), settle=0)
    a.run("close the GitHub tab")
    a.run("continue")
    assert d.closed == ["GitHub"]


@pytest.mark.parametrize("request_", [
    "close Chrome", "close the window", "open a new tab", "go to the GitHub tab", "close the tab bar", "close the new tab",
    "close tabs", "reopen the closed tab", "add a tab", "press tab", "close the popup", "what is in the GitHub tab",
])
def test_requests_that_are_about_something_else(request_):
    assert wanted(quick.normalise(request_)) is None


def test_what_chrome_adds_to_a_title_is_not_shown():
    assert tabs.brief("lofi beats - YouTube - Audio playing - Memory usage - 120 MB") == "lofi beats - YouTube"
    assert tabs.brief("") == "New Tab" and len(tabs.brief("x" * 90)) <= 50
