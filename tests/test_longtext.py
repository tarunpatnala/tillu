import pytest
from conftest import FakeDriver, FakeUI
from test_agent import NOTE, done, field, run, typing
from test_parts import server  # noqa: F401

from tillu import longtext
from tillu.driver import Element, Rect
from tillu.llm import BadReply, ModelError

LONG = "Dear Sam, thank you for the lovely Dinner. " * 65 + "Yours, Tarun"
SHORT = "Dear Sam, thank you. " * 9  # still short enough for the model to repeat


def out(request, said=None):
    task, texts = longtext.take_out(request, said or request)
    return task.split("\n[TEXT 1] stands for")[0], texts


@pytest.mark.parametrize("request_, task", [
    (f"Type this into the note: {LONG}", "Type this into the note: [TEXT 1]"),
    (f"Type this into the note:\n\n{LONG}", "Type this into the note:\n\n[TEXT 1]"),
    (f"Reply to Sam saying {LONG}", "Reply to Sam saying [TEXT 1]"),
    (f"Reply to Sam saying that {LONG}, and send it.", "Reply to Sam saying that [TEXT 1], and send it."),
    (f"Text Sam: {LONG}. Then press send", "Text Sam: [TEXT 1] Then press send"),
    (f'Write "{LONG}" at the end of "My day: June"', 'Write [TEXT 1] at the end of "My day: June"'),
    (f"Add to “My day: June”: {LONG}", "Add to “My day: June”: [TEXT 1]"),
    (f'Put this in the note: "{LONG}" and save it', "Put this in the note: [TEXT 1] and save it"),
    (f"In Notes, at 10:30: write: {LONG}", "In Notes, at 10:30: write: [TEXT 1]"),
])
def test_long_text_to_type_is_taken_out(request_, task):
    short, (text,) = out(request_)
    assert short == task and text.rstrip(".") == LONG


@pytest.mark.parametrize("request_", [
    "Type this into the note: buy milk", f"Type this into the note: {SHORT}", f"Reply to Sam saying {SHORT}",
    "Open the mail app and find the last message from Sam. " * 6,
    f"Do the following: {'open the mail app and write to Sam. ' * 9}",
    f"Follow these steps and type what they say: {LONG}", f'Translate "{LONG}" into French and type it here',
    f"Write an email to Sam covering these points: {LONG}", f"Fill in the form: {LONG}",
    f'Find the email that has "{LONG}" in it',
    f'Write "Hello" in the box and then do all of the other things on the list. {SHORT}{SHORT} Then add "Bye" to it',
])
def test_everything_else_is_left_as_it_is(request_):
    assert longtext.take_out(request_, request_) == (request_, [])


def test_two_long_texts():
    a, b = "One. " * 50, "Two. " * 50
    task, texts = longtext.take_out(f'Type "{a}" in the title and "{b}" in the note', "")
    assert task.startswith("Type [TEXT 1] in the title and [TEXT 2] in the note\n") and task.count("\n") == 1
    assert texts == [a.strip(), b.strip()] and longtext.put_back("[TEXT 2]", texts) == b.strip()


def test_the_users_own_capitals_and_what_the_agent_added_to_the_request():
    said = f"Open Gmail and write a message saying {LONG}"
    task = f"write a message saying {LONG.lower()}\nThe page for it is open: Opened Gmail."
    short, texts = longtext.take_out(task, said)
    assert texts == [LONG] and short.startswith("write a message saying [TEXT 1]\nThe page for it is open: Opened Gmail.\n")


@pytest.mark.parametrize("wrote", ["[TEXT 1]", "[Text 1]", "[ TEXT1 ]", "TEXT 1"])
def test_the_placeholder_is_understood_however_it_is_written(wrote):
    assert longtext.put_back(f"Hi. {wrote}", ["one"]) == "Hi. one"


@pytest.mark.parametrize("wrote", ["[TEXT 2]", "[TEXT 0]", "some text 1", "CONTEXT 1"])
def test_nothing_else_is_taken_for_it(wrote):
    assert longtext.put_back(wrote, ["one"]) == wrote
    assert longtext.put_back("[TEXT 1]", []) == "[TEXT 1]"


EMPTY = Element("text area", "", NOTE.rect, "")


def test_the_model_names_the_place_and_the_whole_text_is_typed():
    steps = [typing("[TEXT 1]", replace=False), typing("[TEXT 1]", replace=False), done("I typed [TEXT 1] into it.")]
    r, d, _, m, agent = run(f"Type this into the note: {LONG}", steps, driver=field(EMPTY))
    assert [c for c in d.calls if c[0] == "type"] == [("type", LONG)]
    assert "Task: Type this into the note: [TEXT 1]\n[TEXT 1] stands for a text of 2807 characters." in m.prompts[0]
    assert "1. Type “[TEXT 1]” in Untitled" in m.prompts[1] and "“[TEXT 1]” is typed there already." in m.prompts[2]
    assert not any("lovely" in p for p in m.prompts)
    assert r.ok and r.text.startswith("I typed Dear Sam") and len(r.text) < 200


def test_a_step_in_a_field_of_one_line_is_told_with_the_placeholder():
    text = "One line.\nAnother line.\n" * 12
    title = Element("text area", "", Rect(500, 280, 400, 40), "Untitled")
    _, d, _, m, _ = run(f'change the title to "{text}"', [typing("[TEXT 1]"), done()], driver=field(title, "Untitled"))
    assert d.calls[-1] == ("type", " ".join(text.split())) and "Changed “Untitled” to “[TEXT 1]”" in m.prompts[1]


def test_the_safety_check_and_the_card_get_the_real_text():
    lines = "Dear Sam,\nthank you for dinner.\n" * 9
    ui = FakeUI(yes=False)
    r, d, *_ = run(f"Reply to Sam saying {lines}", [typing("[TEXT 1]")], driver=FakeDriver(app="Messages"), ui=ui)
    assert not r.ok and d.calls == []
    asked = ui.questions[0]
    assert "to “Dear Sam,\nthank you" in asked and asked.endswith("thank you for…”?\nReturn may send this in Messages.")


def test_short_text_is_shown_and_told_in_full():
    ui = FakeUI()
    *_, m, _ = run("Reply to Sam", [typing(SHORT, enter=True), done()], driver=FakeDriver(app="Messages"), ui=ui)
    assert SHORT in ui.questions[0] and SHORT in m.prompts[1]


CUT = BadReply("The model's reply was cut off because it was too long")


@pytest.mark.parametrize("bad, ok", [(2, True), (3, False)])
def test_a_reply_that_was_cut_off_is_asked_for_again(bad, ok):
    r, d, _, m, _ = run("write a poem in my note", [CUT] * bad + [typing("Roses are red."), done()])
    assert r.ok is ok and "Your last reply was not usable: The model's reply was cut off" in m.prompts[1]
    assert ok or r.text == ("The model kept writing actions I could not use (The model's reply was cut off because it was "
                            "too long).") and d.calls == []


def test_ollama_not_answering_still_ends_the_task_at_once():
    r, _, _, m, _ = run("write a poem in my note", [ModelError("Ollama is not answering."), done()])
    assert not r.ok and r.text == "Ollama is not answering." and len(m.prompts) == 1


@pytest.mark.parametrize("content, why, message", [
    ('{"thought": "I wr', "length", "cut off"), ("{oops", "stop", "JSON"), ("[1]", "stop", "JSON"), ("", "stop", "JSON"),
])
def test_replies_that_cannot_be_used(server, content, why, message):  # noqa: F811
    client, handler = server
    handler.body = [{"message": {"content": content}}, {"message": {"content": ""}, "done": True, "done_reason": why}]
    with pytest.raises(ValueError, match=message):
        client.chat("s", "u", None, {})


def test_a_reply_has_room_for_the_longest_text_the_schema_allows(server):  # noqa: F811
    client, handler = server
    handler.body = [{"message": {"content": "{}"}, "done": True}]
    client.chat("s", "u", None, {})
    assert handler.sent[-1]["options"]["num_predict"] >= 2000 / 2.5  # characters in a token, on the careful side
