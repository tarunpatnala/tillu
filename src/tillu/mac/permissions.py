from __future__ import annotations

import platform
from collections.abc import Callable

import Quartz

from . import ax

_SETTINGS = "x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension"


def _split() -> bool:
    """From macOS 27.3 on, "Accessibility" lists only aids that Apple has approved, and Tillu belongs on another page."""
    return _version() >= (27, 3)


def _version() -> tuple[int, ...]:
    return tuple(int(p) for p in platform.mac_ver()[0].split(".")[:2] if p)


def control_page() -> str:
    """The page with the switch that lets Tillu click and type. macOS 27 renamed it, twice."""
    if _split():
        return "System & App Protection Override"
    return "Device Control and Data Access" if _version() >= (27, 0) else "Accessibility"


def refused() -> str:
    """Says why nothing is clicked, and what to do."""
    also = ", not “Bypass System Protections”" if _split() else ""
    return (f"macOS throws away my clicks and keys. In System Settings > Privacy & Security > {control_page()}, turn on "
            f"Tillu{also}. If it is on already, turn it off and on again.")


def settings_url() -> str:
    return _SETTINGS if _split() else f"{_SETTINGS}?Privacy_Accessibility"


def missing(works: Callable[[], bool], prompt: bool = False) -> list[str]:
    """What is not allowed yet. `works` tells whether clicks arrive, because macOS can say yes and drop them."""
    out = []
    if not Quartz.CGPreflightScreenCaptureAccess():
        out.append("Screen & System Audio Recording")
        if prompt:
            Quartz.CGRequestScreenCaptureAccess()
    trusted = ax.trusted(prompt)
    if not (trusted and works()):
        out.append(control_page())
        if prompt and (trusted or _split()):  # sending clicks is a permission of its own there
            Quartz.CGRequestPostEventAccess()
    return out
