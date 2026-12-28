"""What Tillu has to ask before it can start, and what the answers mean.

A small model does not notice that something is missing: it lets "book a flight" pass and makes the rest up. So the usual
gaps are known here. Each is asked about once, in a few words.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import apps

_A = r"(?:an?|another|one|the|my|new|quick|short|some) "
# request, without what is missing: (the question, the request once it is answered). \g<..> are parts of the request.
_GAPS = [(re.compile(said), question, whole) for said, question, whole in (
    (rf"(?:(?:set|start|create|make) )?(?:{_A})*timer", "For how long?", "set a timer for {}"),
    (rf"(?:(?:set|create|make) )?(?:{_A})*alarm", "For what time?", "set an alarm for {}"),
    (r"remind me(?P<when> (?:today|tonight|tomorrow|at .+|in .+|on \w+day))?", "What should I remind you of?",
     "remind me to {}{when}"),
    (rf"(?P<verb>send|write|draft|compose) (?:{_A})*(?P<what>message|text|text message|e-?mail|mail|letter)",
     "Who is it for?", "{verb} a {what} to {}"),
    (rf"(?:(?:create|make|add|start) )?(?:{_A})*folder(?P<where> (?:on|in) .+)?", "What should the folder be called?",
     "create a folder called {}{where}"),
    (rf"(?:add|create|make|schedule|set up|put in) (?:{_A})*(?:calendar )?(?:event|appointment|meeting)"
     r"(?: (?:to|in) my calendar)?", "What is it, and when?", "add an event called {}"),
    (r"(?:search|google|look up|look something up|find something)(?: for)?(?: something)?", "What should I search for?",
     "search for {}"),
    (r"(?:open|launch|start)(?: something| an app| some app)?", "What should I open?", "open {}"),
    (r"(?:play|watch) (?:something|a video|a song|a movie|a film)", "What should I play?", "play {}"),
    (r"rename (?P<what>it|this|that|(?:this|that|the) \w+)", "What should the new name be?", "rename {what} to {}"),
    (r"change (?P<what>(?:the|this|its|my) (?:title|name|subject|heading|date|time|status))", "To what?",
     "change {what} to {}"),
    (r"translate(?P<what> (?:it|this|that|(?:this|that|the) \w+))?", "Into which language?", "translate{what} into {}"),
    (r"type(?: something)?(?: here)?", "What should I type?", "type {}"),
    (r"(?P<verb>call|ring|phone|message|text)(?: someone| somebody)?", "Who?", "{verb} {}"),
    (r"(?:calculate|work out|do a sum)(?: something)?", "What should I work out?", "calculate {}"),
    (r"book (?:me )?(?:an?|the|some|my) (?P<what>flight|hotel|table|taxi|cab|ticket|train|room|appointment)s?",
     "Where, and when?", "book a {what}: {}"),
    (r"(?P<verb>buy|order|get)(?: me)?(?: some| the)? (?P<what>tickets?|food|groceries|something)",
     "What exactly, and from where?", "{verb} {what}: {}"),
    (r"pay (?P<what>(?:the|my|this) bills?)", "Which one, and where do I find it?", "pay {what}: {}"),
    (r"(?:do|play) (?:the usual|it like last time)|set it up like last time",
     "I don't remember earlier tasks. What should I do?", "{}"),
    (r"(?:open|show me|find) (?P<what>(?:the|that|my) (?:document|doc|file|folder|note|page|website|site|pdf|picture"
     r"|photo))", "Which one?", "open {what} {}"),
)]
# "Him" is somebody that only the user knows. "Her" can also be a part of "her e-mail".
_WHO = re.compile(r"\b(?:to|call|ring|phone|message|text|e-?mail|tell|ask|invite) (?P<who>him|her|them)"
                  r"(?=$|[ ,.](?!\w+['’]s\b))")
_YES = re.compile(r"(?:yes|yeah|yep|yup|sure|ok|okay|right|correct|exactly|of course|please|go on|go ahead|carry on|continue"
                  r"|keep going|do it|that's right|please do|avunu|haan|ha)(?:[ ,.!].*)?")
_NO = re.compile(r"(?:no|nope|nah|not that|wrong|neither|none)(?:[ ,.!]+(?P<rest>.+))?")
_ORDER = {w: n for n, words in enumerate(("one first 1 1st", "two second 2 2nd", "three third 3 3rd", "four fourth 4 4th",
                                           "five fifth 5 5th", "six sixth 6 6th"), 1) for w in words.split()}


def missing(request: str, chatting: bool = False) -> tuple[str, str] | None:
    """The question to ask first, and the request with {} where the answer goes. `request` is normalised.

    With `chatting` a conversation is open, and "tell them I'm late" is for the people in it.
    """
    for said, question, whole in _GAPS:
        if m := said.fullmatch(request):
            for name, value in m.groupdict().items():
                whole = whole.replace(f"{{{name}}}", (value or "").replace("{", "(").replace("}", ")"))
            return question, whole
    if not chatting and (m := _WHO.search(request)) and not re.search(r"\b(?:and|then) \w+", request[:m.start()]):
        at = m.start("who")
        return f"Who do you mean by “{m['who']}”?", f"{request[:at]}{{}}{request[m.end('who'):]}"
    return None


def yes(answer: str) -> bool:
    return _YES.fullmatch(_plain(answer)) is not None


def no(answer: str) -> str | None:
    """None when it is not a no. What follows it, such as "no, open Notes", or "" when nothing does."""
    m = _NO.fullmatch(_plain(answer))
    return m and (m["rest"] or "")


def _plain(answer: str) -> str:
    return " ".join(answer.lower().replace("’", "'").split()).strip(" .!?,")


def number(answer: str, most: int) -> int | None:
    """Which of `most` things "the second one", "number two" or "the last" means, from 1."""
    words = re.findall(r"[a-z0-9]+", answer.lower())
    if "last" in words or "bottom" in words:
        return most
    if "top" in words:
        return 1
    found = {_ORDER[w] for w in words if w in _ORDER and w != "one"}  # "one" is no number in "the good one"
    if not found and re.fullmatch(r"(?:it's |it is )?(?:number |the )?one(?: please)?", _plain(answer)):
        found = {1}
    return n if len(found) == 1 and (n := found.pop()) <= most else None


@dataclass(frozen=True)
class Job:
    """Something that several apps can do."""

    setting: str  # where the preferred app is kept
    said: re.Pattern
    apps: tuple[str, ...]


JOBS = [Job(setting, re.compile(said, re.I), names) for setting, said, names in (
    ("note_app", r"(?<!sticky )\bnotes?\b(?! (?:app|to self))",
     ("Notes", "Obsidian", "Bear", "Notion", "Evernote", "Craft")),
    ("message_app", r"\b(?:send|write|draft) (?:\w+ )?(?:(?:an?|another|new|quick|short) )*(?:text |chat )?"
                    r"(?:message|text)\b|^\W*(?:please )?(?:text|message) (?!this|that|it\b|on\b|in\b)\w",
     ("Messages", "WhatsApp", "Telegram", "Signal", "Slack", "Microsoft Teams", "Discord", "Messenger")),
    ("mail_app", r"\b(?:send|write|draft|compose|check|read|open) (?:(?:an?|another|my|the|new|quick|short) )*"
                 r"(?:e-?mails?|mails?|inbox)\b|^\W*(?:please )?e-?mail (?!this|that|it\b)\w",
     ("Mail", "Microsoft Outlook", "Spark", "Airmail", "Thunderbird", "Superhuman")),
    ("music_app", r"^\W*(?:please )?(?:play|put on|listen to) (?:some |my |a |the )?(?:[\w'-]+ ){0,4}"
                  r"(?:music|songs?|playlist|album|jazz|rock|pop|lo-?fi|classical|hip.?hop)\b",
     ("Music", "Spotify", "YouTube Music", "Tidal")),
    ("call_app", r"^\W*(?:please )?(?:call|ring|phone|video ?call) (?!this|that|it\b|off\b)\w",
     ("FaceTime", "Phone", "WhatsApp", "zoom.us", "Microsoft Teams", "Telegram", "Signal")),
)]


def job(request: str, have: dict[str, Path]) -> tuple[Job, list[str]] | None:
    """The job that this request is, and the installed apps that can do it."""
    for each in JOBS:
        if each.said.search(request) and (there := [a for a in each.apps if a in have]):
            return each, there
    return None


def listed(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"


def chosen(answer: str, names: list[str]) -> str | None:
    """Which of these apps an answer means: "in WhatsApp please", "the second one"."""
    if re.search(r"\b(?:any|either|whatever|you (?:choose|decide)|doesn't matter|don't care)\b", _plain(answer)):
        return names[0]
    have = {n: Path(n) for n in names}
    if "WhatsApp" in names:  # said alone, it is often written down like this
        answer = re.sub(r"\bwhat(?:'s|’s|s| is)? ?(?:up|app|that)\b", "WhatsApp", answer, flags=re.I)
    for said in apps.names_in(answer, have):
        return said
    n = number(answer, len(names))
    return names[n - 1] if n else None
