"""Sends the commands for macOS itself to stand-ins. Whether macOS obeys them can only be seen on a Mac."""

import importlib
import re
import subprocess
import sys
import types
from unittest.mock import MagicMock

import pytest
from test_mac_app import Framework


class Keys:
    """Records keys in place of `events.Input`."""

    def __init__(self):
        self.pressed = []

    def press(self, keys): self.pressed.append("+".join(keys))
    def special(self, key): self.pressed.append(key)


class Sound:
    """Understands the few lines of AppleScript that are used. Some outputs have no volume of their own."""

    def __init__(self, volume=50, muted=False):
        self.volume, self.muted = volume, muted

    def run(self, args, **_):
        out = ""
        assert args[0] == "/usr/bin/osascript" and args[1::2] == ["-e"] * (len(args) // 2)
        for line in args[2::2]:
            if m := re.fullmatch(r"set volume output volume (\d+)", line):
                self.volume = int(m[1])
            elif m := re.fullmatch(r"set volume output muted (true|false)", line):
                self.muted = self.muted if self.muted is None else m[1] == "true"
            else:
                of = re.fullmatch(r"output (volume|muted) of \(get volume settings\)", line)[1]
                value = getattr(self, of)
                out = "missing value" if value is None else str(value).lower()
        return types.SimpleNamespace(stdout=out + "\n")


@pytest.fixture
def mac(monkeypatch):
    for name in ("AppKit", "Quartz", "ApplicationServices", "ScreenCaptureKit"):
        monkeypatch.setitem(sys.modules, name, Framework(name))
    monkeypatch.setattr("ctypes.CDLL", MagicMock())
    for name in [m for m in sys.modules if m.startswith("tillu.mac")]:
        monkeypatch.delitem(sys.modules, name)
    system = importlib.import_module("tillu.mac.system")
    monkeypatch.setattr(system.time, "sleep", lambda _s: None)
    yield system
    for name in [m for m in sys.modules if m.startswith("tillu.mac")]:
        sys.modules.pop(name)


@pytest.mark.parametrize("start, what, volume, muted", [
    ((50, False), "volume up", 62, False), ((50, True), "volume up", 62, False), ((95, False), "volume up", 100, False),
    ((50, True), "volume down", 38, True), ((5, False), "volume down", 0, False), ((50, True), "volume 30", 30, False),
    ((50, False), "mute", 50, True), ((50, True), "unmute", 50, False),
])
def test_volume(mac, monkeypatch, start, what, volume, muted):
    sound = Sound(*start)
    monkeypatch.setattr(mac.subprocess, "run", sound.run)
    said = mac.run(what, Keys())
    assert (sound.volume, sound.muted) == (volume, muted)
    assert said == (f"The volume is at {volume}%." if "volume" in what else f"The sound is {'off' if muted else 'on'}.")


def test_a_sound_output_without_a_volume_is_explained(mac, monkeypatch):
    monkeypatch.setattr(mac.subprocess, "run", Sound(None, None).run)
    for what in ("volume up", "volume 30", "mute"):
        with pytest.raises(LookupError, match="this sound output"):
            mac.run(what, Keys())
    monkeypatch.setattr(mac.subprocess, "run", MagicMock(side_effect=subprocess.TimeoutExpired("osascript", 10)))
    with pytest.raises(LookupError, match="did not change the sound"):
        mac.run("mute", Keys())


@pytest.mark.parametrize("what, pressed", [
    ("lock", ["ctrl+cmd+q"]), ("screenshot", ["cmd+shift+3"]), ("next track", [17]), ("previous track", [18]),
    ("play or pause", [16]), ("brightness up", [2, 2]), ("brightness down", [3, 3]),
])
def test_keys(mac, what, pressed):
    keys = Keys()
    assert mac.run(what, keys) and keys.pressed == pressed


def test_a_special_key_is_marked_as_its_own(mac):
    events, q = sys.modules["tillu.mac.events"], sys.modules["Quartz"]
    posted = []
    make = MagicMock(side_effect=lambda *a: MagicMock(CGEvent=lambda: {"kind": a[0], "subtype": a[6], "data1": a[7]}))
    events.NSEvent = types.SimpleNamespace(
        otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_=make)
    q.CGEventSetIntegerValueField = lambda event, field, value: event.update({field: value})
    q.CGEventPost = lambda tap, event: posted.append(event)
    keys = events.Input()
    keys.ensure = lambda: None  # that events arrive is tested in test_events
    keys.special(17)
    tag = {q.kCGEventSourceUserData: events.TAG}
    assert posted == [{"kind": 14, "subtype": 8, "data1": 17 << 16 | state, **tag} for state in (0xA00, 0xB00)]


@pytest.mark.parametrize("start, what, calls", [
    (False, "dark on", [True]), (True, "dark on", []), (True, "dark off", [False]),
])
def test_dark_mode(mac, monkeypatch, start, what, calls):
    sky = MagicMock()
    sky.SLSGetAppearanceThemeLegacy.return_value = start
    monkeypatch.setattr(mac.ctypes, "CDLL", lambda path: sky)
    assert mac.run(what, Keys()) == f"Dark mode is {what[5:]}."
    assert [c.args[0] for c in sky.SLSSetAppearanceThemeLegacy.call_args_list] == calls


@pytest.mark.parametrize("library", [MagicMock(side_effect=OSError("no such file")), lambda path: object()])
def test_dark_mode_without_the_private_switch_is_explained(mac, monkeypatch, library):
    monkeypatch.setattr(mac.ctypes, "CDLL", library)
    with pytest.raises(LookupError, match="System Settings > Appearance"):
        mac.run("dark on", Keys())


def test_the_driver_passes_it_on(mac):
    driver = object.__new__(importlib.import_module("tillu.mac.driver").MacDriver)
    driver.input = Keys()
    assert driver.system("lock") == "Locked the screen." and driver.input.pressed == ["ctrl+cmd+q"]
