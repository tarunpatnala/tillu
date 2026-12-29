"""Volume, music, brightness, lock, screenshot and dark mode, each by the direct way that macOS has for it."""

from __future__ import annotations

import ctypes
import subprocess
import time
from pathlib import Path

from ..timers import in_words
from .events import Input

STEP = 12  # percent of the volume, about two presses of its key
# Special keys and how often to press them, by their numbers in IOKit's ev_keymap.h.
_KEYS = {"brightness up": (2, 2), "brightness down": (3, 2), "play or pause": (16, 1), "next track": (17, 1),
         "previous track": (18, 1)}
_SKYLIGHT = "/System/Library/PrivateFrameworks/SkyLight.framework/SkyLight"


def run(what: str, keys: Input) -> str:
    """Do one of the things that `quick.match` calls "system", and say what came of it. LookupError when it can't."""
    name, _, rest = what.partition(" ")
    if name == "volume":
        return _volume(rest)
    if name == "dark":
        return _dark_mode(rest == "on")
    if name in ("mute", "unmute"):
        return _mute(name == "mute")
    if name == "timer":
        return _timer(int(rest))
    if name == "folder":
        place = Path("/Applications") if rest == "Applications" else Path.home() / rest
        subprocess.run(["/usr/bin/open", str(place)], check=True, timeout=15)
        time.sleep(1)
        return f"Opened {'the Bin' if rest == '.Trash' else rest or 'your home folder'}."
    if name == "lock":
        keys.press(["ctrl", "cmd", "q"])
        return "Locked the screen."
    if name == "screenshot":
        time.sleep(0.15)  # until the caption is gone, and then until the picture is taken
        keys.press(["cmd", "shift", "3"])
        time.sleep(0.6)
        return "Took a screenshot."
    key, times = _KEYS[what]
    for _ in range(times):
        keys.special(key)
        time.sleep(0.05)
    return f"Pressed the {what} key."


# A program of its own, so that it goes on when Tillu is closed. Its last word is how `pkill` finds it.
_RING = """sleep "$0"
for n in 1 2 3; do /usr/bin/afplay /System/Library/Sounds/Glass.aiff; done &
exec /usr/bin/osascript -e "display dialog \\"Time is up: $1.\\" with title \\"Tillu\\" buttons {\\"OK\\"}" """
_MARK = "tillu-timer"


def _timer(length: int) -> str:
    if not length:
        found = subprocess.run(["/usr/bin/pkill", "-f", f"{_MARK}$"], timeout=10).returncode == 0
        return "The timer is cancelled." if found else "No timer is running."
    nowhere = subprocess.DEVNULL
    subprocess.Popen(["/bin/sh", "-c", _RING, str(length), in_words(length), _MARK], stdin=nowhere, stdout=nowhere,
                     stderr=nowhere, start_new_session=True)
    ends = time.strftime("%H:%M", time.localtime(time.time() + length))
    return f"The timer is set for {in_words(length)}, until {ends}."


def _volume(to: str) -> str:
    now = _script("output volume of (get volume settings)")
    if not now.isdigit():  # "missing value"
        raise LookupError("macOS cannot set the volume of this sound output, as with many screens on HDMI")
    level = {"up": int(now) + STEP, "down": int(now) - STEP}.get(to)
    level = min(max(int(to) if level is None else level, 0), 100)
    # Louder also means that you want to hear it, as with the key.
    lines = [f"set volume output volume {level}"] + ([] if to == "down" else ["set volume output muted false"])
    return f"The volume is at {_script(*lines, 'output volume of (get volume settings)')}%."


def _mute(on: bool) -> str:
    if _script(f"set volume output muted {str(on).lower()}", "output muted of (get volume settings)") != str(on).lower():
        raise LookupError("macOS cannot mute this sound output")
    return "The sound is off." if on else "The sound is on."


def _script(*lines: str) -> str:
    """Run AppleScript and return what its last line gives. These need no permission, because no other app is involved."""
    try:
        done = subprocess.run(["/usr/bin/osascript", *(part for line in lines for part in ("-e", line))],
                              capture_output=True, text=True, timeout=10, check=True)
    except subprocess.SubprocessError as e:
        raise LookupError("macOS did not change the sound") from e
    return done.stdout.strip()


def _dark_mode(on: bool) -> str:
    """The switch behind System Settings > Appearance. Scripting it instead would need one more permission."""
    try:
        sky = ctypes.CDLL(_SKYLIGHT)
        is_on, put = sky.SLSGetAppearanceThemeLegacy, sky.SLSSetAppearanceThemeLegacy
    except (OSError, AttributeError) as e:  # a private framework, which a new macOS may change
        raise LookupError("This macOS has no direct switch for dark mode. Use System Settings > Appearance") from e
    is_on.restype, put.argtypes, put.restype = ctypes.c_bool, [ctypes.c_bool], None
    if is_on() != on:
        put(on)
    return f"Dark mode is {'on' if on else 'off'}."
