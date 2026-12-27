"""Open Tillu when you log in, through one small file that macOS reads then."""

from __future__ import annotations

import plistlib
from pathlib import Path

LABEL = "local.tillu.login"
FILE = Path(f"~/Library/LaunchAgents/{LABEL}.plist").expanduser()


def on() -> bool:
    return FILE.exists()


def switch(to: bool, app: Path) -> None:
    """Takes effect at the next login. Nothing is started or stopped now."""
    if not to:
        FILE.unlink(missing_ok=True)
        return
    if not app.exists():
        raise FileNotFoundError(f"{app} is not there. Run: tillu bundle")
    FILE.parent.mkdir(parents=True, exist_ok=True)
    # `open`, and not the program inside the app: macOS then starts it as a double click does, so it is the app that has
    # your permissions, and it never runs twice.
    FILE.write_bytes(plistlib.dumps({
        "Label": LABEL, "ProgramArguments": ["/usr/bin/open", "-g", str(app)], "RunAtLoad": True}))
