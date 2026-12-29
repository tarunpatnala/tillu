"""An icon for a Tillu.app that was built before it had one."""

from __future__ import annotations

from pathlib import Path

from AppKit import NSImage, NSWorkspace

from .. import bundle


def wear(app: Path) -> bool:
    """Put the icon on from outside, as when you paste one in Finder's Get Info. True when it was needed and worked.

    Building the app again would change its signature. macOS ties the permissions to that, so Tillu could not click any more.
    """
    if (app / "Contents" / "Resources" / bundle.ICON.name).exists() or (app / "Icon\r").exists():
        return False
    image = NSImage.alloc().initWithContentsOfFile_(str(bundle.ICON))
    return image is not None and bool(NSWorkspace.sharedWorkspace().setIcon_forFile_options_(image, str(app), 0))
