"""Keep the log folder small. What you asked and typed is private, and nobody remembers to delete it."""

from __future__ import annotations

import logging
import os
import re
import stat
import time
from pathlib import Path

REQUEST = re.compile(r"\d{8}-\d{6}\.jsonl")  # the names that agent.py gives them
MOST = 1_000_000  # bytes in app.log, where the launcher sends errors
log = logging.getLogger("tillu")


def tidy(folder: Path, days: float) -> None:
    """Delete the logs of requests older than `days`, where 0 keeps them all, and start app.log again when it is large.

    Links stay, and so does what they lead to, because Tillu writes none.
    """
    oldest = time.time() - days * 86400
    for path in folder.glob("*"):
        try:
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode):
                continue
            if days > 0 and REQUEST.fullmatch(path.name) and info.st_mtime < oldest:
                path.unlink()
            elif path.name == "app.log" and info.st_size > MOST:
                os.truncate(path, 0)  # the launcher has it open for adding to, so a new file would stay empty
        except OSError as e:
            log.warning("could not tidy the logs: %s", e)
