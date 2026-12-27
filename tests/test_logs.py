import os
import time

import pytest

from tillu import logs
from tillu.agent import Agent


@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / "Tillu"
    folder.mkdir()
    return folder


def write(path, days, text="{}"):
    path.write_text(text)
    os.utime(path, (time.time() - days * 86400,) * 2)
    return path


def left(folder):
    return sorted(p.name for p in folder.iterdir())


@pytest.mark.parametrize("days,gone", [(14, True), (30, False), (0, False)])
def test_old_requests_are_deleted(folder, days, gone):
    write(folder / "20261201-091432.jsonl", 20)
    write(folder / "20261226-091432.jsonl", 1)
    logs.tidy(folder, days)
    assert left(folder) == ["20261201-091432.jsonl", "20261226-091432.jsonl"][gone:]


def test_only_what_tillu_wrote_is_deleted(folder, tmp_path):
    other = write(tmp_path / "yours.jsonl", 90)
    for name in ("notes.jsonl", "20261201-091432.jsonl.bak", "20261201.jsonl", "app.log"):
        write(folder / name, 90)
    (folder / "20261201-091432.jsonl").symlink_to(other)
    (folder / "20261202-091432.jsonl").mkdir()
    before = left(folder)
    logs.tidy(folder, 14)
    assert left(folder) == before and other.exists()


def test_the_names_are_those_the_agent_gives(folder):
    agent = Agent(None, type("Model", (), {"model": "fake"}), None, None, folder)
    agent._open_log("open Safari")
    agent._log.close()
    name = left(folder)[0]
    write(folder / name, 15)
    logs.tidy(folder, 14)
    assert left(folder) == []


def test_a_large_app_log_starts_again_and_can_still_be_written(folder, tmp_path):
    log = folder / "app.log"
    with log.open("a") as launcher:  # which keeps it open while the app runs
        launcher.write("x" * 1000)
        launcher.flush()
        logs.tidy(folder, 14)
        assert log.stat().st_size == 1000
        launcher.write("x" * logs.MOST)
        launcher.flush()
        logs.tidy(folder, 0)
        launcher.write("new")
    assert log.read_text() == "new"
    elsewhere = write(tmp_path / "large", 0, "x" * (logs.MOST + 1))
    log.unlink()
    log.symlink_to(elsewhere)
    logs.tidy(folder, 14)
    assert elsewhere.stat().st_size > logs.MOST


def test_trouble_with_one_file_does_not_stop_the_rest(folder, monkeypatch):
    for name in ("20261201-091432.jsonl", "20261202-091432.jsonl"):
        write(folder / name, 20)
    tried = []

    def refuse(self):
        tried.append(self.name)
        raise PermissionError(13, "not yours")

    monkeypatch.setattr("pathlib.Path.unlink", refuse)
    logs.tidy(folder, 14)
    logs.tidy(folder / "missing", 14)
    assert len(tried) == 2
