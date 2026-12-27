"""Turns the Mac's sound down while you speak, so that less of a video ends up in the request."""

from __future__ import annotations

import logging
import re
import subprocess
import threading
import time
from collections.abc import Callable

log = logging.getLogger("tillu")

LONGEST = 60.0  # it comes back after this long, whatever happened to the request
SLOW = 3.0  # seconds for one question. A Mac that is busy with a model can need more than one
PATIENCE = 6.0  # seconds to keep trying to put it back before the task starts anyway


def _tell(line: str) -> str:
    """Setting the volume this way needs no permission. One that hangs is given up, so that a request never waits long."""
    try:
        return subprocess.run(["/usr/bin/osascript", "-e", line], capture_output=True, text=True, timeout=SLOW).stdout
    except (OSError, subprocess.SubprocessError) as e:
        log.debug("volume: %s", e)
        return ""


def volume() -> tuple[int | None, bool]:
    """From 0 to 100, or None for a device without one, such as many monitors. And whether it is muted."""
    said = _tell("get volume settings")
    level = re.search(r"output volume:(\d+)", said)
    return int(level[1]) if level else None, "output muted:true" in said


def set_volume(level: int, muted: bool) -> None:
    _tell(f"set volume output volume {level}" + (" with output muted" if muted else ""))  # setting it must not unmute it


class Quieter:
    """Each change takes a moment, so `down` and `up` return at once and a thread carries out the latest of them."""

    def __init__(self, get: Callable[[], tuple[int | None, bool]] = volume, put: Callable[[int, bool], None] = set_volume):
        self.get, self.put = get, put
        self._turn: object | None = None  # why it should be low now, or None
        self._was: tuple[int, int | None] | None = None  # the volume before, and the one it was given if macOS said
        self._lock = threading.Lock()

    def down(self) -> None:
        turn = self._turn = object()

        def work() -> None:
            self.settle()
            time.sleep(LONGEST)
            if self._turn is turn:
                self.up()

        threading.Thread(target=work, name="volume", daemon=True).start()

    def up(self, wait: bool = False) -> None:
        self._turn = None
        if wait:
            self.settle()
        else:
            threading.Thread(target=self.settle, name="volume", daemon=True).start()

    def settle(self) -> None:
        """Do what was asked for last. When this returns, it is done, whichever thread did it."""
        with self._lock:
            if self._turn is not None and self._was is None:
                level, muted = self.get()
                if level and not muted and self._turn is not None:  # a tap of the talk key is over by now
                    self.put(max(1, round(level / 4)), False)
                    given = self.get()[0]  # a device has steps, so it may only be near what was asked
                    self._was = (level, given) if given != level else None
            elif self._turn is None and self._was is not None:
                before, given = self._was
                began = time.monotonic()
                while time.monotonic() - began < PATIENCE:
                    level, muted = self.get()
                    low = level is None or (level <= before / 2 if given is None else level == given)
                    if not low:  # it is seen to be back, or you changed it meanwhile
                        self._was = None
                        break
                    self.put(before, muted)
