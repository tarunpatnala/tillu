"""On a real Mac: requests that Tillu was not built around, in apps that come with macOS.

    uv run python evals/mac_new.py OUT_FOLDER [TASK ...]

Each starts with a large window of another app in front, as in daily use. Without a task it checks clicks, windows and
staying in the app, and needs no model. The task "made" makes new notes and the like, and "closing" closes apps and
empties the Bin, also without it. The others are done by the screen model.
"""

from __future__ import annotations

import base64
import faulthandler
import io
import json
import platform
import subprocess
import sys
import time
from pathlib import Path

import ApplicationServices as AS
import Quartz
from Foundation import NSURL, NSFileManager
from PIL import Image

from tillu import config
from tillu.agent import Agent
from tillu.llm import Ollama
from tillu.mac import ax, permissions, windows
from tillu.mac.driver import MacDriver, front_app

faulthandler.dump_traceback_later(2700, exit=True)
out, names = Path(sys.argv[1]), sys.argv[2:]
out.mkdir(parents=True, exist_ok=True)
failed = []
WELCOME = {"continue", "get started", "not now", "don’t allow", "don't allow", "ok", "later", "skip", "cancel"}
PAGE = """<title>Claude</title><body style="font:22px sans-serif;margin:60px"><h1>New chat</h1><p id=t></p>
<button style="font-size:22px">Send</button> <button style="font-size:22px">New note</button>
<textarea style="font-size:22px;width:80%;height:200px" placeholder="Reply to Claude"></textarea><script>
document.onclick = e => { document.title = 'Claude, clicked ' + e.target.tagName };
setInterval(() => { t.textContent = 'Writing an answer '.repeat(1 + Date.now() / 300 % 20) }, 300)</script>"""


class UI:
    def status(self, text): ...
    def aim(self, x, y, label): print(f"    → {label or 'point'} at {x:.0f},{y:.0f}", flush=True)
    def marks(self, marks, text): ...
    def ask(self, question): return "Use your best judgement."
    def finished(self, text, ok): print(f"    {text}", flush=True)

    def confirm(self, question):
        print("    asked:", question.replace("\n", " "), flush=True)
        return True


class NoModel:
    model, last_stats = "none", {}

    def chat(self, *_args, **_more):
        raise AssertionError("this went to the model")


def picture(name, image):
    """Into the log too, because the files of a run cannot be fetched from everywhere."""
    image.save(out / f"{name}.png")
    small, data = image.convert("RGB"), io.BytesIO()
    small.thumbnail((900, 900))
    small.save(data, "JPEG", quality=45)
    print(f"PICTURE {name} {base64.b64encode(data.getvalue()).decode()}", flush=True)


def result(name, ok, detail=""):
    failed.extend([] if ok else [name])
    print(f"{'ok   ' if ok else 'FAIL '} {name}: {detail}", flush=True)


def front_page():
    """The large window of another app, in front."""
    page = Path("/tmp/claude.html")
    page.write_text(PAGE)
    subprocess.run(["open", "-a", "Safari", str(page)], timeout=60)
    for _ in range(40):
        time.sleep(0.5)
        if driver.front()[0] == "Safari" and "Claude" in driver.frame().window:
            break
    # Not with AppleScript, because macOS would ask whether this may control Safari.
    window = ax._front_window(AS.AXUIElementCreateApplication(front_app().processIdentifier()))
    AS.AXUIElementSetAttributeValue(window, "AXPosition", AS.AXValueCreate(AS.kAXValueCGPointType, (20, 40)))
    AS.AXUIElementSetAttributeValue(window, "AXSize", AS.AXValueCreate(AS.kAXValueCGSizeType, (980, 700)))
    time.sleep(1)


def shown():
    """Every text that the app in front shows."""
    return " | ".join(f"{e.label} {e.value}" for e in ax.controls(front_app().processIdentifier(), driver.display[1],
                                                                  budget=3, limit=2000)[1])


cfg = config.load()
driver = MacDriver(cfg)
agent = Agent(driver, NoModel(), UI(), cfg, config.LOG_DIR)


def check(name):
    def run(work):
        try:
            ok, detail = work()
        except Exception as e:
            ok, detail = False, f"{type(e).__name__}: {e}"
        result(name, ok, detail)
    return run


def basics():
    @check("macOS lets it click")
    def _():
        t = time.monotonic()
        works = driver.works()
        return works, (f"macOS {platform.mac_ver()[0]}, events arrive: {works} ({time.monotonic() - t:.2f} s), trusted: "
                       f"{ax.trusted()}, may post: {Quartz.CGPreflightPostEventAccess()}, "
                       f"page: {permissions.control_page()}, missing: {permissions.missing(driver.works)}")

    front_page()

    @check("open sticky notes")
    def _():
        t = time.monotonic()
        r = agent.run("Open sticky notes")
        return r.ok and driver.front()[0] == "Stickies", f"{r.text} {driver.front()[0]} in {time.monotonic() - t:.1f} s"

    @check("a new sticky note")
    def _():
        driver.press(["cmd", "n"])
        time.sleep(1)
        driver.type_text("buy milk")
        time.sleep(1)
        return "buy milk" in shown(), shown()[:200]

    there = windows.on_screen()
    for w in there[:14]:
        print("     window:", w.layer, w.owner, w.pid, w.rect, flush=True)

    @check("the model does not see the app behind")
    def _():
        t = time.monotonic()
        frame = driver.frame()
        image = Image.open(io.BytesIO(frame.image))
        picture("stickies", image)
        near = sum(max(abs(a - b) for a, b in zip(p, windows.GREY, strict=True)) < 6
                   for p in image.resize((200, 150)).getdata())
        return near > 9000, f"{near / 300:.0f}% of the screen is grey, looked in {time.monotonic() - t:.2f} s"

    page = next(w for w in there if w.owner == "Safari" and w.layer == 0)
    spot = page.rect.x + page.rect.w - 60, page.rect.y + page.rect.h - 60

    @check("it does not click in the app behind")
    def _():
        try:
            driver.click(*spot)
        except LookupError as e:
            return driver.front()[0] == "Stickies", str(e)
        return False, f"it clicked, and now {driver.front()[0]} is in front"

    @check("a click into a window behind brings it up")
    def _():
        driver.input.click(*spot)  # past the check, as when a task leads there
        time.sleep(1.5)
        return driver.front()[0] == "Safari", driver.front()[0]

    @check("an app that is not there")
    def _():
        r = agent.run("Open Figma")
        return not r.ok and driver.front()[0] == "Safari", r.text


def in_app(app, *texts):
    """It ended in this app, and the app shows one of these."""
    return lambda r: driver.front()[0] == app and any(t in shown().lower().replace(",", "") for t in texts)


# request: how to tell that it worked
TASKS = {
    "sticky": ("Create a new sticky note saying call the plumber", in_app("Stickies", "call the plumber")),
    "note": ("Create a new note called Shopping", in_app("Notes", "shopping")),
    "reminder": ("Remind me to buy milk", in_app("Reminders", "buy milk")),
    "sum": ("Calculate 25 times 48", in_app("Calculator", "1200")),
    "event": ("Add an event tomorrow at 3 pm called Dentist", in_app("Calendar", "dentist")),
    "text": ("Open TextEdit and write hello from Tillu", in_app("TextEdit", "hello from tillu")),
    "folder": ("Create a new folder called Work on the desktop", lambda r: Path("~/Desktop/Work").expanduser().is_dir()),
    "setting": ("Open System Settings and go to Appearance", lambda r: "appearance" in driver.frame().window.lower()),
    "word": ("Look up the word serendipity in the Dictionary", in_app("Dictionary", "serendipity")),
}


# request: the app that it is made in, and what must be seen there
MADE = {
    "Create a new sticky note saying call the plumber": in_app("Stickies", "call the plumber"),
    "Create a new note called Shopping saying milk and eggs": in_app("Notes", "shopping"),
    "Remind me to buy bread": in_app("Reminders", "buy bread"),
    "Remind me to call mom tomorrow at 6 pm": lambda r: "goes off tomorrow at 6:00" in r.text.replace("\u202f", " "),
    "Add an event tomorrow at 3 pm called Dentist": in_app("Calendar", "dentist"),
    "Create a new folder called Work on the desktop": TASKS["folder"][1],
    "Set a timer for three seconds": lambda r: time.sleep(4) or any(w.owner == "osascript" for w in windows.on_screen()),
    "What is 25 times 48": lambda r: r.text == "25 × 48 = 1,200",
}


def is_open(app):
    return any(a.localizedName() == app for a in driver._regular())


def closing():
    """Close apps in other words than "close X", and empty a Bin that has something in it."""
    for request, app in (("Close sticky notes for me", "Stickies"), ("Close the TextEdit app now, please", "TextEdit")):
        driver.open_app(app)
        front_page()

        @check(request)
        def _(request=request, app=app):
            was, t = is_open(app), time.monotonic()
            r = agent.run(request)
            took = time.monotonic() - t
            time.sleep(1)
            now = is_open(app)
            return was and r.ok and not now, f"{r.text} {took:.1f} s, open: {now}, {driver.front()[0]} in front"

    @check("close one app and open another")
    def _():
        r = agent.run("Close Safari and open Notes")
        return r.ok and not is_open("Safari") and driver.front()[0] == "Notes", r.text

    @check("the model does not see the Dock")
    def _():
        frame = driver.frame()
        image = Image.open(io.BytesIO(frame.image))
        picture("no-dock", image)
        x, y = frame.to_grid(*driver._where_dock().center)
        spot = image.getpixel((image.width * x // 1000, image.height * y // 1000))
        return max(abs(a - b) for a, b in zip(spot, windows.GREY, strict=True)) < 6, f"{spot}, open apps: {frame.running}"

    for n in range(2):
        old = Path(f"~/tillu-old-{n}.txt").expanduser()
        old.write_text("old")
        NSFileManager.defaultManager().trashItemAtURL_resultingItemURL_error_(NSURL.fileURLWithPath_(str(old)), None, None)
    time.sleep(2)
    for request, wanted in (("Empty the bin", "The Bin is empty."), ("Empty the trash for me", "The Bin is empty already.")):
        front_page()

        @check(request)
        def _(request=request, wanted=wanted):
            t = time.monotonic()
            r = agent.run(request)
            left = [p.name for p in Path("~/.Trash").expanduser().glob("tillu-*")]
            return r.text == wanted and not left, f"{r.text} {time.monotonic() - t:.1f} s, left in it: {left}"

    @check("open the bin")
    def _():
        r = agent.run("What's in the bin?")
        time.sleep(1)
        return r.ok and driver.front() in (("Finder", "Trash"), ("Finder", "Bin")), f"{r.text} {driver.front()}"


def made():
    for app in ("Notes", "Reminders", "Calendar"):  # the first time, these say hello and ask things
        driver.open_app(app)
        for n in range(4):
            time.sleep(2)
            here = driver.controls()
            next_ = next((e for e in here if e.role == "button" and e.label.lower() in WELCOME), None)
            if next_ is None and n:
                break
            if next_:
                driver.click(*next_.rect.center)
        picture(f"first-{app}", Image.open(io.BytesIO(driver.frame().image)))
    for n, (request, passed) in enumerate(MADE.items()):
        front_page()

        @check(request)
        def _(request=request, passed=passed, n=n):
            t = time.monotonic()
            r = agent.run(request)
            took = time.monotonic() - t
            time.sleep(1.5)
            ok = r.ok and bool(passed(r))
            picture(f"made-{n}", Image.open(io.BytesIO(driver.frame().image)))
            return ok, f"{r.text} {took:.1f} s, {driver.front()[0]} in front, {r.steps}"


def do(name):
    request, passed = TASKS[name]
    front_page()
    llm = Ollama(cfg.ollama_url, cfg.model, cfg.context, timeout=900)
    task = Agent(driver, llm, UI(), cfg, out / "logs")
    task.cfg.max_steps = 9
    print(f"\n## {request}", flush=True)
    t = time.monotonic()
    r = task.run(request)
    took = time.monotonic() - t
    time.sleep(1)
    try:
        ok = bool(passed(r))
    except Exception as e:
        ok = False
        print("    could not check:", e, flush=True)
    result(name, ok, f"{took:.0f} s, {len(r.steps)} steps, {driver.front()[0]} in front, {r.text!r} {r.steps}")
    picture(name, Image.open(io.BytesIO(driver.frame().image)))
    for line in max((out / "logs").glob("*.jsonl"), key=lambda p: p.stat().st_mtime).read_text().splitlines():
        said = {k: v for k, v in json.loads(line).items() if k not in ("t", "stats", "model")}
        print("     ", json.dumps(said, ensure_ascii=False)[:420], flush=True)


for each in names or [None]:
    if each == "made":
        made()
    elif each == "closing":
        closing()
    elif each:
        do(each)
    else:
        basics()
driver.close()
print("failed:", ", ".join(failed) or "nothing", flush=True)
sys.exit(bool(failed))
