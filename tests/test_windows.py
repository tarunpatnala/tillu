"""What the model sees of the screen: the app in front, and not the ones behind it."""

import importlib
import sys

import pytest
from PIL import Image
from test_mac_app import Framework

from tillu.driver import Rect

CLAUDE, STICKIES, DOCK, PANEL, FINDER = 10, 20, 30, 40, 50
REGULAR = {CLAUDE, STICKIES, FINDER}
SCREEN = Rect(0, 0, 1000, 500)


@pytest.fixture
def windows(monkeypatch):
    monkeypatch.setitem(sys.modules, "Quartz", Framework("Quartz"))
    monkeypatch.delitem(sys.modules, "tillu.mac.windows", raising=False)
    yield importlib.import_module("tillu.mac.windows")
    sys.modules.pop("tillu.mac.windows")


@pytest.fixture
def desk(windows):
    """A small sticky note on a large window of Claude, with a menu of the note that reaches over Claude."""
    w = windows.Window
    return [w(Rect(300, 100, 100, 200), STICKIES, "Stickies", 101), w(Rect(0, 470, 1000, 30), DOCK, "Dock", 20),
            w(Rect(100, 100, 200, 100), STICKIES, "Stickies", 0), w(Rect(50, 50, 800, 400), CLAUDE, "Claude", 0)]


def seen(windows, there, front):
    return windows.only_front(Image.new("RGB", (500, 250), "white"), SCREEN, there, front, REGULAR)


def at(image, x, y):
    return image.getpixel((x // 2, y // 2))


def test_the_model_does_not_see_the_app_behind(windows, desk):
    image, white = seen(windows, desk, STICKIES), (255, 255, 255)
    assert at(image, 600, 300) == windows.GREY  # Claude
    assert at(image, 150, 150) == white and at(image, 350, 250) == white  # the note and its menu
    assert at(image, 20, 20) == white and at(image, 20, 480) == white  # the menu bar and the Dock


def test_a_window_of_the_front_app_behind_another_one(windows):
    w = windows.Window
    there = [w(Rect(0, 0, 500, 500), CLAUDE, "Claude", 0), w(Rect(400, 0, 600, 500), FINDER, "Finder", 0)]
    image = seen(windows, there, FINDER)
    assert at(image, 450, 100) == windows.GREY and at(image, 700, 100) == (255, 255, 255)


def test_a_question_from_macos_is_seen(windows, desk):
    there = [windows.Window(Rect(400, 200, 200, 100), PANEL, "UserNotificationCenter", 0), *desk]
    assert at(seen(windows, there, STICKIES), 500, 250) == (255, 255, 255)
    assert windows.owner_at(500, 250, there, STICKIES, REGULAR) == ""


@pytest.mark.parametrize("x, y, owner", [(600, 300, "Claude"), (150, 150, ""), (350, 250, ""), (20, 20, ""), (450, 480, "")])
def test_whose_place_it_is(windows, desk, x, y, owner):
    assert windows.owner_at(x, y, desk, STICKIES, REGULAR) == owner


def test_nothing_is_painted_when_the_app_is_alone(windows):
    alone = [windows.Window(Rect(0, 0, 1000, 500), CLAUDE, "Claude", 0)]
    image = Image.new("RGB", (500, 250), "white")
    assert windows.only_front(image, SCREEN, alone, CLAUDE, REGULAR) is image


def test_the_dock_can_be_hidden(windows):
    white, dock = Image.new("RGB", (500, 250), "white"), Rect(200, 450, 600, 40)
    image = windows.without(white, SCREEN, dock)
    assert at(image, 500, 470) == windows.GREY and at(image, 500, 400) == at(image, 100, 470) == (255, 255, 255)
    for elsewhere in (Rect(200, 520, 600, 40), Rect(1200, 450, 600, 40)):  # hidden at the edge, or on another display
        assert windows.without(white, SCREEN, elsewhere) is white
