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


def _tell(line: str) -> str:
    """Setting the volume this way needs no permission. One that hangs is given up, so that a request never waits long."""
    try:
        return subprocess.run(["/usr/bin/osascript", "-e", line], capture_output=True, text=True, timeout=1).stdout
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
        self._was: tuple[int, int] | None = None  # the volume before, and the one it was given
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
                    self.put(low := max(1, round(level / 4)), False)
                    self._was = level, self.get()[0] or low  # a device has steps, so it may be near what was asked
            elif self._turn is None and self._was is not None:
                (before, given), self._was = self._was, None
                for _ in range(2):  # the second time only looks, unless the first did not work
                    level, muted = self.get()
                    if level not in (given, None):
                        break  # it is back, or you changed it meanwhile
                    self.put(before, muted)
