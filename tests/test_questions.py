"""Asking the user: what is missing, which of several, and what to do when stuck. And no question that is not needed."""

from pathlib import Path

import pytest
from conftest import FakeModel, FakeUI
from test_apps import DONE, HAVE, Mac, click
from test_making import Desk

from tillu import questions
from tillu.agent import Agent
from tillu.config import Config
from tillu.quick import normalise


class Person(FakeUI):
    """Answers one question after the other, and gives no answer when it runs out."""

    def __init__(self, *answers):
        super().__init__()
        self.answers, self.shown = list(answers), []

    def ask(self, question):
        self.questions.append(question)
        return self.answers.pop(0) if self.answers else None

    def marks(self, marks, text): self.shown.append(marks)


def run(request, *replies, answers=(), driver=None, cfg=None, **k):
    d, m, ui = driver or Mac(), FakeModel(*replies), Person(*answers)
    agent = Agent(d, m, ui, cfg or Config(), settle=0.05, remember=lambda *kept: ui.shown.append(kept))
    return agent.run(request, **k), d, m, ui


@pytest.mark.parametrize("request_, question, answer, whole", [
    ("Set a timer", "For how long?", "ten minutes", "set a timer for ten minutes"),
    ("Set an alarm", "For what time?", "7 am", "set an alarm for 7 am"),
    ("Remind me", "What should I remind you of?", "buy milk", "remind me to buy milk"),
    ("Remind me tomorrow", "What should I remind you of?", "buy milk", "remind me to buy milk tomorrow"),
    ("Send a message", "Who is it for?", "Priya", "send a message to Priya"),
    ("Create a new folder on the desktop", "What should the folder be called?", "Work",
     "create a folder called Work on the desktop"),
    ("Rename this file", "What should the new name be?", "Report", "rename this file to Report"),
    ("Translate this page", "Into which language?", "Telugu", "translate this page into Telugu"),
    ("Book a flight", "Where, and when?", "Hyderabad on Friday", "book a flight: Hyderabad on Friday"),
    ("Tell her that I'm late", "Who do you mean by “her”?", "Priya", "tell Priya that i'm late"),
    ("Open the document", "Which one?", "called Report", "open the document called Report")])
def test_what_is_missing(request_, question, answer, whole):
    assert questions.missing(normalise(request_)) == (question, whole.replace(answer, "{}"))


@pytest.mark.parametrize("request_", [
    "Set a timer for ten minutes", "Remind me to buy milk", "Send a message to Priya saying I'm late", "Play some jazz",
    "Create a new folder called Work", "Rename this file to report", "Click on the first video", "Turn off Bluetooth",
    "Open her e-mail", "Reply to her mother's message", "Select the rows and delete them", "Search for cats", "Open Safari",
    "Summarise this page", "Open the first link", "Play it", "Close it", "Change my wallpaper", "Create a sticky note"])
def test_what_is_clear_needs_no_question(request_):
    assert questions.missing(normalise(request_)) is None


def test_them_in_an_open_chat_are_the_people_there():
    assert questions.missing("tell them i'm late", chatting=True) is None


def test_it_asks_before_it_starts_and_goes_on_with_the_answer():
    r, d, m, ui = run("Set a timer", answers=["ten minutes"])
    assert ui.questions == ["For how long?"] and d.calls == [("system", "timer 600")] and r.ok and not m.prompts


def test_it_asks_for_one_thing_after_the_other():
    _, _, m, ui = run("Send a message", DONE, answers=["Priya", "I'm late", "WhatsApp"])
    assert ui.questions == ["Who is it for?", "What should the message say?", "In Messages or WhatsApp?"]
    assert m.prompts[0].startswith("Task: send a message to priya: I'm late") and "App in front: WhatsApp" in m.prompts[0]


def test_an_event_needs_a_time():
    r, d, _, ui = run("Add an event called Dentist", answers=["tomorrow at 3 pm"], driver=Desk())
    assert ui.questions == ["When is it?"] and ("type", "Dentist tomorrow at 3 pm") in d.calls


@pytest.mark.parametrize("answers", [["stop"], ["Never mind."], ["forget it"]])
def test_never_mind_ends_it(answers):
    r, d, *_ = run("Set a timer", answers=answers)
    assert r.stopped and d.calls == []


def test_no_answer_ends_it_too():
    r, d, *_ = run("Set a timer")
    assert not r.ok and "Waiting for your answer" in r.text and d.calls == []


def test_which_app_is_asked_once_and_kept():
    cfg = Config()
    r, d, _, ui = run("Create a new note called Ideas", answers=["Obsidian, please"], driver=Desk(), cfg=cfg)
    assert ui.questions == ["In Notes or Obsidian?"] and d.calls[0] == ("open_app", "Obsidian")
    assert ("note_app", "Obsidian") in ui.shown and cfg.note_app == "Obsidian"
    r, d, _, ui = run("Create a new note called More", driver=Desk(), cfg=cfg)
    assert not ui.questions and d.calls[0] == ("open_app", "Obsidian")


@pytest.mark.parametrize("request_, front", [
    ("Create a new note in Notes called Ideas", "Claude"), ("Create a new note called Ideas", "Obsidian"),
    ("Create a sticky note saying hello", "Claude"), ("Write an email to Sam about lunch", "Claude")])
def test_which_app_is_not_asked_when_it_is_clear(request_, front):
    _, _, _, ui = run(request_, DONE, driver=Desk(app=front))
    assert not ui.questions


def test_an_answer_that_names_none_of_them_is_asked_again():
    _, d, _, ui = run("Create a new note called Ideas", answers=["the good one", "the second one"], driver=Desk())
    assert ui.questions[1] == "Please say Notes or Obsidian." and d.calls[0] == ("open_app", "Obsidian")


def test_an_app_that_is_not_there(button):
    r, d, _, ui = run("Open Figma", answers=["I meant Notes"], driver=Mac(elements=[button("New chat", 200, 100)]))
    assert ui.questions == ["I can't find an app called figma. Which app do you mean?"]
    assert r.ok and d.calls == [("open_app", "Notes")]


def test_an_app_that_only_the_screen_shows():
    r, _, m, ui = run("Open Figma", click("Figma"), DONE, answers=["the icon on the left"])
    assert r.ok and len(ui.questions) == 1
    assert m.prompts[0].startswith("Task: Open Figma\nThe user adds: the icon on the left")


@pytest.fixture
def three(button):
    """Three Reply buttons, and one of them has a link of the same name inside."""
    return [button("Reply", 200, y) for y in (100, 200, 300)] + [button("Reply", 210, 205, w=40, h=20, role="link")]


def test_several_buttons_of_one_name_are_numbered(three):
    r, d, _, ui = run("Click reply", click("Reply"), DONE, answers=["the second one"], driver=Mac(elements=three))
    assert ui.questions == ["I see 3 called Reply. Which one? I numbered them."] and len(ui.shown[0]) == 3
    assert r.ok and d.calls[0][0] == "click" and abs(d.calls[0][2] - 215) <= 2


@pytest.mark.parametrize("request_", ["Click the last reply", "Click reply under Priya's comment", "Answer Priya"])
def test_the_buttons_are_not_asked_about_when_it_was_said_or_not_named(three, request_):
    _, _, _, ui = run(request_, click("Reply"), DONE, driver=Mac(elements=three))
    assert not ui.questions


def test_what_the_model_cannot_find_is_asked():
    lost = {**DONE, "answer": "I can't find an Export button."}
    r, _, m, ui = run("Click on export", lost, DONE, answers=["it is in the File menu"])
    assert ui.questions == ["I can't find an Export button. What should I do?"] and r.ok
    assert "The user adds: it is in the File menu" in m.prompts[1]


def test_an_answer_to_a_question_is_not_a_reason_to_ask():
    r, _, _, ui = run("Is there an export button here", {**DONE, "answer": "No, I can't see one here."})
    assert r.ok and not ui.questions


@pytest.mark.parametrize("answer, ok", [("yes, go on", True), ("no", False)])
def test_a_long_task_goes_on_only_when_you_say_so(answer, ok):
    replies = [click("Next"), click("Other", x=100), click("Next"), DONE]
    r, _, _, ui = run("Click through these pages", *replies, answers=[answer], cfg=Config(max_steps=3))
    assert ui.questions == ["This takes longer than I thought. Shall I go on?"] and r.ok is ok


@pytest.mark.parametrize("answers, opened", [
    (["yes"], "Safari"), (["No, open Notes"], "Notes"), (["open Notes"], "Notes"), (["no", "open Mail"], "Mail")])
def test_a_request_that_may_be_misheard(answers, opened):
    _, d, _, ui = run("open safari", answers=answers, sure=False)
    assert ui.questions[0] == "Did you say: open safari?" and d.calls == [("open_app", opened)]


@pytest.mark.parametrize("answer, most, n", [
    ("the second one", 3, 2), ("Two.", 3, 2), ("number three", 3, 3), ("one", 3, 1), ("the last one", 4, 4),
    ("the third one please", 3, 3), ("four", 3, None), ("the blue one", 3, None), ("WhatsApp", 2, None), ("2", 3, 2)])
def test_numbers(answer, most, n):
    assert questions.number(answer, most) == n


@pytest.mark.parametrize("answer, app", [
    ("in WhatsApp please", "WhatsApp"), ("Whats app.", "WhatsApp"), ("What's up?", "WhatsApp"),
    ("the second one", "WhatsApp"), ("Messages", "Messages"),
    ("either", "Messages"), ("Telegram", None), ("I don't know", None)])
def test_the_app_in_an_answer(answer, app):
    assert questions.chosen(answer, ["Messages", "WhatsApp"]) == app


def test_every_preference_is_a_setting():
    assert all(getattr(Config(), job.setting) == "" for job in questions.JOBS)
    assert questions.job("Text Priya that I'm late", {n: Path(n) for n in HAVE})[1] == ["Messages", "WhatsApp"]
