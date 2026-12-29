"""Requests that need no model. Only whole-sentence matches, so anything longer still goes to it."""

from __future__ import annotations

import re

from . import timers
from .actions import Action
from .keys import parse_combo
from .web import _AND, BROWSERS, SITES, _any

_COMBOS = {
    "new tab": "cmd+t", "open a new tab": "cmd+t", "close tab": "cmd+w", "close this tab": "cmd+w",
    "next tab": "ctrl+tab", "previous tab": "ctrl+shift+tab", "reopen tab": "cmd+shift+t", "new window": "cmd+n",
    "go back": "cmd+[", "go forward": "cmd+]", "refresh": "cmd+r", "reload": "cmd+r", "undo": "cmd+z",
    "undo that": "cmd+z", "redo": "cmd+shift+z", "copy": "cmd+c", "copy that": "cmd+c", "paste": "cmd+v",
    "select all": "cmd+a", "save": "cmd+s", "find": "cmd+f", "zoom in": "cmd+=", "zoom out": "cmd+-",
    "close it": "cmd+w",
    "close all windows": "cmd+alt+w", "full screen": "ctrl+cmd+f", "hide this app": "cmd+h",
    "press enter": "enter", "press return": "enter", "press escape": "esc", "minimise": "cmd+m", "minimize": "cmd+m",
}
_FILLERS = re.compile(r"\b(?:the|my|a bit|a little|a|another) ")  # gone before these are compared
_SOUND = "(?:volume|sound|music|audio)"
_MAC = "(?:mac|macbook|computer|laptop)"
_HEARD = rf"(?:it|(?:(?:this|that) )?(?:{_SOUND}|song|video|trailer|film|movie|clip|show|episode)|{_MAC})"
_LEVELS = {"zero": 0, "ten": 10, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "half": 50, "sixty": 60,
           "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100, "one hundred": 100, "full": 100, "max": 100,
           "maximum": 100}
_LEVEL = re.compile(
    rf"(?:(?:set|turn|put|change|bring|raise|increase|lower|reduce)(?: up| down)? {_SOUND}(?: up| down)? (?:to|at)"
    rf"|turn it (?:up|down) to|volume(?: to| at)?) (?P<level>100|\d{{1,2}}|{_any(_LEVELS)})(?: ?%| percent)?")
# What macOS does without an app: (what the driver is asked for, what you see, how it is said).
_SYSTEM = [(what, shown, re.compile(said)) for what, shown, said in (
    ("volume up", "Turn the volume up", rf"(?:(?:turn|bring) )?{_SOUND} up|(?:turn|bring) up {_SOUND}|turn it up"
     rf"|(?:raise|increase) {_SOUND}|(?:make (?:it|{_SOUND}) )?louder"),
    ("volume down", "Turn the volume down", rf"(?:(?:turn|bring) )?{_SOUND} down|(?:turn|bring) down {_SOUND}|turn it down"
     rf"|(?:lower|reduce|decrease) {_SOUND}|(?:make (?:it|{_SOUND}) )?quieter"),
    ("mute", "Mute the sound", rf"mute(?: {_HEARD})?|turn off (?:sound|audio)|turn (?:sound|audio) off"),
    ("unmute", "Unmute the sound", rf"unmute(?: {_HEARD})?|turn on (?:sound|audio)|turn (?:sound|audio)(?: back)? on"),
    ("next track", "Next track", r"(?:(?:play|skip to|go to) )?next (?:song|track)|skip (?:this )?(?:song|track)"),
    ("previous track", "Previous track", r"(?:(?:play|skip back to|go back to|go to) )?previous (?:song|track)"),
    ("play or pause", "Play or pause the music",
     r"(?:play|start|pause|stop|resume|unpause) music|(?:pause|stop|resume|unpause) (?:this )?(?:song|track)"),
    ("brightness up", "Make the screen brighter", r"(?:turn )?(?:screen )?brightness up"
     r"|(?:turn up|raise|increase) (?:screen )?brightness|make screen brighter|brighten screen"),
    ("brightness down", "Make the screen darker", r"(?:turn )?(?:screen )?brightness down"
     r"|(?:turn down|lower|reduce|decrease) (?:screen )?brightness|make screen (?:darker|dimmer)|dim screen"),
    ("lock", "Lock the screen", rf"lock (?:this )?(?:screen|{_MAC})"),
    ("screenshot", "Take a screenshot", r"(?:(?:take|make|grab) )?screen ?shot(?: of (?:(?:whole|entire|full) )?screen)?"),
    ("dark on", "Turn on dark mode", r"(?:turn|switch) (?:on dark mode|dark mode on|off light mode)"
     r"|(?:enable|use|switch to|go to) dark mode"),
    ("dark off", "Turn off dark mode", r"(?:turn|switch) (?:off dark mode|dark mode off|on light mode)|disable dark mode"
     r"|(?:enable|use|switch to|go to) light mode"),
)]
# Some of these words are apps as well, so they need to be called a folder.
_FOLDER = re.compile(r"(?:open|show|show me|go to) (?:the |my )?(?:(?P<alone>downloads|documents|desktop)"
                     r"|(?P<name>downloads|documents|desktop|pictures|movies|music|applications|home) folder)")
_BIN = r"(?:the |my )?(?:recycle |rubbish |waste |trash |garbage )?(?:bin|trash|trash ?can|garbage|dustbin)"
_EMPTY_BIN = re.compile(r"(?:(?:empty|clear|clean)(?: out| up)?"
                        rf"|delete (?:everything|all|all the files|the files) (?:in|from)) {_BIN}"
                        r"(?: (?:now|for me|completely|again|on my (?:mac|desktop|macbook)|in the dock))*")
_OPEN_BIN = re.compile(rf"(?:open|show|show me|go to|look in|look into|what's in|what is in) {_BIN}(?: (?:now|for me))*")
_WINDOW = re.compile(r"close (?:the |this |that |my )?(?:front |current )?window(?: (?:now|for me))*")
_NOT_APPS = re.compile(r"\b(and|then|tabs?|windows?|files?|folders?|menu|link|page|this|that|it|all|everything|document"
                       r"|note|popup|pop-up|dialog|sidebar)\b")
_POLITE = re.compile(r"^(?:(?:ok|okay|hey|please|can you|could you)[ ,]+)+|[ ,]+please$")
_GUIDE = re.compile(r"^(?:show me|where(?:'s| is| are| do| can)|point (?:to|at|out)|how (?:do|can|would) i"
                    r"|what(?:'s| is| does)|explain|which|why)\b")
_ADDRESS = re.compile(
    rf"(?:(?:open|launch|start|use|go to|switch to|in|on)(?: up)? (?P<before>{_any(BROWSERS)})(?: browser| app)?{_AND})?"
    r"(?:go to|open|visit|load) (?P<url>(?:https?://)?[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/\S*?)?)"
    rf"(?:,? (?:in|on|using|with) (?P<after>{_any(BROWSERS)})(?: browser| app)?)?")
# Requests to write something that do not say what. "Create a new note" is not one, because that note may stay empty.
_WHEN = r"(?:today|tonight|tomorrow|\d[\d:.]*(?: ?[ap]\.?m)?)"
_THIS = r"(?:it|this|that|(?:this|that|the|my|his|her|their) [\w'-]+)"
_PLACE = (r"(?:the |my |this )?(?:(?:apple|google|microsoft) )?[\w.&+'-]+"
          r"(?: (?:app|notes?|docs?|keep|word|journal|calendar|document|file|page))?")
_UNSAID = re.compile(
    r"(?:(?:and|also|then|actually)[ ,]+)*(?:(?:i want to|i'd like to|i need to|let me|let's) )?"
    r"(?:(?:open|launch|start|go to|switch to|use|in|on) (?:the |my )?[\w.&+'-]+(?: (?!and\b|then\b)[\w.&+'-]+){0,2}"
    rf"{_AND})?"
    rf"(?:(?:take|make|write|jot|add|leave)(?: down)? (?:a|another|some) (?:quick |short |little )?(note)s?(?: to {_THIS})?"
    rf"|(?:leave|add|write|post|make) (?:a|another) (?:quick |short )?(comment)(?: (?:on|to|under) (?:{_THIS}|[\w'-]+))?"
    rf"|(?:add|set|create|make|write) (?:a|another) (reminder)(?: (?:(?:for|at) )?{_WHEN})*"
    r"|(?:write|draft|compose|send) (?:an?|another) (?:quick |short )?(e-?mail|message|letter|reply|text)(?: message)?"
    r"(?: to (?:my |the )?[\w.@+'-]+)?"
    r"|(?:write|type)(?: down)? something(?: down)?)"
    rf"(?: for me| now)?(?: (?:in|using) {_PLACE})?(?: for me| now)?")
_DICTATED = re.compile(
    r"(?P<asked>(?:(?:ok|okay|hey|please|can you|could you)[ ,]+)*)(?P<verb>type|write(?: down)?)[\s,:]+(?P<words>.+?)"
    r"(?P<enter>[ ,]+(?:(?:and|then)[ ,]+)*(?:press|hit) (?:the )?(?:enter|return)(?: key)?(?:[ ,]+please)?[ .!?]*)?",
    re.I | re.S)
# "Write" often asks for a text to be made up: "write a poem", "write me two lines about rain", "write hello to Sam".
_MADE_UP = re.compile(
    r"(?:an?|another|some|the|my|your|his|her|our|their|me|us|him|them|it|this|that|these|those|to|out|up|back"
    r"|(?:\w+ )?code)\b|.*\babout\b|.* to (?-i:[A-Z])[\w-]+[.!?]*$", re.I | re.S)
_SPOT = (r"(?:bar|box(?:es)?|fields?|cells?|columns?|rows?|lines?|titles?|names?|headings?|headers?|subject|body|address|url"
         r"|search|captions?|descriptions?|notes?|documents?|docs?|files?|pages?|forms?|apps?|windows?|tabs?|chats?|messages?"
         r"|e-?mails?|comments?|reply|sections?|paragraphs?|lists?|tables?|sheets?|slides?|screen|editor|terminal|browser"
         r"|top|bottom|end|start|beginning)")
_THE = r"(?:(?:the|this|that|my|an?|its|each|every|both|all) (?:[\w'-]+ ){0,3})?"
_AT = r"(?:in|into|on|onto|as|at|from|under|below|above|after|before|next to)"
# Typing these words as they are would be wrong, so the model looks at the screen.
_NOT_ONLY_TYPING = re.compile("|".join([
    rf"\b{_AT} {_THE}{_SPOT}(?: (?:in|on|of|at) .{{1,40}})?$|^{_AT} {_THE}{_SPOT}\b",  # "cats in the search bar"
    rf"\b(?:in|into|on|to) (?:{_any([*SITES, *BROWSERS])})$",
    r"^(?!.*\b(?:hello|hi|hey|be|you|almost|i'm|am|is|are) \w+$).* (?:here|there)$",  # "cats there", not "see you there"
    r"^in\b|\bin (?:bold|italics?|(?:all )?caps|capitals?|capital letters|upper ?case|lower ?case|quotes)$",
    r"\bin (?:english|telugu|hindi|tamil|spanish|french|german|italian)$|\b(?:twice|(?:\d+|two|three|four|five|ten) times)$",
    r"^(?:it|this|that|these|them|(?:some|any|every)thing|the (?:same|following))(?: (?:again|in|out|down|for me|now))*$",
    r"^what(?:ever)?(?:'s| (?:i|you|he|she|it|we|they|the|this)\b)",  # "what it says"
    r"^(?:the|this|my|his|her|their|our|today's) (?:[\w-]+ ){0,2}(?:names?|address|password|pin|number|e-?mail|username"
    r"|signature|birthday|date|time|day|code|link|url|title|answer|result|total|price)$",
    r"\b(?:and|then) (?:press|hit|click|tap|send|save|submit|open|close|search|select|scroll|go to|delete|post|play|type"
    r"|write|change|move|make|put)\b.{0,60}$",  # only near the end, because a long text may have these words too
]), re.S)
STOP = {"stop", "cancel", "never mind", "nevermind", "stop it", "forget it", "leave it", "nothing", "don't bother"}
CONTINUE = {"continue", "keep going", "carry on", "go on", "resume"}


def normalise(text: str) -> str:
    t = re.sub(r"\s+", " ", text.lower().replace("’", "'")).strip(" .!?,")
    return _POLITE.sub("", t).strip(" .!?,")


def is_guide(text: str) -> bool:
    """A question about the screen is answered by pointing, never by acting."""
    return bool(_GUIDE.match(normalise(text)))


def is_question(text: str) -> bool:
    """Is it something to answer, and not to do?"""
    return bool(re.match(r"(?:what|who|when|where|which|why|how|is|are|was|were|do|does|did|has|have|tell me|read)\b",
                         normalise(text)))


def asks_the_way(text: str) -> bool:
    """A question that is answered where the user is, unlike "what's on my calendar", which means looking there."""
    return bool(re.match(r"(?:show me )?(?:how|where|which|why|explain|point)\b", normalise(text)))


def unsaid(text: str) -> str | None:
    """What this request asks to write without saying the words for it, such as "note"."""
    m = _UNSAID.fullmatch(normalise(text))
    return m and next(filter(None, m.groups()), "text")


def dictated(text: str) -> Action | None:
    """Words to type just as the user said them, at the cursor: "type hello world and press enter"."""
    m = _DICTATED.fullmatch(text.strip())
    if m is None or unsaid(text.partition(":")[0]):  # "write down a note: buy milk"
        return None
    # In "can you type hello, please?" the end belongs to the question.
    end = r"(?:[ ,]+please)?[ .?]*$" if "you" in m["asked"].lower() else r"(?:,\s*please[ .!]*)?$"
    words = re.sub(end, "", m["words"], count=1, flags=re.I)
    if not words or m["verb"].lower() == "write" and _MADE_UP.match(words):
        return None
    if any(_NOT_ONLY_TYPING.search(normalise(part)) for part in (words, words.partition(":")[0])):  # "into the title: Today"
        return None
    words = re.sub(r"^(?:\"([^\"]+)\"|“([^”]+)”)$", r"\1\2", words)  # the quotes only show where the words are
    return Action("type", text=words, enter=bool(m["enter"]), here=True)


def _system(t: str) -> Action | None:
    plain = _FILLERS.sub("", t + " ").strip()
    if m := _LEVEL.fullmatch(plain):
        level = _LEVELS.get(m["level"], m["level"])
        return Action("system", text=f"volume {level}", shown=f"Set the volume to {level}%")
    return next((Action("system", text=what, shown=shown) for what, shown, said in _SYSTEM if said.fullmatch(plain)), None)


def match(text: str) -> Action | None:
    t = normalise(text)
    if t in _COMBOS:
        return Action("press", keys=tuple(parse_combo(_COMBOS[t])))
    if a := _system(t):
        return a
    if (length := timers.seconds(t)) is not None:
        return Action("system", text=f"timer {length}",
                      shown=f"Set a timer for {timers.in_words(length)}" if length else "Cancel the timer")
    if _EMPTY_BIN.fullmatch(t):
        return Action("system", text="bin empty", shown="Empty the Bin")
    if _OPEN_BIN.fullmatch(t):
        return Action("system", text="folder .Trash", shown="Open the Bin")
    if _WINDOW.fullmatch(t):
        return Action("system", text="window close", shown="Close the window")
    if m := _FOLDER.fullmatch(t):
        name = (m["alone"] or m["name"]).title()
        return Action("system", text=f"folder {'' if name == 'Home' else name}".strip(), shown=f"Open {name}")
    if m := re.fullmatch(r"scroll (up|down|left|right)", t):
        return Action("scroll", x=500, y=500, direction=m[1])
    if m := _ADDRESS.fullmatch(t):
        at = text.lower().find(m["url"])  # paths can depend on capitals, which `normalise` drops
        said = text[at:at + len(m["url"])] if at >= 0 else m["url"]
        url = said if "://" in said else "https://" + said
        return Action("open_url", text=url, browser=m["before"] or m["after"] or "")
    # One or two words only: "open safari", not "open the settings page and turn on dark mode".
    if m := re.fullmatch(r"(?:open|launch|switch to) ((?!the |my |a )[\w.&+-]+(?: [\w.&+-]+)?)", t):
        if not _NOT_APPS.search(m[1]):
            return Action("open_app", text=m[1])
    if re.fullmatch(r"(?:quit|close|exit)(?: (?:this|the) app)?", t) and t != "close":
        return Action("quit_app")
    # An app by its exact name is closed by `apps.to_close`. This is for names that are only like one.
    if m := re.fullmatch(r"(?:quit|close|exit|shut|shut down|close down) (?:the )?"
                         r"((?!my |a )[\w.&+-]+(?: [\w.&+-]+){0,2}?)(?: app)?", t):
        if not _NOT_APPS.search(m[1]):
            return Action("quit_app", text=m[1])
    return None
