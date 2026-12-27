"""Clicks and keys against a stand-in for macOS that can throw them away without a word, as it does without permission."""

import importlib
import sys
import types
from unittest.mock import MagicMock

import pytest
from test_mac_app import Framework

from tillu.driver import NoControl


@pytest.fixture
def mac(monkeypatch):
    for name in ("AppKit", "Quartz", "ApplicationServices", "ScreenCaptureKit"):
        monkeypatch.setitem(sys.modules, name, Framework(name))
    monkeypatch.setattr("ctypes.CDLL", MagicMock())
    for name in [m for m in sys.modules if m.startswith("tillu.mac")]:
        monkeypatch.delitem(sys.modules, name)
    q, at = sys.modules["Quartz"], types.SimpleNamespace(x=500.0, y=300.0)
    q.kCGMouseEventNumber, q.kCGMouseEventClickState, q.kCGEventSourceUserData = "number", "clicks", "tag"
    state = types.SimpleNamespace(at=at, allowed=True, edge=1440.0, posted=[], says=True)

    def post(_tap, event):
        if not state.allowed:
            return
        state.posted.append(event)
        if event.get("to"):
            at.x, at.y = min(event["to"][0], state.edge - 1), event["to"][1]

    q.CGEventGetLocation = lambda _e: at
    q.CGEventCreateMouseEvent = lambda _s, kind, to, _b: {"kind": kind, "to": to}
    q.CGEventCreateKeyboardEvent = lambda _s, code, down: {"kind": "key", "code": code, "down": down}
    q.CGEventSetIntegerValueField = lambda event, name, value: event.update({name: value})
    q.CGEventSetFlags = lambda event, flags: event.update(flags=flags)
    q.CGEventPost = post
    q.CGPreflightScreenCaptureAccess = lambda: True
    q.CGRequestPostEventAccess = MagicMock()
    sys.modules["ApplicationServices"].AXIsProcessTrustedWithOptions = lambda _o: state.says
    events = importlib.import_module("tillu.mac.events")
    monkeypatch.setattr(events.time, "sleep", lambda _s: None)
    state.input, state.q, state.permissions = events.Input(), q, sys.modules["tillu.mac.permissions"]
    yield state
    for name in [m for m in sys.modules if m.startswith("tillu.mac")]:
        sys.modules.pop(name)


def downs(mac):
    return [e for e in mac.posted if e["kind"] == mac.q.kCGEventLeftMouseDown]


def test_a_click_arrives_and_each_has_a_number_of_its_own(mac):
    mac.input.click(100, 200, count=2)
    mac.input.click(300, 200)
    assert [e["to"] for e in downs(mac)] == [(100, 200), (100, 200), (300, 200)]
    numbers = [e[mac.q.kCGMouseEventNumber] for e in downs(mac)]
    assert len(set(numbers)) == 3 and 0 not in numbers


@pytest.mark.parametrize("act", [
    lambda i: i.click(100, 200), lambda i: i.press(["cmd", "n"]), lambda i: i.type_text("hello"),
    lambda i: i.drag(1, 1, 50, 50), lambda i: i.scroll(5, 5, "down", 3), lambda i: i.special(16)])
def test_nothing_is_done_in_silence_when_macos_throws_it_away(mac, act):
    mac.allowed = False
    with pytest.raises(NoControl, match="Privacy & Security"):
        act(mac.input)


@pytest.mark.parametrize("x", [0.0, 700.0, 1439.0])
def test_the_pointer_is_back_where_it_was(mac, x):
    mac.at.x = x
    assert mac.input.works()
    assert mac.at.x == x


@pytest.mark.parametrize("version, page, own_request", [
    ("15.8.3", "Accessibility", False), ("27.0.1", "Device Control and Data Access", False),
    ("27.3", "System & App Protection Override", True), ("28.0", "System & App Protection Override", True)])
def test_the_page_with_the_switch(mac, monkeypatch, version, page, own_request):
    monkeypatch.setattr(mac.permissions.platform, "mac_ver", lambda: (version, ("", "", ""), ""))
    assert mac.permissions.missing(mac.input.works) == []
    assert page in mac.permissions.refused()
    mac.says = False
    assert mac.permissions.missing(mac.input.works, prompt=True) == [page]
    assert mac.q.CGRequestPostEventAccess.called is own_request


def test_macos_can_say_yes_and_still_throw_clicks_away(mac):
    mac.allowed = False
    assert len(mac.permissions.missing(mac.input.works, prompt=True)) == 1
    assert mac.q.CGRequestPostEventAccess.called
