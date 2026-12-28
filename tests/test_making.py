"""New notes, reminders, events and folders, and sums. None of these needs the model."""

from dataclasses import replace

import pytest
from conftest import FakeModel, FakeUI
from test_apps import DONE, HAVE, Mac, click

from tillu import making, sums
from tillu.agent import Agent
from tillu.config import Config
from tillu.driver import Element, Rect
from tillu.quick import normalise


def new(request, front="Claude"):
    n = making.new(request, HAVE, front)
    return n and (n.app, n.text)


@pytest.mark.parametrize("request_, app, text", [
    ("Create a new sticky note saying call the plumber", "Stickies", "Call the plumber"),
    ("Create a sticky note", "Stickies", ""), ("Open sticky notes and write buy milk", "Stickies", "Buy milk"),
    ("Open sticky notes and create a new note saying buy milk", "Stickies", "Buy milk"),
    ("Make a sticky note that says call mom and buy milk.", "Stickies", "Call mom and buy milk"),
    ("Create a new note called Shopping", "Notes", "Shopping"), ("New note", "Notes", ""),
    ("Create a note called Shopping saying milk, eggs", "Notes", "Shopping\nMilk, eggs"),
    ("Create a note called Shopping and add milk and eggs", "Notes", "Shopping\nMilk and eggs"),
    ("Open Notes and create a new note called Shopping", "Notes", "Shopping"),
    ("Open Notes and write a shopping list with milk and eggs", "Notes", "Shopping list\nMilk and eggs"),
    ("Create a new note in Obsidian called Ideas", "Obsidian", "Ideas"),
    ("Take a note: the plumber comes at five", "Notes", "The plumber comes at five"),
    ("Note that the car needs petrol", "Notes", "The car needs petrol"),
    ("Remind me to buy milk", "Reminders", "Buy milk"), ("Add a reminder to call mom at 6", "Reminders", "Call mom at 6"),
    ("Add buy milk to my to-do list", "Reminders", "Buy milk"),
    ("Add an event tomorrow at 3 pm called Dentist", "Calendar", "Dentist tomorrow at 3 pm"),
    ("Schedule a meeting with Sam tomorrow at 3", "Calendar", "Meeting with Sam tomorrow at 3"),
    ("Add dentist on Friday at 3 pm to my calendar", "Calendar", "Dentist on Friday at 3 pm"),
    ("Create a new folder called Work", "Finder", "Work")])
def test_what_is_to_be_made(request_, app, text):
    assert new(request_) == (app, text)


@pytest.mark.parametrize("request_", [
    "Write a note about the rain", "Create a note with a summary of this page", "Open the note", "Delete the note",
    "Open the folder called Work", "Write a note to Sam saying thanks", "Add a note to this page", "Make the note bigger",
    "Take a note in Word", "Add a new event", "Add a comment", "Create a new document", "Open sticky notes",
    "Remind me what this is about", "Click the new note button"])
def test_what_is_left_to_the_model(request_):
    assert new(request_) is None


def test_the_notes_that_are_open_are_used():
    assert new("Create a new note called Ideas", front="Obsidian")[0] == "Obsidian"


def test_a_folder_goes_where_it_was_said():
    for said in ("Create a new folder called Work on the desktop", "Create a new folder on the desktop called Work"):
        n = making.new(said, HAVE)
        assert (n.text, n.folder) == ("Work", "Desktop")


class Desk(Mac):
    """Cmd+N makes an empty field, as in Stickies and Notes. `opens` is what the field holds then."""

    def __init__(self, opens="", **k):
        super().__init__(**k)
        self.opens = opens

    def press(self, keys):
        super().press(keys)
        if keys[-1] == "n" and self.opens is not None:
            self.field = Element("text area", "", Rect(300, 200, 200, 150), self.opens, True)


def make(request, *replies, driver=None):
    d, m = driver or Desk(), FakeModel(*replies)
    return Agent(d, m, FakeUI(), Config(note_app="Notes"), settle=0.05).run(request), d, m


def test_a_sticky_note_is_made_and_written_without_the_model():
    r, d, m = make("Create a new sticky note saying call the plumber")
    assert r.ok and r.text == "Made a new sticky note: “Call the plumber”."
    assert d.calls == [("open_app", "Stickies"), ("press", "cmd", "n"), ("type", "Call the plumber")]
    assert not m.prompts and not m.picks


def test_a_reminder_ends_with_return():
    r, d, _ = make("Remind me to buy milk")
    assert r.ok and d.calls[-2:] == [("type", "Buy milk"), ("press", "enter")]


class Reminders(Desk):
    """Offers a time for what is typed, as the real app does. `offers` is what stays in the name once it is accepted."""

    def __init__(self, offers="Call mom", at="Tomorrow at 6:00 PM"):
        super().__init__()
        self.offers, self.at = offers, at

    def press(self, keys):
        super().press(keys)
        if keys == ["enter"]:
            self.field = replace(self.field, value=self.offers)
            self.elements = [Element("cell", "Incomplete, Today at 9:00 AM", Rect(300, 100, 200, 30)),
                             Element("cell", f"Incomplete, {self.at}", Rect(300, 200, 200, 150))]


def test_a_reminder_says_when_it_goes_off():
    r, d, m = make("Remind me to call mom tomorrow at 6 pm", driver=Reminders())
    assert r.ok and r.text.endswith("It goes off tomorrow at 6:00 PM.") and not m.prompts
    assert d.calls[-4:] == [("type", "Call mom tomorrow at 6 pm"), ("press", "down"), ("press", "enter"), ("press", "esc")]


@pytest.mark.parametrize("offers", ["Call mom tomorrow", "Call mom tomorrow at 6 pm", ""])  # half of it, nothing, a new row
def test_a_reminder_that_may_not_go_off_says_so(offers):
    r, *_ = make("Remind me to call mom tomorrow at 6 pm", driver=Reminders(offers=offers))
    assert "may not go off" in r.text


@pytest.mark.parametrize("request_, folder", [
    ("Open the Downloads folder", "Downloads"), ("Open my documents", "Documents"), ("Open the music folder", "Music"),
    ("Show me my desktop", "Desktop"), ("Open the home folder", "")])
def test_folders_open_at_once(request_, folder):
    r, d, m = make(request_)
    assert r.ok and d.calls == [("system", f"folder {folder}".strip())] and not m.prompts


def test_an_old_note_is_never_written_over():
    """The app shows a note with text in it after Cmd+N, so this is not a new one."""
    r, d, m = make("Create a new sticky note saying call the plumber", DONE, driver=Desk(opens="Buy milk"))
    assert not any(c[0] == "type" for c in d.calls) and "Made a new sticky note with cmd+n" in m.prompts[0]


def test_a_selected_name_is_typed_over():
    d = Desk(opens="untitled folder")
    d.selection = "untitled folder"
    d.type_text = lambda text: (d._did("type", text), setattr(d, "field", replace(d.field, value=text)))
    r, *_ = make("Create a new folder called Work", driver=d)
    assert r.ok and d.calls == [("open_app", "Finder"), ("press", "cmd", "shift", "n"), ("type", "Work"), ("press", "enter")]


def test_what_is_left_goes_to_the_model():
    r, d, m = make("Create a note called Shopping and make it a checklist", click("Checklist"), DONE)
    assert r.ok and m.prompts[0].startswith("Task: make it a checklist") and ("type", "Shopping") in d.calls


@pytest.mark.parametrize("request_, result", [
    ("What is 25 times 48?", "25 × 48 = 1,200"), ("Calculate 10 divided by 4", "10 ÷ 4 = 2.5"), ("7 minus 9", "7 - 9 = -2"),
    ("Open the calculator and add 5 and 7", "5 + 7 = 12"), ("20 percent of 340", "20% of 340 = 68"),
    ("1,200 plus 35", "1200 + 35 = 1,235"), ("What's 12 squared", "12 squared = 144"),
    ("1 divided by 3", "1 ÷ 3 = 0.333333"),
    ("What is 2 to the power of 10", "2 ^ 10 = 1,024"), ("What's 3 times 4 plus 2", "3 × 4 + 2 = 14"),
    ("5 divided by 0", "Nothing can be divided by zero.")])
def test_sums(request_, result):
    r, d, m = make(request_)
    assert r.ok and r.text == result and d.calls == [] and not m.prompts


@pytest.mark.parametrize("request_", ["0412 345 678", "12/12/2026", "What is the time", "Go to line 40", "Add 3 to the list",
                                      "9**9**9**9", "What is 5", "Open the second tab", "Add 5 people to the event"])
def test_no_sums(request_):
    assert sums.answer(normalise(request_)) is None
