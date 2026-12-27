"""Bring this copy of Tillu up to date with git. Nothing here runs unless you ask for it."""

from __future__ import annotations

import os
import re
import shlex
import subprocess
from collections.abc import Callable
from pathlib import Path

from . import programs

ROOT = Path(__file__).resolve().parents[2]  # the checkout that the app runs from
FINISH = "uv sync --no-dev && uv run --no-dev tillu setup --no-app"
Runner = Callable[[list[str], Path, float | None], subprocess.CompletedProcess]


class UpdateError(RuntimeError):
    """Says what is in the way and what to do about it."""


def run(command: list[str], folder: Path, timeout: float | None = None) -> subprocess.CompletedProcess:
    # The app's launcher keeps the speech models offline and has a short PATH. `tillu setup` needs the network and Ollama.
    env = {k: v for k, v in os.environ.items() if k != "HF_HUB_OFFLINE"}
    env |= {"PATH": programs.path(), "GIT_TERMINAL_PROMPT": "0"}  # git must fail and not wait for a password
    return subprocess.run(command, cwd=folder, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          timeout=timeout)


class Updater:
    def __init__(self, folder: Path = ROOT, run: Runner = run):
        self.folder, self.run = folder, run

    def check(self) -> list[str]:
        """Titles of the changes that are new, latest first. Raises when they could not be installed here."""
        self._program("uv", "Install it from https://docs.astral.sh/uv/")
        self._git("Git does not work here. In Terminal, run: xcode-select --install", "--version")
        no_git = f"{self.folder} did not come from git, so it cannot update itself. Install Tillu again as its README says."
        if Path(self._git(no_git, "rev-parse", "--show-toplevel")).resolve() != self.folder.resolve():
            raise UpdateError(no_git)  # some folder around it is in git, and that one is not ours to change
        self._git(f"This branch follows none on the server. {self._terminal('git switch main')}", "rev-parse", "@{upstream}")
        self._git("Could not reach the server, so nothing was changed. Is this Mac online?", "fetch", timeout=60)
        odd = "Git gave no answer, so nothing was changed."
        own, new = map(int, self._git(odd, "rev-list", "--left-right", "--count", "HEAD...@{upstream}").split())
        if not new:
            return []
        if own:
            raise UpdateError("This copy and the one on the server went different ways, so nothing was changed. "
                              + self._terminal("git pull --rebase"))
        if edited := self._git(odd, "diff", "--name-only", "HEAD").splitlines():
            files = ", ".join(edited[:3]) + (" and more" if len(edited) > 3 else "")
            raise UpdateError(f"There is an update, but you edited {files}, so nothing was changed. Put your edits aside "
                              f"and try again. {self._terminal('git stash')} (`git stash pop` brings them back)")
        return self._git(odd, "log", "--format=%s", "HEAD..@{upstream}").splitlines()

    def apply(self, say: Callable[[str], None] = lambda _text: None) -> None:
        """Installs what `check` fetched, and nothing that was published after you saw the list."""
        say("Getting the new version…")
        self._git("The update did not work, so nothing was changed.", "merge", "--ff-only", "@{upstream}")
        uv = self._program("uv")
        for command, what in ((["sync", "--no-dev"], "packages"),
                              (["run", "--no-dev", "tillu", "setup", "--no-app"], "models")):
            say(f"Checking its {what}…")
            self._do([uv, *command], f"The new version is here, but its {what} are not. {self._terminal(FINISH)}")

    def _terminal(self, command: str) -> str:
        return f"In Terminal, run: cd {shlex.quote(str(self.folder))} && {command}"

    def _program(self, name: str, how: str = "") -> str:
        found = programs.find(name)
        if found is None:
            raise UpdateError(f"{name} is missing. {how}".strip())
        return found

    def _git(self, trouble: str, *args: str, timeout: float | None = None) -> str:
        return self._do([self._program("git", "In Terminal, run: xcode-select --install"), *args], trouble, timeout)

    def _do(self, command: list[str], trouble: str, timeout: float | None = None) -> str:
        """What the command prints, or an error that starts with `trouble` and ends with the command's own words."""
        try:
            done = self.run(command, self.folder, timeout)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise UpdateError(trouble) from e
        if done.returncode:
            why = _why(done.stderr.strip() or done.stdout.strip())
            raise UpdateError(f"{trouble} ({why})" if why else trouble)
        return done.stdout.strip()


def _why(text: str) -> str:
    """The complaint in what a program printed, on one line: git names it, others put it last."""
    named = re.search(r"^(?:error|fatal): ", text, re.M)
    return " ".join((text[named.start():] if named else text.rpartition("\n")[2]).split())[:200]


def counted(new: list[str]) -> str:
    return "1 change is new:" if len(new) == 1 else f"{len(new)} changes are new:"


def question(new: list[str], most: int = 6) -> str:
    """For the confirm card, which has room for a few short lines."""
    titles = [f"• {t if len(t) <= 50 else t[:49].rstrip() + '…'}" for t in new[:most]]
    rest = [f"and {len(new) - most} more"] if len(new) > most else []
    return "\n".join([f"Update Tillu? {counted(new)}", *titles, *rest])
