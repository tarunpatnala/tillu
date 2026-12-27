"""Updates real git repositories in a temporary folder. Only `uv` is made up."""

import os
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from tillu import programs, update
from tillu.update import UpdateError, Updater

SETUP = [["sync", "--no-dev"], ["run", "--no-dev", "tillu", "setup", "--no-app"]]


def git(folder, *args):
    return subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True, text=True).stdout.strip()


def commit(folder, title, **files):
    for name, text in files.items():
        (folder / name).write_text(text)
    git(folder, "add", "-A")
    git(folder, "commit", "-m", title)


class Copy:
    """Your copy of Tillu, the author's, and the server between them."""

    def __init__(self, tmp_path):
        self.server, self.author, self.yours = tmp_path / "server.git", tmp_path / "author", tmp_path / "my tillu"
        git(tmp_path, "init", "--bare", "-b", "main", str(self.server))
        git(tmp_path, "clone", str(self.server), str(self.author))
        git(self.author, "checkout", "-B", "main")
        commit(self.author, "First", code="1", other="1")
        git(self.author, "push", "-u", "origin", "main")
        git(tmp_path, "clone", str(self.server), str(self.yours))
        self.ran, self.fails = [], set()
        self.updater = Updater(self.yours, self.run)

    def run(self, command, folder, timeout=None):
        if Path(command[0]).name != "uv":
            return update.run(command, folder, timeout)
        self.ran.append(command[1:])
        return subprocess.CompletedProcess(command, int(command[1] in self.fails), "", "Resolving\nerror: disk full\n")

    def publish(self, title, **files):
        commit(self.author, title, **files)
        git(self.author, "push")

    def state(self):
        files = {p.name: p.read_text() for p in self.yours.iterdir() if p.is_file()}
        return git(self.yours, "rev-parse", "HEAD"), git(self.yours, "status", "--porcelain"), files


@pytest.fixture
def copy(tmp_path, monkeypatch):
    # Git sets these for hooks and for `rebase --exec`. They would send every command here to the real repository.
    for name in [n for n in os.environ if n.startswith("GIT_")]:
        monkeypatch.delenv(name)
    for name, value in {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "HOME": str(tmp_path),
                        "GIT_AUTHOR_NAME": "A", "GIT_AUTHOR_EMAIL": "tests@tillu.invalid", "GIT_COMMITTER_NAME": "A",
                        "GIT_COMMITTER_EMAIL": "tests@tillu.invalid", "LC_ALL": "C"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(programs, "find", lambda name: "/opt/uv" if name == "uv" else shutil.which(name))
    return Copy(tmp_path)


def test_new_changes_are_shown_and_then_installed(copy):
    assert copy.updater.check() == []
    copy.publish("Hear better", code="2")
    copy.publish("Click better", code="3", added="new")
    before = copy.state()
    assert copy.updater.check() == ["Click better", "Hear better"]
    assert copy.state() == before and copy.ran == []
    said = []
    copy.updater.apply(said.append)
    assert copy.state()[2] == {"code": "3", "other": "1", "added": "new"} and copy.ran == SETUP and len(said) == 3
    assert copy.updater.check() == []


@pytest.mark.parametrize("staged", [False, True])
def test_files_you_edited_are_left_alone(copy, staged):
    (copy.yours / "other").write_text("mine")
    if staged:
        git(copy.yours, "add", "-A")
    assert copy.updater.check() == []  # nothing new, so nothing to complain about
    copy.publish("Hear better", code="2")
    before = copy.state()
    with pytest.raises(UpdateError, match="you edited other.*git stash"):
        copy.updater.check()
    assert copy.state() == before and copy.ran == []


def test_a_file_of_yours_in_the_way_of_a_new_one_is_kept(copy):
    (copy.yours / "added").write_text("mine")
    copy.publish("Add a file", added="new")
    assert copy.updater.check() == ["Add a file"]
    before = copy.state()
    with pytest.raises(UpdateError, match="nothing was changed.*overwritten by merge: added"):
        copy.updater.apply()
    assert copy.state() == before and copy.ran == []


def test_a_branch_that_went_another_way_is_left_alone(copy):
    commit(copy.yours, "Mine", other="mine")
    assert copy.updater.check() == []  # only ahead
    copy.publish("Hear better", code="2")
    before = copy.state()
    with pytest.raises(UpdateError, match="different ways.*git pull --rebase"):
        copy.updater.check()
    with pytest.raises(UpdateError, match="nothing was changed"):
        copy.updater.apply()
    assert copy.state() == before and copy.ran == []


def test_no_network(copy):
    copy.server.rename(copy.server.with_name("gone"))
    before = copy.state()
    with pytest.raises(UpdateError, match="Could not reach the server.*online"):
        copy.updater.check()
    assert copy.state() == before

    def hangs(command, folder, timeout=None):
        if "fetch" in command:
            raise subprocess.TimeoutExpired(command, timeout)
        return copy.run(command, folder)

    with pytest.raises(UpdateError, match="Could not reach the server"):
        Updater(copy.yours, hangs).check()


def test_a_folder_that_did_not_come_from_git(copy, tmp_path):
    inside = copy.author / "tillu"  # unpacked from a zip file into a folder that is in git itself
    inside.mkdir()
    (tmp_path / "plain").mkdir()
    for folder in (inside, tmp_path / "plain"):
        with pytest.raises(UpdateError, match="did not come from git"):
            Updater(folder, copy.run).check()


def test_a_branch_of_your_own(copy):
    git(copy.yours, "switch", "-c", "mine")
    with pytest.raises(UpdateError, match="git switch main"):
        copy.updater.check()


@pytest.mark.parametrize("missing,how", [("git", "xcode-select --install"), ("uv", "docs.astral.sh")])
def test_a_missing_program(copy, monkeypatch, missing, how):
    monkeypatch.setattr(programs, "find", lambda name: None if name == missing else shutil.which(name) or name)
    with pytest.raises(UpdateError, match=f"{missing} is missing.*{how}"):
        copy.updater.check()


def test_a_failure_after_the_new_code_arrived_says_how_to_finish(copy):
    copy.publish("Hear better", code="2")
    copy.fails = {"sync"}
    with pytest.raises(UpdateError) as e:
        copy.updater.apply()
    assert f"cd '{copy.yours}' && uv sync --no-dev && uv run --no-dev tillu setup --no-app" in str(e.value)
    assert "(error: disk full)" in str(e.value) and copy.ran == SETUP[:1]


def test_programs_run_online_and_with_the_usual_folders(monkeypatch, tmp_path):
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")  # as the app's launcher sets it
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    env = dict(line.split("=", 1) for line in update.run(["env"], tmp_path).stdout.splitlines() if "=" in line)
    assert "HF_HUB_OFFLINE" not in env and "/opt/homebrew/bin" in env["PATH"].split(":")


def test_the_question_fits_the_card():
    assert update.question(["Hear better"]) == "Update Tillu? 1 change is new:\n• Hear better"
    long = update.question(["Something quite long " * 9] * 40)
    assert long.startswith("Update Tillu? 40 changes are new:") and long.endswith("\nand 34 more")
    assert len(long) <= 400 and max(map(len, long.splitlines())) <= 53


@pytest.mark.parametrize("new,answer,applied,code,said", [
    (["Hear better"], "y", True, 0, "1 change is new:\n  Hear better\n"),
    (["Hear better"], "", False, 0, "Nothing was changed."),
    ([], None, False, 0, "Tillu is up to date."), (UpdateError("No network."), None, False, 1, "No network."),
])
def test_updating_from_terminal(monkeypatch, capsys, new, answer, applied, code, said):
    from tillu import cli

    updater, restart = MagicMock(check=MagicMock(side_effect=[new])), MagicMock()
    monkeypatch.setattr(update, "Updater", lambda: updater)
    monkeypatch.setitem(sys.modules, "tillu.mac.restart", restart)
    monkeypatch.setattr(cli, "_need_mac", lambda: None)
    monkeypatch.setattr("builtins.input", lambda _question: answer)
    assert cli.cmd_update(None, None) == code
    assert updater.apply.called is applied and restart.restart_running.called is applied
    assert said in capsys.readouterr().out


def test_what_is_published_after_you_saw_the_list_waits_for_the_next_time(copy):
    copy.publish("Shown", code="2")
    assert copy.updater.check() == ["Shown"]
    copy.publish("Too late to be shown", code="3")
    copy.updater.apply()
    assert (copy.yours / "code").read_text() == "2" and copy.updater.check() == ["Too late to be shown"]
