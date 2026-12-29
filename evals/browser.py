"""A browser window standing in for the desktop, so the real agent and a real model can be tested off a Mac."""

from __future__ import annotations

import io
import os
import time
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

from tillu import sight
from tillu.driver import Element, Frame, Rect

W, H = 1280, 800
_WHICH = "button,input,textarea,select,a,[role=row],[role=switch],[contenteditable]"
_ELEMENTS = """() => [...document.querySelectorAll('""" + _WHICH + """')].map(e => {
  const r = e.getBoundingClientRect(); if (!r.width || r.bottom < 0 || r.top > innerHeight) return null;
  const role = e.getAttribute('role') || (e.type === 'checkbox' ? 'checkbox' :
               {INPUT:'text field',TEXTAREA:'text area',A:'link'}[e.tagName] || 'button');
  const on = ['checkbox', 'switch'].includes(role) ? e.checked || e.ariaChecked === 'true' ? 'on' : 'off' : null;
  // As macOS reports a title you can edit in place: no name, only what it says.
  if (e.isContentEditable) return {role: 'text area', label: '', value: e.textContent.trim(), x: r.x, y: r.y, w: r.width,
                                   h: r.height, focused: e === document.activeElement, secure: false};
  return {role, label: e.ariaLabel || e.textContent.trim() || e.placeholder || '', value: on || e.value || '',
          x: r.x, y: r.y, w: r.width, h: r.height, focused: e === document.activeElement, secure: e.type === 'password'};
}).filter(Boolean)"""


class BrowserDriver:
    def __init__(self, page_file: str, app: str, elements: bool = True):
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"))  # unset: Playwright's own
        self.page = self.browser.new_page(viewport={"width": W, "height": H})
        self.page.goto((Path(__file__).parent / "pages" / page_file).as_uri())
        self.app, self.with_elements, self.log, self.dock = app, elements, [], False

    def close(self):
        self.browser.close()
        self.pw.stop()

    def controls(self, quick: bool = False) -> list[Element]:
        return self.frame().elements

    def peek(self) -> bytes:
        return sight.fingerprint(Image.open(io.BytesIO(self.page.screenshot())))

    def frame(self) -> Frame:
        shot = self.page.screenshot(type="png")
        els = [Element(e["role"], e["label"], Rect(e["x"], e["y"], e["w"], e["h"]), e["value"], e["focused"], e["secure"])
               for e in self.page.evaluate(_ELEMENTS)] if self.with_elements else []
        fp = sight.fingerprint(Image.open(io.BytesIO(shot)))
        return Frame(shot, Rect(0, 0, W, H), self.app, self.page.title(), els, fp)

    def click(self, x, y, button="left", count=1):
        self.log.append(("click", round(x), round(y), count))
        self.page.mouse.click(x, y, button=button, click_count=count)

    def drag(self, x, y, to_x, to_y):
        self.page.mouse.move(x, y)
        self.page.mouse.down()
        self.page.mouse.move(to_x, to_y, steps=8)
        self.page.mouse.up()

    def scroll(self, x, y, direction, amount):
        self.log.append(("scroll", direction))
        d = amount * 40
        self.page.mouse.move(x, y)
        self.page.mouse.wheel({"left": -d, "right": d}.get(direction, 0), {"up": -d, "down": d}.get(direction, 0))
        time.sleep(0.2)

    def type_text(self, text):
        self.log.append(("type", text))
        self.page.keyboard.type(text)

    def press(self, keys):
        self.log.append(("press", keys))
        if keys == ["cmd", "down"]:  # the Linux equivalent of moving to the end
            return self.page.keyboard.press("Control+End")
        names = {"cmd": "Control", "ctrl": "Control", "alt": "Alt", "shift": "Shift", "enter": "Enter", "esc": "Escape",
                 "delete": "Backspace", "tab": "Tab", "down": "ArrowDown", "up": "ArrowUp", "space": "Space",
                 "pagedown": "PageDown", "pageup": "PageUp", "end": "End", "home": "Home"}
        self.page.keyboard.press("+".join(names.get(k, k) for k in keys))

    def open_app(self, name):
        if name != self.app:
            raise LookupError(f"{name} is not part of this task")
        return name

    def quit_app(self, name):
        self.page.evaluate("name => { window.state.quit = name }", name)
        self.page.evaluate("document.body.innerHTML = ''")
        self.app = "Finder"
        return f"Closed {name}."

    def front(self):
        return self.app, self.page.title()

    def in_front(self, name):
        return self.app == name

    def apps(self):
        usual = ("Calculator", "Calendar", "Clock", "Finder", "Google Chrome", "Mail", "Maps", "Messages", "Music", "Notes",
                 "Obsidian", "Photos", "Reminders", "Safari", "Stickies", "System Settings", "Terminal", "TextEdit")
        return {n: Path(n) for n in usual}

    def focus(self):
        e = self.page.evaluate("""() => { const e = document.activeElement, r = e.getBoundingClientRect();
            return e.isContentEditable || e.selectionStart != null ? {value: e.isContentEditable ? e.innerText : e.value,
            x: r.x, y: r.y, w: r.width, h: r.height} : null }""")
        return e and Element("text area", "", Rect(e["x"], e["y"], e["w"], e["h"]), e["value"], True)

    def selected(self):
        return self.page.evaluate("""() => { const e = document.activeElement; return e && e.selectionStart != null
            ? e.value.slice(e.selectionStart, e.selectionEnd) : String(getSelection()) }""")

    def tabs(self, browser=""):
        return []

    def open_url(self, url, browser=""):
        self.log.append(("open_url", url))

    def system(self, what):
        raise LookupError(f"a browser window has no {what}")

    def typing_blocked(self):
        return ""

    def state(self):
        return self.page.evaluate("window.state")
