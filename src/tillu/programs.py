"""Find command-line programs. An app that macOS opens has a short PATH, without Homebrew's folder or yours."""

from __future__ import annotations

import os
import shutil

FOLDERS = ("/usr/bin", "/opt/homebrew/bin", "/usr/local/bin", "~/.local/bin", "~/.cargo/bin")


def path() -> str:
    """PATH, with the usual folders after what it has already."""
    return os.pathsep.join([os.environ.get("PATH", os.defpath), *(os.path.expanduser(f) for f in FOLDERS)])


def find(name: str) -> str | None:
    return shutil.which(name, path=path())
