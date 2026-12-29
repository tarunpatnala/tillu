"""Follow-ups: what "make it 10" means after "set a timer for 5 minutes", and what must never be taken for one."""

import pytest
from conftest import FakeModel
from test_apps import DONE, HAVE, Mac
from test_routines import Answers, Desk
from test_tabs import Browser

from tillu import prompt
from tillu.agent import Agent
from tillu.config import Config
from tillu.followups import Found, Past, complete

# the first request: (the app in front after it, {what is said then: the full request})
AFTER = {
    "open Mail": ("Mail", {
        "no, I meant Notes": "open Notes", "Actually, Notes.": "open Notes", "Notes instead": "open Notes",
        "not Mail, Notes": "open Notes", "Notes, not Mail": "open Notes", "and Notes": "open Notes",
        "also open Notes": "open Notes", "Notes too": "open Notes", "and Notes and Reminders": "open Notes and Reminders",
        "close it": "close Mail", "now close it": "close Mail", "no, close it": "close Mail", "again": "open Mail",
        "do it again": "open Mail", "undo that": "open Claude", "do the same with Notes": "open Notes",
        "wait, open Safari": "open Safari", "no, youtube": "open youtube"}),
    "close WhatsApp and Mail": ("Claude", {"open them again": "open WhatsApp and Mail", "and Notes": "close Notes"}),
    "close Mail": ("Claude", {"open it again": "open Mail", "undo that": "open mail"}),
    "set a timer for 5 minutes": ("Claude", {
        "make it 10": "set a timer for 10 minutes", "make it tenth": "set a timer for ten minutes",
        "no, 10 minutes": "set a timer for 10 minutes",
        "actually 20 seconds": "set a timer for 20 seconds", "10 minutes": "set a timer for 10 minutes",
        "cancel it": "cancel the timer", "make that half an hour": "set a timer for half an hour"}),
    "set the volume to 30": ("Claude", {
        "no, 50": "set the volume to 50", "make it 50": "set the volume to 50", "a bit more": "turn the volume up",
        "too much": "turn the volume down"}),
    "turn the volume down": ("Claude", {"more": "turn the volume down", "even more": "turn the volume down",
                                        "undo that": "turn the volume up", "no, up": "turn the volume up"}),
    "turn on dark mode": ("Claude", {"turn it off again": "turn off dark mode", "undo that": "turn off dark mode"}),
    "turn on Wi-Fi": ("System Settings", {"turn it off": "turn off wi-fi", "no, Bluetooth": "turn on Bluetooth"}),
    "scroll down": ("Safari", {"more": "scroll down", "a bit less": "scroll up"}),
    "create a note called Shopping": ("Notes", {
        "also add eggs": "add eggs to this note", "and eggs": "add eggs to this note",
        "also add eggs and bread to the list": "add eggs and bread to this note", "now close it": "close it",
        "in Obsidian instead": "create a note in Obsidian called Shopping",
        "rename it to Groceries": "rename the note “Shopping” in Notes to Groceries"}),
    "create a sticky note saying buy milk": ("Stickies", {
        "another one": "create a sticky note saying buy milk", "and one saying call mom":
        "create a new sticky note saying call mom"}),
    "remind me to call mom tomorrow at 6 pm": ("Reminders", {
        "no, at 7": "remind me to call mom tomorrow at 7", "make it 7 pm": "remind me to call mom tomorrow at 7 pm",
        "no, at seven": "remind me to call mom tomorrow at 7", "no. Act 7.": "remind me to call mom tomorrow at 7",
        "no, add seven": "remind me to call mom tomorrow at 7", "tomorrow at eight": "remind me to call mom tomorrow at 8",
        "no, Friday": "remind me to call mom Friday at 6 pm", "and buy milk": "remind me to buy milk",
        "and call dad": "remind me to call dad", "and open Notes": "open Notes"}),
    "Remind me to buy bread": ("Reminders", {"tomorrow at 6": "Remind me to buy bread tomorrow at 6",
                                              "Tomorrow at 6 pm.": "Remind me to buy bread tomorrow at 6 pm",
                                              "On Friday": "Remind me to buy bread on Friday"}),
    "search YouTube for lofi beats": ("Safari", {
        "no, jazz": "search YouTube for jazz", "in Chrome": "search YouTube for lofi beats in Google Chrome",
        "on Google instead": "search Google for lofi beats", "the second one": "open the second result"}),
    "open youtube": ("Safari", {"no, Netflix": "open Netflix", "in Chrome": "open youtube in Google Chrome",
                                "open it again": "open youtube"}),
    "create a new folder called Work on the desktop": ("Finder", {
        "open it": "open the folder “Work”", "no, in Documents": "create a new folder called Work in Documents"}),
    "click the Reply button": ("Safari", {"no, the second one": "click the second Reply button",
                                          "the other one": "click the other Reply button"}),
    "add an event tomorrow at 3 pm called Dentist": ("Calendar", {
        "no, at 4": "add an event tomorrow at 4 called Dentist",
        "make it Friday": "add an event Friday at 3 pm called Dentist"}),
    "close the YouTube tab": ("Safari", {"undo that": "reopen tab", "open it again": "reopen tab"}),
}


def after(first, said):
    app = AFTER[first][0] if first in AFTER else "Notes"
    return complete(said, Past(first, app=app, before="Claude"), HAVE, app)


@pytest.mark.parametrize("first,said,whole", [(f, s, w) for f, (_, all_) in AFTER.items() for s, w in all_.items()])
def test_the_full_request(first, said, whole):
    assert after(first, said).request == whole


@pytest.mark.parametrize("first", AFTER)
@pytest.mark.parametrize("said", [
    "open Notes", "close this tab", "close this window", "delete this file", "rename this file to report",
    "share this photo", "stop this song", "close all tabs", "take a note", "play music", "turn on Night Shift",
    "I want to watch this trailer",
    "I want you to close Google Chrome", "make it brighter", "what is 5 plus 5", "go back", "play the second one", "two",
    "a", "next", "send it", "delete it all from the page", "stop", "never mind", "continue", "click the second one",
    "save it",
    "where do I change the battery settings", "remind me to buy eggs at 7", "set a timer for ten minutes",
])
def test_what_is_complete_by_itself_is_left_alone(first, said):
    assert after(first, said) is None


@pytest.mark.parametrize("said,how", [
    ("no", "ask"), ("That's wrong.", "ask"), ("not that one", "ask"), ("that's not what I meant", "ask"),
    ("what did you just do?", "tell"), ("what did I ask you", "tell"), ("thanks", "nothing"), ("no thanks", "nothing"),
    ("Great, thank you Tillu", "nothing"), ("no, never mind", "nothing"), ("no, I can't see it there", "merge"),
    ("also mention the hotel", "merge"),
])
def test_what_code_cannot_write_out(said, how):
    found = after("open Mail", said)
    assert (found.request, found.how) == ("", how)


def test_a_place_the_first_request_has_no_room_for_goes_to_the_model():
    assert after("search YouTube for lofi beats", "no, on Spotify") == Found(how="merge", instead=True)
    past = Past("open the document called Report", app="Finder")
    assert complete("no, the one from last week", past, HAVE, "Finder") == Found(how="merge", instead=True)
    past = Past("open the settings of Slack", app="Slack")
    assert complete("no, of Zoom", past, HAVE, "Slack") == Found(how="merge", instead=True)
    past = Past("download the PDF", app="Safari")
    assert complete("and open it", past, HAVE, "Safari") == Found(how="merge")


# --- in the agent ---

def tillu(*answers, driver=None, model=None):
    return Agent(driver or Desk(), model or FakeModel(), Answers(*answers), Config(), settle=0)


def opened(a):
    return [c[1] for c in a.driver.calls if c[0] == "open_app"]


def test_one_request_goes_on_from_the_other():
    a = tillu()
    for said in ("open Mail", "no, I meant Notes", "and Obsidian", "now close it", "open it again"):
        assert a.run(said).ok, said
    assert opened(a) == ["Mail", "Notes", "Obsidian", "Obsidian"] and ("quit_app", "Obsidian") in a.driver.calls
    assert not a.llm.prompts and "“open Notes”" in a.ui.said and len(a.ui.ended) == 5


def test_a_timer_that_is_corrected():
    a = tillu()
    a.run("set a timer for 5 minutes")
    a.run("make it 10")
    a.run("cancel it")
    assert [c[1] for c in a.driver.calls] == ["timer 300", "timer 600", "timer 0"]


def test_only_no_is_asked_about():
    a = tillu("Notes")
    a.run("open Mail")
    a.run("no")
    assert a.ui.questions == ["What did you mean?"] and opened(a) == ["Mail", "Notes"]
    a = tillu(None)
    a.run("open Mail")
    assert not a.run("no").ok and opened(a) == ["Mail"] and len(a.ui.ended) == 2


def test_what_did_you_do_and_thanks():
    a = tillu()
    a.run("open Mail")
    assert a.run("what did you just do?").text.startswith("You asked: “open Mail”. ")
    assert a.run("thank you").text == "You're welcome."
    assert a.run("again").ok and opened(a) == ["Mail", "Mail"] and not a.llm.prompts


def test_the_model_writes_out_the_rest():
    m = FakeModel({"request": "mention the hotel in the email to Sam"}, DONE)
    a = tillu(model=m)
    a.llm.replies.insert(0, DONE)
    a.run("write an email to Sam about the trip")
    a.run("also mention the hotel")
    assert m.prompts[1] == '"write an email to Sam about the trip", then "also mention the hotel"'
    assert "Task: mention the hotel in the email to Sam" in m.prompts[2]
    assert '"no, ..."' in prompt.FOLLOW


def test_cutting_in_with_a_correction():
    a = tillu()
    usual, a.driver.open_app = a.driver.open_app, lambda name: (a.stop("Stopped, listening.", listening=True), a._check())
    assert a.run("open Mail").stopped
    a.driver.open_app = usual
    a.run("no, Notes")
    assert opened(a) == ["Notes"] and not a.llm.prompts


def test_later_it_is_something_else(monkeypatch):
    import tillu.agent as module

    a = tillu(model=FakeModel(DONE))
    a.run("open Mail")
    now = module.time.monotonic()
    monkeypatch.setattr(module.time, "monotonic", lambda: now + 400)
    a.run("again")
    assert opened(a) == ["Mail"] and len(a.llm.prompts) == 1


def test_a_corrected_reminder_says_that_the_first_is_still_there(monkeypatch):
    from tillu.agent import Result

    a = tillu()
    monkeypatch.setattr(a, "_make", lambda new, steps: Result(True, f"Made “{new.text}”.", steps))
    a.run("remind me to buy bread")
    assert a.run("tomorrow at 6").text == "Made “Buy bread tomorrow at 6”. The first reminder is still there."


def test_a_correction_takes_the_place_of_the_wrong_one_in_a_routine():
    a = tillu()
    for said in ("open Mail", "no, Notes", "and Obsidian", "save the last two things as work"):
        a.run(said)
    assert a.routines.all() == {"work": ["open Notes", "open Obsidian"]}


def test_a_routine_can_be_run_again():
    a = tillu()
    a.routines.put("morning", ["open Mail", "open Notes"])
    a.run("morning")
    a.run("again")
    assert opened(a) == ["Mail", "Notes"] * 2


def test_risky_things_are_asked_about_again():
    a = tillu(driver=Desk())
    a.ui.yes = False
    a.run("empty the bin")
    a.run("again")
    assert sum("Empty the Bin" in q for q in a.ui.questions) == 2


def test_closing_a_tab_is_not_repeated_by_anything_but_again():
    d = Browser()
    a = tillu(driver=d)
    a.run("close the GitHub tab")
    for said in ("thanks", "what did you just do", "that's all"):
        a.run(said)
    assert d.closed == ["GitHub"]


def test_after_a_question_do_it_is_a_request():
    m = FakeModel({"answer": "In System Settings.", "marks": []}, {"request": "change the battery settings"}, DONE)
    a = tillu(model=m)
    a.run("where do I change the battery settings")
    a.run("do it for me")
    assert "Task: change the battery settings" in m.prompts[2]


def test_a_follow_up_that_was_heard_badly_is_still_preferred():
    a = tillu()
    assert a.makes_sense("make it 10") == 0
    a.run("set a timer for 5 minutes")
    assert a.makes_sense("make it 10") == 2 and a.makes_sense("bake a ten") == 0


# --- several things at once ---

@pytest.mark.parametrize("said,calls", [
    ("open Mail, Notes and Obsidian", ["Mail", "Notes", "Obsidian"]), ("open Mail and open Notes", ["Mail", "Notes"]),
])
def test_several_apps_need_no_model(said, calls):
    a = tillu()
    assert a.run(said).ok and opened(a) == calls and not a.llm.prompts


@pytest.mark.parametrize("said", ["open Mail and write to Sam", "open TextEdit and create a new document"])
def test_what_belongs_together_stays_together(said):
    a = tillu(model=FakeModel(DONE), driver=Mac())
    a.run(said)
    assert f"Task: {said}" in a.llm.prompts[0]
