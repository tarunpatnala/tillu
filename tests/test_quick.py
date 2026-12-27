import pytest
from conftest import FakeDriver, FakeUI
from test_agent import click, done, interrupted, run

from tillu import quick
from tillu.driver import Element, Rect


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


@pytest.mark.parametrize("said,words,enter", [
    ("Type hello world", "hello world", False), ("Type Hello, Sam! How are you?", "Hello, Sam! How are you?", False),
    ("Write down buy milk", "buy milk", False), ("write I'm on my way", "I'm on my way", False),
    ("Type cats and press enter.", "cats", True), ("Type: see you soon. Then hit the Return key", "see you soon.", True),
    ("Can you type hello world?", "hello world", False), ("type yes please", "yes please", False),
    ("type hello, please.", "hello", False), ("type see you there", "see you there", False),
    ("type my name is Tarun", "my name is Tarun", False), ("type thanks for the message", "thanks for the message", False),
    ("type bbc.co.uk/Sport and press return", "bbc.co.uk/Sport", True), ('type "Hello" and press enter', "Hello", True),
    ("Type:\nDear Sam,\nthank you, and then make sure you rest. " + "It was a long week. " * 5 + "Tarun",
     "Dear Sam,\nthank you, and then make sure you rest. " + "It was a long week. " * 5 + "Tarun", False),
])
def test_dictated_words(said, words, enter):
    a = quick.dictated(said)
    assert (a.kind, a.text, a.enter, a.here) == ("type", words, enter, True)


@pytest.mark.parametrize("said", [
    "type cats in the search bar", "type cats in search", "type in the title Today", "type hello world as the title",
    "write Today in both boxes", "write Today there", "type cats on YouTube", "type cats and click the first result",
    "type hello and send it", "type cats, press enter and open the first one", "write a poem about rain",
    "write an email to Sam", "write me two lines", "write it again", "write to Sam", "write code that sorts a list",
    "write two lines about rain", "write happy birthday to Sam", "type it", "type that again", "type what's on the screen",
    "write down the number on this page", "type my email address", "type hello in Telugu", "type hello three times",
    "write down a note: buy milk", "type this into the title: Today", "type the following: Today",
    "typewriter", "type", "how do I type an accent",
])
def test_these_ask_for_more_than_typing(said):
    assert quick.dictated(said) is None


BOX = Element("text area", "Message", Rect(500, 280, 400, 40), "Hi", True)


def dictate(request, *replies, app="Notes", box=BOX, yes=True, secure=""):
    d, ui = FakeDriver(app=app), FakeUI(yes=yes)
    d.field, d.secure = box, secure
    r, _, _, model, _ = run(request, replies, driver=d, ui=ui)
    return r, d, ui, model


def test_words_are_typed_at_the_cursor_without_a_click_or_a_model():
    r, d, ui, model = dictate("Type Hello, World!")
    assert r.ok and d.calls == [("type", "Hello, World!")] and ui.questions == [] and model.prompts == []
    assert r.text == "Type “Hello, World!” in Message"
    r, d, *_ = dictate("write buy milk and press enter", box=Element("text area", "", BOX.rect))
    assert d.calls == [("type", "buy milk"), ("press", "enter")] and r.text == "Type “buy milk” and press Return"


@pytest.mark.parametrize("app, request_, asks", [
    ("Slack", "Type on my way and press enter", True), ("Slack", "Type on my way", False),
    ("Terminal", "Type ls", True), ("Notes", "Type on my way and press enter", False),
])
def test_dictated_words_pass_the_safety_check(app, request_, asks):
    r, d, ui, _ = dictate(request_, app=app, yes=False)
    assert bool(ui.questions) is asks and r.ok is not asks and (d.calls == []) is asks
    r, d, *_ = dictate(request_, app=app)
    assert r.ok and d.calls[0][0] == "type"


def test_you_hear_of_it_when_the_words_did_not_arrive():
    d = FakeDriver()
    d.field, d.takes_text = BOX, False
    r, *_ = run("Type hello", [], driver=d)
    assert not r.ok and r.text == "Type “hello” in Message, but the field says “Hi”"


def test_a_new_line_in_a_field_of_one_line_does_not_send_it():
    _, d, ui, _ = dictate("Type: on my way\nsee you soon", app="Slack")
    assert d.calls == [("type", "on my way see you soon")]
    _, d, *_ = dictate("Type: on my way\nsee you soon", box=Element("text area", "Body", Rect(500, 280, 400, 300)))
    assert d.calls == [("type", "on my way\nsee you soon")]


def test_dictated_words_never_go_into_a_password_field():
    r, d, _, model = dictate("Type hunter two", secure="a password field is active, and I never type in those")
    assert r.text == "Not done: a password field is active, and I never type in those." and not r.ok
    assert d.calls == [] and model.prompts == []
    r, d, *_ = dictate("Type hunter two", box=Element("text field", "", BOX.rect, "", True, secure=True))
    assert not r.ok and d.calls == []


def test_dictation_counts_as_a_command_when_two_wordings_differ():
    agent = interrupted(False, click("One"))[0]
    assert agent.makes_sense("Type hello world") == 2 and agent.makes_sense("Tight hello world") == 0


def test_the_model_types_when_the_cursor_is_in_no_text_field_or_an_app_is_named():
    reply = {"thought": "t", "action": "type", "target": "Name", "x": 500, "y": 500, "text": "cats", "enter": False}
    r, d, _, model = dictate("Type cats", reply, done(), box=None)
    assert r.ok and d.calls[0][0] == "click" and model.prompts[0].startswith("Task: Type cats\n")
    for request in ("type cats in Obsidian", "type cats into Obsidian"):
        r, d, _, model = dictate(request, done())
        assert ("type", "cats") not in d.calls and len(model.prompts) == 1


def test_words_that_change_a_task_are_not_typed_as_they_are():
    agent, model = interrupted(True, click("One"), {"request": "press one and type cats"}, done())
    agent.driver.field = BOX
    assert agent.run("type cats").ok and ("type", "cats") not in agent.driver.calls
    assert model.prompts[1] == '"press one and then two", then "type cats"'


@pytest.mark.parametrize("said,what", [
    ("Turn the volume up.", "volume up"), ("turn up the music a bit", "volume up"), ("make it a little louder", "volume up"),
    ("Turn it up", "volume up"), ("quieter", "volume down"), ("lower the volume", "volume down"),
    ("Set the volume to 30 percent", "volume 30"), ("turn it down to 5%", "volume 5"), ("volume 100", "volume 100"),
    ("set the volume to thirty", "volume 30"), ("turn the volume up to a hundred percent", "volume 100"),
    ("Mute", "mute"), ("mute the video", "mute"), ("turn off the sound", "mute"), ("Unmute my Mac", "unmute"),
    ("Next song", "next track"), ("skip this track", "next track"), ("play the previous song", "previous track"),
    ("Pause the music", "play or pause"), ("play music", "play or pause"), ("stop this song", "play or pause"),
    ("turn the brightness up", "brightness up"), ("dim the screen", "brightness down"),
    ("Lock the screen", "lock"), ("Lock my Mac please", "lock"), ("Can you take a screenshot?", "screenshot"),
    ("Turn on dark mode", "dark on"), ("switch to dark mode", "dark on"), ("turn dark mode off", "dark off"),
    ("switch to light mode", "dark off"),
])
def test_what_macos_does_by_itself_needs_no_model(said, what):
    a = quick.match(said)
    assert (a.kind, a.text) == ("system", what) and a.describe()
    r, d, ui, model, agent = run(said, [])
    assert r.ok and r.text == f"Did {what}." and d.calls == [("system", what)]
    assert ui.questions == [] and model.prompts == [] and agent.makes_sense(said) == 2


@pytest.mark.parametrize("said", [
    "set the volume to 30 in Spotify", "set the volume to 130", "set it to 30", "turn the volume up by 10", "turn it off",
    "mute the microphone", "mute this tab", "mute this conversation", "mute notifications", "turn the heating up",
    "play the song", "play the next video", "pause", "play my music video", "make it brighter", "lock the door",
    "lock this note", "take a screenshot of this window", "take a screenshot and send it to Sam",
    "turn on dark mode in Obsidian", "turn on the Dark mode switch", "turn up the keyboard brightness",
])
def test_these_are_about_something_else(said):
    assert quick.match(said) is None


def test_a_video_and_a_website_come_before_the_music_and_the_mac():
    from test_video import Player

    d = Player(playing=True)
    assert run("Pause the video", [], driver=d)[0].ok and d.history == [("playing", False)]
    _, d, _, model, _ = run("Open YouTube and turn on dark mode", [done()])
    assert d.calls == [("open_url", "https://www.youtube.com")] and "Task: turn on dark mode\n" in model.prompts[0]


def test_the_model_cannot_ask_for_what_only_you_may():
    reply = {"thought": "t", "action": "system", "text": "lock"}
    r, d, _, model, _ = run("tidy up this screen for me", [reply] * 3)
    assert not r.ok and d.calls == [] and "unknown action" in model.prompts[1]


def test_what_cannot_be_done_is_said():
    d = FakeDriver()
    d.system = lambda what: (_ for _ in ()).throw(LookupError("macOS cannot mute this sound output"))
    r, *_ = run("mute", [], driver=d)
    assert not r.ok and r.text == "macOS cannot mute this sound output."


def test_no_caption_is_in_the_way_of_a_screenshot():
    class Watcher(FakeUI):
        def status(self, text): seen.append(text)

    seen = []
    run("take a screenshot", [], ui=Watcher())
    run("mute", [], ui=Watcher())
    assert seen == ["", "Mute the sound"]
