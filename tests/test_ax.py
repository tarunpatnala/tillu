"""Reads made-up windows through the real reader. What macOS itself reports is checked on a Mac, in evals/."""

import ctypes
import importlib
import sys
import types
from unittest.mock import MagicMock

import pytest

from tillu import video
from tillu.driver import Rect

SCREEN = Rect(0, 0, 1800, 1169)


def node(role, title="", children=(), x=10, y=10, w=40, h=30):
    return {"AXRole": role, "AXTitle": title, "AXChildren": list(children), "AXPosition": ("p", x, y), "AXSize": ("s", w, h)}


@pytest.fixture
def ax(monkeypatch):
    fake = types.SimpleNamespace(
        kAXValueCGPointType=1, kAXValueCGSizeType=2,
        AXUIElementCreateApplication=lambda pid: fake.app,
        AXUIElementSetMessagingTimeout=lambda *a: 0,
        AXUIElementSetAttributeValue=lambda *a: -1,
        AXUIElementCopyAttributeValue=lambda el, name, _: (0, el[name]) if name in el else (-1, None),
        AXUIElementCopyMultipleAttributeValues=lambda el, names, *_: (0, [el.get(n) for n in names]),
        AXValueGetValue=lambda v, kind, _: (True, types.SimpleNamespace(x=v[1], y=v[2]) if kind == 1
                                            else types.SimpleNamespace(width=v[1], height=v[2])))
    monkeypatch.setitem(sys.modules, "ApplicationServices", fake)
    monkeypatch.setattr(ctypes, "CDLL", MagicMock())
    monkeypatch.delitem(sys.modules, "tillu.mac.ax", raising=False)
    module = importlib.import_module("tillu.mac.ax")
    yield fake, module
    sys.modules.pop("tillu.mac.ax", None)


def nested(child, depth):
    for _ in range(depth):
        child = node("AXGroup", children=[child])
    return child


def page(fake):
    """A video page: the player's buttons sit deeper than a long list of comments."""
    bar = node("AXGroup", children=[node("AXButton", "Pause (k)"), node("AXButton", "Full screen (f)", x=700)])
    comments = node("AXGroup", children=[node("AXButton", f"Like comment {n}") for n in range(190)])
    replies = [node("AXGroup", children=[node("AXLink", f"Reply {n}") for n in range(110)]) for _ in range(3)]
    window = node("AXWindow", "Trailer - YouTube", [comments, *replies, nested(bar, 6), nested(comments, 9)])
    fake.app = {"AXFocusedWindow": window}


def test_the_usual_look_stops_before_a_deep_player(ax):
    fake, module = ax
    page(fake)
    title, found = module.controls(1, SCREEN)
    assert title == "Trailer - YouTube" and len(found) == 400 and not video.player(found).buttons


def test_a_long_page_is_read_past_its_menus_and_links(ax):
    fake, module = ax
    menus = [node("AXMenuBarItem", f"Menu {n}") for n in range(12)]
    links = node("AXGroup", children=[node("AXLink", f"Link {n}") for n in range(120)])
    fake.app = {"AXMenuBar": node("AXMenuBar", children=menus),
                "AXFocusedWindow": node("AXWindow", "News", [links, nested(node("AXButton", "Subscribe"), 5)])}
    assert module.controls(1, SCREEN)[1][-1].label == "Subscribe"


def test_the_longer_look_finds_the_player_and_then_stops(ax):
    fake, module = ax
    page(fake)
    _, found = module.controls(1, SCREEN, budget=1.5, limit=1000, until=video.finder())
    player = video.player(found)
    assert player.now("play") is True and player.now("full") is False
    assert found[-1].label == "Full screen (f)" and len(found) == 522


def test_the_field_in_use_is_named_as_web_pages_name_it(ax):
    fake, module = ax
    field = node("AXTextField", w=300) | {"AXDescription": "Search", "AXValue": "cats"}
    fake.AXUIElementCreateSystemWide = lambda: {"AXFocusedUIElement": field}
    found = module.focused_text()
    assert (found.role, found.label, found.value) == ("text field", "Search", "cats")
    field["AXSubrole"] = "AXSearchField"
    assert module.focused_text().role == "search field"


@pytest.fixture
def asked(ax):
    """What apps were told about listing their controls, as (app, on)."""
    fake, module = ax
    page(fake)
    said, usual = [], fake.app
    fake.AXUIElementCreateApplication = lambda pid: {**usual, "pid": pid}
    fake.AXUIElementSetAttributeValue = lambda app, name, on: said.append((app["pid"], on)) or fake.reply
    fake.reply = 0
    return fake, module, said


@pytest.mark.parametrize("reply", [0, -25205])  # older versions of Electron do it and still report an error
def test_listing_controls_is_taken_back_and_asked_for_again(asked, reply):
    fake, module, said = asked
    fake.reply = reply
    for pid in (1, 1, 2):
        module.controls(pid, SCREEN)
    assert said == [(1, True), (2, True)]
    fake.reply = -25211  # they have quit
    module.release()
    module.release()
    assert sorted(said[2:]) == [(1, False), (2, False)]
    module.controls(1, SCREEN)
    assert said[4:] == [(1, True)]


def test_what_voiceover_turned_on_is_left_on(asked):
    fake, module, said = asked
    page(fake)
    fake.app["AXManualAccessibility"] = True
    fake.AXUIElementCreateApplication = lambda _pid: fake.app
    module.controls(1, SCREEN)
    module.release()
    assert said == []


def test_where_the_front_window_is(ax):
    fake, module = ax
    window = node("AXWindow", x=1800, y=25, w=900, h=600)
    fake.app = {"AXFocusedWindow": window}
    assert module.window(1) == Rect(1800, 25, 900, 600)
    fake.app = {"AXMainWindow": window}
    assert module.window(1) == Rect(1800, 25, 900, 600)
    del window["AXPosition"]
    assert module.window(1) is None
    fake.app = {}
    assert module.window(1) is None


def item(char, modifiers, enabled):
    return {"AXTitle": "Papierkorb entleeren", "AXMenuItemCmdChar": char, "AXMenuItemCmdModifiers": modifiers,
            "AXEnabled": enabled}


@pytest.mark.parametrize("items, empty", [
    ([item(",", 0, True), item("\x08", 1, True), item("\x08", 3, True)], False),
    ([item(",", 0, True), item("\x08", 1, False)], True), ([item(",", 0, True)], None), ([], None)])
def test_finder_knows_whether_the_bin_is_empty_in_any_language(ax, items, empty):
    fake, module = ax
    menu = node("AXMenuBarItem", "Finder", [node("AXMenu", children=items)])
    fake.app = {"AXMenuBar": node("AXMenuBar", children=[node("AXMenuBarItem", "Apple"), menu])}
    assert module.bin_is_empty(1) is empty


def test_where_the_dock_is(ax):
    fake, module = ax
    fake.app = {"AXChildren": [node("AXList", x=35, y=702, w=954, h=56)]}
    assert module.dock(1) == Rect(35, 702, 954, 56)
    fake.app = {}
    assert module.dock(1) is None


@pytest.mark.parametrize("closes, result", [(True, True), (False, False)])
def test_closing_a_window_is_believed_only_when_it_is_gone(ax, monkeypatch, closes, result):
    fake, module = ax
    monkeypatch.setattr(module.time, "sleep", lambda _s: None)
    window = node("AXWindow", "Note") | {"AXCloseButton": node("AXButton")}
    fake.app = {"AXFocusedWindow": window, "AXWindows": [window]}
    fake.AXUIElementPerformAction = lambda button, what: closes and fake.app["AXWindows"].clear()
    assert module.close_window(1) is result
    del window["AXCloseButton"]
    assert module.close_window(1) is None
