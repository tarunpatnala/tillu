"""On a real Mac: Tillu asks aloud, hears the answer and goes on. Also how its pointer, rings and captions look.

    uv run python evals/mac_talk.py OUT_FOLDER

The questions are spoken for real. The answers come from macOS voices and are played in as the microphone.
"""

from __future__ import annotations

import base64
import os
import re
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import AppKit
import numpy as np
from PyObjCTools import AppHelper

from tillu import questions
from tillu.config import Config
from tillu.mac.app import TilluApp
from tillu.voice import RATE, Speech
from tillu.wake import without_name

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
failed = []
cfg = Config(listen=False)


def result(name, ok, detail=""):
    failed.extend([] if ok else [name])
    print(f"{'ok   ' if ok else 'FAIL '} {name}: {detail}", flush=True)


def shoot(name):
    subprocess.run(["screencapture", "-x", str(out / f"{name}.png")], timeout=30)
    subprocess.run(["sips", "-Z", "1000", "-s", "format", "jpeg", str(out / f"{name}.png"), "--out", "/tmp/shot.jpg"],
                   capture_output=True, timeout=30)
    print(f"PICTURE {name} {base64.b64encode(Path('/tmp/shot.jpg').read_bytes()).decode()}", flush=True)


def voice(text, name="Samantha"):
    subprocess.run(["say", "-v", name, "-o", "/tmp/say.wav", "--data-format=LEI16@16000", text], check=True, timeout=60)
    raw = Path("/tmp/say.wav").read_bytes()
    return np.frombuffer(raw[raw.index(b"data") + 8:], "<i2").astype("float32") / 32768


class Microphone:
    """Plays an answer to whoever listens, after a second of quiet and as fast as a person speaks."""

    def __init__(self):
        self.answer, self.ears = np.zeros(0, "float32"), []

    def add(self, ear):
        self.ears.append(ear)
        threading.Thread(target=self._play, args=(ear, self.answer), daemon=True).start()

    def remove(self, ear):
        self.ears = [e for e in self.ears if e != ear]

    def _play(self, ear, answer):
        sound = np.concatenate([np.zeros(RATE, "float32"), answer, np.zeros(12 * RATE, "float32")])
        for i in range(0, len(sound), 640):
            if ear not in self.ears:
                return
            ear(sound[i:i + 640])
            time.sleep(0.04)


def short_answers():
    """Are a few words enough for the speech models? They have no name before them and little context."""
    speech = Speech(cfg.whisper_model, cfg.language, cfg.accurate, tillu.agent.makes_sense, [], tillu.driver.apps)
    speech.load()
    right, lines, quiet = [], [], np.zeros(RATE, "float32")
    for name in ("Samantha", "Karen", "Daniel", "Rishi", "Tessa"):
        for text, passed in (("ten minutes", lambda t: re.search(r"\b(ten|10) min", t.lower())), ("yes", questions.yes),
                             ("no", lambda t: questions.no(t) == ""),
                             ("the second one", lambda t: questions.number(t, 3) == 2),
                             ("WhatsApp", lambda t: questions.chosen(t, ["Messages", "WhatsApp"]) == "WhatsApp"),
                             ("sticky notes", lambda t: "stick" in t.lower()),
                             ("tomorrow at three", lambda t: "tomorrow" in t.lower()),
                             ("use the file menu", lambda t: "file menu" in t.lower())):
            t = time.monotonic()
            heard = without_name(speech.text(np.concatenate([quiet, voice(text, name), quiet])))
            right.append(bool(passed(heard)))
            if not right[-1]:
                lines.append(f"{name}: {text!r} was heard as {heard!r} ({time.monotonic() - t:.1f} s)")
    result("short answers in five voices", sum(right) >= 0.9 * len(right), f"{sum(right)} of {len(right)} right. {lines}")


def talk(a):
    mic = a.mic = Microphone()
    a.cfg.listen, a.listener = True, types.SimpleNamespace(paused=False, level=0.0)
    said, real = [], a.say
    a.say = lambda text: (said.append(text), real(text))[1]
    a.transcriber.load()
    a.driver.open_app("Stickies")

    def ask(name, request, answer, want, picture=""):
        mic.answer = voice(answer, name="Karen") if answer else np.zeros(0, "float32")
        said.clear()
        t = time.monotonic()
        AppHelper.callAfter(a.submit, request)
        while not said and time.monotonic() - t < 20:
            time.sleep(0.05)
        if picture:
            time.sleep(1.6)
            shoot(picture)
        while a.busy and time.monotonic() - t < 40 and "or type it" not in a.overlay.view.caption:
            time.sleep(0.05)
        time.sleep(0.2)
        caption = a.overlay.view.caption
        took = time.monotonic() - t
        result(name, want in caption, f"it said {said}, I said {answer!r}, then: {caption!r} after {took:.1f} s")

    ask("how long", "set a timer", "ten minutes", "timer is set for 10 minutes", picture="asking")
    a.driver.system("timer 0")
    ask("an app that is not there", "open figma", "sticky notes please", "Open Stickies")
    ask("never mind", "set an alarm", "never mind", "Stopped")
    ask("nobody answers", "remind me", "", "or type it", picture="waiting")
    AppHelper.callAfter(a.stop, "Stopped.")
    time.sleep(1)
    AppHelper.callAfter(a.ui.marks, [(300, 300, "Reply"), (300, 420, "Reply"), (700, 300, "Reply")], "")
    AppHelper.callAfter(a.overlay.caption, "I see 3 called Reply. Which one? I numbered them.")
    time.sleep(1)
    shoot("numbered")
    AppHelper.callAfter(a.overlay.aim, 640, 380, "New Note")
    time.sleep(1)
    shoot("pointer")


def drive():
    try:
        talk(tillu)
        short_answers()
    except Exception as e:
        result("the conversation", False, repr(e))
    print("failed:", ", ".join(failed) or "nothing", flush=True)
    os._exit(bool(failed))


app = AppKit.NSApplication.sharedApplication()
app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
tillu = TilluApp.alloc().initWithConfig_(cfg)
app.setDelegate_(tillu)
AppHelper.callLater(3, lambda: threading.Thread(target=drive, daemon=True).start())
AppHelper.runEventLoop(installInterrupt=False)
