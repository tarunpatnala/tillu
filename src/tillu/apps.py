"""Find an installed app from what someone said or a model wrote."""

from __future__ import annotations

import difflib
import re
from pathlib import Path

FOLDERS = ["/Applications", "/Applications/Utilities", "/System/Applications", "/System/Applications/Utilities",
           "~/Applications", "/System/Library/CoreServices/Applications"]
# What people call an app, when that is not its name.
ALSO = {"chrome": "Google Chrome", "vs code": "Visual Studio Code", "vscode": "Visual Studio Code", "word": "Microsoft Word",
        "excel": "Microsoft Excel", "powerpoint": "Microsoft PowerPoint", "teams": "Microsoft Teams",
        "settings": "System Settings", "system preferences": "System Settings", "iterm": "iTerm", "zoom": "zoom.us",
        "facetime": "FaceTime", "outlook": "Microsoft Outlook", "edge": "Microsoft Edge", "browser": "Safari",
        "sticky notes": "Stickies", "sticky note": "Stickies", "stick notes": "Stickies", "stickie notes": "Stickies",
        "stickys": "Stickies", "apple notes": "Notes", "apple music": "Music", "itunes": "Music", "apple tv": "TV",
        "apple maps": "Maps", "apple mail": "Mail", "imessage": "Messages", "imessages": "Messages",
        "quicktime": "QuickTime Player", "photobooth": "Photo Booth", "voice recorder": "Voice Memos",
        "activity viewer": "Activity Monitor", "intellij": "IntelliJ IDEA"}
# The same, with words so common that they mean the app only after "open".
_ORDINARY = {"sticky": "Stickies", "code": "Visual Studio Code", "email": "Mail", "emails": "Mail", "inbox": "Mail",
             "texts": "Messages", "text messages": "Messages", "preferences": "System Settings", "files": "Finder",
             "file explorer": "Finder", "file manager": "Finder", "file browser": "Finder", "camera": "Photo Booth",
             "webcam": "Photo Booth", "task manager": "Activity Monitor", "gallery": "Photos", "pictures": "Photos",
             "todo list": "Reminders", "to do list": "Reminders", "to-do list": "Reminders", "todos": "Reminders",
             "command line": "Terminal", "command prompt": "Terminal", "console": "Terminal", "notepad": "TextEdit",
             "text editor": "TextEdit", "address book": "Contacts", "password manager": "Passwords",
             "pdf viewer": "Preview", "find my phone": "Find My", "find my iphone": "Find My", "alarm": "Clock",
             "alarms": "Clock", "timer": "Clock", "stopwatch": "Clock"}
_MAKERS = re.compile(r"^(?:apple|google|microsoft|mac) ")


def installed(folders: list[str] = FOLDERS) -> dict[str, Path]:
    apps: dict[str, Path] = {}
    for folder in folders:
        for pattern in ("*.app", "*/*.app"):  # some come in a folder of their own
            for path in sorted(Path(folder).expanduser().glob(pattern)):
                apps.setdefault(path.stem, path)
    finder = Path("/System/Library/CoreServices/Finder.app")
    if finder.exists():
        apps.setdefault("Finder", finder)
    return apps


def _bare(name: str) -> str:
    return re.sub(r"[\W_]+", "", name.lower())


def find(name: str, apps: dict[str, Path]) -> tuple[str, Path]:
    whole = re.sub(r"^(?:the|my|an?) ", "", " ".join(name.lower().split()))
    want = re.sub(r"(?:\.app| app| application)$", "", whole)
    # Without spaces, because speech models write "whats app" and "quick time".
    bare = {_bare(n): n for n in reversed(apps)}
    also = {_bare(said): _bare(full) for said, full in (_ORDINARY | ALSO).items()}
    for said in map(_bare, (whole, want, want + "s", want.removesuffix("s"), _MAKERS.sub("", want))):
        if hit := bare.get(said) or bare.get(also.get(said, "")):
            return hit, apps[hit]
    by_lower = {n.lower(): n for n in apps}
    starts = [n for low, n in by_lower.items() if low.startswith(want + " ") or low.endswith(" " + want)]
    if len(starts) == 1:
        return starts[0], apps[starts[0]]
    names = _spoken(apps, ordinary=True)
    if close := difflib.get_close_matches(want, names, n=1, cutoff=0.84):  # "Photoshop" is not Photos
        return names[close[0]], apps[names[close[0]]]
    raise LookupError(f"no app called “{name}” is installed")


def _spoken(apps: dict[str, Path], ordinary: bool = False) -> dict[str, str]:
    """Everything an installed app may be called, longest first."""
    short = ALSO | (_ORDINARY if ordinary else {})
    names = {s: full for s, full in short.items() if full in apps} | {n.lower(): n for n in apps}
    return dict(sorted(names.items(), key=lambda n: -len(n[0])))


def names_of(app: str, apps: dict[str, Path]) -> list[str]:
    """What this app may be called, longest first."""
    return [said for said, name in _spoken(apps, ordinary=True).items() if name == app]


def names_in(text: str, apps: dict[str, Path]) -> list[str]:
    """The apps that a short answer names, such as "WhatsApp, please"."""
    found = [name for said, name in _spoken(apps, ordinary=True).items() if re.search(rf"\b{re.escape(said)}\b", text, re.I)]
    if not found:
        try:
            found = [find(re.sub(r"^\W*(?:in|on|with|use|the|open|please|i mean|i meant) |[ ,]*please\W*$|[.!?]+$", "", text,
                                 flags=re.I), apps)[0]]
        except LookupError:
            pass
    return list(dict.fromkeys(found))


_VERB = (r"(?:create|make|write|take|add|type|search|find|look|play|send|show|turn|click|press|start|set|open|go|read|check"
         r"|put|paste|draw|calculate|tell|delete|change|rename)\b")


NAMING = r" +(?:called|named|titled|saying|that says)\b"  # "in Obsidian called Ideas"


def meant(request: str, apps: dict[str, Path]) -> str | None:
    """The app a request is to be done in: "change the title to Today in Obsidian" and "open Obsidian and ..." say it.

    Otherwise only at the end of a phrase, because app names are ordinary words too: "in notes 3 to 5" is not about Notes.
    """
    opened = re.match(r"\W*(?:(?:ok|okay|hey|please|now|can you|could you)[ ,]+)*"
                      r"(?P<how>open|launch|start|go to|switch to|bring up|use|in|on)(?: up)? (?:the |my )?(?P<rest>.+)",
                      request, re.I | re.S)
    if opened:
        for low, name in _spoken(apps, ordinary=opened["how"].lower() not in {"in", "on", "use"}).items():
            if re.match(rf"{re.escape(low)}(?: app)?(?:[ ,]*(?:,|\band\b|\bthen\b)| +{_VERB})", opened["rest"], re.I):
                return name
    found = None
    for low, name in _spoken(apps).items():
        m = re.search(rf"\b(?:in|on|using|inside) (?:the |my )?{re.escape(low)}(?: app)?"
                      rf"(?= *(?:$|[,.;!?]|\band\b|\bthen\b)|{NAMING})", request, re.I)
        if m and (found is None or len(low) > len(found[0])):
            found = low, name
    return found[1] if found else None


_EXTRA = r"(?:[ ,]+(?:for me|now|right now|please|too|as well|again|completely|entirely|at once|thanks|thank you))*[\s.!?]*$"
_CLOSE = re.compile(
    r"^\W*(?:(?:ok|okay|hey|please|now|then|and|also|can you|could you|will you|i want to|i want you to|i'd like to|let's"
    r"|just)[ ,]+)*(?P<how>close|quit|exit|shut|kill|end|turn off|get rid of)(?: down| out of| out| off)?\s+(?P<what>.+?)"
    + _EXTRA, re.I)
_KIND = re.compile(r" (?:(?:web )?browser|app|application|program)$", re.I)
_SOUNDS = {"Music", "TV", "Clock", "Phone", "Home"}  # "turn off the music" is about the sound


def to_close(request: str, apps: dict[str, Path]) -> tuple[list[str], str]:
    """The apps that a request asks to close, and what it asks for after that: "close Chrome and open Notes"."""
    m = _CLOSE.match(request.replace("’", "'"))
    if m is None:
        return [], ""
    what = re.sub(r"^(?:all )?(?:(?:of|the|my) )*(.+?) windows$", r"\1", m["what"], flags=re.I)
    found: list[str] = []
    parts = re.split(r"(\s*,\s*(?:and then |and |then )?|\s+(?:and then|and|then)\s+)", what)
    for n in range(0, len(parts), 2):
        said = re.sub(_EXTRA, "", re.sub(r"^(?:(?:all|the|my|this|that) )+", "", parts[n].strip(), flags=re.I), flags=re.I)
        name = _called(said, apps)
        if name is None and found:
            return found, "".join(parts[n:]).strip()
        if name is None or m["how"].lower() == "turn off" and name in _SOUNDS:
            return [], ""
        found.append(name)
    return list(dict.fromkeys(found)), ""


def window_of(request: str, apps: dict[str, Path]) -> str | None:
    """The app of which one window is to be closed, and not the app itself."""
    m = _CLOSE.match(request.replace("’", "'"))
    name = re.fullmatch(r"(?:(?:the|my|this|that) )?(.+?) window", m["what"], re.I) if m else None
    return _called(name[1], apps) if name else None


def _called(said: str, apps: dict[str, Path]) -> str | None:
    """The app of exactly this name, and nothing that is only like it, because closing the wrong one is no fun."""
    names = {_bare(n): full for n, full in reversed(_spoken(apps).items())}
    return names.get(_bare(said)) or names.get(_bare(_KIND.sub("", said)))


# Things that are made in one app, whatever is open now. The first that is installed counts.
_MADE_IN = [(re.compile(said, re.I), app) for said, app in (
    (r"\bstick(?:y|ie)(?: notes?)?\b|\bpost-?its?\b", "Stickies"),
    (r"^(?:please )?remind me\b|\b(?:a|another|new) reminder\b|\bmy reminders\b", "Reminders"),
    (r"\b(?:set|start|create|add) (?:an?|another|the) (?:[\w-]+ ){0,3}(?:timer|alarm|stopwatch)\b", "Clock"),
    (r"\b(?:add|create|make|schedule) (?:an?|another|the) (?:new )?(?:calendar |all-day )?(?:event|appointment)\b"
     r"|\bmy (?:calendar|schedule)\b", "Calendar"),
    (r"\bthe (?:weather|forecast)\b", "Weather"),
)]


def made_in(request: str, apps: dict[str, Path]) -> str | None:
    return next((app for said, app in _MADE_IN if app in apps and said.search(request)), None)


_POINTS = re.compile(r"\b(?:this|these|that|those|here|it|them|the (?:first|second|third|fourth|fifth|next|last|previous|top"
                     r"|bottom|other|same|selected|current))\b", re.I)
_ON_SCREEN = re.compile(
    r"^\W*(?:(?:please|now|then|and|can you|could you)[ ,]+)*(?:click|tap|press|hit|scroll|select|highlight|skip|close"
    r"|dismiss|accept|decline|next|previous|go (?:back|forward|up|down|to the)|zoom|submit|reply|answer|bold|underline"
    r"|italic|undo|delete|remove|fix|correct|rename|mark|like|dislike|subscribe|follow|pause|resume|continue|type|fill|paste|copy"
    r"|cut|drag|move|tick|untick|check|uncheck|sort|filter|expand|collapse|log in|sign in|turn (?:on|off) (?:the )?"
    r"(?:subtitles|captions|autoplay)|read|summari[sz]e|translate|explain|(?:change|make|set|edit|put|write) (?:the|its)"
    r"|(?:add|insert|write) (?:an?|another|some) (?:\w+ )?"
    r"(?:line|title|heading|paragraph|sentence|row|column|slide|comment)s?)\b", re.I)


_FROM_HERE = re.compile(r"^\W*(?:(?:please|now|can you|could you)[ ,]+)*"
                        r"(?:copy|cut|share|save|drag|move|send|forward|take)\b"
                        r"[^,]*?\b(?:this|these|that|those|it|selected|selection|everything|all)\b", re.I)


def starts_here(request: str) -> bool:
    """ "Copy this and paste it in Notes" begins in the app in front, and goes to the one it names later."""
    return bool(_FROM_HERE.search(request))


def about_screen(request: str) -> bool:
    """Is it about what is open now? Then it stays in the app in front."""
    return bool(_ON_SCREEN.search(request) or _POINTS.search(request))


def was_named(app: str, request: str) -> bool:
    """Did the user say this app's name? "chrome" is enough for Google Chrome, "google" is not."""
    said = request.lower()
    names = [app.lower(), *(short for short, full in (ALSO | _ORDINARY).items() if full.lower() == app.lower())]
    names += [w for w in app.lower().split() if len(w) > 3 and w not in {"google", "microsoft", "adobe", "apple", "system"}]
    return any(re.search(rf"\b{re.escape(n)}\b", said) for n in names if n)
