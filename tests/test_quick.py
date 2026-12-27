import pytest
from conftest import FakeUI
from test_agent import click, done, interrupted, run

from tillu import quick


@pytest.mark.parametrize("said,what", [
    ("Take a note.", "note"), ("make a quick note in Obsidian", "note"), ("in obsidian, take a note", "note"),
    ("Can you take a note for me?", "note"), ("open Google Docs and then write some notes", "note"),
    ("add a note to this file", "note"), ("write an email", "email"), ("write an email to my boss in Gmail", "email"),
    ("send a message to Priya", "message"), ("send a text message to mum", "text"), ("add a reminder", "reminder"),
    ("set a reminder for tomorrow at 5 p.m.", "reminder"), ("leave a comment on this video", "comment"),
    ("open YouTube and leave a comment", "comment"), ("write something down", "text"),
])
def test_requests_that_do_not_say_what_to_write(said, what):
    assert quick.unsaid(said) == what


@pytest.mark.parametrize("said", [
    "take a note saying buy milk", "take a note: buy milk", "Take a note, buy milk", "take a note in Obsidian buy milk",
    "take a note that the plumber comes at five", "make a note to buy milk", "make a note of this", "take a note on whales",
    "write an email to Sam about lunch", "write an email about lunch", "send a message to Sam saying hello",
    "write an email to Sam thanking him", "create a new note", "make a new note", "open Obsidian and create a note",
    "add a reminder to call mum", "set a reminder for the dentist", "leave a comment saying great video", "open my note",
    "write a poem", "send this email",
])
def test_requests_that_say_it_or_can_do_without(said):
    assert quick.unsaid(said) is None


def written(request, answer):
    return run(request, [done()], ui=FakeUI(answer=answer))


@pytest.mark.parametrize("request_, question, task", [
    ("Take a note.", "note", "take a note: Buy milk, Sam!"),
    ("Open Obsidian and take a note", "note", "open obsidian and take a note: Buy milk, Sam!"),
    ("Can you write an email to Sam please", "email", "write an email to sam: Buy milk, Sam!"),
])
def test_a_request_to_write_something_asks_what(request_, question, task):
    r, _, ui, model, agent = written(request_, "Buy milk, Sam!")
    assert r.ok and ui.questions == [f"What should the {question} say?"]
    assert model.prompts[0].startswith(f"Task: {task}\n") and agent.request == task


def test_the_words_to_write_do_not_choose_the_app():
    _, d, _, model, _ = written("Make a note in Obsidian", "Fix the login page in Chrome")
    assert d.calls == [("open_app", "Obsidian")] and "in obsidian: Fix the login page in Chrome\n" in model.prompts[0]


def test_the_words_for_a_website_keep_their_capitals():
    _, d, _, model, _ = written("Open YouTube and leave a comment", "Great video, Sam!")
    assert d.calls == [("open_url", "https://www.youtube.com")]
    assert model.prompts[0].startswith("Task: leave a comment: Great video, Sam!\n")


def test_a_long_answer_is_not_written_by_the_model():
    long = "The plumber comes on Friday. " * 10 + "Ask for Sam."
    for request in ("Take a note", "Leave a comment on this video", "Draft an email to Sam", "Set a reminder"):
        *_, model, _ = written(request, long)
        assert ": [TEXT 1]\n" in model.prompts[0] and "plumber" not in model.prompts[0]


def test_nothing_is_written_without_an_answer():
    r, d, _, model, _ = written("Take a note", None)
    assert not r.ok and r.text.startswith("Waiting for your answer") and model.prompts == [] and d.calls == []
    r, d, _, model, _ = written("Take a note", "Never mind.")
    assert r.stopped and model.prompts == [] and d.calls == []


def test_a_note_as_a_change_to_a_task_has_its_words_too():
    agent, model = interrupted(True, click("One"), {"request": "press one and take a note: buy milk"}, done())
    agent.ui.answer = "buy milk"
    assert agent.run("And take a note").ok and agent.request == "press one and then two\nand take a note: buy milk"
    assert model.prompts[1] == '"press one and then two", then "and take a note: buy milk"'
