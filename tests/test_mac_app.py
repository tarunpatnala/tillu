"""Runs the menu bar app's own code against stand-ins for Apple's frameworks, on any system.

It proves the wiring (talk key to prompt bar to agent to confirm card and back). It cannot prove what macOS does.
"""

import importlib
import os
import sys
import time
import types
from unittest.mock import MagicMock

import numpy as np
import pytest
from conftest import FakeDriver, FakeModel

from tillu.driver import Rect
from tillu.llm import Cancelled
from tillu.wake import after_name


class NSObject:
    @classmethod
    def alloc(cls):
        return cls.__new__(cls)

    def init(self):
        return self


class NSView(NSObject):
    def initWithFrame_(self, frame):
        return self

    def bounds(self):
        return types.SimpleNamespace(size=types.SimpleNamespace(width=1440.0, height=900.0))

    def setNeedsDisplay_(self, _): ...
    def setNeedsDisplayInRect_(self, _): ...


class NSPanel(NSObject):
    def initWithContentRect_styleMask_backing_defer_(self, *_):
        return self

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a: None


class Framework(types.ModuleType):
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        value = 1 << (sum(map(ord, name)) % 40) if name.startswith("kCG") else MagicMock(name=name)
        setattr(self, name, value)
        return value


@pytest.fixture
def mac(monkeypatch, tmp_path):
    names = ("AppKit", "Foundation", "Quartz", "ApplicationServices", "ScreenCaptureKit", "PyObjCTools")
    fakes = {n: Framework(n) for n in names}
    fakes["AppKit"].NSObject, fakes["AppKit"].NSView, fakes["AppKit"].NSPanel = NSObject, NSView, NSPanel
    fakes["AppKit"].NSMakeRect = lambda x, y, w, h: types.SimpleNamespace(size=types.SimpleNamespace(width=w, height=h))
    size = types.SimpleNamespace(width=1440.0, height=900.0)
    fakes["AppKit"].NSScreen = MagicMock()
    fakes["AppKit"].NSScreen.screens.return_value = [MagicMock(frame=lambda: types.SimpleNamespace(size=size))]
    text = MagicMock()
    small = types.SimpleNamespace(width=80.0, height=16.0)
    text.size.return_value = small
    text.boundingRectWithSize_options_.return_value = types.SimpleNamespace(size=small)
    fakes["Foundation"].NSAttributedString = MagicMock()
    fakes["Foundation"].NSAttributedString.alloc().initWithString_attributes_.return_value = text
    # One queue for the main thread, emptied by `pump`.
    queue = []
    helper = types.SimpleNamespace(callAfter=lambda f, *a: queue.append((f, a)),
                                   callLater=lambda _s, f, *a: queue.append((f, a)))
    fakes["PyObjCTools"].AppHelper = helper
    objc = types.ModuleType("objc")
    objc.super, objc.python_method = super, lambda f: f
    for name, module in {**fakes, "objc": objc}.items():
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr("ctypes.CDLL", lambda _p: MagicMock())
    for name in [m for m in sys.modules if m.startswith("tillu.mac")]:
        monkeypatch.delitem(sys.modules, name)
    app = importlib.import_module("tillu.mac.app")
    monkeypatch.setattr(app.permissions, "missing", lambda prompt=False: [])
    monkeypatch.setattr(app.capture, "display_under_pointer", lambda: (1, Rect(0, 0, 1440, 900)))
    monkeypatch.setattr(app.EventTap, "start", lambda self: True)
    monkeypatch.setattr(app, "LOG_DIR", tmp_path)
    monkeypatch.setattr(app.login, "FILE", tmp_path / "LaunchAgents" / "login.plist")
    monkeypatch.setattr(app.TilluApp, "warm", lambda self: None)
    monkeypatch.setattr(app, "Detector", MagicMock())
    monkeypatch.setattr(app, "Mic", MagicMock())
    monkeypatch.setattr(app, "locked", lambda: False)
    driver = FakeDriver()
    driver.new_task, driver.display = lambda: None, (1, Rect(0, 0, 1440, 900))
    driver.task_over, driver.close = MagicMock(), MagicMock()
    monkeypatch.setattr(app, "MacDriver", lambda cfg: driver)

    def start(*replies):
        from tillu.config import Config

        a = app.TilluApp.alloc().initWithConfig_(Config())
        a.applicationDidFinishLaunching_(None)
        a.agent.llm, a.agent.settle = FakeModel(*replies), 0.2
        a.recorder = MagicMock(stop=lambda: np.zeros(16000, "float32"))
        return a

    def pump(until, seconds=6):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            while queue:
                f, args = queue.pop(0)
                f(*args)
            if until():
                return
            time.sleep(0.01)
        raise AssertionError("timed out")

    return types.SimpleNamespace(start=start, pump=pump, driver=driver)


def click(target):
    return {"thought": "Looking", "action": "click", "target": target, "x": 500, "y": 500}


DONE = {"thought": "t", "action": "done", "answer": "Finished."}


def test_tap_type_and_run(mac):
    a = mac.start(click("Next"), DONE)
    a.hotkey("press")
    assert a.overlay.view.level is not None  # listening
    a.hotkey("tap")
    assert a.panels.bar is not None
    a.panels.field.stringValue = lambda: "press the next button here"
    a.panels.submitBar_(None)
    mac.pump(lambda: not a.busy)
    assert mac.driver.calls[0][0] == "click" and a.overlay.view.caption == "Finished."
    a.overlay.tick()
    a.overlay.view.drawRect_(None)


def test_speech_reaches_the_agent(mac):
    a = mac.start(DONE)
    a.transcriber = MagicMock(text=lambda audio: "Is this page finished loading?")
    a.hotkey("press")
    a.hotkey("release")
    mac.pump(lambda: a.overlay.view.caption == "Finished.")
    assert "Is this page finished loading?" in a.agent.llm.prompts[0]


@pytest.mark.parametrize("answer,clicks", [("cardYes_", 1), ("cardNo_", 0)])
def test_confirm_card(mac, answer, clicks):
    a = mac.start(click("Send"), DONE)
    a.submit("send this off now")
    mac.pump(lambda: a.panels.card is not None)
    a.hotkey("press")  # speaking cannot approve
    assert not a.recording and not a.watching("click")
    getattr(a.panels, answer)(None)
    mac.pump(lambda: not a.busy)
    assert len(mac.driver.calls) == clicks


def test_stop_while_the_card_is_open(mac):
    a = mac.start(click("Delete"), DONE)
    a.submit("clear out this one")
    mac.pump(lambda: a.panels.card is not None)
    a.stop("Stopped.")
    mac.pump(lambda: not a.busy)
    assert mac.driver.calls == [] and a.panels.card is None


def test_talking_over_a_task_changes_it(mac):
    a = mac.start({"request": "press the other button here"}, DONE)
    looks = []

    def look(*args, real=a.agent.llm.chat):  # hold the first call until the task is interrupted
        looks.append(args)
        if len(looks) == 1:
            a.agent._cancel.wait(5)
            raise Cancelled
        return real(*args)

    a.agent.llm.chat = look
    a.submit("press the next button here")
    mac.pump(lambda: looks)
    a.hotkey("press")
    a.hotkey("tap")
    a.panels.close_bar("the other one")
    mac.pump(lambda: a.overlay.view.caption == "Finished.")
    assert a.agent.llm.prompts[0] == '"press the next button here", then "the other one"'
    assert "Task: press the other button here" in a.agent.llm.prompts[1]


def say(mac, a, whisper_wrote, sure=True):
    """You say something the detector takes for the name, and Whisper writes this."""
    a.transcriber = MagicMock(request=lambda audio: after_name(whisper_wrote))
    if sure:
        a.woken()
    heard = []
    a.named = lambda request, real=a.named: (heard.append(request), real(request))
    a.request_heard(np.zeros(16000, "float32"))
    mac.pump(lambda: heard)
    del a.named


def test_its_name_starts_a_task(mac):
    a = mac.start(click("Next"), DONE)
    say(mac, a, "Tillu, press the next button here")
    mac.pump(lambda: not a.busy)
    assert mac.driver.calls[0][0] == "click" and a.overlay.view.caption == "Finished."


def test_something_that_only_sounded_like_the_name_does_nothing(mac):
    a = mac.start()
    say(mac, a, "We will do the delete it all thing")
    assert not a.busy and a.overlay.view.caption == "" and a.overlay.timer is None


def busy_thinking(mac, a):
    looks = []

    def look(*args, real=a.agent.llm.chat):
        looks.append(args)
        if len(looks) == 1:
            a.agent._cancel.wait(5)
            raise Cancelled
        return real(*args)

    a.agent.llm.chat = look
    a.submit("press the next button here")
    mac.pump(lambda: looks)


def test_a_false_alarm_mid_task_goes_on_with_the_task(mac):
    a = mac.start(DONE)
    busy_thinking(mac, a)
    say(mac, a, "It will do for now")
    mac.pump(lambda: a.overlay.view.caption == "Finished.")
    assert "Task: press the next button here" in a.agent.llm.prompts[0]


def test_its_name_mid_task_changes_the_task(mac):
    a = mac.start({"request": "press the other button here"}, DONE)
    busy_thinking(mac, a)
    say(mac, a, "Tillu, the other one")
    mac.pump(lambda: a.overlay.view.caption == "Finished.")
    assert "Task: press the other button here" in a.agent.llm.prompts[1]


@pytest.mark.parametrize("wrote,answers", [("Tillu, the other one", 2), ("It will do for now", 0)])
def test_a_doubtful_name_interrupts_only_once_whisper_agrees(mac, wrote, answers):
    a = mac.start({"request": "press the other button here"}, DONE)
    busy_thinking(mac, a)
    say(mac, a, wrote, sure=False)
    if answers:
        mac.pump(lambda: a.overlay.view.caption == "Finished.")
    else:
        assert a.busy and a.overlay.view.caption == "Thinking…"
        a.stop("Stopped.")
        mac.pump(lambda: not a.busy)
    assert len(a.agent.llm.prompts) == answers


def test_voice_cannot_approve_but_can_stop(mac):
    a = mac.start(click("Delete"), DONE)
    a.submit("clear out this one")
    mac.pump(lambda: a.panels.card is not None)
    say(mac, a, "Tillu, do it")
    assert a.panels.card is not None and mac.driver.calls == []
    say(mac, a, "Tillu, stop")
    mac.pump(lambda: not a.busy)
    assert a.panels.card is None and mac.driver.calls == []


def test_nothing_starts_on_a_locked_mac(mac, monkeypatch):
    a = mac.start()
    monkeypatch.setattr(sys.modules["tillu.mac.app"], "locked", lambda: True)
    a.listener = MagicMock()
    a.woken()
    assert a.listener.forget.called and a.overlay.level_source is None


def test_takeover_rules(mac):
    a = mac.start()
    assert not a.watching("click")
    a.busy, a.grace_until = True, 0
    assert a.watching("click") and not a.watching("move")
    a.agent.acting = True
    assert a.watching("move")
    assert a.escape() is True


def test_ask_can_be_answered_by_voice(mac):
    a = mac.start({"thought": "t", "action": "ask", "question": "Which one?"}, DONE)
    a.submit("pick a colour for this")
    mac.pump(lambda: a.panels.bar is not None)
    a.heard("the red one")
    mac.pump(lambda: not a.busy)
    assert "the red one" in a.agent.llm.prompts[1]


def test_marks_are_drawn(mac):
    marks = [{"label": "Battery", "x": 100, "y": 200}, {"label": "Wi-Fi", "x": 1, "y": 1}]
    a = mac.start({"answer": "It's here.", "marks": marks})
    a.submit("where is the battery setting?")
    mac.pump(lambda: not a.busy)
    assert len(a.overlay.view.marks) == 2 and mac.driver.calls == []
    a.overlay.tick()
    a.overlay.view.drawRect_(None)


@pytest.fixture
def mac_driver(mac, monkeypatch):
    """The real driver, on made-up frameworks."""
    from tillu.config import Config

    module = sys.modules["tillu.mac.driver"]
    monkeypatch.setattr(module.ax, "KEEP", 0.05)
    monkeypatch.setattr(module.ax, "release", MagicMock())
    return module, module.MacDriver(Config())


def test_apps_go_back_to_normal_a_while_after_the_last_task(mac_driver):
    module, driver = mac_driver
    driver.task_over()
    driver.new_task()  # soon enough, so nothing is taken back
    time.sleep(0.15)
    assert not module.ax.release.called
    driver.task_over()
    time.sleep(0.15)
    assert module.ax.release.call_count == 1
    driver.task_over()
    driver.close()  # at once, and not again later
    time.sleep(0.15)
    assert module.ax.release.call_count == 2


def test_the_end_of_a_task_and_quitting_reach_the_driver(mac):
    a = mac.start(DONE)
    a.submit("press the next button here")
    mac.pump(lambda: not a.busy)
    assert mac.driver.task_over.call_count == 1 and not mac.driver.close.called
    a.applicationWillTerminate_(None)
    assert mac.driver.close.called


@pytest.mark.parametrize("item,key,usual", [("menuSpeak_", "speak", False), ("menuListen_", "listen", True)])
def test_the_switches_in_the_menu_survive_a_restart(mac, monkeypatch, tmp_path, item, key, usual):
    from tillu import config

    a, file, sender = mac.start(), tmp_path / "config.toml", MagicMock()
    monkeypatch.setattr(config, "save", lambda *args, real=config.save: real(*args, file))
    for now in (not usual, usual):
        getattr(a, item)(sender)
        assert getattr(config.load(file), key) is now and sender.setState_.call_args.args == (int(now),)


def test_starting_deletes_old_logs(mac, tmp_path):
    old = tmp_path / "20200101-090000.jsonl"
    old.write_text("{}")
    os.utime(old, (0, 0))
    mac.start()
    mac.pump(lambda: not old.exists())


def test_the_login_switch_shows_whether_its_file_is_there(mac, tmp_path, monkeypatch):
    a, sender, app = mac.start(), MagicMock(), sys.modules["tillu.mac.app"]
    bundle = tmp_path / "Tillu.app"
    monkeypatch.setattr(app.NSBundle, "mainBundle", lambda: MagicMock(
        bundleIdentifier=lambda: "local.tillu.app", bundlePath=lambda: str(bundle)))
    a.menuLogin_(sender)  # the app has been moved away meanwhile
    assert sender.setState_.call_args.args == (0,) and "tillu bundle" in a.overlay.view.caption
    bundle.mkdir()
    a.menuLogin_(sender)
    assert sender.setState_.call_args.args == (1,) and str(bundle) in app.login.FILE.read_text()
    a.menuLogin_(sender)
    assert sender.setState_.call_args.args == (0,) and not app.login.FILE.exists()


def test_a_request_says_that_it_waits_for_ollama(mac, monkeypatch):
    made = MagicMock()
    monkeypatch.setattr(sys.modules["tillu.mac.app"], "Ollama", made)
    a = mac.start()
    say = made.call_args.kwargs["start"].say
    ready = a.overlay.view.caption
    for busy, caption in ((False, ready), (True, "Starting Ollama…")):
        a.busy = busy
        say()
        mac.pump(lambda c=caption: a.overlay.view.caption == c)


@pytest.fixture
def updating(mac, monkeypatch):
    """The app after a click on "Check for updates…", with an update to install."""
    app = sys.modules["tillu.mac.app"]
    monkeypatch.setattr(app, "reopen", MagicMock())
    monkeypatch.setattr(app, "in_own_app", lambda: True)
    monkeypatch.setattr(app.NSApplication, "sharedApplication", MagicMock())
    a = mac.start()
    a.updater = MagicMock(check=MagicMock(return_value=["Hear better", "Click better"]))
    return app, a, app.NSApplication.sharedApplication().terminate_


def test_an_update_waits_for_your_click_and_then_restarts(mac, updating):
    app, a, quit_ = updating
    assert not a.updater.check.called  # never by itself
    a.menuUpdate_(None)
    mac.pump(lambda: a.panels.card is not None)
    a.menuUpdate_(None)
    say(mac, a, "Tillu, do it")  # approved with the mouse, never by voice
    assert not a.updater.apply.called and a.updater.check.call_count == 1
    a.panels.cardYes_(None)
    mac.pump(lambda: quit_.called)
    assert a.updater.apply.called and app.reopen.call_args.args[1] == os.getpid()


def test_an_update_you_decline_changes_nothing(mac, updating):
    _, a, quit_ = updating
    for _ in range(2):  # and you can ask again
        a.menuUpdate_(None)
        mac.pump(lambda: a.panels.card is not None)
        a.panels.cardNo_(None)
        assert a.overlay.view.caption == "Nothing was changed."
    assert not a.updater.apply.called and not quit_.called


@pytest.mark.parametrize("found,caption", [([], "Tillu is up to date."), (OSError("No network."), "No network.")])
def test_nothing_to_update_or_a_reason_why_not(mac, updating, found, caption):
    _, a, quit_ = updating
    a.updater.check.side_effect = [found]
    a.menuUpdate_(None)
    mac.pump(lambda: a.overlay.view.caption == caption)
    assert a.panels.card is None and not a.updating and not quit_.called


def test_an_update_does_not_cut_a_task_short(mac, updating):
    _, a, quit_ = updating
    a.busy = True
    a.offer_update(["Hear better"])
    a.updated(None)
    assert a.panels.card is None and not quit_.called
    a.busy = False
    mac.pump(lambda: quit_.called)


def test_the_app_opens_again_once_it_has_quit(mac, tmp_path):
    import subprocess

    old, mark = subprocess.Popen(["sleep", "30"]), tmp_path / "Tillu 2.app"
    importlib.import_module("tillu.mac.restart").reopen(mark, old.pid, ("touch",))
    time.sleep(0.5)
    assert not mark.exists()
    old.kill()
    old.wait()
    mac.pump(mark.exists)


def test_an_update_from_terminal_restarts_the_app_that_is_open(mac, monkeypatch):
    restart = importlib.import_module("tillu.mac.restart")
    monkeypatch.setattr(restart, "reopen", MagicMock())
    running = MagicMock(processIdentifier=lambda: 7)
    running.bundleURL().path.return_value = "/Users/me/Applications/Tillu.app"
    open_ = [running]
    monkeypatch.setattr(restart.NSRunningApplication, "runningApplicationsWithBundleIdentifier_", lambda _id: open_)
    assert restart.restart_running() and running.terminate.called
    assert [str(x) for x in restart.reopen.call_args.args] == ["/Users/me/Applications/Tillu.app", "7"]
    open_.clear()
    assert not restart.restart_running()


def test_the_card_grows_with_its_text(mac):
    a, sizes = mac.start(), []
    a.panels._glass = lambda rect, level, real=a.panels._glass: sizes.append(rect.size.height) or real(rect, level)
    for lines in (1, 4, 8):
        a.panels.open_card(Rect(0, 0, 1440, 900), "\n".join(["line"] * lines), lambda yes: None)
    assert sizes[0] == sizes[1] == 156 and sizes[2] >= 156 + 4 * 18
