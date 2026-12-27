"""Starting Ollama, with a small local server in its place."""

import json
import subprocess
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import MagicMock

import pytest

from tillu import ollama, programs
from tillu.llm import Cancelled, ModelError, Ollama


class Handler(BaseHTTPRequestHandler):
    def answer(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(200)
        self.end_headers()
        chat = {"message": {"content": "{}"}, "done": True}
        self.wfile.write(json.dumps(chat if "chat" in self.path else {"version": "0.40"}).encode())

    do_GET = do_POST = answer

    def log_message(self, *a): ...


@pytest.fixture
def gone(monkeypatch):
    """Ollama is not running. `launch` starts it, unless `broken`."""
    with HTTPServer(("127.0.0.1", 0), Handler) as s:
        port = s.server_port
    servers, launched = [], []
    this = types.SimpleNamespace(launched=launched, broken=False, said=[], url=f"http://127.0.0.1:{port}")

    def launch():
        launched.append(port)
        time.sleep(0.1)  # so that a second request comes while this one starts it
        if not this.broken:
            servers.append(HTTPServer(("127.0.0.1", port), Handler))
            threading.Thread(target=servers[-1].serve_forever, args=(0.01,), daemon=True).start()
        return True

    monkeypatch.setattr(ollama, "launch", launch)
    monkeypatch.setattr(ollama, "USUAL", {("127.0.0.1", port)})
    monkeypatch.setattr(ollama, "WAIT", 5)  # a busy Mac takes a while
    this.client = Ollama(this.url, "m", start=ollama.Starter(this.url, lambda: this.said.append("starting")))
    yield this
    for s in servers:
        s.shutdown()
        s.server_close()


def test_a_request_starts_it_once_and_then_goes_on(gone):
    assert gone.client.chat("s", "u", None, {}) == {}
    gone.client.warm()
    assert len(gone.launched) == 1 and gone.said == ["starting"]


def test_two_requests_share_one_start(gone):
    done = []
    threads = [threading.Thread(target=lambda: done.append(gone.client.version())) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert done == ["0.40"] * 3 and len(gone.launched) == 1


def test_a_request_that_waits_forgives_a_missed_look(gone, monkeypatch):
    """The server is up, and too busy to answer the first time after another request has started it."""
    starter, looks = gone.client.start, iter([False, False, True])
    monkeypatch.setattr(starter, "_answers", lambda: next(looks))
    monkeypatch.setattr(starter, "_starting", MagicMock(acquire=lambda blocking: False, locked=lambda: False))
    assert starter() and gone.launched == []


def test_the_error_comes_after_the_wait(gone, monkeypatch):
    monkeypatch.setattr(ollama, "WAIT", 0.5)
    gone.broken, began = True, time.monotonic()
    with pytest.raises(ModelError, match="Open the Ollama app"):
        gone.client.warm()
    assert 0.5 <= time.monotonic() - began < 3 and len(gone.launched) == 1


def test_stopping_the_task_ends_the_wait(gone, monkeypatch):
    monkeypatch.setattr(ollama, "WAIT", 30)
    gone.broken, stop = True, threading.Event()
    threading.Timer(0.3, stop.set).start()
    with pytest.raises(Cancelled):
        gone.client.chat("s", "u", None, {}, stop.is_set)


def test_a_server_of_your_own_is_left_to_you(gone, monkeypatch):
    monkeypatch.setattr(ollama, "USUAL", {("127.0.0.1", 11434)})
    mine = Ollama(gone.url, "m", start=ollama.Starter(gone.url))
    with pytest.raises(ModelError):
        mine.warm()
    assert gone.launched == []


@pytest.mark.parametrize("opens,there,started,ran", [
    (0, True, True, []), (1, True, True, [["/opt/homebrew/bin/ollama", "serve"]]), (1, False, False, []),
])
def test_the_app_comes_before_the_command_line_version(monkeypatch, opens, there, started, ran):
    opened, served = [], []
    monkeypatch.setattr(subprocess, "run", lambda c, **k: opened.append(c) or MagicMock(returncode=opens))
    monkeypatch.setattr(subprocess, "Popen", lambda c, **k: served.append(c))
    monkeypatch.setattr(programs, "find", lambda name: f"/opt/homebrew/bin/{name}" if there else None)
    assert ollama.launch() is started
    assert opened == [["/usr/bin/open", "-g", "-a", "Ollama"]] and served == ran


def test_programs_are_found_with_the_short_path_of_an_app(monkeypatch, tmp_path):
    tool = tmp_path / ".cargo" / "bin" / "tillu-tool"
    tool.parent.mkdir(parents=True)
    tool.write_text("#!/bin/sh\n")
    tool.chmod(0o755)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    assert programs.find("tillu-tool") == str(tool) and programs.find("tillu-other") is None
