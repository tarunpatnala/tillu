"""Start Ollama when it is not running, as after a restart of the Mac."""

from __future__ import annotations

import subprocess
import threading
import time
from collections.abc import Callable

from . import programs
from .llm import ModelError, Ollama, require_local

WAIT = 30.0  # seconds for it to answer
LAST_LOOKS = 2.0  # and for a request that came later, because a busy server can miss one look
USUAL = {("127.0.0.1", 11434), ("localhost", 11434)}  # any other address is a server that you run yourself


class Starter:
    """Not for the main thread, because it waits. At most one start runs at a time, and whoever comes later waits for it."""

    def __init__(self, url: str, say: Callable[[], None] = lambda: None):
        self.usual, self.say = require_local(url) in USUAL, say
        self._probe = Ollama(url, "", timeout=2)
        self._starting = threading.Lock()

    def __call__(self, cancelled: Callable[[], bool] = lambda: False) -> bool:
        """True once Ollama answers."""
        if not self.usual:
            return False
        mine = self._starting.acquire(blocking=False)
        try:
            if mine and not launch():
                return False
            self.say()
            deadline, over = time.monotonic() + WAIT, False
            while time.monotonic() < deadline and not cancelled():
                if not (mine or over or self._starting.locked()):  # the start that this call waits for has ended
                    over, deadline = True, min(deadline, time.monotonic() + LAST_LOOKS)
                if self._answers():
                    return True
                time.sleep(0.2)
            return False
        finally:
            if mine:
                self._starting.release()

    def _answers(self) -> bool:
        try:
            return bool(self._probe.version())
        except ModelError:
            return False


def launch() -> bool:
    """Open the app, or run the server where only the command line version is installed. False when there is neither."""
    try:
        if subprocess.run(["/usr/bin/open", "-g", "-a", "Ollama"], capture_output=True, timeout=15).returncode == 0:
            return True
    except (OSError, subprocess.SubprocessError):
        pass
    program = programs.find("ollama")
    if program is None:
        return False
    nowhere = subprocess.DEVNULL
    # In a session of its own, so that it goes on when Tillu quits or Control+C stops a request from Terminal.
    subprocess.Popen([program, "serve"], stdin=nowhere, stdout=nowhere, stderr=nowhere, start_new_session=True)
    return True
