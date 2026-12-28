"""The check that every action passes. It is code, not a prompt, so text on the screen cannot influence it."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from .actions import Action
from .apps import was_named
from .config import Config
from .driver import Frame

ALLOW, ASK, BLOCK = "allow", "ask", "block"

# Whole words on a control whose effect cannot be undone or reaches other people.
RISKY = re.compile(
    r"\b(send|submit|post|publish|tweet|reply all|share|invite|call(?! of\b)|hang up|(?:join|end) (?:call|meeting|now)"
    r"|delete|erase|remove|discard|wipe|permanently|empty (?:trash|bin)|move to (?:trash|bin)|uninstall|reset|eject|unpair"
    r"|clear (?:\w+ )?(?:all|everything|history|data|cache|cookies|recents?|list|chats?|conversations?|logs?|storage)"
    r"|format (?:disk|drive|volume)|restore (?:defaults|backup|from)|forget (?:this|network|device)|without saving"
    r"|don.t save|replace|overwrite|pay|buy|purchase|checkout|check out|donate|transfer|withdraw"
    r"|start (?:\w+ )?(?:free )?trial|subscribe|unsubscribe"
    r"|(?<!sort )(?<!reading )order(?! (?:by|of|in|history|status|number|details)\b)"
    r"|book(?= (?:now|an?|the|your|this|it|online|appointment|tickets?|table|room|flights?|hotel|trip)\b)|^book$"
    r"|cancel (?:\w+ )?(?:subscription|plan|membership|order|booking|reservation|appointment|account|trial)"
    r"|confirm|approve|authori[sz]e|allow|deny|block|unfriend|trust|grant|revoke|agree|accept"
    r"|report (?:abuse|spam|junk|user|post)|(?<!\w )archive|leave(?! an? (?:comment|reply|review|message)\b)"
    r"|(?:turn off|disable|deactivate) (?:\w+ )?(?:account|find my|filevault|firewall|backups?|two.factor|2fa|passcode)"
    r"|deactivate|terminate|force quit|sign out|log ?out|shut down|restart|deploy|merge|install|unlock)\b", re.I)
# Titles, not commands: a link to "Don't Buy This Car" buys nothing.
_CONTENT = {"link", "row", "cell", "image"}
_INVITES = re.compile(r"(?:click|tap|press)(?: here)? to ", re.I)
_ADDRESS = re.compile(r"https?://\S+|[a-z0-9-]+(?:\.[a-z0-9-]+)+[/?]\S*", re.I)
# Return sends in these. Some are web apps saved to the Dock, which have the name of their site.
CHAT_APPS = {"messages", "mail", "slack", "whatsapp", "telegram", "discord", "microsoft teams", "teams", "signal",
             "messenger", "zoom.us", "zoom", "outlook", "microsoft outlook", "gmail", "google chat", "linkedin", "instagram",
             "facebook", "wechat", "line", "viber", "whatsapp web"}
BROWSERS = {"safari", "google chrome", "firefox", "arc", "microsoft edge", "brave browser", "opera", "vivaldi", "chromium"}
# The web versions of those, by the title of the window.
_CHAT_SITES = re.compile(r"\b(whatsapp|messenger|slack|discord|telegram|signal|gmail|outlook|microsoft teams|google chat"
                         r"|linkedin|instagram|facebook|messages|inbox|chat|direct)\b", re.I)
# Return only looks something up in these fields, and only starts a new line in these documents.
_LOOK_UP = re.compile(r"\b(search|find|address|url|website|filter|look up|go to|jump to)\b", re.I)
_DOCUMENT = re.compile(r" - (?:Google (?:Docs|Sheets|Slides)|Overleaf)\b")
RISKY_COMBOS = {
    ("cmd", "delete"): "moves the selection to the Bin", ("cmd", "shift", "delete"): "empties the Bin",
    ("cmd", "alt", "delete"): "deletes for good", ("cmd", "q"): "quits the app",
    ("cmd", "alt", "esc"): "opens Force Quit", ("cmd", "shift", "q"): "logs you out",
    ("cmd", "shift", "d"): "sends the message in Mail",
}


@dataclass(frozen=True)
class Verdict:
    decision: str
    reason: str = ""


def _in(app: str, names: list[str]) -> bool:
    return app.lower() in {n.lower() for n in names}


def _named(url: str, request: str) -> bool:
    """Did the user name this site? "youtube.com" and "bbc.co.uk" count as named by "youtube" and "bbc"."""
    parts = (urlsplit(url).hostname or "").split(".")
    at = -3 if len(parts) > 2 and parts[-2] in {"co", "com", "org", "net", "gov", "ac", "edu"} else -2
    site = parts[at] if len(parts) >= -at else parts[0]
    return bool(site) and re.search(rf"\b{re.escape(site)}\b", request, re.I) is not None


def _risky(name: str, role: str) -> bool:
    """Is this the name of something that needs an OK? In the long name of a link or a row, only the start counts."""
    if role in _CONTENT and len(name.split()) > 5 and not _INVITES.match(name):
        return RISKY.match(name) is not None
    return RISKY.search(name) is not None


def is_chat(app: str, title: str) -> bool:
    """Is a conversation open in this window?"""
    return app.lower() in CHAT_APPS or app.lower() in BROWSERS and _CHAT_SITES.search(title) is not None


def _may_send(frame: Frame, field: str | None) -> bool:
    """Could Return send something from here? `field` is the name of the text field in use, None when there is none.

    A web page does not say what Return does, so in a browser only fields for looking something up are taken as harmless.
    """
    if frame.app.lower() in CHAT_APPS:
        return True
    if frame.app.lower() not in BROWSERS or _DOCUMENT.search(frame.window):
        return False
    return bool(_CHAT_SITES.search(frame.window)) if field is None else not _LOOK_UP.search(field)


def check(action: Action, frame: Frame, cfg: Config, element_label: str = "", request: str = "",
          field: str | None = None, role: str = "") -> Verdict:
    """`element_label` is what the system says sits under the pointer, which may differ from the model's claim.

    `role` is what kind of control that is, "" when the system does not know it.
    `field` is the name of the text field that Return would go to, "" when it has none, None when no field is in use.
    """
    app = frame.app or "this app"
    if action.kind in {"wait", "ask", "done"}:
        return Verdict(ALLOW)
    if action.kind == "open_url":
        if urlsplit(action.text).scheme not in {"http", "https"}:
            return Verdict(BLOCK, "only http and https links can be opened")
        if not _named(action.text, request):  # a page could trick the model into leaking data through a link
            return Verdict(ASK, "you did not name this site")
        return Verdict(ALLOW)
    if action.kind == "open_app":
        if _in(action.text, cfg.blocked_apps):
            return Verdict(BLOCK, f"{action.text} is on your blocked list")
        return Verdict(ALLOW)
    if action.kind == "quit_app":  # a normal quit, so the app can still ask about unsaved work
        return Verdict(ALLOW) if was_named(action.text, request) else Verdict(ASK, "you did not name this app")
    if _in(frame.app, cfg.blocked_apps):
        return Verdict(BLOCK, f"{app} is on your blocked list")
    if action.kind == "scroll":
        return Verdict(ALLOW)
    if _in(frame.app, cfg.ask_in_apps):
        return Verdict(ASK, f"{app} is on your ask-first list")
    if action.kind in {"click", "double_click", "right_click", "drag"}:
        if _risky(element_label, role) or _risky(action.target, role):
            return Verdict(ASK, f"“{element_label or action.target}” may not be undoable")
    if action.kind == "press":
        why = RISKY_COMBOS.get(action.keys)
        if why:
            return Verdict(ASK, f"{'+'.join(action.keys)} {why}")
        if action.keys[-1] == "enter" and _may_send(frame, field):
            return Verdict(ASK, f"Return may send in {app}")
    if action.kind == "type" and _ADDRESS.fullmatch(action.text.strip()):
        url = action.text.strip()
        if not _named(url if "://" in url else "https://" + url, request):
            return Verdict(ASK, "it is an address on a site you did not name")
    if action.kind == "type" and (action.enter or "\n" in action.text) and _may_send(frame, field or action.target):
        return Verdict(ASK, f"Return may send this in {app}")
    return Verdict(ALLOW)
