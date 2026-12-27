"""Has the screen changed? Cheap enough to ask several times a second."""

from __future__ import annotations

from PIL import Image

from .driver import Rect

GRID = (160, 100)
TOP = 4  # rows of the menu bar, where the clock ticks


def fingerprint(img: Image.Image) -> bytes:
    small = img.convert("L").resize(GRID, Image.Resampling.BOX)
    return small.crop((0, TOP, *GRID)).tobytes()


def changed_cells(a: bytes, b: bytes) -> int:
    if len(a) != len(b):
        return max(len(a), len(b))
    return sum(abs(p - q) > 10 for p, q in zip(a, b, strict=True))


def settled(a: bytes, b: bytes) -> bool:
    return changed_cells(a, b) <= 4  # a blinking caret or a small spinner


def unchanged(a: bytes, b: bytes) -> bool:
    return changed_cells(a, b) == 0


def around(seen: bytes, x: int, y: int, reach: int = 4) -> bytes:
    """The part of a fingerprint around a point on the model's 0-1000 grid, about as large as a button."""
    wide, high = GRID[0], GRID[1] - TOP
    column, row = min(x * wide // 1000, wide - 1), min(y * GRID[1] // 1000 - TOP, high - 1)
    left, right = max(column - reach, 0), min(column + reach + 1, wide)
    return b"".join(seen[r * wide + left:r * wide + right] for r in range(max(row - reach, 0), min(row + reach + 1, high)))


def share_changed(a: bytes, b: bytes, area: Rect, bounds: Rect) -> float:
    """How much of one area of the screen looks different, from 0 to 1. `bounds` is the whole screen."""
    wide, high = GRID[0], GRID[1] - TOP
    left, right = (min(max(round((x - bounds.x) / bounds.w * wide), 0), wide) for x in (area.x, area.x + area.w))
    top, bottom = (min(max(round((y - bounds.y) / bounds.h * GRID[1]) - TOP, 0), high) for y in (area.y, area.y + area.h))
    cells = (bottom - top) * (right - left)
    if len(a) != len(b) or cells <= 0:
        return 0
    return sum(changed_cells(a[r * wide + left:r * wide + right], b[r * wide + left:r * wide + right])
               for r in range(top, bottom)) / cells
