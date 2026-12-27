from __future__ import annotations

import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

import AppKit

from .. import apps, sight, video
from ..config import Config
from ..driver import Element, Frame, Rect
from . import ax, capture, system, windows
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
        self.moved: Callable[[Rect], None] = lambda _bounds: None  # told when the task goes on to another display

    def new_task(self) -> None:
        """Start on the display the pointer is on now. `_follow` moves on to where the front window is."""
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

    def _follow(self, app=None) -> tuple[int, Rect]:
        """The display to work on: the one with most of the front window. With a single display nothing is looked up."""
        there = capture.displays()
        app = (app or front_app()) if len(there) > 1 else None
        window = ax.window(app.processIdentifier()) if app else None
        if window is not None:
            most = max(there, key=lambda d: (window.shared(d[1]), d == self.display))  # when even, stay
            if window.shared(most[1]) and most != self.display:
                self._display = most
                self.moved(most[1])
        return self.display

    def frame(self) -> Frame:
        app = front_app()
        number, bounds = self._follow(app)
        name = str(app.localizedName() or "") if app else ""
        title, elements = "", []
        if self.cfg.use_accessibility and app and ax.trusted():
            title, elements = ax.controls(app.processIdentifier(), bounds)
        img = self._own(self.screen.grab(number, bounds), bounds, app)
        return Frame(capture.encode(img), bounds, name, title, elements, self._fingerprint(number, bounds))

    def controls(self, quick: bool = False) -> list[Element]:
        app = front_app()
        if not (self.cfg.use_accessibility and app and ax.trusted()):
            return []
        if quick:
            return ax.controls(app.processIdentifier(), self.display[1])[1]
        # A long page of comments can use up the usual limits before the player's buttons are reached.
        return ax.controls(app.processIdentifier(), self._follow(app)[1], budget=1.5, limit=1000, until=video.finder())[1]

    def peek(self) -> bytes:
        return self._fingerprint(*self._follow())

    def _fingerprint(self, number: int, bounds: Rect) -> bytes:
        return sight.fingerprint(self._own(self.screen.grab(number, bounds, max_edge=640), bounds, front_app()))

    def _around(self, app) -> tuple[list[windows.Window], int, set[int]] | None:
        """All windows, the app in front and the apps that have windows. None when they can't be told apart."""
        if app is None:
            return None
        there, pid = windows.on_screen(), int(app.processIdentifier())
        if not any(w.pid == pid and w.layer == 0 for w in there) and ax.window(pid) is not None:
            return None  # its window is run by another program
        regular = {int(a.processIdentifier()) for a in AppKit.NSWorkspace.sharedWorkspace().runningApplications()
                   if a.activationPolicy() == 0}
        return there, pid, regular

    def _own(self, image, bounds: Rect, app):
        around = self._around(app)
        return image if around is None else windows.only_front(image, bounds, *around)

    def _check_place(self, x: float, y: float) -> None:
        app = front_app()
        around = self._around(app)
        if around is not None and (other := windows.owner_at(x, y, *around)):
            raise LookupError(f"that place belongs to {other}, which is behind {app.localizedName()}")

    def works(self) -> bool:
        """Do clicks and keys arrive?"""
        return self.input.works()

    def click(self, x, y, button="left", count=1):
        self._check_place(x, y)
        self.input.click(x, y, button, count)

    def drag(self, x, y, to_x, to_y):
        self.input.drag(x, y, to_x, to_y)

    def scroll(self, x, y, direction, amount):
        self._check_place(x, y)
        self.input.scroll(x, y, direction, amount)

    def type_text(self, text):
        self.input.type_text(text)

    def press(self, keys):
        self.input.press(keys)

    def open_app(self, name: str) -> str:
        found, path = apps.find(name, apps.installed())
        try:
            subprocess.run(["/usr/bin/open", "-a", str(path)], check=True, timeout=15)
        except subprocess.SubprocessError as e:
            raise LookupError(f"macOS could not open {found}") from e
        self._wait_for(path)
        self._follow()
        return found

    def _wait_for(self, path: Path | None) -> None:
        """Until this app is in front. Large ones take their time when they are opened for the first time."""
        deadline = time.monotonic() + 12
        while path is not None and time.monotonic() < deadline and not self._is_front(path):
            time.sleep(0.1)

    def front(self) -> tuple[str, str]:
        app = front_app()
        if app is None:
            return "", ""
        return str(app.localizedName() or ""), ax.title(app.processIdentifier()) if ax.trusted() else ""

    def in_front(self, name: str) -> bool:
        path = apps.installed().get(name)
        return path is not None and self._is_front(path)

    @staticmethod
    def _is_front(path: Path) -> bool:
        front = front_app()
        # Compare names, because Safari reports a different path from the one it was opened by.
        return bool(front and front.bundleURL() and front.bundleURL().lastPathComponent() == path.name)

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
        app, path = [], self._browser(url)
        if browser:
            try:
                path = apps.find(browser, apps.installed())[1]
                app = ["-a", str(path)]
            except LookupError:
                pass  # not installed: use the default browser
        subprocess.run(["/usr/bin/open", *app, url], check=True, timeout=15)
        self._wait_for(path)  # until then the model would see the app that was open before
        time.sleep(0.8)
        self._follow()

    @staticmethod
    def _browser(url: str) -> Path | None:
        """The app that macOS opens this address with."""
        app = AppKit.NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_(AppKit.NSURL.URLWithString_(url))
        return Path(str(app.path())) if app else None

    def system(self, what: str) -> str:
        return system.run(what, self.input)

    def typing_blocked(self) -> str:
        return "a password field is active, and I never type in those" if ax.password_field_active() else ""
