"""Open Tillu.app again after an update."""

from __future__ import annotations

import subprocess
from pathlib import Path

from AppKit import NSRunningApplication

from .. import bundle

# Gives up waiting after 30 seconds. Opening an app that still runs does no harm.
_WAIT = 'n=0; while [ $n -lt 150 ] && kill -0 "$0" 2>/dev/null; do n=$((n+1)); sleep 0.2; done; exec "$@"'


def reopen(app: Path, pid: int, opener: tuple[str, ...] = ("/usr/bin/open", "-g")) -> None:
    """Once `pid` has ended, because macOS runs only one Tillu at a time. In a session of its own, to outlive the app."""
    nowhere = subprocess.DEVNULL
    subprocess.Popen(["/bin/sh", "-c", _WAIT, str(pid), *opener, str(app)], stdin=nowhere, stdout=nowhere, stderr=nowhere,
                     start_new_session=True)


def restart_running() -> bool:
    """Quit the app that is open and open it again. False when none is."""
    for app in NSRunningApplication.runningApplicationsWithBundleIdentifier_(bundle.ID):
        reopen(Path(str(app.bundleURL().path())), app.processIdentifier())
        app.terminate()
        return True
    return False
