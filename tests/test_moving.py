"""The page changes while the model thinks."""

import importlib
import types

import pytest
from conftest import FakeDriver
from PIL import Image, ImageDraw
from test_agent import click, done, run
from test_mac_app import mac  # noqa: F401

from tillu import sight
from tillu.driver import Element, Rect


def button(label, x, y, w=80, h=30, role="button"):
    return Element(role, label, Rect(x, y, w, h))


class Page(FakeDriver):
    """Draws its controls. After each screenshot it changes to the next of `later`, which are lists of controls.

    `video` is a part of the page that never looks the same twice.
    """

    def __init__(self, elements=(), later=(), video=None, seen=None):
        super().__init__(elements=elements)
        self.later, self.video, self.seen, self.shots, self.looks = list(later), video, seen, 0, []

    def _print(self):
        self.shots += 1
        img = Image.new("RGB", (1000, 500), "white")
        draw = ImageDraw.Draw(img)
        for e in self.elements:
            x, y = e.rect.x - 100, e.rect.y - 50
            draw.rectangle((x, y, x + e.rect.w, y + e.rect.h), fill=(sum(map(ord, e.label)) % 90 + 40,) * 3)
        if self.video:
            draw.rectangle(self.video, fill=(self.shots * 60 % 250,) * 3)
        return sight.fingerprint(img)

    def frame(self):
        frame = super().frame()
        if self.later:
            self.elements = self.later.pop(0)
        return frame

    def controls(self, quick=False):
        self.looks.append(quick)
        return self.elements if self.seen is None else self.seen


SAVE, AD = button("Save", 560, 285), button("Buy a sofa", 560, 285)
ON_SAVE, MOVED = ("click", 600, 300, "left", 1), "The screen changed while you were thinking"
WHOLE, CORNER = (0, 0, 1000, 500), (0, 0, 200, 100)


def press_save(driver, *replies, request="save what I have here", target="Save"):
    r, d, _, m, _ = run(request, [*(replies or [click(target)] * 2), done()], driver=driver)
    return r, d, [MOVED in p for p in m.prompts]


def test_a_page_that_stays_as_it_is_costs_no_extra_look():
    r, d, told = press_save(Page([SAVE]), click("Save"))
    assert r.ok and d.calls == [ON_SAVE] and d.looks == [] and not any(told)


def test_a_change_somewhere_else_does_not_matter():
    r, d, told = press_save(Page([SAVE], [[SAVE, button("News", 200, 100)]]), click("Save"))
    assert r.ok and d.calls == [ON_SAVE] and d.looks == [True] and not any(told)


def test_a_control_that_moved_is_aimed_at_in_its_new_place():
    r, d, told = press_save(Page([SAVE], [[AD, button("Save", 560, 385)]]), click("Save"))
    assert r.ok and d.calls == [("click", 600, 400, "left", 1)] and not any(told)


def test_typing_follows_its_field():
    field, reply = button("Search", 500, 280, 200, 30, "text field"), {"action": "type", "target": "Search", "text": "cats"}
    d = Page([field], [[AD, button("Search", 500, 180, 200, 30, "text field")]])
    run("search this page for cats", [{**reply, "x": 500, "y": 490}, done()], driver=d)
    assert d.calls == [("click", 600, 195, "left", 1), ("type", "cats")]


def test_the_safety_check_sees_what_is_there_now():
    """The model aims at a point. What is under it by now has another name."""
    delete = button("Delete", 560, 285)
    r, d, ui, *_ = run("tidy this up", [click("OK"), click("OK"), done()], driver=Page([SAVE], [[delete]]))
    assert "Delete" in ui.questions[0]


def test_nothing_is_clicked_when_the_control_is_gone():
    r, d, told = press_save(Page([SAVE], [[AD]]), done("It is saved already."))
    assert r.ok and d.calls == [] and told == [False]
    r, d, told = press_save(Page([SAVE], [[AD]]), click("Save"), done("It is saved already."))
    assert r.ok and d.calls == [] and told == [False, True]


@pytest.mark.parametrize("before, after", [
    ([SAVE, button("Save", 200, 100)], [AD, button("Save", 200, 100)]),  # the one left may be the other one
    ([SAVE], [button("Save", 200, 100), button("Save", 400, 100)]),
    ([SAVE], [AD, button("Save", 200, 100, role="link")]),
])
def test_two_of_one_name_are_not_mixed_up(before, after):
    _, d, told = press_save(Page(before, [after]), click("Save"), done())
    assert d.calls == [] and told[1]


def test_a_page_that_never_stops_changing_is_looked_at_again_only_once_in_a_row():
    d = Page([], video=WHOLE)
    r, d, told = press_save(d, *[click("the film")] * 4)
    assert r.ok and len(d.calls) == 2 and told == [False, True, False, True, False]


def test_a_quick_look_can_miss_a_control_that_is_still_in_the_picture():
    r, d, told = press_save(Page([SAVE], video=CORNER, seen=[]), click("Save"))
    assert r.ok and d.calls == [ON_SAVE] and not any(told)


@pytest.mark.parametrize("video, clicks", [(CORNER, 1), ((440, 200, 560, 300), 0)])
def test_without_a_name_the_picture_around_the_point_counts(video, clicks):
    _, d, told = press_save(Page([], video=video), click("the red dot"), done())
    assert len(d.calls) == clicks and d.looks == [] and told[1] == (not clicks)


@pytest.mark.parametrize("video, drags", [(CORNER, 1), ((750, 200, 900, 300), 0)])
def test_a_drag_also_needs_the_place_it_ends_at(video, drags):
    reply = {"action": "drag", "target": "Save", "x": 500, "y": 500, "to_x": 800, "to_y": 500}
    _, d, _ = press_save(Page([SAVE], video=video), reply, done())
    assert len(d.calls) == drags


def test_keys_and_scrolling_need_no_look():
    scroll = {"action": "scroll", "x": 500, "y": 500, "direction": "down"}
    _, d, told = press_save(Page([SAVE], [[AD], [SAVE]]), {"action": "press", "keys": "cmd+s"}, scroll)
    assert len(d.calls) == 2 and d.looks == [] and not any(told)


def test_the_part_around_a_point():
    a = Image.new("RGB", (1000, 500), "white")
    b = a.copy()
    ImageDraw.Draw(b).rectangle((480, 240, 520, 260), fill="black")
    a, b = sight.fingerprint(a), sight.fingerprint(b)
    assert sight.around(a, 500, 500) != sight.around(b, 500, 500)
    assert sight.around(a, 600, 500) == sight.around(b, 600, 500)
    assert len(sight.around(a, 500, 500)) == 81 and len(sight.around(a, 1000, 1000)) == 5 * 5
    assert sight.around(a, 0, 0) == b"\xff" * 5


def test_the_quick_look_on_a_mac_keeps_the_usual_limits(mac, monkeypatch):  # noqa: F811
    driver, looks = importlib.import_module("tillu.mac.driver"), []
    monkeypatch.setattr(driver.ax, "controls", lambda pid, bounds, **k: (looks.append(k), ("", ["found"]))[1])
    d = types.SimpleNamespace(cfg=types.SimpleNamespace(use_accessibility=True), display=(1, None),
                              _follow=lambda _app: (1, None))
    assert driver.MacDriver.controls(d, quick=True) == driver.MacDriver.controls(d) == ["found"]
    assert looks[0] == {} and looks[1]["budget"] > 1
