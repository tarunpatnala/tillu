"""Which parts of the screen belong to the app in front.

The model sees only those. Otherwise a small window, such as a sticky note, lies on top of a large one of another app, and
the model clicks in the large one. A window that keeps changing behind would also look as if the app had changed.
"""

from __future__ import annotations

from dataclasses import dataclass

import Quartz as Q
from PIL import Image, ImageDraw

from ..driver import Rect

GREY = (112, 112, 112)


@dataclass(frozen=True)
class Window:
    rect: Rect
    pid: int
    owner: str
    layer: int  # 0 for usual windows, more for menus, the Dock and the like


def on_screen() -> list[Window]:
    """All windows that can be seen, front to back."""
    options = Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements
    out = []
    for w in Q.CGWindowListCopyWindowInfo(options, Q.kCGNullWindowID) or []:
        b = w.get("kCGWindowBounds") or {}
        if w.get("kCGWindowAlpha", 1) > 0 and b.get("Width", 0) > 1 and b.get("Height", 0) > 1:
            out.append(Window(Rect(b["X"], b["Y"], b["Width"], b["Height"]), int(w.get("kCGWindowOwnerPID", 0)),
                              str(w.get("kCGWindowOwnerName", "")), int(w.get("kCGWindowLayer", 0))))
    return out


def of_others(windows: list[Window], front: int, regular: set[int]) -> list[Window]:
    """The usual windows of other apps. Questions from macOS itself and open panels are not among them, as those are run by
    programs that are no `regular` apps."""
    return [w for w in windows if w.layer == 0 and w.pid != front and w.pid in regular]


def owner_at(x: float, y: float, windows: list[Window], front: int, regular: set[int]) -> str:
    """The other app whose window a click at this point would reach, or "" when it is for the app in front."""
    others = set(of_others(windows, front, regular))
    for w in windows:
        if w.rect.contains(x, y):
            if w in others:
                return w.owner
            if w.pid == front or w.layer == 0:
                return ""
    return ""


def without(image: Image.Image, bounds: Rect, there: Rect, margin: float = 8) -> Image.Image:
    """The picture with this part of the display painted over."""
    scale = image.width / bounds.w
    x, y = (there.x - bounds.x - margin) * scale, (there.y - bounds.y - margin) * scale
    if x >= image.width or y >= image.height or there.w < 2 or there.h < 2:  # on another display, or hidden at the edge
        return image
    out = image.copy()
    ImageDraw.Draw(out).rectangle((x, y, x + (there.w + 2 * margin) * scale, y + (there.h + 2 * margin) * scale), fill=GREY)
    return out


def only_front(image: Image.Image, bounds: Rect, windows: list[Window], front: int, regular: set[int]) -> Image.Image:
    """The picture of the display with the windows of other apps painted over, where nothing of this app covers them."""
    others = set(of_others(windows, front, regular))
    if not others:
        return image
    scale = image.width / bounds.w
    mask = Image.new("1", image.size)
    draw = ImageDraw.Draw(mask)
    for w in reversed(windows):  # back to front
        if w in others or w.pid == front or w.layer == 0:
            x, y = (w.rect.x - bounds.x) * scale, (w.rect.y - bounds.y) * scale
            draw.rectangle((x, y, x + w.rect.w * scale - 1, y + w.rect.h * scale - 1), fill=int(w in others))
    out = image.copy()
    out.paste(GREY, (0, 0), mask)
    return out
