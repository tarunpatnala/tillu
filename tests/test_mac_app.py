"""Runs the menu bar app's own code against stand-ins for Apple's frameworks, on any system.

It proves the wiring (talk key to prompt bar to agent to confirm card and back). It cannot prove what macOS does.
"""

import importlib
import os
import sys
import time
import types
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest
from conftest import FakeDriver, FakeModel
from PIL import Image
from test_sound import Speaker

from tillu.driver import NoControl, Rect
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
    monkeypatch.setattr(app.permissions, "missing", lambda works, prompt=False: [])
    monkeypatch.setattr(app.capture, "display_under_pointer", lambda: (1, Rect(0, 0, 1440, 900)))
    monkeypatch.setattr(app.EventTap, "start", lambda self: True)
    monkeypatch.setattr(app, "LOG_DIR", tmp_path)
    monkeypatch.setattr(app, "ROUTINES", tmp_path / "routines.toml")
    monkeypatch.setattr(app.login, "FILE", tmp_path / "LaunchAgents" / "login.plist")
    monkeypatch.setattr(app.TilluApp, "warm", lambda self: None)
    monkeypatch.setattr(app, "Detector", MagicMock())
    monkeypatch.setattr(app, "Mic", MagicMock())
    monkeypatch.setattr(app, "locked", lambda: False)
    speaker, quieter = Speaker(60), app.Quieter
    monkeypatch.setattr(app, "Quieter", lambda: quieter(speaker.get, speaker.put))
    driver = FakeDriver()
    driver.new_task, driver.display = lambda: None, (1, Rect(0, 0, 1440, 900))
    driver.task_over, driver.close, driver.works = MagicMock(), MagicMock(), lambda: True
    monkeypatch.setattr(app, "MacDriver", lambda cfg: driver)

    def start(*replies, **settings):
        from tillu.config import Config

        a = app.TilluApp.alloc().initWithConfig_(Config(**settings))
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

    return types.SimpleNamespace(start=start, pump=pump, driver=driver, speaker=speaker)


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
    a.named = lambda request, sure=True, real=a.named: (heard.append(request), real(request, sure))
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


def test_it_says_so_when_a_command_in_your_language_was_not_understood(mac):
    a = mac.start()
    a.cfg.language = "te"
    say(mac, a, "Tillu.")
    assert not a.busy and a.overlay.view.caption.startswith("I didn't catch that. Try a short command")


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


def test_the_sound_is_back_before_the_task_and_stays_as_the_task_leaves_it(mac):
    a = mac.start()
    mac.speaker.slow, found = 0.15, []

    def run(text):  # such as "turn the volume up"
        found.append((text, mac.speaker.level))
        mac.speaker.level = 90
        a.ui.finished("Done.", True)

    a.agent.run = run
    a.transcriber = MagicMock(request=lambda audio: "by name", text=lambda audio: "by key")
    a.woken()
    mac.pump(lambda: mac.speaker.level == 15)
    a.request_heard(np.zeros(16000, "float32"))
    mac.pump(lambda: found and not a.busy)
    mac.speaker.level = 60
    a.hotkey("press")
    mac.pump(lambda: mac.speaker.level == 15)
    a.hotkey("release")
    mac.pump(lambda: len(found) == 2 and not a.busy)
    a.hotkey("press")
    a.submit("while it goes down")
    mac.pump(lambda: len(found) == 3 and not a.busy)
    assert found == [("by name", 60), ("by key", 60), ("while it goes down", 90)]
    time.sleep(0.5)
    assert mac.speaker.level == 90


def test_the_sound_is_back_before_an_answer_reaches_a_waiting_task(mac):
    a = mac.start()
    mac.speaker.slow, found = 0.15, []
    a.transcriber = MagicMock(request=lambda audio: "by name", text=lambda audio: "by key")
    a.heard = lambda text, _sure: found.append((text, mac.speaker.level))
    a.woken()
    mac.pump(lambda: mac.speaker.level == 15)
    a.request_heard(np.zeros(16000, "float32"))
    mac.pump(lambda: found)
    a.hotkey("press")
    mac.pump(lambda: mac.speaker.level == 15)
    a.hotkey("release")
    mac.pump(lambda: len(found) == 2)
    assert found == [("by name", 60), ("by key", 60)]


@pytest.mark.parametrize("ends", [
    lambda a: a.stop("Stopped."), lambda a: a.applicationWillTerminate_(None), lambda a: a.set_listening(False),
    lambda a: a.no_microphone("unplugged"), lambda a: a.escape(), lambda a: (a.hotkey("press"), a.hotkey("tap")),
])
def test_the_sound_comes_back_however_the_listening_ends(mac, ends):
    a = mac.start()
    a.woken()
    mac.pump(lambda: mac.speaker.level == 15)
    ends(a)
    mac.pump(lambda: mac.speaker.level == 60)


def test_the_sound_stays_when_there_is_no_need(mac, monkeypatch):
    a = mac.start(quieter=False)
    a.woken()
    a.hotkey("press")
    a.hotkey("tap")
    a = mac.start()
    monkeypatch.setattr(sys.modules["tillu.mac.app"], "locked", lambda: True)
    a.woken()
    a.sound.settle()
    assert mac.speaker.set == []


def test_the_model_is_loaded_while_you_speak(mac):
    a = mac.start()
    a.woken()
    a.hotkey("press")
    assert a.agent.llm.woken == 2
    a.busy = True
    a.woken()
    assert a.agent.llm.woken == 2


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


def test_the_menu_lists_the_routines_and_runs_them(mac, monkeypatch):
    a, app, opened = mac.start(), sys.modules["tillu.mac.app"], MagicMock()
    monkeypatch.setattr(app.subprocess, "Popen", opened)
    made = app.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_
    menu = MagicMock()

    def titles():
        made.reset_mock()
        a.menuNeedsUpdate_(menu)
        return [c.args[:2] for c in made.call_args_list]

    assert titles()[0][1] is None and "None yet" in titles()[0][0]  # nothing to click
    a.agent.routines.put("deep work", ["open Notes", "open Obsidian"])
    assert titles() == [("Deep work", "menuRoutine:"), ("Edit…", "menuEditRoutines:")]
    a.menuRoutine_(MagicMock(title=lambda: "Deep work"))
    mac.pump(lambda: not a.busy and a.overlay.view.caption == "Deep work is done.")
    assert [c[1].lower() for c in mac.driver.calls if c[0] == "open_app"] == ["notes", "obsidian"]
    a.menuEditRoutines_(None)
    assert opened.call_args.args[0] == ["/usr/bin/open", "-t", str(a.agent.routines.path)]


def test_said_by_name_a_routine_runs_and_the_app_stays_busy_until_its_end(mac):
    a = mac.start()
    a.agent.routines.put("morning", ["open Notes", "open Obsidian"])
    a.named("Morning.")
    assert a.busy
    mac.pump(lambda: not a.busy)
    assert a.overlay.view.caption == "Morning is done." and mac.driver.task_over.call_count == 1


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


class Talk:
    """`say`, the microphone and the speech models, in a conversation. Remembers what was said aloud, in order."""

    def __init__(self, mac, a, *answers):
        self.said, self.answers, self.mic_open = [], list(answers), []
        a.say = lambda text: self.said.append(text) or True
        a.hear_answer = lambda reply: (self.mic_open.append(a.listener.paused), self._next())[1]
        a.listener = MagicMock(paused=False)
        a.cfg.listen = True
        a.panels.typed = lambda: ""
        a.transcriber = MagicMock(text=lambda audio: audio, unsure=False)

    def _next(self):
        return self.answers.pop(0) if self.answers else None


def test_a_question_is_said_and_the_answer_needs_no_name(mac):
    a = mac.start(DONE)
    talk = Talk(mac, a, "ten minutes")
    a.submit("set a timer")
    mac.pump(lambda: not a.busy)
    assert talk.said == ["For how long?"] and mac.driver.calls == [("system", "timer 600")]
    assert talk.mic_open == [True] and a.listener.paused is False  # it does not listen for its name in its own words


def test_only_questions_are_said_and_no_thoughts_or_results(mac):
    a = mac.start(click("Next"), DONE)
    talk = Talk(mac, a)
    a.submit("press the next button here")
    mac.pump(lambda: a.overlay.view.caption == "Finished.")
    time.sleep(0.05)
    assert talk.said == []


def test_an_answer_it_did_not_catch_is_asked_for_once_more(mac):
    a = mac.start(DONE)
    talk = Talk(mac, a, "", "Tillu, ten minutes")
    a.submit("set a timer")
    mac.pump(lambda: not a.busy)
    assert talk.said == ["For how long?", "Sorry, I did not catch that."] and mac.driver.calls == [("system", "timer 600")]


def test_a_question_nobody_answers_stays_open_without_nagging(mac):
    a = mac.start(DONE)
    talk = Talk(mac, a)
    a.submit("set a timer")
    mac.pump(lambda: "or type it" in a.overlay.view.caption)
    assert talk.said == ["For how long?"] and a.panels.bar is not None and a.busy and a.listener.paused is False
    a.panels.close_bar("five minutes")
    mac.pump(lambda: not a.busy)
    assert mac.driver.calls == [("system", "timer 300")]


def test_what_you_are_typing_wins_over_what_it_hears(mac):
    a = mac.start(DONE)
    Talk(mac, a, "the television")
    a.panels.typed = lambda: "ten min"
    a.submit("set a timer")
    mac.pump(lambda: a.panels.bar is not None)
    time.sleep(0.05)
    mac.pump(lambda: True)
    assert a.panels.bar is not None and mac.driver.calls == []
    a.panels.close_bar("ten minutes")
    mac.pump(lambda: not a.busy)
    assert mac.driver.calls == [("system", "timer 600")]


def test_stop_is_an_answer_as_well(mac):
    a = mac.start(DONE)
    Talk(mac, a, "Stop.")
    a.submit("set a timer")
    mac.pump(lambda: not a.busy)
    assert mac.driver.calls == [] and a.panels.bar is None


def test_a_card_is_said_but_only_the_mouse_answers_it(mac):
    a = mac.start(click("Send"), DONE)
    talk = Talk(mac, a, "yes do it")
    a.submit("send this off now")
    mac.pump(lambda: a.panels.card is not None and talk.said)
    assert talk.said == ["Shall I click Send? Please choose on the screen."] and not talk.mic_open and not mac.driver.calls
    a.panels.cardYes_(None)
    mac.pump(lambda: not a.busy)
    assert len(mac.driver.calls) == 1


@pytest.mark.parametrize("settings, said, heard", [({"ask_aloud": False}, 0, 0), ({"listen": False}, 1, 0)])
def test_the_settings_for_talking(mac, settings, said, heard):
    a = mac.start(DONE)
    talk = Talk(mac, a, "ten minutes")
    for name, value in settings.items():
        setattr(a.cfg, name, value)
    a.submit("set a timer")
    mac.pump(lambda: a.panels.bar is not None)
    time.sleep(0.1)
    assert (len(talk.said), len(talk.mic_open)) == (said, heard)
    a.stop("Stopped.")
    mac.pump(lambda: not a.busy)


def test_how_things_sound(mac):
    app = sys.modules["tillu.mac.app"]
    assert app.spoken("I'm stuck. “Press cmd+n” changes nothing.\nWhat now?") == (
        "I'm stuck. Press command n changes nothing.. What now?".replace("..", "."))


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


LEFT, RIGHT = (1, Rect(0, 0, 1440, 900)), (2, Rect(1440, -100, 1920, 1080))


@pytest.fixture
def two_displays(mac_driver, monkeypatch):
    """The real driver on two displays. The pointer is on the left one, and `window` is where the front window is."""
    module, driver = mac_driver
    this = types.SimpleNamespace(driver=driver, window=Rect(100, 100, 800, 600), shot=[], moved=[], module=module,
                                 displays=[LEFT, RIGHT], opens_at=None, asked=[])
    app = MagicMock(localizedName=lambda: "Notes", processIdentifier=lambda: 7)
    app.bundleURL().lastPathComponent.return_value = "Notes.app"

    def grab(number, bounds, max_edge=None):
        this.shot.append(number)
        assert dict(this.displays)[number] == bounds
        return Image.new("RGB", (64, 40), (number * 60,) * 3)

    def opened(*_args, **_options):
        this.window = this.opens_at

    monkeypatch.setattr(module.capture, "displays", lambda: this.displays)
    monkeypatch.setattr(module.capture, "encode", lambda img: b"")
    monkeypatch.setattr(module.ax, "window", lambda pid: this.asked.append(pid) or this.window)
    monkeypatch.setattr(module.ax, "trusted", lambda: True)
    monkeypatch.setattr(module.ax, "controls", lambda pid, bounds, *_a, **_k: ("Title", [bounds]))
    monkeypatch.setattr(module.MacDriver, "_around", lambda self, app: None)  # see test_windows
    monkeypatch.setattr(module.MacDriver, "_browser", staticmethod(lambda url: None))
    monkeypatch.setattr(module.MacDriver, "_regular", staticmethod(list))
    monkeypatch.setattr(module.MacDriver, "_where_dock", lambda self: None)
    monkeypatch.setattr(module, "front_app", lambda: this.asked.append("front") or app)
    monkeypatch.setattr(module.apps, "find", lambda name, _have: ("Notes", Path("/Applications/Notes.app")))
    monkeypatch.setattr(module.subprocess, "run", opened)
    monkeypatch.setattr(module.time, "sleep", lambda _s: None)
    driver.screen.grab, driver.moved = grab, this.moved.append
    driver.new_task()
    return this


@pytest.mark.parametrize("window,display", [
    (Rect(100, 100, 800, 600), LEFT), (Rect(1500, 0, 800, 600), RIGHT),
    (Rect(1240, 100, 1000, 600), RIGHT), (Rect(640, 100, 1000, 600), LEFT),  # across both, with most of it on one
    (Rect(1340, 100, 200, 200), LEFT), (Rect(9000, 0, 800, 600), LEFT), (None, LEFT),  # even, out of sight, no window
])
def test_it_works_on_the_display_with_the_front_window(two_displays, window, display):
    two_displays.window = window
    number, bounds = display
    for _ in range(2):
        frame = two_displays.driver.frame()
        assert frame.bounds == bounds and frame.elements == [bounds] and two_displays.driver.controls() == [bounds]
    assert set(two_displays.shot) == {number}
    assert two_displays.moved == ([] if display == LEFT else [bounds])


def test_it_goes_back_when_the_front_window_does(two_displays):
    for window in (Rect(1500, 0, 800, 600), Rect(100, 100, 800, 600)):
        two_displays.window = window
        two_displays.driver.peek()
    assert two_displays.shot == [2, 1] and two_displays.moved == [RIGHT[1], LEFT[1]]


@pytest.mark.parametrize("act", [lambda d: d.open_app("notes"), lambda d: d.open_url("https://example.com")])
def test_it_follows_what_it_opens_at_once(two_displays, act):
    two_displays.opens_at = Rect(1500, 0, 800, 600)
    act(two_displays.driver)
    assert two_displays.moved == [RIGHT[1]] and two_displays.driver.display == RIGHT


def test_with_one_display_nothing_is_looked_up(two_displays):
    two_displays.displays, two_displays.window = [LEFT], Rect(1500, 0, 800, 600)
    two_displays.driver.peek()
    two_displays.driver.frame()
    assert set(two_displays.asked) == {"front"} and two_displays.moved == []


def test_the_displays_macos_reports(mac, monkeypatch):
    capture = sys.modules["tillu.mac.capture"]
    sizes = {n: types.SimpleNamespace(origin=types.SimpleNamespace(x=b.x, y=b.y),
                                      size=types.SimpleNamespace(width=b.w, height=b.h)) for n, b in (LEFT, RIGHT)}
    monkeypatch.setattr(capture.Quartz, "CGDisplayBounds", sizes.get)
    monkeypatch.setattr(capture.Quartz, "CGGetActiveDisplayList", lambda *_a: (0, (1, 2), 2))
    assert capture.displays() == [LEFT, RIGHT]


def test_captions_arrows_and_the_card_follow_to_another_display(mac):
    a, cards, bounds = mac.start(click("Send"), DONE), [], RIGHT[1]
    a.panels.open_card = lambda where, *rest, real=a.panels.open_card: cards.append(where) or real(where, *rest)
    a.overlay.mark([(10, 10, "Old")])

    def frame(real=mac.driver.frame):
        mac.driver.moved(bounds)
        return real()

    mac.driver.frame = frame
    a.submit("send this off now")
    mac.pump(lambda: a.panels.card is not None)
    x, y = mac.driver.frame().to_screen(500, 500)
    assert cards == [bounds] and a.overlay.origin == (bounds.x, bounds.y)
    assert a.overlay.view.goal == (x - bounds.x, y - bounds.y) and a.overlay.view.marks == []
    assert a.current_bounds() == bounds
    a.panels.cardYes_(None)
    mac.pump(lambda: not a.busy)
    assert a.current_bounds() == Rect(0, 0, 1440, 900)  # the next one starts at the pointer again


def test_it_says_when_macos_throws_its_clicks_away(mac, monkeypatch):
    app = sys.modules["tillu.mac.app"]
    a, opened, off = mac.start(click("Next"), DONE), [], [["Accessibility"]]
    monkeypatch.setattr(app.permissions, "missing", lambda works, prompt=False: off[0])
    monkeypatch.setattr(app.subprocess, "Popen", opened.append)
    monkeypatch.setattr(app, "in_own_app", lambda: True)
    monkeypatch.setattr(app, "reopen", lambda path, pid: opened.append("again"))

    def refuse(*_):
        raise NoControl("macOS throws away my clicks.")

    mac.driver.click = refuse
    a.submit("press the next button here")
    mac.pump(lambda: a.panels.card is not None)
    assert not a.busy and len(a.agent.llm.prompts) == 1  # no more looks that lead nowhere
    a.panels.cardYes_(None)
    assert opened[0][0] == "/usr/bin/open" and "again" not in opened
    off[0] = []
    mac.pump(lambda: "again" in opened)


def test_it_does_not_open_again_for_something_a_permission_cannot_fix(mac, monkeypatch):
    app = sys.modules["tillu.mac.app"]
    again = []
    monkeypatch.setattr(app.EventTap, "start", lambda self: False)  # no talk key, though clicks arrive
    monkeypatch.setattr(app, "in_own_app", lambda: True)
    monkeypatch.setattr(app, "reopen", lambda path, pid: again.append(pid))
    a = mac.start()
    assert a.panels.card is not None
    mac.pump(lambda: not a.waiting_for_permission)
    time.sleep(0.1)
    mac.pump(lambda: True)
    assert not again
