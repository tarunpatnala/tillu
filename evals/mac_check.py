"""Use a real Mac through Tillu's own code: see, read controls, click, type, notice the talk key, draw the overlay.

    uv run python evals/mac_check.py OUT_FOLDER

It opens TextEdit, takes over the mouse for about a minute, and replaces what is on the clipboard.
"""

from __future__ import annotations

import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

import AppKit
import Quartz as Q
from PyObjCTools import AppHelper

from tillu.config import Config
from tillu.driver import Frame
from tillu.keys import CODES
from tillu.mac import permissions
from tillu.mac.app import TilluApp
from tillu.mac.driver import MacDriver
from tillu.mac.tap import EventTap

out = Path(sys.argv[1] if len(sys.argv) > 1 else "out")
out.mkdir(parents=True, exist_ok=True)
failed = []


def check(name):
    def run(f):
        t = time.monotonic()
        try:
            print(f"ok    {name}: {f()}  [{time.monotonic() - t:.1f} s]", flush=True)
        except Exception as e:
            failed.append(name)
            print(f"FAIL  {name}: {e!r}", flush=True)
            traceback.print_exc()
    return run


def save(frame: Frame, name: str):
    (out / f"{name}.jpg").write_bytes(frame.image)
    return f"{frame.app!r}, window {frame.window!r}, {len(frame.elements)} controls"


cfg = Config()
d = MacDriver(cfg)
print("missing permissions:", permissions.missing(d.works) or "none", flush=True)
note = Path("/tmp/tillu-check.txt")
note.write_text("")


@check("open an app by name")
def _():
    subprocess.run(["open", "-a", "TextEdit", str(note)], check=True)
    time.sleep(3)
    d.open_app("finder")
    time.sleep(1)
    before = d.frame().app
    d.open_app("textedit")
    time.sleep(1)
    after = d.frame().app
    assert (before, after) == ("Finder", "TextEdit"), (before, after)
    return f"{before} then {after}"


@check("see the screen and its controls")
def _():
    f = d.frame()
    said = save(f, "1-textedit")
    assert f.elements and any(e.role == "text area" for e in f.elements), f.elements[:20]
    return said


@check("click, type and use shortcuts")
def _():
    f = d.frame()
    box = next(e for e in f.elements if e.role == "text area")
    d.click(*box.rect.center)
    d.type_text("Tillu was here: naïve café, టిల్లు 😀\nSecond line")
    time.sleep(0.5)
    d.press(["cmd", "a"])
    d.press(["cmd", "c"])
    time.sleep(0.5)
    got = subprocess.run(["pbpaste"], capture_output=True, env={"LANG": "en_US.UTF-8"}).stdout.decode()
    save(d.frame(), "2-typed")
    assert got == "Tillu was here: naïve café, టిల్లు 😀\nSecond line", got
    return repr(got)


@check("open a menu and read it")
def _():
    f = d.frame()
    menu = next(e for e in f.elements if e.role == "menu" and e.label == "Format")
    d.click(*menu.rect.center)
    time.sleep(1)
    f = d.frame()
    save(f, "3-menu")
    items = [e.label for e in f.elements if e.role == "menu item"]
    d.press(["esc"])
    assert any("Font" in i for i in items), items
    return items


@check("hear its name, in voices macOS has, and the request after it")
def _():
    import re

    import numpy as np

    from tillu.voice import RATE, Transcriber
    from tillu.wake import HINT, Detector, Listener, after_name

    speech, detector, lines = Transcriber(cfg.whisper_model, cfg.language), Detector(), []
    speech.load()
    right = tried = 0
    for voice in ("Samantha", "Karen", "Daniel", "Rishi", "Tessa"):
        for text, want in (("Tillu, open Safari", "safari"), ("Hey Tillu, scroll down", "scroll down"),
                           ("I will tell you later about it", None)):
            subprocess.run(["say", "-v", voice, "-o", "/tmp/say.wav", "--data-format=LEI16@16000", text], check=True)
            raw = Path("/tmp/say.wav").read_bytes()
            sound = np.frombuffer(raw[raw.index(b"data") + 8:], "<i2").astype("float32") / 32768
            sound = np.concatenate([np.zeros(2 * RATE, "float32"), sound, np.zeros(6 * RATE, "float32")])
            requests = []
            ear = Listener(detector, lambda: None, requests.append)
            detector.reset()
            t = time.monotonic()
            for i in range(0, len(sound), 640):
                ear.take(sound[i:i + 640])
            took = (time.monotonic() - t) / (len(sound) / RATE)
            wrote = speech.text(requests[0], hint=HINT) if requests else ""
            got = after_name(wrote) if requests else None
            ok = got is None if want is None else got is not None and want in re.sub(r"[^a-z ]", "", got.lower())
            tried += 1
            right += ok
            lines.append(f"{'  ' if ok else '✗ '}{voice}: {text!r} -> {wrote!r} -> {got!r}, {took:.0%} of a core")
    print("\n".join(lines), flush=True)
    assert right >= tried - 2, f"{right} of {tried}"
    return f"{right} of {tried} right"


@check("notice the talk key and Escape, and ignore its own keys")
def _():
    heard = []
    tap = EventTap("ctrl+space", heard.append, lambda: bool(heard.append("escape")), lambda: heard.append("takeover"),
                   lambda kind: False)
    assert tap.start(), "macOS refused the event tap"

    def key(code, down, flags=0):
        e = Q.CGEventCreateKeyboardEvent(None, code, down)
        Q.CGEventSetFlags(e, flags)
        Q.CGEventPost(Q.kCGHIDEventTap, e)

    d.press(["esc"])  # tagged as its own
    time.sleep(0.3)
    assert not heard, heard
    key(CODES["space"], True, Q.kCGEventFlagMaskControl)
    time.sleep(0.8)
    key(CODES["space"], False, Q.kCGEventFlagMaskControl)
    time.sleep(0.3)
    key(CODES["esc"], True)
    key(CODES["esc"], False)
    time.sleep(0.3)
    assert heard[0] == "press" and heard[-1] == "escape" and len(heard) == 3, heard
    return heard


class Script:
    """Stands in for the model, so this checks the Mac side alone."""

    model, last_stats = "script", {}

    def __init__(self):
        self.replies = [
            {"thought": "The File menu has what I need.", "action": "click", "target": "Edit", "x": 0, "y": 0},
            {"thought": "Closing the menu.", "action": "press", "keys": "esc"},
            {"thought": "This one needs your approval.", "action": "press", "keys": "cmd+q"},
            {"thought": "", "action": "done", "answer": "Opened the Edit menu and closed it again."},
        ]

    def warm(self): ...

    def chat(self, system, user, image, schema, cancelled=lambda: False, on_text=lambda t: None):
        time.sleep(0.6)
        if "marks" in schema.get("properties", {}):
            return {"answer": "The Format menu changes how text looks.",
                    "marks": [{"label": "Format", "x": 200, "y": 12}, {"label": "Edit", "x": 150, "y": 12}]}
        reply = self.replies.pop(0)
        if reply.get("target") == "Edit":
            line = next(ln for ln in user.splitlines() if ln.startswith('menu "Edit" at '))
            reply["x"], reply["y"] = (int(n) for n in line.split(" at ")[1].split()[0].split(","))
        return reply


def shoot(name):
    subprocess.run(["screencapture", "-x", str(out / f"{name}.png")])


def drive(a: TilluApp):
    """From a worker thread, use the running app the way you would."""
    def main(f, *args):
        AppHelper.callAfter(f, *args)

    def until(what, seconds=25):
        end = time.monotonic() + seconds
        while not what():
            if time.monotonic() > end:
                raise AssertionError("timed out")
            time.sleep(0.05)

    try:
        @check("the app starts and says it is ready")
        def _():
            until(lambda: "Ready" in a.overlay.view.caption or "microphone" in a.overlay.view.caption)
            said = a.overlay.view.caption  # it goes away after a few seconds
            time.sleep(1)
            shoot("4-ready")
            return said

        @check("point at things")
        def _():
            main(a.submit, "where do I change how the text looks?")
            time.sleep(2.5)
            shoot("5-point")
            return a.overlay.view.caption

        @check("carry out a task and ask before quitting an app")
        def _():
            until(lambda: not a.busy)
            main(a.submit, "open the edit menu and then quit this app please now")
            time.sleep(1.6)
            shoot("6-working")
            until(lambda: a.panels.card is not None)
            time.sleep(0.6)
            shoot("7-approve")
            main(a.panels.close_card, False)
            until(lambda: not a.busy)
            time.sleep(0.4)
            shoot("8-after")
            return a.overlay.view.caption

        @check("the typing box")
        def _():
            main(a.type_request)
            time.sleep(1)
            shoot("9-typing")
            main(a.panels.close_bar, None)
            return "shown"

        @check("its name starts a task")
        def _():
            a.transcriber.load()
            a.agent.llm.replies = [{"thought": "", "action": "done", "answer": "Heard you."}]
            main(a.woken)
            time.sleep(0.8)
            shoot("10-listening")
            subprocess.run(["say", "-v", "Karen", "-o", "/tmp/say.wav", "--data-format=LEI16@16000",
                            "Tillu, tidy up this window for me"], check=True)
            raw = Path("/tmp/say.wav").read_bytes()
            import numpy as np

            a.request_heard(np.frombuffer(raw[raw.index(b"data") + 8:], "<i2").astype("float32") / 32768)
            until(lambda: a.overlay.view.caption == "Heard you.")
            return a.agent.last or "done"
    finally:
        time.sleep(0.5)
        print("failed:", ", ".join(failed) or "nothing", flush=True)
        import os
        os._exit(1 if failed else 0)


app = AppKit.NSApplication.sharedApplication()
app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
tillu = TilluApp.alloc().initWithConfig_(cfg)
app.setDelegate_(tillu)


def begin():
    tillu.agent.llm = Script()
    threading.Thread(target=drive, args=(tillu,), daemon=True).start()


AppHelper.callLater(1.5, begin)
AppHelper.runEventLoop(installInterrupt=False)
