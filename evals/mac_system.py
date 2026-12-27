"""On a real Mac: what Tillu does without the screen model, and what it does beside a request.

    uv run python evals/mac_system.py OUT_FOLDER

Changes the volume and the appearance for a moment, takes a screenshot, and opens TextEdit and Tillu.app.
"""

from __future__ import annotations

import faulthandler
import os
import subprocess
import sys
import time
from pathlib import Path

from tillu import config, login
from tillu.agent import Agent
from tillu.llm import Ollama
from tillu.mac.driver import MacDriver
from tillu.mac.sound import Quieter, volume
from tillu.ollama import Starter

faulthandler.dump_traceback_later(240, exit=True)  # print a traceback if it hangs
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
failed = []


class UI:
    def status(self, text): ...
    def aim(self, x, y, label): ...
    def marks(self, marks, text): ...
    def ask(self, question): return None
    def finished(self, text, ok): ...

    def confirm(self, question):
        print("    asked:", question.replace("\n", " "), flush=True)
        return False


class NoModel:
    model, last_stats = "none", {}

    def chat(self, *_args, **_more):
        raise AssertionError("this went to the model")


def result(name, ok, detail=""):
    failed.extend([] if ok else [name])
    print(f"{'ok   ' if ok else 'FAIL '} {name}: {detail}", flush=True)


def check(name):
    """Runs a check at once, and goes on when it breaks."""
    def run(work):
        try:
            ok, detail = work()
        except Exception as e:
            ok, detail = False, f"{type(e).__name__}: {e}"
        result(name, ok, detail)
    return run


def sh(*command):
    return subprocess.run(command, capture_output=True, text=True, timeout=30).stdout.strip()


def level():
    """The volume. A busy Mac can need a few tries to tell."""
    return next((now for _ in range(10) if (now := volume()[0]) is not None), -1)


cfg = config.load()
driver = MacDriver(cfg)
agent = Agent(driver, NoModel(), UI(), cfg, config.LOG_DIR)
started = volume()
print("volume at the start:", started, flush=True)


@check("volume")
def _():
    if started[0] is None:
        return agent.run("Turn the volume up").ok is False, "this Mac has no volume to set, and it says so"
    said = [agent.run(t).text for t in ("Set the volume to 30", "Turn the volume up", "Mute")]
    louder, muted = volume()
    said.append(agent.run("Unmute").text)
    return louder > 30 and muted and not volume()[1], f"{said}, then {volume()}"


@check("quieter while listening")
def _():
    if started[0] is None:
        return True, "no volume here"
    agent.run("Set the volume to 60")
    before, quieter = level(), Quieter()
    began = time.monotonic()
    quieter.down()
    quieter.settle()
    took, low = time.monotonic() - began, level()
    quieter.up(wait=True)
    after = level()
    return low < before / 2 and abs(after - before) <= 2, f"{before} to {low} in {took:.1f} s, and back to {after}"


@check("dark mode")
def _():
    seen = []
    for text in ("Turn on dark mode", "Turn off dark mode"):
        said = agent.run(text).text
        time.sleep(1.5)
        seen.append((said, sh("defaults", "read", "-g", "AppleInterfaceStyle") or "Light"))
    return [s for _, s in seen] == ["Dark", "Light"], str(seen)


@check("screenshot")
def _():
    folder = Path(sh("defaults", "read", "com.apple.screencapture", "location") or "~/Desktop").expanduser()
    before = set(folder.glob("*"))
    said = agent.run("Take a screenshot").text
    time.sleep(8)  # the little preview comes first
    new = [p.name for p in set(folder.glob("*")) - before]
    return bool(new), f"{said} New in {folder}: {new}"


@check("special keys")
def _():
    return all(agent.run(t).ok for t in ("Next song", "Make the screen brighter")), "sent without an error"


@check("dictation")
def _():
    note = Path("/tmp/dictation.txt")
    note.write_text("")
    subprocess.run(["open", "-a", "TextEdit", str(note)], timeout=30)
    time.sleep(4)
    r = agent.run("Type See you at Five, Priya!")
    says = getattr(driver.focus(), "value", None)
    return says is not None and says.strip() == "See you at Five, Priya!", f"{r.text} The field says {says!r}"


@check("an address in a named browser")
def _():
    r = agent.run("Open Safari and go to example.com")
    began, ok = time.monotonic(), False
    while not ok and time.monotonic() - began < 30:  # some days the network there is slow
        time.sleep(1)
        f = driver.frame()
        ok = f.app == "Safari" and "example" in f.window.lower()
    return ok, f"{r.text} {f.app}, window {f.window!r} after {time.monotonic() - began:.0f} s"


@check("Ollama is started when it is gone")
def _():
    subprocess.run(["pkill", "-if", "ollama"])
    time.sleep(3)
    began = time.monotonic()
    version = Ollama(cfg.ollama_url, cfg.model, start=Starter(cfg.ollama_url)).version()
    return bool(version), f"{version} after {time.monotonic() - began:.1f} s"


@check("open at login")
def _():
    app, me = Path("~/Applications/Tillu.app").expanduser(), f"gui/{os.getuid()}"
    subprocess.run(["pkill", "-x", "Tillu"])
    time.sleep(1)
    login.switch(True, app)
    lint = sh("plutil", "-lint", str(login.FILE))
    subprocess.run(["launchctl", "bootstrap", me, str(login.FILE)], timeout=30)  # what macOS does when you log in
    time.sleep(6)
    runs = bool(sh("pgrep", "-x", "Tillu"))
    subprocess.run(["launchctl", "bootout", f"{me}/{login.LABEL}"], timeout=30)
    login.switch(False, app)
    subprocess.run(["pkill", "-x", "Tillu"])
    return runs and not login.on(), f"{lint}, Tillu runs: {runs}"


driver.close()
if started[0] is not None:
    agent.run(f"Set the volume to {started[0]}")
subprocess.run(["screencapture", "-x", str(out / "system.png")])
print("failed:", ", ".join(failed) or "nothing", flush=True)
sys.exit(bool(failed))
