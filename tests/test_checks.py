"""What the Mac shows is read back before the model is believed."""

import pytest
from conftest import FakeDriver, FakeModel, FakeUI
from test_agent import NOTE, TITLE, click, done, field, run, typing

from tillu import switches
from tillu.agent import Agent
from tillu.config import Config
from tillu.driver import Element, Rect

ASK, SAYS = "change the title to Today", ", but the field says"


def stuck(element, value=None, app="Notes"):
    """A field that does not take what is typed. With `value`, it says that instead."""
    d = field(element, app=app)
    d.takes_text = False
    if value is not None:
        d.type_text = lambda text: (FakeDriver.type_text(d, text), setattr(d, "field", Element(
            element.role, "", element.rect, value, True)))
    return d


def test_text_that_did_not_arrive_is_told_and_may_be_typed_again():
    r, d, _, m, _ = run(ASK, [typing("Today"), typing("Today"), done()], driver=stuck(TITLE))
    assert r.ok and "1. Change Untitled to “Today”, but the field says “Untitled”" in m.prompts[1]
    assert [c[0] for c in d.calls].count("type") == 2


def test_text_that_was_changed_is_told_but_not_typed_twice():
    r, d, _, m, _ = run(ASK, [typing("Todayy"), typing("Todayy"), done()], driver=stuck(TITLE, "Today"))
    assert "but the field says “Today”" in m.prompts[1] and "typed there already" in m.prompts[2]
    assert [c[0] for c in d.calls].count("type") == 1


@pytest.mark.parametrize("says", [
    "Untitled TODAY!", "to day\n", "",  # other marks, spaces and capitals, or nothing that can be read
])
def test_nothing_is_said_when_the_text_is_there_or_cannot_be_read(says):
    *_, m, _ = run(ASK, [typing("“Today”"), done()], driver=stuck(TITLE, says))
    assert SAYS not in m.prompts[1]


@pytest.mark.parametrize("element", [None, Element("text field", "", Rect(110, 60, 50, 20), "12"),
                                     Element("text field", "", TITLE.rect, "12", secure=True)])
def test_another_field_or_none_proves_nothing(element):
    d = field(TITLE)
    d.type_text = lambda text: (d._did("type", text), setattr(d, "field", element))
    *_, m, _ = run(ASK, [typing("Today"), done()], driver=d)
    assert SAYS not in m.prompts[1]


def test_a_slow_app_gets_a_moment():
    d, late = field(TITLE), []
    real = d.focus

    def focus():
        late.append(1)
        return TITLE if len(late) < 4 else real()

    d.focus = focus
    *_, m, _ = run(ASK, [typing("Today"), done()], driver=d)
    assert SAYS not in m.prompts[1] and len(late) == 4


def test_the_end_of_a_long_note_is_shown():
    d = stuck(NOTE, "word " * 100 + "and buy mill")
    *_, m, _ = run("add buy milk to this note", [typing("buy milk", replace=False), done()], driver=d)
    said = m.prompts[1].split("the field says “")[1].split("”")[0]
    assert len(said) <= 60 and said.endswith("and buy mill")


def test_stopping_while_the_field_is_read_does_not_repeat_the_text():
    d = stuck(TITLE)
    agent = Agent(d, FakeModel(typing("Today", enter=True), done()), FakeUI(), Config(), settle=0.3)
    d.type_text = lambda text: (d._did("type", text), agent.stop("Stopped."))
    assert agent.run(ASK).stopped and ("press", "enter") not in d.calls
    assert agent.run("continue").ok and "1. Change Untitled to “Today”" in agent.llm.prompts[1]


# --- switches ---

class Settings(FakeDriver):
    def __init__(self, works=True, **on):
        self.on, self.works = {"Dark mode": False, "Night Shift": False, **on}, works
        super().__init__("Settings")

    @property
    def elements(self):
        return [Element("switch", name, Rect(1000, 100 + 50 * i, 40, 20), "on" if on else "off")
                for i, (name, on) in enumerate(self.on.items())]

    @elements.setter
    def elements(self, _): ...

    def click(self, x, y, button="left", count=1):
        super().click(x, y, button, count)
        if self.works:
            name = list(self.on)[int(y - 100) // 50]
            self.on[name] = not self.on[name]


DARK, SHIFT, SHOWS = click("Dark mode", 920, 120), click("Night Shift", 920, 220), "macOS shows “Dark mode” as off."


def test_a_switch_that_is_not_on_yet_is_told_once():
    r, d, _, m, _ = run("Turn on the Dark mode switch", [done("It is on."), DARK], driver=Settings())
    assert r.ok and r.text == "Dark mode is on." and d.on["Dark mode"] and SHOWS in m.prompts[1]


def test_a_model_that_insists_is_believed_but_the_answer_says_what_the_switch_shows():
    r, d, _, m, _ = run("Turn on the Dark mode switch", [DARK, done("It is on."), done("It is on.")],
                        driver=Settings(works=False))
    assert r.ok and r.text == f"It is on. {SHOWS}" and len(m.prompts) == 3


def test_a_switch_that_is_right_needs_no_second_look():
    d = Settings()
    d.controls = lambda quick=False: pytest.fail("not needed")
    r, _, _, m, _ = run("Set Dark mode and Night Shift to on", [DARK, SHIFT, done("Both are on.")], driver=d)
    assert r.text == "Both are on." and len(m.prompts) == 3


def test_a_switch_that_was_only_slow_is_not_mentioned():
    d = Settings()
    d.controls = lambda quick=False: Settings(**{"Dark mode": True}).elements
    r, _, _, m, _ = run("Turn on the Dark mode switch", [done("It is on.")], driver=d)
    assert r.text == "It is on." and len(m.prompts) == 1


def test_after_a_change_of_mind_only_the_new_wish_counts():
    d = Settings()
    agent = Agent(d, FakeModel({"request": "Turn on Night Shift"}, SHIFT, done("It is on.")), FakeUI(), Config(), settle=0.1)
    agent.last = ("Turn on dark mode", ["Click Appearance"], "Turn on dark mode")
    agent.stop("Stopped, listening.", listening=True)
    assert agent.run("Actually, turn on Night Shift instead").text == "Night Shift is on."


@pytest.mark.parametrize("request_, names", [
    ("Turn on dark mode", ["dark"]), ("Turn off dark mode", []), ("turn off Wi-Fi", ["wifi"]),
    ("Turn on Dark Mode and Night Shift", ["dark", "shift"]), ("Turn wifi off, please", ["wifi"]),
    ("turn on Night Shift, then turn wi-fi off", ["shift", "wifi"]), ("enable “Dark mode”", ["dark"]),
    ("Please switch the dark mode on", ["dark"]), ("make sure that Wi-Fi is off", ["wifi"]),
    ("Uncheck Wi-Fi", ["wifi"]), ("tick the box for Night Shift", ["shift"]), ("turn off dark mode on this Mac", []),
    ("I want you to turn on the switch called Dark mode in the settings", ["dark"]), ("set Wi-Fi to off", ["wifi"]),
    ("write a note and turn on dark mode\nThe page for it is open: Opened GitHub.", ["dark"]),
    # Unclear, or about something else
    ("turn on Wi-Fi calling", []), ("Don't turn on dark mode", []), ("turn on Night Shift instead of dark mode", ["shift"]),
    ("turn off everything but Wi-Fi", []), ("leave Wi-Fi alone", []), ("turn off the sound and open Wi-Fi", []),
    ("check if dark mode is on", []), ("is dark mode on?", []), ("turn on dark mode and turn it off again", []),
    ("turn on dark mode when the sun sets", []), ("turn off notifications", []), ("click Dark mode", []),
    ("turn on the lights", []), ("turn off Wi-Fi and then turn on Wi-Fi", []), ("turn on True Tone", []),
])
def test_which_switches_are_not_as_asked_for(request_, names, button):
    elements = {"dark": button("Dark Mode", 0, 0, role="switch", value="off"),
                "shift": button("Night Shift", 0, 0, role="checkbox", value="off"),
                "wifi": button("Wi\u2011Fi", 0, 0, role="switch", value="on"),
                "lights": button("The lights", 0, 0, role="radio button", value="off"),
                "notifications": button("Notifications", 0, 0, value="on"),
                "tone": button("True Tone", 0, 0, role="switch", value="off"),
                "tone too": button("True Tone", 0, 0, role="switch", value="on")}
    assert switches.wrong(request_, list(elements.values())) == [elements[n] for n in names]


def test_a_task_about_switches_ends_when_macos_shows_them_as_asked():
    d = Settings()
    r, _, _, m, agent = run("Turn on Dark mode and Night Shift.", [DARK, SHIFT], driver=d)
    assert r.ok and r.text == "Dark mode and Night Shift are on." and len(m.prompts) == 2 and agent.last is None


@pytest.mark.parametrize("request_, says", [
    ("Turn on the Dark mode switch", "Dark mode is on."), ("please switch off night shift", "Night Shift is off."),
    ("Can you enable dark mode for me?", "Dark mode is on."),
    ("Disable Night Shift and True Tone", "Night Shift and True Tone are off."),
    ("Turn on Night Shift", ""), ("Turn on dark mode and Bluetooth", ""), ("Turn on dark mode in Obsidian", ""),
    ("Turn on dark mode and close the window", ""), ("Is dark mode on?", ""), ("Turn on dark", ""),
])
def test_when_switches_are_all_there_is_to_do(request_, says, button):
    states = {"Dark mode": "on", "Night Shift": "off", "True Tone": "off"}
    shown = [button(name, 0, 0, role="switch", value=state) for name, state in states.items()]
    assert switches.settled(request_, lambda: shown, {}) == says


def test_switches_on_two_pages_are_remembered(button):
    def page(name, state, more=()):
        return lambda: [button(name, 0, 0, role="switch", value=state), *more]

    known, request_ = {}, "Turn on Night Shift and Low power mode"
    assert switches.settled(request_, page("Night Shift", "on"), known) == ""
    assert switches.settled(request_, page("Low power mode", "off"), known) == ""
    assert switches.settled(request_, page("Low power mode", "on"), known) == "Night Shift and Low power mode are on."
    twin = button("Low power mode", 0, 90, role="switch", value="on")
    assert switches.settled(request_, page("Low power mode", "on", [twin]), known) == ""
