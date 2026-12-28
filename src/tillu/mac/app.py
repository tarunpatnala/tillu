"""The menu bar app: say its name, or hold the talk key, and speak. Or tap the key and type."""

from __future__ import annotations

import logging
import os
import platform
import subprocess
import threading
import time
from pathlib import Path

import objc
import Quartz
from AppKit import (
    NSApplication,
    NSApplicationActivationPolicyAccessory,
    NSBundle,
    NSImage,
    NSMenu,
    NSMenuItem,
    NSObject,
    NSStatusBar,
    NSVariableStatusItemLength,
)
from PyObjCTools import AppHelper

from .. import bundle, config, login, logs, quick, update
from ..agent import Agent, Result
from ..config import LOG_DIR, Config
from ..languages import COMMANDS
from ..llm import ModelError, Ollama
from ..ollama import Starter
from ..voice import Mic, Recorder, Speech
from ..wake import Detector, Listener
from . import capture, permissions
from .driver import MacDriver
from .overlay import Overlay, Panels
from .restart import reopen
from .sound import Quieter
from .tap import EventTap

log = logging.getLogger("tillu")


class MacUI:
    """Called from the agent's thread. Hands everything to the main thread, and waits only for answers."""

    def __init__(self, app: TilluApp):
        self.app = app
        self.waiting = False  # a panel is open, so the keyboard and mouse are yours
        self._answer: threading.Event | None = None

    def status(self, text):
        AppHelper.callAfter(self.app.overlay.caption, text)

    def aim(self, x, y, label):
        AppHelper.callAfter(self.app.overlay.aim, x, y, label)
        threading.Event().wait(0.28)  # let the pointer arrive before the action

    def marks(self, marks, text):
        AppHelper.callAfter(self.app.overlay.mark, marks)

    def finished(self, text, ok):
        AppHelper.callAfter(self.app.finished, text, ok)

    def confirm(self, question):
        return bool(self._wait(lambda done: self.app.panels.open_card(self.app.bounds, question, done)))

    def ask(self, question):
        self.status(question)
        hint = "Type your answer, or hold the talk key"
        return self._wait(lambda done: self.app.panels.open_bar(self.app.bounds, hint, done))

    def _wait(self, opener):
        box, self._answer, self.waiting = [], threading.Event(), True

        def done(value):
            box.append(value)
            self._answer.set()

        AppHelper.callAfter(opener, done)
        self._answer.wait()
        self.app.grace_until = time.monotonic() + 0.8
        self.waiting = False
        time.sleep(0.2)  # give the keyboard focus back to the app behind
        return box[0] if box else None

    def release(self):
        if self._answer is not None:
            self._answer.set()


class TilluApp(NSObject):
    def initWithConfig_(self, cfg: Config):
        self = objc.super(TilluApp, self).init()
        if self is None:
            return None
        self.cfg = cfg
        self.bounds = None
        self.busy = False
        self.recording = False
        self.updating = self.waiting_for_permission = False
        self.updater = update.Updater()
        self.speech = None
        self.listener = None
        self.sound = Quieter()
        self.cut_in = False  # a task was stopped by the name, before Whisper confirmed it
        self.grace_until = 0.0  # ignore the mouse for a moment after an answer
        return self

    def applicationDidFinishLaunching_(self, _note):
        self.overlay = Overlay()
        self.panels = Panels.alloc().init()
        self.build_menu()
        self.mic = Mic(self.cfg.microphone, lambda text: AppHelper.callAfter(self.no_microphone, text))
        self.recorder = Recorder(self.mic)
        self.ui = MacUI(self)
        self.driver = MacDriver(self.cfg)
        self.driver.moved = lambda bounds: AppHelper.callAfter(self.follow, bounds)
        start = Starter(self.cfg.ollama_url, lambda: AppHelper.callAfter(self.starting_ollama))
        llm = Ollama(self.cfg.ollama_url, self.cfg.model, self.cfg.context, start=start)
        self.agent = Agent(self.driver, llm, self.ui, self.cfg, LOG_DIR)
        self.transcriber = Speech(self.cfg.whisper_model, self.cfg.language, self.cfg.accurate, self.agent.makes_sense,
                                  self.cfg.words, self.driver.apps)
        _, self.bounds = capture.display_under_pointer()
        self.overlay.cover(self.bounds)
        missing = permissions.missing(self.driver.works, prompt=True)
        self.tap = EventTap(self.cfg.hotkey, lambda what: AppHelper.callAfter(self.hotkey, what), self.escape, self.takeover,
                            self.watching)
        if not self.tap.start():
            missing = missing or [permissions.control_page()]
        log.warning("macOS %s, not allowed: %s", platform.mac_ver()[0], ", ".join(missing) or "nothing")
        if missing:
            self.offer_settings(f"I can't work yet. Turn on Tillu in System Settings > Privacy & Security, under "
                                f"{' and '.join(missing)}.")
        else:
            say = "Say “Tillu” and what you want, or hold" if self.cfg.listen else "Hold"
            self.overlay.caption(f"Ready. {say} {self.key_name()} to talk. Tap it to type.", linger=6)
        threading.Thread(target=self.warm, daemon=True).start()
        threading.Thread(target=logs.tidy, args=(LOG_DIR, self.cfg.keep_logs), daemon=True).start()
        if self.cfg.listen:
            self.set_listening(True)

    def applicationWillTerminate_(self, _note):
        self.sound.up(wait=True)
        self.driver.close()

    @objc.python_method
    def key_name(self):
        names = {"ctrl": "Control", "cmd": "Command", "alt": "Option"}
        return "+".join(names.get(k, k.title()) for k in self.cfg.hotkey.split("+"))

    @objc.python_method
    def warm(self):
        try:
            self.transcriber.load()
        except Exception as e:
            log.warning("speech model: %s", e)
            AppHelper.callAfter(self.overlay.caption, "The speech model is missing. Run: tillu setup", 12)
        try:
            self.agent.llm.warm()
        except ModelError as e:
            AppHelper.callAfter(self.overlay.caption, str(e), 15)

    @objc.python_method
    def offer_settings(self, why: str):
        """Say what macOS does not allow, and open the page with the switch. Tillu opens again once it is on."""
        if self.panels.card is not None:
            return

        def answered(yes: bool):
            if yes:
                subprocess.Popen(["/usr/bin/open", permissions.settings_url()])
                self.overlay.caption("I'll open again by myself once Tillu is on.", 30)

        self.overlay.hide()
        # Lower than usual, because macOS puts its own question in the upper half.
        self.panels.open_card(self.current_bounds(), f"{why}\n\nOpen System Settings?", answered, down=0.52)
        if not self.waiting_for_permission:
            self.waiting_for_permission = True
            threading.Thread(target=self.wait_for_permission, daemon=True).start()

    @objc.python_method
    def wait_for_permission(self):
        if not permissions.missing(self.driver.works):  # something else is wrong, and opening again would not help
            self.waiting_for_permission = False
            return
        while permissions.missing(self.driver.works):
            time.sleep(2)
        AppHelper.callAfter(self.allowed)

    @objc.python_method
    def allowed(self):
        """What was refused at the start works only in a new run."""
        if self.in_use():
            AppHelper.callLater(1, self.allowed)
        elif in_own_app():
            reopen(own_app(), os.getpid())
            NSApplication.sharedApplication().terminate_(None)
        else:
            self.waiting_for_permission = False
            self.panels.close_card(False)
            self.overlay.caption("That works now. Quit Tillu and start it again.", 15)

    @objc.python_method
    def starting_ollama(self):
        if self.busy:  # at start nothing waits for it yet
            self.overlay.caption("Starting Ollama…")

    # --- menu ---

    @objc.python_method
    def build_menu(self):
        self.item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
        icon = NSImage.imageWithSystemSymbolName_accessibilityDescription_("cursorarrow.rays", "Tillu")
        if icon is not None:
            self.item.button().setImage_(icon)
        else:
            self.item.button().setTitle_("Tillu")
        menu = NSMenu.alloc().init()
        switches = {"menuListen:": self.cfg.listen, "menuSpeak:": self.cfg.speak, "menuLogin:": login.on()}
        for title, action in (("Ask…", "menuAsk:"), ("Stop", "menuStop:"), (None, None),
                              ("Listen for “Tillu”", "menuListen:"), ("Speak answers", "menuSpeak:"),
                              ("Open at login", "menuLogin:"), ("Open logs", "menuLogs:"),
                              ("Check for updates…", "menuUpdate:"), (None, None), ("Quit Tillu", "menuQuit:")):
            if title is None:
                menu.addItem_(NSMenuItem.separatorItem())
                continue
            entry = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, "")
            entry.setTarget_(self)
            if action in switches:
                entry.setState_(int(switches[action]))
            menu.addItem_(entry)
        self.item.setMenu_(menu)

    def menuAsk_(self, _s):
        self.type_request()

    def menuStop_(self, _s):
        self.stop("Stopped.")

    def menuSpeak_(self, sender):
        self.cfg.speak = not self.cfg.speak
        config.save("speak", self.cfg.speak)
        sender.setState_(int(self.cfg.speak))

    def menuListen_(self, sender):
        self.cfg.listen = not self.cfg.listen
        config.save("listen", self.cfg.listen)
        sender.setState_(int(self.cfg.listen))
        self.set_listening(self.cfg.listen)

    def menuLogin_(self, sender):
        try:
            login.switch(not login.on(), own_app())
        except OSError as e:
            self.overlay.caption(f"That did not work: {e}", 10)
        sender.setState_(int(login.on()))

    def menuLogs_(self, _s):
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["/usr/bin/open", str(LOG_DIR)])

    def menuQuit_(self, _s):
        self.stop("Stopped.")
        NSApplication.sharedApplication().terminate_(None)

    # --- update, only ever from the menu ---

    def menuUpdate_(self, _s):
        if self.updating or self.panels.card is not None:
            return
        self.updating = True
        self.overlay.cover(self.current_bounds())
        self.overlay.caption("Looking for updates…")
        self.update_step(self.updater.check, self.offer_update)

    @objc.python_method
    def update_step(self, step, then):
        """On a thread of its own, because git and the downloads take their time."""
        def work():
            try:
                AppHelper.callAfter(then, step())
            except Exception as e:
                log.warning("update: %s", e)
                AppHelper.callAfter(self.update_over, str(e), 30)

        threading.Thread(target=work, daemon=True).start()

    @objc.python_method
    def in_use(self) -> bool:
        return self.busy or self.overlay.level_source is not None or self.panels.bar is not None

    @objc.python_method
    def offer_update(self, new: list[str]):
        if self.in_use():  # the task may need the card for a question of its own
            AppHelper.callLater(1, self.offer_update, new)
        elif new:
            self.overlay.hide()
            self.panels.open_card(self.current_bounds(), update.question(new), self.update_answered)
        else:
            self.update_over("Tillu is up to date.", 4)

    @objc.python_method
    def update_answered(self, yes: bool):
        if not yes:
            self.update_over("Nothing was changed.", 4)
            return
        self.overlay.caption("Updating. This can take a few minutes.")
        self.update_step(self.updater.apply, self.updated)

    @objc.python_method
    def updated(self, _nothing):
        if self.in_use():  # you started something meanwhile
            AppHelper.callLater(1, self.updated, None)
        elif in_own_app():
            reopen(own_app(), os.getpid())
            NSApplication.sharedApplication().terminate_(None)
        else:
            self.update_over("Updated. Quit Tillu and start it again.", 30)

    @objc.python_method
    def update_over(self, text: str, linger: float):
        self.updating = False
        self.overlay.caption(text, linger)

    # --- hands-free ---

    @objc.python_method
    def set_listening(self, on: bool):
        if self.listener is not None:
            self.mic.remove(self.listener.hear)
            self.listener.stop()
            self.listener = None
            self.sound.up()
        if on:
            self.listener = Listener(Detector(), lambda: AppHelper.callAfter(self.woken), self.request_heard,
                                     self.cfg.sensitivity)
            self.listener.start()
            self.mic.add(self.listener.hear)

    @objc.python_method
    def no_microphone(self, why: str):
        self.sound.up()
        self.overlay.caption(f"No microphone, so I can't hear you. I'll keep trying. ({why})", 8)

    @objc.python_method
    def get_ready(self):
        """You are about to say something."""
        if self.cfg.quieter:
            self.sound.down()
        if not self.busy:
            self.agent.llm.get_ready()

    @objc.python_method
    def woken(self):
        """The detector heard the name. Show it and pause the task until Whisper confirms."""
        if self.recording or locked():
            self.listener.forget()
            return
        self.get_ready()
        if self.panels.card is not None:
            return  # only "stop" counts here, see `named`
        self.hush()
        if self.busy and not self.ui.waiting:
            self.stop("Stopped, listening.", listening=True)
            self.cut_in = True
        self.overlay.cover(self.current_bounds())
        self.overlay.listen(lambda: self.listener.level if self.listener else 0.0)

    @objc.python_method
    def request_heard(self, audio):
        """Called on the listener's thread, which must keep up with the microphone, so transcribe on another."""
        def work():
            try:
                request = self.transcriber.request(audio)
            except Exception as e:
                log.warning("speech: %s", e)
                request = None
            self.sound.settle()  # the request may be about the volume
            AppHelper.callAfter(self.named, request)

        if not self.recording:
            self.sound.up()
            threading.Thread(target=work, daemon=True).start()

    @objc.python_method
    def named(self, request: str | None):
        """`request` is what followed the name, or None when it was not the name after all."""
        cut_in, self.cut_in = self.cut_in, False
        if self.recording:
            return
        if self.panels.card is not None:  # approve with the mouse, never by voice
            if request is not None and quick.normalise(request) in quick.STOP:
                self.stop("Stopped.")
            return
        showing = self.overlay.level_source is not None  # false when the detector was unsure
        if showing:
            self.overlay.listen(None)
        if request:
            if self.busy and not self.ui.waiting:
                self.stop("Stopped, listening.", listening=True)
            self.overlay.cover(self.current_bounds())
            self.heard(request)
        elif request is None and cut_in:
            self.submit("continue")
        elif cut_in:
            self.overlay.caption("Stopped. Say “Tillu, continue” to go on.", 6)
        elif self.ui.waiting:
            self.overlay.caption("I'm still waiting for your answer.")
        elif showing and self.cfg.language in COMMANDS:  # it knows few commands in these, so say when it was none of them
            self.overlay.caption("I didn't catch that. Try a short command, or say it in English.", 4)
        elif showing:
            self.overlay.hide()

    # --- talk key ---

    @objc.python_method
    def hotkey(self, what: str):
        self.hush()
        if what == "press":
            if self.busy and not self.ui.waiting:
                self.stop("Stopped, listening.", listening=True)
            if self.panels.card is not None:
                return  # approve with the mouse, never by voice: anything playing aloud could say "do it"
            if self.listener is not None:
                self.listener.paused = True
            self.get_ready()
            self.recorder.start()
            self.recording = True
            self.overlay.cover(self.current_bounds())
            self.overlay.listen(lambda: self.recorder.level)
        elif self.recording:
            self.recording = False
            audio = self.recorder.stop()
            self.sound.up()
            if self.listener is not None:
                self.listener.paused = False
            self.overlay.listen(None)
            if what == "tap":
                self.overlay.hide()
                if self.panels.bar is None:
                    self.type_request()
                return
            self.overlay.caption("…")
            threading.Thread(target=self.transcribe, args=(audio,), daemon=True).start()

    @objc.python_method
    def current_bounds(self):
        if not self.busy:
            _, self.bounds = capture.display_under_pointer()
        return self.bounds

    @objc.python_method
    def transcribe(self, audio):
        try:
            text = self.transcriber.text(audio)
        except Exception as e:
            AppHelper.callAfter(self.overlay.caption, f"Could not transcribe that: {e}", 8)
            return
        self.sound.settle()
        AppHelper.callAfter(self.heard, text)

    @objc.python_method
    def heard(self, text: str):
        if not text:
            self.overlay.caption("I didn't catch that.", 3)
        elif self.panels.bar is not None:
            self.panels.close_bar(text)
        else:
            self.submit(text)

    @objc.python_method
    def type_request(self):
        if self.busy:
            self.stop("Stopped, listening.", listening=True)
        self.panels.open_bar(self.current_bounds(), "What should I do?", lambda text: text and self.submit(text))

    # --- running ---

    @objc.python_method
    def submit(self, text: str):
        if quick.normalise(text) in quick.STOP:
            self.stop("Stopped.")
            self.overlay.caption("Stopped.", 2)
            return
        if self.busy:  # the previous task is still finishing
            AppHelper.callLater(0.1, self.submit, text)
            return
        self.busy = True
        self.grace_until = time.monotonic() + 0.8
        self.driver.new_task()
        self.bounds = self.driver.display[1]
        self.overlay.cover(self.bounds)
        self.overlay.mark([])
        self.overlay.caption(f"“{text}”")
        threading.Thread(target=self.work, args=(text,), daemon=True).start()

    @objc.python_method
    def follow(self, bounds):
        """The task went on to another display, so what it shows and asks belongs there too."""
        self.bounds = bounds
        self.overlay.cover(bounds)
        self.overlay.view.pointer, self.overlay.view.marks = None, []  # those were places on the other one

    @objc.python_method
    def work(self, text: str) -> Result | None:
        self.sound.up(wait=True)  # before the task, which may set the volume itself, and never after it began
        try:
            result = self.agent.run(text)
            if result is not None and result.refused:
                AppHelper.callAfter(self.offer_settings, result.text)
            return result
        except Exception as e:
            log.exception("task failed")
            self.ui.finished(f"Something broke: {e}", False)

    @objc.python_method
    def finished(self, text: str, ok: bool):
        self.busy = False
        self.sound.up()  # nothing to do, unless macOS was too busy to answer before the task
        self.driver.task_over()
        self.overlay.view.pointer = None
        if self.overlay.level_source is None:  # otherwise the user is speaking, having interrupted this task
            self.overlay.caption(text, linger=max(4, min(14, len(text) / 12)))
        if self.cfg.speak and self.overlay.level_source is None:
            self.speech = subprocess.Popen(["/usr/bin/say", "--", text])

    @objc.python_method
    def hush(self):
        if self.speech is not None and self.speech.poll() is None:
            self.speech.terminate()
        self.speech = None

    @objc.python_method
    def stop(self, why: str, listening: bool = False):
        self.hush()
        if not listening:
            self.sound.up()
        self.agent.stop(why, listening)
        self.panels.close_card(False)
        self.panels.close_bar(None)
        self.ui.release()

    # --- from the event tap's thread ---

    @objc.python_method
    def escape(self) -> bool:
        """Swallow Escape only when it stopped something, so it still works everywhere else."""
        if self.busy and not self.ui.waiting:
            self.agent.stop("Stopped.")
            return True
        if self.overlay.timer is not None and not self.ui.waiting and self.panels.bar is None:
            AppHelper.callAfter(self.hush)
            AppHelper.callAfter(self.sound.up)
            AppHelper.callAfter(self.overlay.hide)
        return False

    @objc.python_method
    def watching(self, kind: str) -> bool:
        """Moving the mouse while the model thinks is fine. A click or a key is not, nor is a tug while it acts."""
        return (self.busy and not self.ui.waiting and time.monotonic() > self.grace_until
                and (kind != "move" or self.agent.acting))

    @objc.python_method
    def takeover(self):
        self.agent.stop("You took over, so I stopped. Say “continue” to carry on.")


def in_own_app() -> bool:
    """False in a run from Terminal, where macOS sees only Python."""
    return NSBundle.mainBundle().bundleIdentifier() == bundle.ID


def own_app() -> Path:
    """Tillu.app: this one, or in a run from Terminal the one that `tillu setup` builds."""
    return Path(str(NSBundle.mainBundle().bundlePath()) if in_own_app() else "~/Applications/Tillu.app").expanduser()


def locked() -> bool:
    session = Quartz.CGSessionCopyCurrentDictionary()
    return bool(session and session.get("CGSSessionScreenIsLocked"))


def main(cfg: Config) -> None:
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    delegate = TilluApp.alloc().initWithConfig_(cfg)
    app.setDelegate_(delegate)
    AppHelper.runEventLoop(installInterrupt=True)
