from __future__ import annotations

import subprocess
import threading
import time
from pathlib import Path

import AppKit

from .. import apps, sight, video
from ..config import Config
from ..driver import Element, Frame, Rect
from . import ax, capture
from .events import Input


def front_app():
    """The app in front. macOS refreshes this only while the main thread's run loop turns, so without the menu bar app
    (`tillu do`) it has to be turned here."""
    if threading.current_thread() is threading.main_thread():
        AppKit.NSRunLoop.currentRunLoop().runUntilDate_(AppKit.NSDate.dateWithTimeIntervalSinceNow_(0.02))
    return AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()


class MacDriver:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.screen = capture.Screen(cfg.max_edge)
        self.input = Input()
        self._display: tuple[int, Rect] | None = None
        self._release: threading.Timer | None = None

    def new_task(self) -> None:
        """Work on the display the pointer is on now, for the whole task."""
        if self._release is not None:
            self._release.cancel()
        self._display = capture.display_under_pointer()

    def task_over(self) -> None:
        """Let the apps that list their controls for Tillu stop doing so, unless another task starts soon."""
        self._release = threading.Timer(ax.KEEP, ax.release)
        self._release.daemon = True
        self._release.start()

    def close(self) -> None:
        if self._release is not None:
            self._release.cancel()
        ax.release()

    @property
    def display(self) -> tuple[int, Rect]:
        if self._display is None:
            self.new_task()
        return self._display

    def frame(self) -> Frame:
        number, bounds = self.display
        app = front_app()
        name = str(app.localizedName() or "") if app else ""
        title, elements = "", []
        if self.cfg.use_accessibility and app and ax.trusted():
            title, elements = ax.controls(app.processIdentifier(), bounds)
        img = self.screen.grab(number, bounds)
        return Frame(capture.encode(img), bounds, name, title, elements, self.peek())

    def controls(self) -> list[Element]:
        app = front_app()
        if not (self.cfg.use_accessibility and app and ax.trusted()):
            return []
        # A long page of comments can use up the usual limits before the player's buttons are reached.
        return ax.controls(app.processIdentifier(), self.display[1], budget=1.5, limit=1000, until=video.finder())[1]

    def peek(self) -> bytes:
        number, bounds = self.display
        return sight.fingerprint(self.screen.grab(number, bounds, max_edge=640))

    def click(self, x, y, button="left", count=1):
        self.input.click(x, y, button, count)

    def drag(self, x, y, to_x, to_y):
        self.input.drag(x, y, to_x, to_y)

    def scroll(self, x, y, direction, amount):
        self.input.scroll(x, y, direction, amount)

    def type_text(self, text):
        self.input.type_text(text)

    def press(self, keys):
        self.input.press(keys)

    def open_app(self, name: str) -> str:
        found, path = apps.find(name, apps.installed())
        subprocess.run(["/usr/bin/open", "-a", str(path)], check=True, timeout=15)
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            front = front_app()
            # Compare names, because Safari reports a different path from the one it was opened by.
            if front and front.bundleURL() and front.bundleURL().lastPathComponent() == path.name:
                break
            time.sleep(0.1)
        return found

    def apps(self) -> dict:
        return apps.installed()

    def quit_app(self, name: str) -> str:
        """Ask it to quit, as Command+Q does, so it can still ask you about unsaved work."""
        found, path = apps.find(name, self._running() | apps.installed())
        app = next((a for a in AppKit.NSWorkspace.sharedWorkspace().runningApplications()
                    if a.bundleURL() and a.bundleURL().lastPathComponent() == path.name), None)
        if app is None:
            return f"{found} isn't open."
        if found == "Finder":  # Finder never quits, so close its windows
            app.activateWithOptions_(AppKit.NSApplicationActivateIgnoringOtherApps)
            time.sleep(0.4)
            self.input.press(["cmd", "alt", "w"])
            return "Closed the Finder windows."
        app.terminate()
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            time.sleep(0.15)
            front_app()  # lets macOS bring its list up to date
            if app.isTerminated():
                return f"Closed {found}."
        return f"{found} is still open. It may be asking about unsaved work."

    def _running(self) -> dict:
        """Apps with a window or a Dock icon, wherever they are installed."""
        return {str(a.localizedName()): Path(str(a.bundleURL().path()))
                for a in AppKit.NSWorkspace.sharedWorkspace().runningApplications()
                if a.bundleURL() and a.localizedName() and a.activationPolicy() == 0}  # 0 = regular

    def focus(self):
        return ax.focused_text()

    def selected(self) -> str | None:
        return ax.selected_text()

    def open_url(self, url: str, browser: str = "") -> None:
        app = []
        if browser:
            try:
                app = ["-a", str(apps.find(browser, apps.installed())[1])]
            except LookupError:
                pass  # not installed: use the default browser
        subprocess.run(["/usr/bin/open", *app, url], check=True, timeout=15)
        time.sleep(0.8)

    def typing_blocked(self) -> str:
        return "a password field is active, and I never type in those" if ax.password_field_active() else ""
