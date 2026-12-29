"""Read the controls of the front window through the Accessibility API."""

from __future__ import annotations

import ctypes
import threading
import time
from collections import deque
from collections.abc import Callable

import ApplicationServices as AS

from ..driver import Element, Rect

ROLES = {
    "AXButton": "button", "AXTextField": "text field", "AXTextArea": "text area", "AXCheckBox": "checkbox",
    "AXRadioButton": "radio button", "AXPopUpButton": "pop-up menu", "AXMenuButton": "menu button", "AXLink": "link",
    "AXComboBox": "combo box", "AXSlider": "slider", "AXDisclosureTriangle": "disclosure", "AXMenuItem": "menu item",
    "AXMenuBarItem": "menu", "AXTab": "tab", "AXSwitch": "switch", "AXSearchField": "search field", "AXRow": "row",
    "AXCell": "cell", "AXIncrementor": "stepper", "AXImage": "image",
}
ATTRS = ["AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXPosition", "AXSize", "AXFocused",
         "AXChildren", "AXPlaceholderValue", "AXHelp"]
# Rows and images usually have no name of their own; their text is in a child.
BORROW = {"AXRow", "AXCell", "AXLink", "AXButton"}
KEEP = 60.0  # seconds after a task before `release`, because a change to the request often follows and asking again is slow
_asked: set[int] = set()  # apps that were asked to list their controls
_asking = threading.Lock()  # asking and taking it back happen on different threads


def _get(el, name):
    err, value = AS.AXUIElementCopyAttributeValue(el, name, None)
    return value if err == 0 else None


def _many(el) -> dict:
    err, values = AS.AXUIElementCopyMultipleAttributeValues(el, ATTRS, 0, None)
    if err != 0 or values is None:
        return {}
    return dict(zip(ATTRS, values, strict=False))


def _rect(a: dict) -> Rect | None:
    try:
        ok_p, p = AS.AXValueGetValue(a["AXPosition"], AS.kAXValueCGPointType, None)
        ok_s, s = AS.AXValueGetValue(a["AXSize"], AS.kAXValueCGSizeType, None)
    except (KeyError, TypeError, ValueError):  # a missing attribute arrives as an AXError value
        return None
    if not ok_p or not ok_s or s.width < 4 or s.height < 4:
        return None
    return Rect(p.x, p.y, s.width, s.height)


def _text(value) -> str:
    return " ".join(value.split())[:120] if isinstance(value, str) else ""


def _name(a: dict) -> str:
    """Web pages name their fields in the description, and apps in the title."""
    return _text(a.get("AXTitle")) or _text(a.get("AXDescription")) or _text(a.get("AXPlaceholderValue"))


def _borrowed_label(children) -> str:
    """First text found in the next two levels."""
    queue = deque((c, 1) for c in (children or [])[:6])
    while queue:
        el, depth = queue.popleft()
        role = _get(el, "AXRole")
        if role in ("AXStaticText", "AXTextField") and (t := _text(_get(el, "AXValue")) or _text(_get(el, "AXTitle"))):
            return t
        if depth < 3:
            queue.extend((c, depth + 1) for c in (_get(el, "AXChildren") or [])[:4])
    return ""


def _ask(app, pid: int) -> bool:
    """Electron apps such as Obsidian and Slack list their controls only when asked. True when this one now will."""
    with _asking:
        # Where it is on already, VoiceOver or another program needs it, so it is not Tillu's to take back.
        if pid in _asked or _get(app, "AXManualAccessibility") is True:
            return False
        _asked.add(pid)
        return AS.AXUIElementSetAttributeValue(app, "AXManualAccessibility", True) == 0


def release() -> None:
    """Take back what `_ask` turned on. VS Code, for one, edits differently while it thinks a screen reader is in use.

    Every app that was asked is told, because older versions of Electron do as asked and still report an error. An app
    that has quit reports one too, and that is fine.
    """
    with _asking:
        for pid in _asked:
            app = AS.AXUIElementCreateApplication(pid)
            AS.AXUIElementSetMessagingTimeout(app, 0.25)
            AS.AXUIElementSetAttributeValue(app, "AXManualAccessibility", False)
        _asked.clear()


def controls(pid: int, bounds: Rect, budget: float = 0.35, limit: int = 400,
             until: Callable[[Element], bool] = lambda e: False) -> tuple[str, list[Element]]:
    """(window title, controls) of the app's focused window, within a time budget or until the one looked for."""
    app = AS.AXUIElementCreateApplication(pid)
    AS.AXUIElementSetMessagingTimeout(app, 0.25)
    if _ask(app, pid):  # the list comes after a short delay. Other apps reject the question and need no wait
        deadline = time.monotonic() + 2.5
        while time.monotonic() < deadline:
            title, found = _read(app, bounds, budget, limit, until)
            if sum(e.role not in ("menu", "menu item", "button") for e in found) or len(found) > 20:
                return title, found
            time.sleep(0.25)
    return _read(app, bounds, budget, limit, until)


def _front_window(app):
    return _get(app, "AXFocusedWindow") or _get(app, "AXMainWindow")


def title(pid: int) -> str:
    """The title of the window that `controls` reads."""
    front = _front_window(_app(pid))
    return _text(_get(front, "AXTitle")) if front is not None else ""


def _place(el) -> Rect | None:
    return _rect({name: value for name in ("AXPosition", "AXSize") if (value := _get(el, name)) is not None})


def _app(pid: int):
    app = AS.AXUIElementCreateApplication(pid)
    AS.AXUIElementSetMessagingTimeout(app, 0.25)
    return app


def dock(pid: int) -> Rect | None:
    """Where the Dock's icons are. `pid` is the Dock's."""
    icons = next((c for c in _get(_app(pid), "AXChildren") or [] if _get(c, "AXRole") == "AXList"), None)
    return _place(icons) if icons is not None else None


def bin_is_empty(pid: int) -> bool | None:
    """Finder greys out "Empty Bin" when there is nothing in it. None when it does not say. `pid` is Finder's."""
    bar = _get(_app(pid), "AXMenuBar")
    for menu in (_get(bar, "AXChildren") or [])[1:2] if bar is not None else []:
        for items in _get(menu, "AXChildren") or []:
            for item in _get(items, "AXChildren") or []:
                # Known by its shortcut, Shift+Command+Delete, because its name depends on the language.
                if _get(item, "AXMenuItemCmdChar") == "\x08" and _get(item, "AXMenuItemCmdModifiers") in (1, 3):
                    return not _get(item, "AXEnabled")
    return None


def close_window(pid: int) -> bool | None:
    """Press the red button of the front window. False when the window stays, None when it has no such button."""
    app = _app(pid)
    front = _front_window(app)
    button = _get(front, "AXCloseButton") if front is not None else None
    if button is None:
        return None
    before = len(_get(app, "AXWindows") or [])
    AS.AXUIElementPerformAction(button, "AXPress")
    for _ in range(15):
        time.sleep(0.1)
        if len(_get(app, "AXWindows") or []) < before:
            return True
    return False


def tabs(pid: int, alone: bool = False) -> list[tuple]:
    """(title, is it shown, number of the window, element) of each tab from left to right, the front window first.

    `alone` is for a browser that does not list a tab when it is the only one, which is Safari. Then the window stands for
    it, and there is no element.
    """
    app = _app(pid)
    front, found = _front_window(app), []
    windows = _get(app, "AXWindows") or []
    for number, window in enumerate(sorted(windows, key=lambda w: w != front)):
        if _get(window, "AXSubrole") not in (None, "AXStandardWindow"):
            continue
        there: list = []
        _find_tabs(window, there)
        places = {n: _place(tab) for n, tab in enumerate(there)}
        order = sorted(places, key=lambda n: (round(places[n].y / 12), places[n].x) if places[n] else (0, n))
        for tab in (there[n] for n in order):
            title = _text(_get(tab, "AXTitle")) or _text(_get(tab, "AXDescription"))
            found.append((title, bool(_get(tab, "AXValue")), number, tab))
        if alone and not there:
            found.append((_text(_get(window, "AXTitle")), True, number, None))
    return found


def _find_tabs(el, found: list, depth: int = 0) -> None:
    role = _get(el, "AXRole")
    if role == "AXWebArea" or depth > 14:  # a page has tabs of its own
        return
    if _get(el, "AXSubrole") == "AXTabButton":
        found.append(el)
        return
    for child in _get(el, "AXChildren") or []:
        _find_tabs(child, found, depth + 1)


def press_close(tab) -> bool:
    """Close a tab by its own button or action, which cannot close another one. False when it has none."""
    for action in AS.AXUIElementCopyActionNames(tab, None)[1] or []:  # Safari hides the button of a tab that is not used
        if action.lower().startswith("name:close tab"):
            return AS.AXUIElementPerformAction(tab, action) == 0
    for child in _get(tab, "AXChildren") or []:
        name = f"{_get(child, 'AXTitle')} {_get(child, 'AXDescription')}".lower()
        if _get(child, "AXRole") == "AXButton" and "close" in name:
            return AS.AXUIElementPerformAction(child, "AXPress") == 0
    return False


def show_tab(pid: int, tab, window: int) -> None:
    """Bring this tab of the window with this number to the front. `tab` is None for the only one in it."""
    app = _app(pid)
    front = _front_window(app)
    windows = sorted(_get(app, "AXWindows") or [], key=lambda w: w != front)
    if window < len(windows):
        AS.AXUIElementPerformAction(windows[window], "AXRaise")
    if tab is not None:
        AS.AXUIElementPerformAction(tab, "AXPress")


def window(pid: int) -> Rect | None:
    """Where the window is that `controls` reads, or None when the app has none or does not say."""
    front = _front_window(_app(pid))
    return _place(front) if front is not None else None


def _read(app, bounds: Rect, budget: float, limit: int,
          until: Callable[[Element], bool]) -> tuple[str, list[Element]]:
    window = _front_window(app)
    title = _text(_get(window, "AXTitle")) if window is not None else ""
    deadline = time.monotonic() + budget
    # The menu bar first: it is short, and an open menu hangs off it.
    queue = deque(x for x in (_get(app, "AXMenuBar"), window) if x is not None)
    found: list[Element] = []
    while queue and len(found) < limit and time.monotonic() < deadline:
        a = _many(queue.popleft())
        role = a.get("AXRole")
        children = a.get("AXChildren")
        children = list(children) if isinstance(children, (list, tuple)) or hasattr(children, "count") else []
        rect = _rect(a)
        if role != "AXMenu" or rect:  # a closed menu has no size: skip what is in it
            queue.extend(children[:200])
        if role not in ROLES or rect is None or not bounds.contains(*rect.center):
            continue
        label = _name(a)
        if not label and role in BORROW:
            label = _borrowed_label(children)
        label = label or _text(a.get("AXHelp"))
        secure = a.get("AXSubrole") == "AXSecureTextField"
        value = "" if secure else _value(role, a.get("AXValue"))
        if label or value or role in ("AXTextField", "AXTextArea"):
            found.append(Element(ROLES[role], label, rect, value, a.get("AXFocused") is True, secure))
            if until(found[-1]):
                break
    return title, found


def _value(role: str, value) -> str:
    if role in ("AXCheckBox", "AXSwitch", "AXRadioButton") and isinstance(value, (int, bool)):
        return "on" if value else "off"
    return _text(value)


def _focused():
    return _get(AS.AXUIElementCreateSystemWide(), "AXFocusedUIElement")


def focused_text() -> Element | None:
    """The text field the keyboard goes to. None in a list, a spreadsheet, or an app that does not say."""
    focused = _focused()
    a = _many(focused) if focused is not None else {}
    rect = _rect(a)
    if rect is None or a.get("AXRole") not in ("AXTextField", "AXTextArea", "AXComboBox", "AXSearchField"):
        return None
    value = a.get("AXValue")
    role = "search field" if a.get("AXSubrole") == "AXSearchField" else ROLES[a["AXRole"]]
    return Element(role, _name(a) or _text(a.get("AXHelp")), rect, value if isinstance(value, str) else "", True,
                   a.get("AXSubrole") == "AXSecureTextField")


def selected_text() -> str | None:
    """What is selected where the keyboard goes, or None when the app does not say."""
    focused = _focused()
    text = _get(focused, "AXSelectedText") if focused is not None else None
    return str(text) if text is not None else None


_carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
_carbon.IsSecureEventInputEnabled.restype = ctypes.c_bool


def password_field_active() -> bool:
    """True while any app has asked macOS to protect typing, as every password field does."""
    return bool(_carbon.IsSecureEventInputEnabled())


def trusted(prompt: bool = False) -> bool:
    return bool(AS.AXIsProcessTrustedWithOptions({AS.kAXTrustedCheckOptionPrompt: prompt}))
