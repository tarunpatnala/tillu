"""Several requests under one name: "when I say morning, open Chrome, Obsidian and Gmail".

A routine is a list of requests in the user's own words, in a file that anyone can read and change. Running one is the same
as saying them one after the other, so everything that Tillu checks and asks about for a request holds here too.
"""

from __future__ import annotations

import difflib
import json
import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import questions, web
from .quick import CONTINUE, STOP, normalise

MOST = 12  # steps. More is a program and no routine
_HEADER = """# Tillu's routines. Each step is a request, just as you would say it.
# You can change this file. When you save or change a routine by voice, Tillu writes all of it anew, without your comments.
"""
_EXAMPLE = """# "morning" = [
#     "open Chrome",
#     "open Obsidian",
#     "set the volume to 30",
# ]
"""


class Routines:
    """The routines in a file, or in memory without one. It is read each time, because you may have changed it."""

    def __init__(self, path: Path | None = None):
        self.path, self._all = path, {}

    def all(self) -> dict[str, list[str]]:
        """Raises ValueError with a reason when the file cannot be read."""
        if self.path is None or not self.path.exists():
            return dict(self._all) if self.path is None else {}
        try:
            data = tomllib.loads(self.path.read_text())
        except tomllib.TOMLDecodeError as e:
            raise ValueError(f"There is a mistake in {self.path}: {e}") from e
        for name, steps in data.items():
            if not isinstance(steps, list) or not all(isinstance(s, str) and s.strip() for s in steps):
                raise ValueError(f"There is a mistake in {self.path}: {name} has to be a list of requests in quotes")
        return {tidy(name): steps for name, steps in data.items()}

    def names(self) -> list[str]:
        """Also of a file with a mistake in it, so that asking for one of them says what is wrong."""
        try:
            return list(self.all())
        except ValueError:
            text = self.path.read_text(errors="replace")
            return [tidy(n) for n in re.findall(r"^\s*[\"']?([^\"'=#\n\[]+?)[\"']?\s*=", text, re.M)]

    def put(self, name: str, steps: list[str]) -> None:
        """Save a routine, or delete it with no steps."""
        every = self.all() | {name: steps}
        every = {n: every[n] for n in every if every[n]}
        if self.path is None:
            self._all = every
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        texts = [f"{_quoted(n)} = [\n" + "".join(f"    {_quoted(s)},\n" for s in every[n]) + "]\n" for n in every]
        new = self.path.with_suffix(".new")  # a full disk must not cost you the routines you have
        new.write_text("\n".join([_HEADER, *texts]))
        new.replace(self.path)

    def file(self) -> Path:
        """The file to open for you, with an example in it when there is none yet."""
        if not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(f"{_HEADER}\n{_EXAMPLE}")
        return self.path


def _quoted(text: str) -> str:
    return json.dumps(text, ensure_ascii=False).replace("\x7f", "\\u007f")


@dataclass(frozen=True)
class Command:
    """What a request asks about routines. `what` is the verb: run, list, show, define, save, add and so on."""

    what: str
    name: str = ""
    text: str = ""  # the steps to add or to define, as they were said, or the new name
    last: int = 0  # for save: how many of the last requests, 0 when it does not say
    plain: bool = True  # it says "routine", so nothing else can be meant
    first: bool = False  # for add: before the other steps


_POLITE = r"\W*(?:(?:ok|okay|hey|please|now|then|and|can you|could you|i want you to|from now on)[ ,]+)*"
_AFTER = r"(?P<after> routine)?[ .!?]*"
_NAME = r"[\"“']?(?P<name>[\w'’ -]{2,40}?)[\"”']?"
_MY = r"(?:(?:the|my|a|an|new|another|your) )*"
_VERBS = ("open|close|quit|start|launch|go to|visit|play|pause|search|look up|find|show|turn|switch|set|create|make|add"
          "|write|type|take|send|mute|unmute|lock|empty|remind|read|check|tell|click|press|scroll|run|do|log|call|message"
          "|put|bring")
# These begin a request of their own. The others may go on with it: "go to YouTube and play lofi".
_ANEW = re.compile(r"(?:please )?(?:open|close|quit|start|launch|go to|visit|turn|switch|set|create|make|mute|unmute|lock"
                   r"|empty|take|remind|run)\b", re.I)
_STARTS = re.compile(rf"(?:please )?(?:{_VERBS})\b", re.I)
_GO = re.compile(r"(?:please )?go to\b", re.I)
_THERE = re.compile(r"(?:please )?(?:open|start|launch|go to|visit|switch to)\b", re.I)
_YOU = r"(?:you (?:should|have to|need to|must) |i want you to |please |then )*"
_WHEN = re.compile(rf"{_POLITE}(?:when(?:ever)?|if|every time) i (?:say|tell you)[ ,:]+{_NAME}(?:[ ,:.]+)"
                   rf"{_YOU}(?P<text>(?:{_VERBS})\b.+)", re.I | re.S)
_CREATE = re.compile(
    rf"{_POLITE}(?:let's )?(?:create|make|add|save|set up|start|build|define|i want|i need|i'd like)(?: me)? {_MY}"
    r"(?:(?P<before>(?!.* to (?:a|the|my) routine)[\w'’-]+(?: [\w'’-]+){0,2}) )?routine"
    rf"(?:,? (?:called|named|for) (?:my )?{_NAME})?(?: ?[,:]+ *(?P<a>.+)"
    r"|,? (?:that|which|to|and)(?: it)?(?: should| will| can)? (?P<b>.+)|(?= *[.!?]*$)[ .!?]*)", re.I | re.S)
_SAVE = re.compile(
    rf"{_POLITE}(?:save|remember|keep|store) (?:this|that|it|these|those|all (?:of )?(?:this|that)|(?:this|that) routine"
    r"|what (?:i|we|you)(?: just)? did|(?:the|my) (?:last|previous) (?P<last>\w+)"
    r"(?: (?:things?|requests?|steps?|commands?|ones?))?)"
    rf"(?: as| under the name| under)(?P<routine> {_MY}?routine(?: called| named)?)?(?: {_MY}{_NAME})?{_AFTER}", re.I)
_ADD = re.compile(rf"{_POLITE}add (?P<text>.+) (?:(?:to|at) the (?:end|(?P<first>start|beginning|top)) of|to) "
                  rf"{_MY}{_NAME}{_AFTER}", re.I | re.S)
_RENAME = re.compile(rf"rename {_MY}{_NAME}(?: routine)?(?: to| as| into) {_MY}(?P<new>[\w'’ -]{{2,40}}?)(?: routine)?")
_HOW = re.compile(rf"(?:change|edit|update|fix) {_MY}(?:{_NAME} )?routines?")
_REMOVE = re.compile(rf"{_POLITE}(?:remove|delete|take) (?P<text>.+?) (?:out of|from) {_MY}{_NAME}{_AFTER}", re.I | re.S)
_DELETE = re.compile(rf"(?:delete|remove|forget) {_MY}(?:routine (?:called |named )?)?{_NAME}(?P<after> routine)?")
_LIST = re.compile(r"(?:what|which)(?: are)? (?:my )?routines(?: (?:do i|do you|have you|did i) (?:have|know|got|saved?))?"
                   r"(?: there)?|(?:list|show|show me|tell me|read) (?:all )?(?:of )?(?:my|the) routines|(?:my )?routines")
_SHOW = re.compile(r"(?:what does|what will|what's in|what is in|show me|show|what happens (?:when i say|in))"
                   rf" {_MY}{_NAME}(?P<after> routine)?(?: do)?")
_RUN = re.compile(rf"(?:(?P<how>run|start|do|begin|time for|play|open|launch|go with) )?{_MY}{_NAME}"
                  r"(?P<after> routine| mode| time)?(?: (?:now|please|for me|again))*")
_COUNTS = {w: n for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}


def understand(request: str, names: list[str]) -> Command | None:
    """What this asks about routines, or None when it is about something else. `names` are those that exist."""
    said = normalise(request)
    if _LIST.fullmatch(said):
        return Command("list")
    if tidy(said) in names:
        return Command("run", tidy(said))
    m = _RUN.fullmatch(said)  # "movie time" may be all of the name
    if m and (name := known(m["name"] + (m["after"] or ""), names) or known(m["name"], names)):
        if m["how"] not in {"play", "open", "launch"} or m["after"]:  # "open music" is about the app
            return Command("run", name)
    if m := _WHEN.fullmatch(request.strip()):
        return Command("define", tidy(m["name"]), m["text"].strip())
    if m := _SAVE.fullmatch(request.strip()):
        last = (m["last"] or "").lower()
        many = _COUNTS.get(last) or (int(last) if last.isdigit() else int(last in {"thing", "request", "step", "command"}))
        plain = bool(m["routine"] or m["after"] or "routine" in said)
        return Command("save", tidy(m["name"] or ""), last=many, plain=plain) if plain or m["name"] else None
    if (m := _ADD.fullmatch(request.strip())) and (name := known(m["name"], names)):
        return Command("add", name, m["text"].strip(), plain=bool(m["after"]), first=bool(m["first"]))
    if (m := _REMOVE.fullmatch(request.strip())) and (name := known(m["name"], names)):
        return Command("remove", name, m["text"].strip(), plain=bool(m["after"]))
    if m := _CREATE.fullmatch(request.strip()):
        name = tidy(m["name"] or m["before"] or "")
        text = m["a"] or _as_order(m["b"] or "")
        return Command("define", name, text.strip())
    if (m := _SHOW.fullmatch(said)) and (name := known(m["name"], names)):
        return Command("show", name)
    if (m := _RENAME.fullmatch(said)) and (name := known(m["name"], names)):
        return Command("rename", name, tidy(m["new"]), plain="routine" in said)
    if m := _HOW.fullmatch(said):
        return Command("how", known(m["name"] or "", names) or "")
    if (m := _DELETE.fullmatch(said)) and (name := known(m["name"], names)):
        return Command("delete", name, plain="routine" in said)
    return None


def tidy(name: str) -> str:
    """ "My Morning routine" is morning."""
    name = " ".join(name.lower().replace("’", "'").split()).strip(" .!?,:;\"“”")
    return re.sub(r"^(?:(?:the|my|a) )+| (?:routine|mode)$|^routine$", "", name).strip(" '-")


def known(said: str, names: list[str]) -> str | None:
    """The routine of this name. A long name may be misheard a little: "mourning"."""
    said = tidy(said)
    if said in names:
        return said
    long = [n for n in names if len(n) > 5 and n.count(" ") == said.count(" ")]
    near = difflib.get_close_matches(said, long, n=1, cutoff=0.85)
    return near[0] if near else None


def unusable(name: str, is_command: Callable[[str], bool]) -> bool:
    """Would saying this name do something else already?"""
    return not re.search(r"[^\W\d_]{2}", name) or name in STOP | CONTINUE or bool(_LIST.fullmatch(name)) or is_command(name)


def _as_order(text: str) -> str:
    """ "Opens Chrome and plays music" said as an order: "open Chrome and play music"."""
    return re.sub(rf"\b({_VERBS})e?s\b", r"\1", text, flags=re.I) if re.match(rf"(?:{_VERBS})e?s\b", text, re.I) else text


_BREAK = re.compile(r"(\s*[,;]\s*(?:and then |and |then )?|\s+(?:and then|and|then)\s+|\s*\n+\s*|(?<=[a-z0-9])\. +)",
                    re.I)


def split(text: str, is_command: Callable[[str], bool]) -> list[str]:
    """The single requests in "open Chrome, Obsidian and Gmail and play some jazz".

    "And" can also be inside of one: "create a note called Shopping and add milk", "open Slack and go to the general
    channel". So the longest piece that is a command counts as one, unless something new begins in it, and what is no command
    alone goes on with the app or the page that was opened before.
    """
    pieces = _BREAK.split(text.strip().strip(".!?,; "))
    steps: list[str] = []
    verb = "open"  # for names in a list without one
    n = 0
    while n < len(pieces):
        for end in range(len(pieces), n, -2):
            whole = "".join(pieces[n:end]).strip()
            begins = [k for k in range(n + 2, end, 2) if _ANEW.match(pieces[k])]
            if begins and not (begins == [n + 2] and _in_browser(pieces[n], pieces[n + 2])):
                continue
            if not _STARTS.match(whole) and verb and is_command(f"{verb} {whole}"):
                whole = f"{verb} {whole}"
            elif not is_command(whole):
                continue
            steps.append(whole)
            break
        else:
            end, whole = n + 1, pieces[n].strip()
            goes_on = not _STARTS.match(whole) or steps and _THERE.match(steps[-1]) and (
                not _ANEW.match(whole) or _GO.match(whole))  # "go to the general channel" of the app just opened
            if steps and goes_on:
                steps[-1] += f"{pieces[n - 1]}{whole}"
            else:
                steps.append(whole)
        if started := _STARTS.match(steps[-1]):
            verb = re.sub(r"^please ", "", started[0], flags=re.I)
        n = end + 1
    return [s for s in steps if s]


def _in_browser(first: str, second: str) -> bool:
    """ "Open Safari, go to YouTube": the browser is part of the request."""
    place = web.visit(normalise(f"{first} and {second}"))
    return place is not None and bool(place.browser)


def picked(answer: str, steps: list[str]) -> list[str] | None:
    """The requests that an answer means: "all of them", "the last two", "just Chrome". None when it says neither."""
    said = answer.lower()
    if re.search(r"\b(?:except|without|but|not)\b", said):
        return None
    if questions.yes(answer) or re.search(r"\b(?:all|both|everything|every one)\b", said):
        return steps
    words = re.findall(r"[a-z0-9]+", said)
    ordinary = {*_VERBS.split("|"), *_COUNTS, "the", "and", "only", "just", "last", "first", "to", "for", "in", "on", "of"}
    named = set(words) - ordinary
    if by_name := [s for s in steps if named & set(re.findall(r"[a-z0-9]+", s.lower()))]:
        return by_name
    many = [_COUNTS.get(w) or int(w) for w in words if w in _COUNTS or w.isdigit()]
    count = many[0] if many else 1
    if len(many) > 1 or not 0 < count <= len(steps):
        return None
    if "first" in words:
        return steps[:count]
    return steps[-count:] if "last" in words or many else None
