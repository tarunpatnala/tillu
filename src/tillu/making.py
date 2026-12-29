"""New notes, reminders, events and folders: "create a sticky note saying buy milk".

A small model writes into the note that is open, or says "done" because it sees one. The way to a new one is the same in all
of these apps, so it needs no model. Only plain requests are understood here, anything else is left to the model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import apps


@dataclass(frozen=True)
class New:
    app: str
    what: str  # as the user is told
    keys: tuple[str, ...] = ("cmd", "n")
    text: str = ""  # what to write into it, in the user's own words
    enter: bool = False  # press Return to finish it
    rest: str = ""  # what is left to do then, for the model
    folder: str = ""  # where a folder goes, "" for the one that is open
    timed: bool = False  # the text has a time that Reminders has to be told apart


# word said: (app, name for the user, keys, Return at the end)
_KINDS = {
    "sticky note": ("Stickies", "sticky note", ("cmd", "n"), False),
    "note": ("Notes", "note", ("cmd", "n"), False),
    "reminder": ("Reminders", "reminder", ("cmd", "n"), True),
    "event": ("Calendar", "event", ("cmd", "n"), True),
    "folder": ("Finder", "folder", ("cmd", "shift", "n"), True),
}
_WORDS = {"sticky note": r"stick(?:y|ie)(?: notes?)?|post-?it(?: notes?)?", "note": "note",
          "reminder": r"reminder|to-?do|to do|task", "event": r"(?:calendar )?(?:event|entry)|appointment",
          "folder": "folder"}
_KIND = "|".join(f"(?P<{name.replace(' ', '_')}>{said})" for name, said in _WORDS.items())
_POLITE = r"\W*(?:(?:ok|okay|hey|please|now|then|and|can you|could you|i want to|i need to|let's)[ ,]+)*"
_MAKE = r"(?:create|make|add|start|write|take|leave|put|jot down|set up|set|open(?= (?:an? |another )?new)|new)"
_CALLED = r"(?:called|named|titled|with the (?:title|name))"
_SAYING = r"(?:saying|that says|which says|with the (?:text|words)|reading)(?: that)?"
NAMED = rf"\b(?:{_CALLED}|{_SAYING})\b"  # where its text begins
_NEW = re.compile(
    rf"{_POLITE}(?:{_MAKE} )?(?:me )?(?:(?:an?|another|one|the) )?(?:(?:new|quick|short|little|empty|blank) )*(?:{_KIND})\b"
    rf"(?P<place>(?: (?:in|on|to) (?:the |my )?(?:calendar|desktop|downloads|documents)(?: folder)?)?)"
    rf"(?P<when> (?:for |on |at )?(?:today|tonight|tomorrow|(?:next |on )?\w+day|at \d)\b.*?(?= {_CALLED}))?"
    rf"(?:\s*[:,]?\s*(?P<how>(?:{_CALLED}|{_SAYING}|that|to|for)\b|:)\s*[:,]?\s*(?P<text>.+?))?[\s.!]*", re.I | re.S)
_REMIND = re.compile(rf"{_POLITE}remind me (?:to |about |that |of )?(?P<text>.+?)[\s.!]*", re.I | re.S)
_NOTE_THAT = re.compile(rf"{_POLITE}(?:note|note down|make a note of|take note)(?: that| of|:)? (?P<text>.+?)[\s.!]*",
                        re.I | re.S)
_SCHEDULE = re.compile(rf"{_POLITE}(?:schedule|put in my calendar|add to my calendar) (?:an? |the )?(?P<text>.+?)[\s.!]*",
                       re.I | re.S)
# After "open Stickies and", where there is nothing else to write on than a new one.
_WRITE = re.compile(rf"{_POLITE}(?:write|type|note|jot|put)(?: down)?:? (?P<text>.+?)[\s.!]*", re.I | re.S)
_ADD_TO = re.compile(rf"{_POLITE}(?:add|put) (?P<text>.+?) (?:to|on|in|into) (?:the |my )"
                     r"(?P<list>calendar|schedule|reminders|to-?do list|to do list)[\s.!]*", re.I | re.S)
# "about" asks for a text to be made up, and "this" for one that is on the screen.
_MADE_UP = re.compile(r"\b(?:about|summar\w+|poem|story|joke|based on)\b|^(?:this|that|it|these|those|what)\b"
                      r"|\bthis (?:page|video|text)\b", re.I)
_NEXT = re.compile(r"[ ,]+(?:and then|and|then) (?P<rest>(?:add|write|put|type|open|set|send|close|make|pin|share|move"
                   r"|go to|turn|format|change) .+)$", re.I | re.S)
_BODY = re.compile(r"(?:add|write|put|type)(?: in| down)? (?P<text>.+)", re.I | re.S)
_LIST = re.compile(r"(?:an? |my |the )?(?P<title>(?:[\w-]+ ){0,3}list)(?: with| of|:) (?P<items>.+)", re.I | re.S)
_TIME = re.compile(r"\b(?:today|tonight|tomorrow|(?:mon|tues|wednes|thurs|fri|satur|sun)day|noon|midnight|at \d"
                   r"|\d ?[ap]\.?m\b|in (?:an?|\d+|two|three|five|ten|twenty|thirty) (?:minute|hour|day|week)s?)", re.I)
FOLDERS = {"desktop": "Desktop", "downloads": "Downloads", "documents": "Documents"}


def new(request: str, have: dict[str, Path], front: str = "") -> New | None:
    """What a request asks to make, or None when that is not plain."""
    said, app = _without_app(request.strip(), have)
    text, how, place, kind = "", "", "", ""
    if m := _REMIND.fullmatch(said):
        kind, text, how = "reminder", m["text"], "to"
    elif m := _ADD_TO.fullmatch(said):
        kind, text, how = "event" if m["list"].lower() in {"calendar", "schedule"} else "reminder", m["text"], "called"
    elif m := _SCHEDULE.fullmatch(said):
        kind, text, how = "event", m["text"], "called"
    elif m := _NEW.fullmatch(said):
        kind = next(name for name in _KINDS if m[name.replace(" ", "_")])
        text, how, place = (m["text"] or "") + (m["when"] or ""), (m["how"] or "").lower(), m["place"].lower()
        if how == "to" and re.search(rf"\b{_SAYING}\b", text, re.I):  # "a note to Sam saying thanks" is a message
            return None
        if not text and not re.search(r"\b(?:new|another|an?|empty|blank)\b", said, re.I):  # "open the note"
            return None
    elif m := _NOTE_THAT.fullmatch(said):
        kind, text, how = "note", m["text"], "that"
    elif app in {"Stickies", "Notes"} and said != request.strip() and (m := _WRITE.fullmatch(said)):
        kind, text, how = "sticky note" if app == "Stickies" else "note", m["text"], "saying"
        if items := _LIST.fullmatch(text):  # "a shopping list with milk and eggs"
            text = f"{items['title'][0].upper()}{items['title'][1:]}\n{items['items'][0].upper()}{items['items'][1:]}"
    if not kind or _MADE_UP.search(text):
        return None
    usual, name, keys, enter = _KINDS[kind]
    if kind == "note" and (app or front) in {"Obsidian", "Stickies"}:
        usual = app or front
    if app and app != usual:  # such as a note in Word, which works in its own way
        return None
    if usual not in have:
        return None
    rest = ""
    if re.match(rf"{_CALLED}$", how) and (more := _NEXT.search(text)):
        text, rest = text[:more.start()], more["rest"]
    if kind == "note" and re.match(rf"{_CALLED}$", how):  # its first line is its title
        both = re.split(rf"[ ,]+(?:and )?{_SAYING}\s*[:,]?\s+", text, maxsplit=1, flags=re.I)
        if len(both) == 1 and (body := _BODY.fullmatch(rest)) and not _MADE_UP.search(body["text"]):
            both, rest = [text, body["text"]], ""
        text = "\n".join(part[0].upper() + part[1:] for part in both)
    if kind == "event" and not (text and _TIME.search(text)):  # Calendar takes the time from the words
        return None
    text = re.sub(r"^[\"“](.+)[\"”]$", r"\1", text.strip(" ,"), flags=re.S)
    where = ""
    if kind == "folder":
        in_text = re.search(rf" (?:on|in) (?:the |my )?({'|'.join(FOLDERS)})(?: folder)?$", text, re.I)
        text = text[:in_text.start()] if in_text else text
        named = in_text[1].lower() if in_text else place
        where = next((folder for word, folder in FOLDERS.items() if word in named), "")
    elif text:
        text = text[0].upper() + text[1:]
    timed = kind == "reminder" and has_time(text)
    return New(usual, name, keys, text, enter and bool(text) and not timed, rest, where, timed)


def has_time(text: str) -> bool:
    return _TIME.search(text) is not None


def has_no_time(request: str, have: dict[str, Path]) -> bool:
    """Is this an event that does not say when? Then "at 3" would complete it."""
    if new(request, have) is not None:
        return False
    made = new(f"{request.rstrip(' .!')} at 3", have)
    return made is not None and made.what == "event"


def _without_app(request: str, have: dict[str, Path]) -> tuple[str, str]:
    """The request without "open Notes and" at the start and "in Notes" at the end, and the app that these name."""
    app = apps.meant(request, have)
    if app is None:
        return request, ""
    names = "|".join(re.escape(n) for n in apps.names_of(app, have))
    start = re.compile(rf"^{_POLITE}(?:open|launch|start|go to|switch to|bring up|use|in|on)(?: up)? (?:the |my )?"
                       rf"(?:{names})(?: app)?[ ,]*(?:and then|and|then)?[ ,]+", re.I)
    end = re.compile(rf",? (?:in|on|using|inside) (?:the |my )?(?:{names})(?: app)?(?=[\s.!]*$|{apps.NAMING})", re.I)
    return end.sub("", start.sub("", request, count=1), count=1), app

