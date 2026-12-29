"""On a real Mac: requests that Tillu was not built around, in apps that come with macOS.

    uv run python evals/mac_new.py OUT_FOLDER [TASK ...]

Each starts with a large window of another app in front, as in daily use. Without a task it checks clicks, windows and
staying in the app, and needs no model. The task "made" makes new notes and the like, "closing" closes apps and empties the
Bin, "tabs" closes tabs in the browsers that are here, and "routines" saves some and runs them, and "followups" makes
requests that go on from each other, all without it. The others are done by the screen model.
"""

from __future__ import annotations

import base64
import faulthandler
import io
import json
import platform
import re
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import AppKit
import ApplicationServices as AS
import Quartz
from Foundation import NSURL, NSFileManager
from PIL import Image

from tillu import config, followups, routines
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
    answer = "Use your best judgement."
    def ask(self, question): return self.answer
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
agent = Agent(driver, NoModel(), UI(), cfg, config.LOG_DIR, routines_file=out / "routines.toml")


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
        agent.ui.answer = None  # nobody answers "Which app do you mean?"
        r = agent.run("Open Figma")
        agent.ui.answer = UI.answer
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


class PressesOn(NoModel):
    """Wants to press cmd+w for as long as it is asked, as the 4B model did."""

    asked = 0

    def chat(self, _system, _user, _image, schema, *_args, **_more):
        self.asked += 1
        if "app" in schema.get("properties", {}):
            return {"app": driver.front()[0]}
        return {"thought": "The tab has to be closed.", "action": "press", "keys": "cmd+w"}


def tabs_closed():
    """Only the tab that was asked for is closed, in each browser that is here."""
    pages = []
    for n, title in enumerate(("Inbox - Gmail", "lofi beats - YouTube", "GitHub", "Obsidian Forum", "Doomsday - YouTube")):
        pages.append(Path(f"/tmp/tab{n}.html"))
        pages[-1].write_text(f"<title>{title}</title><h1>{title}</h1>")
    for browser in ("Safari", "Google Chrome", "Microsoft Edge"):  # Firefox does not list its tabs
        if browser in driver.apps():
            try:
                tabs_of(browser, pages)
            except subprocess.TimeoutExpired:
                print(f"      {browser} does not start here", flush=True)


def tabs_of(browser, pages):
    def fill():
        for page in pages:
            subprocess.run(["open", "-a", browser, str(page)], timeout=100)
            time.sleep(1.5)

    def there():
        return [t.title.split(" - ")[0] for t in read(browser) if " tab" not in t.title.lower()]

    def left(request, wanted, answer=None, start=lambda: None, llm=None):
        """`wanted` are the tabs that have to be gone after it. With `llm`, macOS does not tell the tabs."""
        @check(f"{browser}: {request}{', by a model that presses on' if llm else ''}")
        def _():
            start()
            was, task = there(), Agent(driver, llm or NoModel(), UI(), cfg)
            task.ui.answer = answer
            driver.tabs = (lambda _browser="": []) if llm else read
            t = time.monotonic()
            try:
                r = task.run(request)
            finally:
                driver.tabs = read
            took = time.monotonic() - t
            time.sleep(1)
            now = there()
            gone = sorted((Counter(was) - Counter(now)).elements())
            asked = f", model asked {llm.asked} times" if llm else ""
            return gone == sorted(wanted), f"{r.text!r} {took:.1f} s{asked}. Before: {was}, now: {now}"

    read = driver.tabs
    first = ["--args", "--no-first-run", "--no-default-browser-check"]
    subprocess.Popen(["open", "-a", browser, *(first if browser in ("Google Chrome", "Microsoft Edge") else [])])
    time.sleep(4 if browser == "Safari" else 20)
    fill()
    driver.open_app(browser)
    left("Close the GitHub tab", ["GitHub"])
    left("Close the YouTube tab", ["lofi beats"], answer="the lofi one")
    left(f"Close the Gmail tab in {browser.split()[-1]}", ["Inbox"], start=lambda: driver.open_app("Notes"))
    left("Close the Netflix tab", [], answer="none of them")
    driver.open_app(browser)
    fill()
    driver.open_app(browser)
    left("Close the Gmail tab", [], llm=PressesOn())  # another one is in front
    picture(f"tabs-{browser.split()[-1]}", Image.open(io.BytesIO(driver.frame().image)))
    left("Close the Doomsday tab", ["Doomsday"], llm=PressesOn())  # that one is in front
    others = there()
    others.remove(driver.front()[1].split(" - ")[0])
    left("Close the other tabs", others, answer="yes")
    driver.quit_app(browser)


def spoken(phrases):
    """What is heard when these are said with the name first, by three voices: (voice, phrase, text)."""
    import numpy as np

    from tillu.voice import RATE, Speech

    speech = Speech(cfg.whisper_model, cfg.language, cfg.accurate, agent.makes_sense, [], driver.apps)
    speech.load()
    quiet = np.zeros(RATE, "float32")
    for voice in ("Samantha", "Daniel", "Rishi"):
        for said in phrases:
            subprocess.run(["say", "-v", voice, "-o", "/tmp/say.wav", "--data-format=LEI16@16000", f"Tillu, {said}"],
                           check=True, timeout=60)
            raw = Path("/tmp/say.wav").read_bytes()
            sound = np.frombuffer(raw[raw.index(b"data") + 8:], "<i2").astype("float32") / 32768
            yield voice, said, speech.request(np.concatenate([quiet, sound, quiet])) or ""


def going_on():
    """One request after the other, each of which goes on from the last. Then the same by voice."""
    def say(request, passed):
        @check(request)
        def _():
            t = time.monotonic()
            r = agent.run(request)
            took = time.monotonic() - t
            time.sleep(1)
            return r.ok and bool(passed(r)), f"{r.text} {took:.1f} s, {driver.front()[0]} in front"

    past_the_welcome("Notes", "Reminders")
    for app in ("Stickies", "Notes", "TextEdit"):
        agent.run(f"close {app}")
    front_page()
    say("Open Notes", lambda r: driver.front()[0] == "Notes")
    say("No, I meant sticky notes", lambda r: driver.front()[0] == "Stickies")
    say("And TextEdit", lambda r: driver.front()[0] == "TextEdit")
    say("Now close it", lambda r: not is_open("TextEdit"))
    say("Open it again", lambda r: driver.front()[0] == "TextEdit")
    say("Set a timer for 5 minutes", lambda r: "5 minutes" in r.text)
    say("Make it 10", lambda r: "10 minutes" in r.text)
    say("Cancel it", lambda r: "cancelled" in r.text)
    say("Remind me to water the plants", in_app("Reminders", "water the plants"))
    say("Tomorrow at 6 pm", lambda r: "off tomorrow at 6:00" in r.text.replace("\u202f", " ") and "still there" in r.text)
    picture("reminders", Image.open(io.BytesIO(driver.frame().image)))
    say("What did you just do?", lambda r: "tomorrow at 6 pm" in r.text.lower())
    three = ("Notes", "Stickies", "TextEdit")
    say("Close Notes, sticky notes and TextEdit", lambda r: not any(map(is_open, three)))
    say("Open Notes, sticky notes and TextEdit", lambda r: all(map(is_open, three)))

    have = driver.apps()
    right, wrong = 0, []
    phrases = {"no, I meant Notes": ("open Mail", "open notes"), "and Notes": ("open Mail", "open notes"),
               "now close it": ("open Mail", "close mail"), "do it again": ("open Mail", "open mail"),
               "what did you just do": ("open Mail", "tell"), "no, that's wrong": ("open Mail", "ask"),
               "make it ten": ("set a timer for 5 minutes", "set a timer for (10|ten) minutes"),
               "cancel it": ("set a timer for 5 minutes", "cancel the timer"),
               "a bit more": ("turn the volume down", "turn the volume down"),
               "no, at seven": ("remind me to call mom tomorrow at 6", "remind me to call mom tomorrow at (7|seven)"),
               "no, jazz": ("search YouTube for lofi beats", "search youtube for jazz")}
    for voice, said, text in spoken(phrases):
        first, wanted = phrases[said]
        found = followups.complete(text, followups.Past(first, app="Mail", before="Safari"), have, "Mail")
        got = (found.request or found.how).lower() if found else text
        fits = re.fullmatch(wanted, got) is not None
        right += fits
        wrong += [] if fits else [f"{voice}: {said!r} was heard as {text!r}, so {got!r}"]
    result("follow-ups by voice", right >= 0.85 * 3 * len(phrases), f"{right} of {3 * len(phrases)} right. {wrong}")


def heard():
    """Are the names of routines, and what they do, understood when they are spoken?"""
    agent.routines.put("morning", ["open Notes"])
    agent.routines.put("deep work", ["open TextEdit"])
    right, wrong = 0, []
    phrases = {"when I say evening, open Safari, Notes and Stickies": ("define", "evening", 3),
               "when I say movie time, open YouTube and turn on dark mode": ("define", "movie time", 2),
               "create a routine called focus that opens Obsidian and Calendar": ("define", "focus", 2),
               "save this as my evening routine": ("save", "evening", 0),
               "save the last three things as work": ("save", "work", 0),
               "morning": ("run", "morning", 0), "run my morning routine": ("run", "morning", 0),
               "deep work": ("run", "deep work", 0), "what routines do I have": ("list", "", 0),
               "add Stickies to my morning routine": ("add", "morning", 0),
               "delete the deep work routine": ("delete", "deep work", 0)}
    for voice, said, text in spoken(phrases):
        c = routines.understand(text, agent.routines.names())
        steps = routines.split(c.text, agent._knows) if c and c.what == "define" else []
        got = c and (c.what, c.name, len(steps))
        right += got == phrases[said]
        wrong += [] if got == phrases[said] else [f"{voice}: {said!r} was heard as {text!r}"]
    result("routines by voice", right >= 0.85 * 3 * len(phrases), f"{right} of {3 * len(phrases)} right. {wrong}")


def replay():
    """Save routines by saying them, and run them with another app in front."""
    from tillu.mac.app import TilluApp

    for app in ("Stickies", "Notes", "TextEdit"):
        agent.run(f"close {app}")
    front_page()

    @check("say what a routine does")
    def _():
        r = agent.run("When I say morning, open Stickies, Notes and TextEdit and set the volume to 20")
        return r.ok and len(agent.routines.all()["morning"]) == 4, f"{r.text} {agent.routines.path.read_text()!r}"

    @check("run it by its name")
    def _():
        t = time.monotonic()
        r = agent.run("Morning")
        took = time.monotonic() - t
        there = [is_open(a) for a in ("Stickies", "Notes", "TextEdit")]
        loud = subprocess.run(["osascript", "-e", "output volume of (get volume settings)"], capture_output=True, text=True)
        loud = loud.stdout.strip()  # "missing value" on a Mac without speakers
        ok = r.ok and all(there) and loud in {"20", "missing value"}
        return ok, f"{r.text} {took:.1f} s, open: {there}, volume {loud}"

    picture("morning", Image.open(io.BytesIO(driver.frame().image)))
    front_page()

    @check("save what was just done")
    def _():
        agent.run("Create a new sticky note saying water the plants")
        agent.run("Close TextEdit")
        r = agent.run("Save the last two things as my evening routine")
        driver.open_app("TextEdit")
        front_page()
        t = time.monotonic()
        again = agent.run("run my evening routine")
        time.sleep(1)
        ok = r.ok and again.ok and not is_open("TextEdit")
        return ok, f"{r.text} Then: {again.text} {time.monotonic() - t - 1:.1f} s, TextEdit open: {is_open('TextEdit')}"

    @check("an app that is not there")
    def _():
        agent.run("When I say broken, open Figma and Notes")
        agent.ui.answer = None
        front_page()
        r = agent.run("broken")
        agent.ui.answer = UI.answer
        return not r.ok and "1 of 2" in r.text and driver.front()[0] == "Notes", f"{r.text!r} {driver.front()[0]} in front"

    @check("the menu lists them")
    def _():
        app = AppKit.NSApplication.sharedApplication()
        app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
        a = TilluApp.alloc().initWithConfig_(cfg)
        a.agent = agent
        a.build_menu()
        seen = []

        def look():
            time.sleep(2)
            subprocess.run(["screencapture", "-x", "/tmp/menu.png"], timeout=30)
            seen.extend(str(i.title()) for i in a.routines_menu.itemArray())
            a.routines_menu.performSelectorOnMainThread_withObject_waitUntilDone_("cancelTracking", None, False)

        threading.Thread(target=look, daemon=True).start()
        a.routines_menu.popUpMenuPositioningItem_atLocation_inView_(None, (500, 500), None)  # waits until it closes
        picture("menu", Image.open("/tmp/menu.png"))
        return seen == ["Morning", "Evening", "Broken", "", "Edit…"], seen

    agent.routines.path.unlink()


def past_the_welcome(*names):
    """The first time, these say hello and ask things."""
    for app in names:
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


def made():
    past_the_welcome("Notes", "Reminders", "Calendar")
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
    elif each == "tabs":
        tabs_closed()
    elif each == "followups":
        going_on()
    elif each == "routines":
        replay()
        heard()
    elif each:
        do(each)
    else:
        basics()
driver.close()
print("failed:", ", ".join(failed) or "nothing", flush=True)
sys.exit(bool(failed))
