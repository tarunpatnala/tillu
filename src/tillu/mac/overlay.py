"""What you see: a click-through layer with the ghost cursor, rings and caption, plus two small panels."""

from __future__ import annotations

import math
import time

import objc
from AppKit import (
    NSBackingStoreBuffered,
    NSBezelStyleRounded,
    NSBezierPath,
    NSButton,
    NSColor,
    NSFont,
    NSFontAttributeName,
    NSForegroundColorAttributeName,
    NSGraphicsContext,
    NSImage,
    NSImageResizingModeStretch,
    NSMakePoint,
    NSMakeRect,
    NSObject,
    NSPanel,
    NSScreen,
    NSScreenSaverWindowLevel,
    NSShadow,
    NSStatusWindowLevel,
    NSTextField,
    NSTimer,
    NSView,
    NSVisualEffectBlendingModeBehindWindow,
    NSVisualEffectMaterialHUDWindow,
    NSVisualEffectStateActive,
    NSVisualEffectView,
    NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorFullScreenAuxiliary,
    NSWindowCollectionBehaviorStationary,
    NSWindowStyleMaskBorderless,
    NSWindowStyleMaskNonactivatingPanel,
)
from Foundation import NSAttributedString

from ..driver import Rect

SKY = (0.30, 0.72, 1.0)
INK = (0.06, 0.075, 0.09)  # for what has to stand out from the blue, and round it on a white page
GREY = (0.85, 0.865, 0.885)
_ALL_SPACES = (NSWindowCollectionBehaviorCanJoinAllSpaces | NSWindowCollectionBehaviorFullScreenAuxiliary
               | NSWindowCollectionBehaviorStationary)
_POINTER = [(0, 0), (0, 22), (5.2, 17.2), (9, 25.4), (12.6, 23.8), (9, 15.8), (16, 15.4)]


def cocoa_rect(r: Rect):
    """Quartz counts y down from the top of the main display, Cocoa counts up from its bottom."""
    top = NSScreen.screens()[0].frame().size.height
    return NSMakeRect(r.x, top - r.y - r.h, r.w, r.h)


def _color(rgb, alpha=1.0):
    return NSColor.colorWithSRGBRed_green_blue_alpha_(*rgb, alpha)


def _attributed(text, size, color):
    return NSAttributedString.alloc().initWithString_attributes_(text, {
        NSFontAttributeName: NSFont.systemFontOfSize_weight_(size, 0.23),
        NSForegroundColorAttributeName: color})


class LayerView(NSView):
    def initWithFrame_(self, frame):
        self = objc.super(LayerView, self).initWithFrame_(frame)
        if self is not None:
            self.pointer = None  # (x, y) in this view
            self.goal = None
            self.label = ""
            self.marks = []
            self.caption = ""
            self.level = None  # 0-1 while listening
            self.pulse = 0.0
            self.tags = []  # where labels went in this pass, so that two close marks do not cover each other's
        return self

    def isFlipped(self):
        return True

    def drawRect_(self, _dirty):
        self.tags = []
        for i, (x, y, label) in enumerate(self.marks, 1):
            self.ring_at_label_(x, y, f"{i}. {label}" if len(self.marks) > 1 else label)
        if self.pointer is not None:
            self.ghost()
        if self.caption or self.level is not None:
            self.pill()

    @objc.python_method
    def ring_at_label_(self, x, y, label):
        r = 24 + 4 * math.sin(self.pulse * 4)
        for radius, rgb, alpha, width in ((r + 7, SKY, 0.3, 7), (r, INK, 0.55, 5.5), (r, SKY, 1.0, 3.5)):
            path = NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(x - radius, y - radius, 2 * radius, 2 * radius))
            path.setLineWidth_(width)
            _color(rgb, alpha).setStroke()
            path.stroke()
        self.tag_(x, y + r + 12, label)

    @objc.python_method
    def tag_(self, x, y, text):
        if not text:
            return
        s = _attributed(text[:60], 13, _color(INK))
        size = s.size()
        w, h = size.width + 18, size.height + 8
        bounds = self.bounds().size
        x = min(max(x - w / 2, 8), bounds.width - w - 8)
        y = min(max(y, 8), bounds.height - h - 8)
        while any(abs(y - ty) < h and x < tx + tw and tx < x + w for tx, ty, tw in self.tags):
            y += h + 3
        self.tags.append((x, y, w))
        _color(SKY).setFill()
        NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(x, y, w, h), 7, 7).fill()
        s.drawAtPoint_(NSMakePoint(x + 9, y + 4))

    @objc.python_method
    def ghost(self):
        x, y = self.pointer
        path = NSBezierPath.bezierPath()
        path.moveToPoint_(NSMakePoint(x, y))
        for px, py in _POINTER[1:]:
            path.lineToPoint_(NSMakePoint(x + px * 1.15, y + py * 1.15))
        path.closePath()
        NSGraphicsContext.saveGraphicsState()
        glow = NSShadow.alloc().init()
        glow.setShadowColor_(_color(SKY, 0.8))
        glow.setShadowBlurRadius_(14)
        glow.set()
        _color(SKY).setFill()
        path.fill()
        NSGraphicsContext.restoreGraphicsState()
        _color(INK, 0.9).setStroke()
        path.setLineWidth_(1.6)
        path.stroke()
        self.tag_(x + 30, y + 34, self.label)

    @objc.python_method
    def pill(self):
        text = self.caption if self.caption else "Listening…"
        bounds = self.bounds().size
        s = _attributed(text[:400], 15, _color(GREY))
        limit = min(620, bounds.width - 120)
        box = s.boundingRectWithSize_options_((limit, 400), 1)  # 1 = NSStringDrawingUsesLineFragmentOrigin
        tw, th = math.ceil(box.size.width) + 2, math.ceil(box.size.height)
        w, h = tw + 62, max(44, th + 22)
        x, y = (bounds.width - w) / 2, bounds.height - h - 96
        _color(INK, 0.95).setFill()
        NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(x, y, w, h), 16, 16).fill()
        _color(SKY).setFill()
        r = 6 + (9 * self.level if self.level is not None else 1.6 * math.sin(self.pulse * 5))
        NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(x + 26 - r, y + h / 2 - r, 2 * r, 2 * r)).fill()
        s.drawWithRect_options_(NSMakeRect(x + 46, y + (h - th) / 2, tw, th), 1)


def _rounded(radius):
    def draw(rect):
        NSColor.blackColor().setFill()
        NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(rect, radius, radius).fill()
        return True

    side = 2 * radius + 1
    image = NSImage.imageWithSize_flipped_drawingHandler_((side, side), False, draw)
    image.setCapInsets_((radius, radius, radius, radius))  # stretch the middle, keep the corners
    image.setResizingMode_(NSImageResizingModeStretch)
    return image


def _panel(cls, rect, level):
    p = cls.alloc().initWithContentRect_styleMask_backing_defer_(
        rect, NSWindowStyleMaskBorderless | NSWindowStyleMaskNonactivatingPanel, NSBackingStoreBuffered, False)
    p.setOpaque_(False)
    p.setBackgroundColor_(NSColor.clearColor())
    p.setLevel_(level)
    p.setCollectionBehavior_(_ALL_SPACES)
    p.setHidesOnDeactivate_(False)
    p.setReleasedWhenClosed_(False)
    return p


class Overlay:
    """Main thread only."""

    def __init__(self):
        frame = NSScreen.screens()[0].frame()
        self.window = _panel(NSPanel, frame, NSScreenSaverWindowLevel)
        self.window.setIgnoresMouseEvents_(True)
        self.window.setHasShadow_(False)
        self.view = LayerView.alloc().initWithFrame_(NSMakeRect(0, 0, frame.size.width, frame.size.height))
        self.window.setContentView_(self.view)
        self.origin = (0.0, 0.0)
        self.hide_at: float | None = None
        self.level_source = None
        self.timer = None
        self.painted: list = []

    def cover(self, bounds: Rect) -> None:
        self.origin = (bounds.x, bounds.y)
        self.window.setFrame_display_(cocoa_rect(bounds), True)

    def caption(self, text: str, linger: float | None = None) -> None:
        self.view.caption = text
        self.hide_at = time.monotonic() + linger if linger else None
        self.show()

    def listen(self, source, keep: bool = False) -> None:
        """`source` returns the microphone level, or None to stop showing it. `keep` leaves a question there."""
        self.level_source = source
        self.view.level = 0.0 if source else None
        if source and not keep:
            self.view.caption, self.view.marks, self.view.pointer, self.hide_at = "", [], None, None
        self.show()

    def aim(self, x: float, y: float, label: str) -> None:
        v = self.view
        v.goal = (x - self.origin[0], y - self.origin[1])
        if v.pointer is None:
            size = v.bounds().size
            v.pointer = (size.width / 2, size.height - 120)
        v.label, v.marks = label[:40], []
        self.show()

    def mark(self, marks) -> None:
        self.view.marks = [(x - self.origin[0], y - self.origin[1], label) for x, y, label in marks]
        self.view.pointer = None
        self.show()

    def show(self) -> None:
        if self.timer is None:
            self.window.orderFrontRegardless()
            self.timer = NSTimer.scheduledTimerWithTimeInterval_repeats_block_(1 / 60, True, lambda _t: self.tick())

    def tick(self) -> None:
        v = self.view
        v.pulse += 1 / 60
        if self.level_source is not None:
            v.level = 0.7 * (v.level or 0) + 0.3 * self.level_source()
        if v.goal is not None and v.pointer is not None:
            v.pointer = tuple(p + (g - p) * 0.22 for p, g in zip(v.pointer, v.goal, strict=True))
        if self.hide_at is not None and time.monotonic() > self.hide_at:
            self.hide()
        self.redraw()

    def redraw(self) -> None:
        """Only the parts in use, before and after. Repainting a whole 5K screen 60 times a second would cost a core."""
        v, size = self.view, self.view.bounds().size
        now = [NSMakeRect(x - 270, y - 44, 540, 200) for x, y, _ in v.marks]
        if v.pointer is not None:
            now.append(NSMakeRect(v.pointer[0] - 240, v.pointer[1] - 24, 560, 104))
        if v.caption or v.level is not None:
            now.append(NSMakeRect(size.width / 2 - 360, size.height - 400, 720, 320))
        for rect in self.painted + now:
            v.setNeedsDisplayInRect_(rect)
        self.painted = now

    def hide(self) -> None:
        v = self.view
        v.pointer = v.goal = v.level = self.hide_at = self.level_source = None
        v.marks, v.caption = [], ""
        if self.timer is not None:
            self.timer.invalidate()
            self.timer = None
        self.view.setNeedsDisplay_(True)
        self.painted = []
        self.window.orderOut_(None)


class KeyPanel(NSPanel):
    """Takes typing without bringing Tillu to the front, so the app you were in stays in front."""

    on_cancel = None

    def canBecomeKeyWindow(self):
        return True

    def cancelOperation_(self, _sender):
        if self.on_cancel:
            self.on_cancel()


class Panels(NSObject):
    """Owns the prompt bar and the confirm panel."""

    def init(self):
        self = objc.super(Panels, self).init()
        if self is not None:
            self.bar = self.field = self.card = None
            self.bar_done = self.card_done = None
        return self

    @objc.python_method
    def _glass(self, rect, level):
        panel = _panel(KeyPanel, rect, level)
        panel.setHasShadow_(True)
        glass = NSVisualEffectView.alloc().initWithFrame_(NSMakeRect(0, 0, rect.size.width, rect.size.height))
        glass.setMaterial_(NSVisualEffectMaterialHUDWindow)
        glass.setBlendingMode_(NSVisualEffectBlendingModeBehindWindow)
        glass.setState_(NSVisualEffectStateActive)
        glass.setMaskImage_(_rounded(16))  # a rounded layer alone leaves the blur and the shadow with square corners
        panel.setContentView_(glass)
        return panel, glass

    @objc.python_method
    def open_bar(self, bounds: Rect, placeholder: str, done, down: float = 0.24) -> None:
        """`done` gets the text, or None when it is dismissed. `down` is how far down the screen it goes, from 0 to 1."""
        self.close_bar(None)
        w = min(620, bounds.w - 80)
        rect = cocoa_rect(Rect(bounds.x + (bounds.w - w) / 2, bounds.y + bounds.h * down, w, 60))
        self.bar, glass = self._glass(rect, NSStatusWindowLevel)
        self.bar_done = done
        self.bar.on_cancel = lambda: self.close_bar(None)
        self.field = NSTextField.alloc().initWithFrame_(NSMakeRect(22, 15, w - 44, 30))
        self.field.setPlaceholderString_(placeholder)
        self.field.setFont_(NSFont.systemFontOfSize_(20))
        self.field.setBezeled_(False)
        self.field.setDrawsBackground_(False)
        self.field.setFocusRingType_(1)  # NSFocusRingTypeNone
        self.field.setTarget_(self)
        self.field.setAction_("submitBar:")
        self.field.cell().setSendsActionOnEndEditing_(False)
        glass.addSubview_(self.field)
        self.bar.makeKeyAndOrderFront_(None)
        self.bar.makeFirstResponder_(self.field)

    def submitBar_(self, _sender):
        self.close_bar(self.typed() or None)

    @objc.python_method
    def typed(self) -> str:
        """What is in the prompt bar so far."""
        return str(self.field.stringValue()).strip() if self.bar is not None else ""

    @objc.python_method
    def close_bar(self, text) -> None:
        bar, done, self.bar, self.bar_done = self.bar, self.bar_done, None, None
        if bar is not None:
            bar.orderOut_(None)
        if done is not None:
            done(text)

    @objc.python_method
    def open_card(self, bounds: Rect, question: str, done, down: float = 0.24) -> None:
        """`down` is how far down the screen it goes, from 0 to 1."""
        self.close_card(False)
        lines = sum(1 + len(line) // 52 for line in question.split("\n"))
        w, h = 460, 156 + 19 * max(0, lines - 4)  # there is room for four
        rect = cocoa_rect(Rect(bounds.x + (bounds.w - w) / 2, bounds.y + bounds.h * down, w, h))
        self.card, glass = self._glass(rect, NSStatusWindowLevel)
        self.card_done = done
        self.card.on_cancel = lambda: self.close_card(False)
        text = NSTextField.wrappingLabelWithString_(question[:400])
        text.setFont_(NSFont.systemFontOfSize_weight_(15, 0.23))
        text.setFrame_(NSMakeRect(24, 60, w - 48, h - 80))
        glass.addSubview_(text)
        # No Return shortcut on purpose: a Return you were already typing must not approve anything.
        for title, action, x, width in (("Don’t", "cardNo:", w - 262, 110), ("Do it", "cardYes:", w - 142, 118)):
            b = NSButton.buttonWithTitle_target_action_(title, self, action)
            b.setBezelStyle_(NSBezelStyleRounded)
            b.setFrame_(NSMakeRect(x, 16, width, 32))
            if action == "cardNo:":
                b.setKeyEquivalent_("\x1b")
            glass.addSubview_(b)
        self.card.makeKeyAndOrderFront_(None)

    def cardYes_(self, _sender):
        self.close_card(True)

    def cardNo_(self, _sender):
        self.close_card(False)

    @objc.python_method
    def close_card(self, answer: bool) -> None:
        card, done, self.card, self.card_done = self.card, self.card_done, None, None
        if card is not None:
            card.orderOut_(None)
        if done is not None:
            done(answer)
