"""Mouse and keyboard, sent as hardware-level events and tagged so Tillu can tell its own from yours."""

from __future__ import annotations

import itertools
import threading
import time

import Quartz as Q
from AppKit import NSEvent

from ..driver import NoControl
from ..keys import CODES, MODIFIERS
from . import permissions

TAG = 0x54494C55  # "TILU"
_FLAGS = {"cmd": Q.kCGEventFlagMaskCommand, "shift": Q.kCGEventFlagMaskShift,
          "alt": Q.kCGEventFlagMaskAlternate, "ctrl": Q.kCGEventFlagMaskControl}


SURE = 60.0  # seconds for which one proof that events arrive is good


def _pointer() -> tuple[float, float]:
    at = Q.CGEventGetLocation(Q.CGEventCreate(None))
    return at.x, at.y


class Input:
    def __init__(self):
        self.source = Q.CGEventSourceCreate(Q.kCGEventSourceStateHIDSystemState)
        Q.CGEventSourceSetLocalEventsSuppressionInterval(self.source, 0.0)
        self._numbers = itertools.count(1)
        self._proven = -SURE
        self._proving = threading.Lock()

    def ensure(self) -> None:
        """Raise NoControl when macOS throws Tillu's events away. It gives no error for that, and what it says about the
        permission is not always true, so this moves the pointer by a hair and looks whether it moved."""
        with self._proving:
            if time.monotonic() - self._proven < SURE:
                return
            for _ in range(3):  # you may be moving the mouse yourself
                if self._nudge():
                    self._proven = time.monotonic()
                    return
            raise NoControl(permissions.refused())

    def works(self) -> bool:
        try:
            self.ensure()
        except NoControl:
            return False
        return True

    def _nudge(self) -> bool:
        x, y = _pointer()
        for step in (2, -2):  # at the edge of the screen only one of them can work
            self._mouse(Q.kCGEventMouseMoved, x + step, y, Q.kCGMouseButtonLeft)
            for _ in range(15):
                time.sleep(0.01)
                if abs(_pointer()[0] - x) >= 1:
                    self._mouse(Q.kCGEventMouseMoved, x, y, Q.kCGMouseButtonLeft)
                    return True
        return False

    def _post(self, event, flags: int = 0) -> None:
        Q.CGEventSetFlags(event, flags)
        Q.CGEventSetIntegerValueField(event, Q.kCGEventSourceUserData, TAG)
        Q.CGEventPost(Q.kCGHIDEventTap, event)

    def _mouse(self, kind: int, x: float, y: float, button: int, click: int = 0) -> None:
        event = Q.CGEventCreateMouseEvent(self.source, kind, (x, y), button)
        if click:
            Q.CGEventSetIntegerValueField(event, Q.kCGMouseEventClickState, click)
            # Without a number of its own, a click into a window behind others does not bring that window up on macOS 27.
            Q.CGEventSetIntegerValueField(event, Q.kCGMouseEventNumber, self._number)
        self._post(event)

    def glide(self, x: float, y: float, seconds: float = 0.18) -> None:
        """Move there instead of jumping, so hover states fire and you can see where it is going."""
        self.ensure()
        at = Q.CGEventGetLocation(Q.CGEventCreate(None))
        steps = max(1, int(seconds / 0.012))
        for i in range(1, steps + 1):
            t = i / steps
            t = t * t * (3 - 2 * t)
            self._mouse(Q.kCGEventMouseMoved, at.x + (x - at.x) * t, at.y + (y - at.y) * t, Q.kCGMouseButtonLeft)
            time.sleep(0.012)

    def click(self, x: float, y: float, button: str = "left", count: int = 1) -> None:
        down, up, which = ((Q.kCGEventRightMouseDown, Q.kCGEventRightMouseUp, Q.kCGMouseButtonRight) if button == "right"
                           else (Q.kCGEventLeftMouseDown, Q.kCGEventLeftMouseUp, Q.kCGMouseButtonLeft))
        self.glide(x, y)
        for n in range(1, count + 1):
            self._number = next(self._numbers)
            self._mouse(down, x, y, which, n)
            time.sleep(0.03)
            self._mouse(up, x, y, which, n)
            time.sleep(0.04)

    def drag(self, x: float, y: float, to_x: float, to_y: float) -> None:
        self.glide(x, y)
        self._number = next(self._numbers)
        self._mouse(Q.kCGEventLeftMouseDown, x, y, Q.kCGMouseButtonLeft, 1)
        try:
            time.sleep(0.12)
            for i in range(1, 25):
                at = x + (to_x - x) * i / 24, y + (to_y - y) * i / 24
                self._mouse(Q.kCGEventLeftMouseDragged, *at, Q.kCGMouseButtonLeft)
                time.sleep(0.014)
            time.sleep(0.1)
        finally:  # never leave the button held
            self._mouse(Q.kCGEventLeftMouseUp, to_x, to_y, Q.kCGMouseButtonLeft, 1)

    def scroll(self, x: float, y: float, direction: str, lines: int) -> None:
        self.glide(x, y, 0.08)
        dy = {"up": 1, "down": -1}.get(direction, 0)
        dx = {"left": 1, "right": -1}.get(direction, 0)
        for _ in range(lines):
            self._post(Q.CGEventCreateScrollWheelEvent(self.source, Q.kCGScrollEventUnitLine, 2, dy, dx))
            time.sleep(0.012)

    def press(self, keys: list[str]) -> None:
        self.ensure()
        mods = [k for k in keys if k in MODIFIERS]
        flags = 0
        try:
            for m in mods:
                flags |= _FLAGS[m]
                self._key(CODES[m], True, flags)
            for k in keys:
                if k not in MODIFIERS:
                    self._key(CODES[k], True, flags)
                    time.sleep(0.02)
                    self._key(CODES[k], False, flags)
        finally:
            for m in reversed(mods):
                flags &= ~_FLAGS[m]
                self._key(CODES[m], False, flags)

    def special(self, key: int) -> None:
        """Press a key for sound, music or brightness. macOS has these as system events and not as keys."""
        self.ensure()
        event = NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_
        for state in (0xA00, 0xB00):  # down, up
            # 14 is NSSystemDefined, and its subtype 8 is for these keys.
            self._post(event(14, (0, 0), state, 0, 0, None, 8, (key << 16) | state, -1).CGEvent(), state)

    def _key(self, code: int, down: bool, flags: int) -> None:
        self._post(Q.CGEventCreateKeyboardEvent(self.source, code, down), flags)

    def type_text(self, text: str) -> None:
        self.ensure()
        for chunk in chunks(text):
            if chunk in ("\n", "\t"):
                self.press(["enter" if chunk == "\n" else "tab"])
                continue
            for down in (True, False):
                event = Q.CGEventCreateKeyboardEvent(self.source, 0, down)
                Q.CGEventKeyboardSetUnicodeString(event, len(chunk.encode("utf-16-le")) // 2, chunk)
                self._post(event)
            time.sleep(0.008)


def chunks(text: str, limit: int = 16) -> list[str]:
    """Split for CGEventKeyboardSetUnicodeString (20 UTF-16 units at most), with newlines and tabs on their own."""
    out, current, used = [], "", 0
    for ch in text.replace("\r\n", "\n"):
        size = 2 if ord(ch) > 0xFFFF else 1
        if ch in "\n\t" or used + size > limit:
            if current:
                out.append(current)
            current, used = "", 0
            if ch in "\n\t":
                out.append(ch)
                continue
        current += ch
        used += size
    return out + [current] if current else out
