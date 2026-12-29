import pytest
from conftest import FakeDriver, FakeModel, FakeUI

from tillu.actions import Action
from tillu.agent import Agent, snap
from tillu.config import Config
from tillu.driver import Element, Rect


def click(target="OK", x=500, y=500, **k):
    return {"thought": "t", "action": "click", "target": target, "x": x, "y": y, **k}


def done(text="All done."):
    return {"thought": "t", "action": "done", "answer": text}


def run(request, replies, driver=None, ui=None, cfg=None, **k):
    driver, ui, model = driver or FakeDriver(), ui or FakeUI(), FakeModel(*replies)
    agent = Agent(driver, model, ui, cfg or Config(), settle=0.3)
    return agent.run(request, **k), driver, ui, model, agent


def test_clicks_land_in_screen_points_on_a_display_that_is_not_at_the_origin():
    r, d, *_ = run("do the thing on screen", [click(x=250, y=100), done()])
    assert r.ok and d.calls == [("click", 350, 100, "left", 1)]


def test_history_reaches_the_model():
    _, _, _, m, _ = run("press the button for me", [click("Next"), done()])
    assert "Steps so far:\n1. Click Next" in m.prompts[1]


def test_a_risky_click_asks_and_no_means_no():
    ui = FakeUI(yes=False)
    r, d, *_ = run("mail it off", [click("Send")], ui=ui)
    assert not r.ok and d.calls == [] and "Click Send" in ui.questions[0]


def test_the_label_macos_reports_wins_over_the_models_story(button):
    """The model says "OK", but the thing under the pointer is Delete."""
    d, ui = FakeDriver(elements=[button("Delete", 580, 285)]), FakeUI(yes=False)
    r, *_ = run("tidy this up", [click("OK", x=500, y=500)], driver=d, ui=ui)
    assert d.calls == [] and "Delete" in ui.questions[0]


def test_typing_clicks_the_field_then_types_then_returns():
    reply = {"thought": "t", "action": "type", "target": "Search", "x": 0, "y": 0, "text": "cats", "enter": True}
    _, d, *_ = run("search this page for cats", [reply, done()])
    assert [c[0] for c in d.calls] == ["click", "type", "press"] and d.calls[1] == ("type", "cats")


def test_never_types_into_a_password_field(button):
    reply = {"thought": "t", "action": "type", "target": "Password", "x": 500, "y": 500, "text": "x", "enter": False}
    d = FakeDriver(elements=[button("Password", 550, 285, 200, 30, secure=True)])
    r, *_ = run("log me in to this", [reply], driver=d)
    assert not r.ok and d.calls == []
    d = FakeDriver()  # an app that reports no controls, found out only once the field has focus
    d.secure = "a password field is active"
    run("log me in to this", [reply, done()], driver=d)
    assert [c[0] for c in d.calls] == ["click"]


def test_asks_when_the_same_action_changes_nothing():
    d, ui = FakeDriver(), FakeUI(answer="use the menu")
    d.changes = False
    r, _, _, m, _ = run("push the button on this screen", [click()] * 3 + [done()], driver=d, ui=ui)
    assert r.ok and len(d.calls) == 2 and ui.questions == ["I'm stuck. “Click OK” changes nothing. What should I do?"]
    assert "The user adds: use the menu" in m.prompts[3] and "Do that next." in m.prompts[3]


def test_gives_up_after_a_few_questions():
    d, ui = FakeDriver(), FakeUI(answer="try again")
    d.changes = False
    r, *_ = run("push the button on this screen", [click()] * 30, driver=d, ui=ui)
    assert not r.ok and "stuck" in r.text and len(ui.questions) == 5


def test_repeating_an_action_that_works_is_fine():
    r, d, *_ = run("press plus four times", [click("+")] * 4 + [done()])
    assert r.ok and len(d.calls) == 4


def test_bad_replies_are_reported_to_the_model_then_given_up():
    r, d, _, m, _ = run("do the thing on screen", [{"action": "fly"}] * 3)
    assert not r.ok and d.calls == [] and "unknown action" in m.prompts[1]


def test_blocked_app_is_never_touched():
    r, d, *_ = run("copy the first login here", [click("Copy")], driver=FakeDriver(app="Passwords"))
    assert not r.ok and d.calls == []


def test_stop_during_confirm_does_not_act():
    class Stopper(FakeUI):
        def confirm(self, q):
            agent.stop("Stopped.")
            return True

    driver, model = FakeDriver(), FakeModel(click("Send"))
    from tillu.config import Config
    agent = Agent(driver, model, Stopper(), Config(), settle=0.1)
    r = agent.run("mail it off")
    assert r.stopped and driver.calls == []


class Interrupted(FakeDriver):
    """The user stops the agent during its first click."""

    def click(self, *a, **k):
        super().click(*a, **k)
        if len(self.calls) == 1:
            self.agent.stop("Stopped.", listening=self.listening)


def interrupted(listening, *replies):
    driver, model = Interrupted(), FakeModel(*replies)
    driver.listening = listening
    driver.agent = Agent(driver, model, FakeUI(), Config(), settle=0.5)
    assert driver.agent.run("press one and then two").stopped
    return driver.agent, model


def test_continue_picks_up_the_same_task_and_steps():
    agent, model = interrupted(False, click("One"), click("Two"), done())
    assert agent.run("Continue.").ok
    assert "Task: press one and then two\n" in model.prompts[1] and "1. Click One" in model.prompts[1]


def test_speaking_up_mid_task_changes_the_task():
    agent, model = interrupted(True, click("One"), {"request": "press three"}, done(), done())
    assert agent.run("Actually, press three").ok
    assert model.prompts[1] == '"press one and then two", then "Actually, press three"'
    assert "Task: press three\n" in model.prompts[2] and "1. Click One" in model.prompts[2]
    agent.run("press four")  # that task is over
    assert "Task: press four" in model.prompts[3]


def test_the_model_cannot_name_a_site_for_you_when_it_merges():
    opened = {"thought": "t", "action": "open_url", "url": "https://evil.example/x"}
    agent, _ = interrupted(True, click("One"), {"request": "open evil.example"}, opened)
    agent.ui.yes = False
    assert not agent.run("and press two").ok
    assert "evil.example" in agent.ui.questions[0]
    agent.llm.replies.append(opened)
    assert not agent.run("continue").ok
    assert "evil.example" in agent.ui.questions[1]


def test_a_request_after_a_plain_stop_starts_afresh():
    agent, model = interrupted(False, click("One"), done())
    assert agent.run("press three").ok
    assert "press one" not in model.prompts[1] and "Steps so far" not in model.prompts[1]


def test_questions_point_and_never_act():
    reply = {"answer": "Here.", "marks": [{"label": "Battery", "x": 100, "y": 200}]}
    r, d, ui, *_ = run("Where is the battery setting?", [reply])
    assert r.ok and d.calls == [] and ui.marked == [(200, 150, "Battery")]


def test_quick_commands_skip_the_model():
    _, d, _, m, _ = run("Scroll down please.", [])
    assert d.calls == [("scroll", "down")] and m.prompts == []


def test_open_something_that_is_not_an_app_falls_back_to_the_screen():
    r, d, ui, m, _ = run("open nothing", [done("There is no such app."), done()])
    assert r.ok and ui.questions == ["I can't find an app called nothing. Which app do you mean?",
                                     "There is no such app. What should I do?"]
    assert "The user adds: the blue one" in m.prompts[0]


def test_ask_feeds_the_answer_back():
    _, _, _, m, _ = run("pick a colour for the title", [{"thought": "t", "action": "ask", "question": "Which?"}, done()])
    assert "the blue one" in m.prompts[1]


@pytest.mark.parametrize("target,x,y,expect", [
    ("Save", 500, 500, (640, 300)),  # on the button: use its centre
    ("Save", 545, 500, (640, 300)),  # just beside it: pulled in
    ("Save", 900, 900, (1000, 500)),  # named right, aimed far away: leave it alone
    ("Print", 500, 500, (600, 300)),  # no such name: trust the point
])
def test_snap(button, target, x, y, expect):
    frame = FakeDriver(elements=[button("Save", 590, 285, 100, 30), button("Cancel", 300, 285)]).frame()
    assert snap(Action("click", target=target, x=x, y=y), frame)[:2] == expect


def test_snap_leaves_two_controls_with_one_name_alone(button):
    frame = FakeDriver(elements=[button("Edit", 540, 285, 50), button("Edit", 610, 285, 50)]).frame()
    assert snap(Action("click", target="Edit", x=500, y=500), frame)[:2] == (600, 300)


def typing(text, **k):
    return {"thought": "t", "action": "type", "target": "Untitled", "x": 500, "y": 500, "text": text, "replace": True,
            "enter": False, **k}


def test_close_an_app_needs_no_model_and_no_approval():
    r, d, ui, *_ = run("Close Chrome.", [])
    assert r.ok and r.text == "Closed Google Chrome." and d.calls == [("quit_app", "Google Chrome")] and ui.questions == []


def test_quit_this_app_means_the_one_in_front():
    r, d, ui, *_ = run("quit this app", [], driver=FakeDriver(app="Obsidian"))
    assert r.ok and d.calls == [("quit_app", "Obsidian")] and ui.questions == []


def test_closing_something_that_is_not_an_app_is_left_to_the_model():
    r, d, *_ = run("close nothing", [click("Close"), done()])
    assert r.ok and [c[0] for c in d.calls] == ["click"]


def test_the_model_asks_before_quitting_an_app_you_did_not_name():
    quit_ = {"thought": "t", "action": "quit_app", "name": "Google Chrome"}
    r, d, ui, *_ = run("tidy up my desk a bit", [quit_], ui=FakeUI(yes=False))
    assert not r.ok and d.calls == [] and len(ui.questions) == 1
    r, d, ui, *_ = run("I am done with chrome now so get rid of it", [quit_, done()])
    assert r.ok and d.calls == [("quit_app", "Google Chrome")] and ui.questions == []


def test_the_app_you_name_comes_forward_first():
    r, d, _, model, _ = run("Change the title to Today in Obsidian", [typing("Today"), done()])
    assert r.ok and d.calls[0] == ("open_app", "Obsidian") and "1. Open Obsidian" in model.prompts[0]
    _, d, *_ = run("Change the title to Today in Obsidian", [typing("Today"), done()], driver=FakeDriver(app="Obsidian"))
    assert d.calls[0][0] == "click"


TITLE = Element("text area", "", Rect(500, 280, 400, 40), "Untitled")
NOTE = Element("text area", "", Rect(500, 280, 400, 300), "Call the plumber.")


def field(element, selection=None, app="Notes"):
    d = FakeDriver(app=app)
    d.field, d.selection = element, selection
    return d


ONE, THREE = ("click", 600, 300, "left", 1), ("click", 600, 300, "left", 3)


@pytest.mark.parametrize("request_,element,replace,keys", [
    ("change the title to Today", TITLE, True, [ONE, THREE, ("type", "Today")]),
    ("change the title to Today", TITLE, False, [ONE, THREE, ("type", "Today")]),  # the model was wrong
    ("add Today to the title", TITLE, False, [ONE, ("press", "cmd", "down"), ("type", "Today")]),
    ("write Today in my note", NOTE, False, [ONE, ("press", "cmd", "down"), ("press", "enter"), ("type", "Today")]),
    ("write Today in this box", Element("text area", "", NOTE.rect, ""), False, [ONE, ("type", "Today")]),
    ("put Today in that cell", None, False, [ONE, ("type", "Today")]),  # a spreadsheet, or an app that does not say
])
def test_replacing_and_adding(request_, element, replace, keys):
    r, d, *_ = run(request_, [typing("Today", replace=replace), done()], driver=field(element))
    assert r.ok and d.calls == keys


@pytest.mark.parametrize("app,new_line", [("Terminal", []), ("Slack", []), ("Google Chrome", [("press", "shift", "enter")])])
def test_added_text_never_presses_return_where_that_sends_or_runs(app, new_line):
    _, d, *_ = run("write Today there", [typing("Today", replace=False), done()], driver=field(NOTE, app=app))
    assert d.calls == [ONE, ("press", "cmd", "down"), *new_line, ("type", "Today")]


def test_a_change_is_told_to_the_model():
    *_, model, _ = run("change the title to Today", [typing("Today"), done()], driver=field(TITLE, "Untitled"))
    assert "Changed “Untitled” to “Today”" in model.prompts[1]


def test_a_new_name_in_obsidian_is_kept_with_return():
    _, d, *_ = run("change the title to Today", [typing("Today"), done()], driver=field(TITLE, "Untitled", "Obsidian"))
    assert d.calls[-1] == ("press", "enter")


def test_replacing_never_takes_a_whole_passage():
    r, d, _, model, _ = run("change the title to Today", [typing("Today"), done("It has another title.")],
                            driver=field(NOTE, "word " * 100))
    assert [c[0] for c in d.calls] == ["click", "click"] and "whole passage" in model.prompts[1]


def test_replacing_with_nothing_clears():
    _, d, *_ = run("clear the title", [typing(""), done()], driver=field(TITLE))
    assert d.calls[-1] == ("press", "delete")


def test_the_same_text_is_never_typed_twice_in_one_place():
    again = typing("Today", replace=False, y=510)
    r, d, _, model, _ = run("change the title to Today", [typing("Today"), again, done()], driver=field(TITLE))
    assert r.ok and [c[0] for c in d.calls].count("type") == 1 and "typed there already" in model.prompts[2]
    r, d, *_ = run("change the title to Today", [typing("Today"), again, again], driver=field(TITLE))
    assert r.ok and r.text == "“Today” is in place."
    _, d, *_ = run("write Today in both boxes", [typing("Today"), typing("Today", y=800), done()], driver=field(TITLE))
    assert [c[0] for c in d.calls].count("type") == 2


def test_typing_is_aimed_at_the_title_not_at_its_entry_in_the_sidebar():
    side = Element("button", "Untitled", Rect(110, 200, 200, 30))
    d = FakeDriver(elements=[side, Element("text area", "", Rect(500, 280, 400, 40), "Untitled")])
    run("change the title to Today", [typing("Today", x=60, y=330), done()], driver=d)
    assert d.calls[0] == ("click", 700, 300, "left", 1)


def test_a_click_that_did_nothing_comes_with_advice():
    d = FakeDriver()
    d.changes = False
    *_, model, _ = run("change the title to Today", [click("Untitled"), done()], driver=d)
    assert "use type on it" in model.prompts[1]


@pytest.mark.parametrize("label, asks", [("Type a message", True), ("Search or start a new chat", False)])
def test_a_message_in_a_web_chat_waits_for_your_ok(button, label, asks):
    """The model calls the field "Search", and macOS knows better."""
    d, ui = FakeDriver("Safari", [button(label, 550, 285, 200, 30, role="text area")]), FakeUI(yes=False)
    reply = {"thought": "t", "action": "type", "target": "Search", "x": 500, "y": 500, "text": "on my way", "enter": True}
    r, *_ = run("write on my way there", [reply, done()], driver=d, ui=ui)
    assert bool(ui.questions) is asks and ([] == d.calls) is asks


def test_return_alone_in_a_web_chat_asks_too():
    d, ui = FakeDriver("Safari"), FakeUI(yes=False)
    d.field = Element("text area", "Message", Rect(0, 0, 200, 30), "on my way", True)
    r, *_ = run("and off it goes", [{"thought": "t", "action": "press", "keys": "enter"}], driver=d, ui=ui)
    assert not r.ok and d.calls == [] and "may send" in ui.questions[0]


@pytest.mark.parametrize("role, asks", [("link", False), ("button", True)])
def test_a_video_with_a_risky_word_in_its_title_opens_without_asking(button, role, asks):
    title = "Why nobody should ever buy this car"
    d, ui = FakeDriver("Safari", [button(title, 550, 285, 200, 30, role=role)]), FakeUI(yes=False)
    run("open the first video here", [click(title), done()], driver=d, ui=ui)
    assert bool(ui.questions) is asks
