"""Screenshots through ScreenCaptureKit (macOS 14+), without Tillu's own windows or password managers."""

from __future__ import annotations

import io
import os
import threading
import time

import Quartz
import ScreenCaptureKit as SCK
from PIL import Image

from ..driver import Rect

PRIVATE_APPS = {
    "com.apple.keychainaccess", "com.apple.Passwords", "com.apple.SecurityAgent", "com.1password.1password",
    "com.agilebits.onepassword7", "com.bitwarden.desktop", "org.keepassxc.keepassxc", "com.dashlane.dashlanephonefinal",
}


class CaptureError(OSError):
    pass


def _await(start, timeout: float = 5.0):
    """Run an Objective-C call that reports through a completion handler and wait for it."""
    done, box = threading.Event(), []

    def handler(value, error):
        box.append((value, error))
        done.set()

    start(handler)
    if not done.wait(timeout):
        raise CaptureError("macOS did not deliver a screenshot in time.")
    value, error = box[0]
    if value is None:
        raise CaptureError(f"No screenshot. Is Screen Recording turned on for this app? ({error})")
    return value


def display_under_pointer() -> tuple[int, Rect]:
    where = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
    err, ids, count = Quartz.CGGetDisplaysWithPoint(where, 1, None, None)
    return _display(ids[0] if err == 0 and count else Quartz.CGMainDisplayID())


def displays() -> list[tuple[int, Rect]]:
    err, ids, count = Quartz.CGGetActiveDisplayList(16, None, None)
    return [_display(n) for n in ids[:count]] if err == 0 else []


def _display(number) -> tuple[int, Rect]:
    b = Quartz.CGDisplayBounds(number)
    return int(number), Rect(b.origin.x, b.origin.y, b.size.width, b.size.height)


class Screen:
    def __init__(self, max_edge: int):
        self.max_edge = max_edge
        self._filter = None
        self._key: tuple[int, float] = (0, 0.0)

    def _content_filter(self, display: int):
        # Listing windows is the slow part, so reuse it for a few seconds.
        if self._filter is not None and self._key[0] == display and time.monotonic() - self._key[1] < 3:
            return self._filter
        content = _await(lambda h: SCK.SCShareableContent
                         .getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_(False, True, h))
        target = next((d for d in content.displays() if int(d.displayID()) == display), None)
        if target is None:
            raise CaptureError("That display cannot be captured.")
        hidden = [a for a in content.applications()
                  if a.processID() == os.getpid() or a.bundleIdentifier() in PRIVATE_APPS]
        blank = SCK.SCContentFilter.alloc()
        self._filter = blank.initWithDisplay_excludingApplications_exceptingWindows_(target, hidden, [])
        self._key = (display, time.monotonic())
        return self._filter

    def grab(self, display: int, bounds: Rect, max_edge: int | None = None, cursor: bool = False) -> Image.Image:
        scale = min(1.0, (max_edge or self.max_edge) / max(bounds.w, bounds.h))
        cfg = SCK.SCStreamConfiguration.alloc().init()
        cfg.setWidth_(int(bounds.w * scale))
        cfg.setHeight_(int(bounds.h * scale))
        cfg.setScalesToFit_(True)
        cfg.setShowsCursor_(cursor)
        try:
            return self._shoot(display, cfg)
        except CaptureError:  # the first capture can be late, or the display may have changed
            self._filter = None
            return self._shoot(display, cfg)

    def _shoot(self, display: int, cfg) -> Image.Image:
        filt = self._content_filter(display)
        return _to_pil(_await(lambda h: SCK.SCScreenshotManager
                              .captureImageWithFilter_configuration_completionHandler_(filt, cfg, h)))


def _to_pil(image) -> Image.Image:
    w, h = Quartz.CGImageGetWidth(image), Quartz.CGImageGetHeight(image)
    data = Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(image))
    row = Quartz.CGImageGetBytesPerRow(image)
    return Image.frombuffer("RGBA", (w, h), bytes(data), "raw", "BGRA", row, 1).convert("RGB")


def encode(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, "JPEG", quality=88)
    return out.getvalue()
