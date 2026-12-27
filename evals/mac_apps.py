"""On a real Mac: "close chrome", and "change the title to Today in Obsidian", with the real apps.

    uv run python evals/mac_apps.py OUT_FOLDER [--model]

Needs Chrome and Obsidian, and makes a small vault in /tmp. With --model the screen model decides for itself. Without it a
script stands in, which checks the Mac side alone.
"""

from __future__ import annotations

import faulthandler
import json
import shutil
import subprocess
import sys
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

from tillu import config, video
from tillu.agent import Agent
from tillu.llm import Ollama
from tillu.mac.driver import MacDriver
from tillu.voice import Speech
from tillu.wake import HINT, after_name

faulthandler.dump_traceback_later(720, exit=True)  # print a traceback if it hangs. The model is slow on a cloud Mac
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
real = "--model" in sys.argv
VAULT = Path("/tmp/vault")
NOTE = "Call the plumber about the kitchen tap.\n\nBook the train to Leeds.\n"
failed = []


class UI:
    def status(self, text): ...
    def aim(self, x, y, label): print(f"    → {label or 'point'} at {x:.0f},{y:.0f}", flush=True)
    def marks(self, marks, text): ...
    def ask(self, question): return "Use your best judgement."
    def finished(self, text, ok): print(f"    {text}", flush=True)

    def confirm(self, question):
        print("    asked:", question.replace("\n", " "), flush=True)
        return True


class Script:
    """Clicks the title that the Accessibility list shows, wherever that is."""

    model, last_stats = "script", {}

    def __init__(self):
        self.turn = 0

    def chat(self, system, user, image, schema, cancelled=lambda: False, on_text=lambda t: None):
        self.turn += 1
        if self.turn == 2:  # typing the same text again must change nothing
            return {**self.first, "replace": False}
        if self.turn > 2:
            return {"thought": "", "action": "done", "answer": "Changed."}
        print("    " + user.split("Controls macOS reports")[-1].replace("\n", "\n    ")[:2500], flush=True)
        line = next((ln for ln in user.splitlines() if "text" in ln and '"Untitled"' in ln), None)
        if line is None:
            return {"thought": "", "action": "done", "answer": "The title is not in the list of controls."}
        x, y = (int(n) for n in line.split(" at ")[1].split()[0].split(","))
        self.first = {"thought": "", "action": "type", "target": "Untitled", "x": x, "y": y, "text": "Today",
                      "replace": True, "enter": False}
        return self.first


class Page(SimpleHTTPRequestHandler):
    now = (0.0, None, None)  # since when, playing, in full screen

    def do_GET(self):
        if not self.path.startswith("/state"):
            return super().do_GET()
        Page.now = (time.monotonic(), "play=true" in self.path, "full=true" in self.path)
        print(f"    the player: {self.path[7:]}", flush=True)
        self.send_response(204)
        self.end_headers()

    def log_message(self, *_): ...


def shoot(name):
    subprocess.run(["screencapture", "-x", str(out / f"{name}.png")])


def running(name):
    return subprocess.run(["pgrep", "-x", name], capture_output=True).returncode == 0


def result(name, ok, detail):
    failed.extend([] if ok else [name])
    print(f"{'ok   ' if ok else 'FAIL '} {name}: {detail}", flush=True)


def vault():
    subprocess.run(["pkill", "-x", "Obsidian"])
    time.sleep(2)
    shutil.rmtree(VAULT, ignore_errors=True)
    (VAULT / ".obsidian").mkdir(parents=True)
    (VAULT / "Untitled.md").write_text(NOTE)
    settings = Path("~/Library/Application Support/obsidian").expanduser()
    settings.mkdir(parents=True, exist_ok=True)
    (settings / "obsidian.json").write_text(json.dumps(
        {"vaults": {"0123456789abcdef": {"path": str(VAULT.resolve()), "ts": 1766800000000, "open": True}}}))
    subprocess.run(["open", "/Applications/Obsidian.app"], timeout=30)
    time.sleep(12)
    subprocess.run(["open", "obsidian://open?vault=vault&file=Untitled"], timeout=30)
    time.sleep(5)


cfg = config.load()
driver = MacDriver(cfg)
llm = Ollama(cfg.ollama_url, cfg.model, cfg.context) if real else Script()
agent = Agent(driver, llm, UI(), cfg, config.LOG_DIR)
tag = "model" if real else "script"

vault()
driver.open_app("finder")
time.sleep(1)
shoot(f"obsidian-{tag}-1")
t = time.monotonic()
r = agent.run("Change the title to Today in Obsidian")
time.sleep(3)
shoot(f"obsidian-{tag}-2")
files = {p.name: p.read_text() for p in VAULT.glob("*.md")}
took = time.monotonic() - t
result(f"title in Obsidian ({tag})", files == {"Today.md": NOTE} and r.ok, f"{files}, {took:.0f} s, {r.steps}")

if not real:
    t = time.monotonic()
    r = agent.run("Open Safari and open YouTube and search for doomsday trailer.")
    took = time.monotonic() - t
    for _ in range(30):  # some days the network there is slow
        time.sleep(1)
        f = driver.frame()
        if ok := f.app == "Safari" and "doomsday trailer" in f.window.lower():
            break
    shoot("youtube")
    result("search YouTube in Safari", ok, f"{f.app}, window {f.window!r}. {r.text} It took {took:.1f} s")

    # A copy of a video page, because YouTube itself may ask a cloud Mac to sign in. It reports how its player really is.
    server = ThreadingHTTPServer(("127.0.0.1", 8123), partial(Page, directory=str(Path(__file__).parent / "pages")))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    subprocess.run(["open", "-a", "Safari", "http://127.0.0.1:8123/video.html#paused"], timeout=30)
    time.sleep(5)
    for text, play, full in (("Play it in full screen", True, True), ("Play it in full screen", True, True),
                             ("Pause the video", False, True), ("Exit full screen", False, False)):
        t = time.monotonic()
        r = agent.run(text)
        took = time.monotonic() - t
        late = None  # how long macOS takes to name the buttons as they are
        while time.monotonic() - t < took + 10:
            player = video.player(driver.controls())
            if (player.now("play"), player.now("full")) == Page.now[1:]:
                late = time.monotonic() - Page.now[0]
                break
            time.sleep(0.1)
        shoot(f"video-{text.split()[0].lower()}")
        names = [e.label for e in player.buttons.values()]
        result(f"{text} (Safari)", r.ok and Page.now[1:] == (play, full),
               f"{r.text} It took {took:.1f} s. Playing, full: {Page.now[1:]}. Named right after: {late} s, {names}")
    server.shutdown()

    speech = Speech(cfg.whisper_model, cfg.language)
    speech.load()
    for text in ("Tillu, open Safari and open YouTube and search for doomsday trailer.", "Hey Tillu, close Chrome.",
                 "Tillu, change the title to Today in Obsidian."):
        for voice in ("Samantha", "Karen", "Daniel", "Rishi", "Tessa"):
            subprocess.run(["say", "-v", voice, "-o", "/tmp/say.wav", "--data-format=LEI16@16000", text], check=True)
            raw = Path("/tmp/say.wav").read_bytes()
            sound = np.frombuffer(raw[raw.index(b"data") + 8:], "<i2").astype("float32") / 32768
            sound = np.concatenate([np.zeros(8000, "float32"), sound, np.zeros(8000, "float32")])
            t = time.monotonic()
            got, took = speech.request(sound), time.monotonic() - t
            alone = after_name(speech.whisper.text(sound, hint=HINT))
            print(f"    {voice}: {got!r} in {took:.1f} s. Whisper alone: {alone!r}", flush=True)
    both = speech.scribe is not None
    result("both speech models run side by side", both, "yes" if both else "Parakeet is missing")

    subprocess.run(["open", "-a", "Google Chrome", "--args", "--no-first-run", "--no-default-browser-check"], timeout=30)
    time.sleep(8)
    subprocess.run(["open", "-a", "Google Chrome", str(Path(__file__).parent / "pages" / "notes.html")], timeout=30)
    time.sleep(4)
    shoot("chrome-1")
    page = [e for e in driver.frame().elements if e.role != "menu"]
    print(f"Chrome lists {len(page)} controls: {[(e.role, e.label or e.value[:20]) for e in page][:40]}", flush=True)
    was = running("Google Chrome")
    t = time.monotonic()
    r = agent.run("Close Chrome.")
    took = time.monotonic() - t
    time.sleep(1)
    shoot("chrome-2")
    result("close chrome", was and not running("Google Chrome") and r.ok, f"{r.text} It took {took:.1f} s")
    r = agent.run("close chrome")
    result("close chrome when it is closed", r.ok, r.text)
    driver.open_app("textedit")
    time.sleep(2)
    r = agent.run("quit this app")
    result("quit this app", not running("TextEdit"), r.text)

print("failed:", ", ".join(failed) or "nothing", flush=True)
sys.exit(bool(failed))
