"""What a request means that goes on from the one before: "no, I meant Safari", "make it 10", "also add eggs", "again".

Each request is done on its own, so a follow-up is first written out in full: after "set a timer for 5 minutes", "make it 10"
is "set a timer for 10 minutes". The usual shapes are known here. For others, which can only be a follow-up too, the model
writes the full request, without looking at the screen. What makes sense alone is never touched.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import apps, making, quick, routines, tabs, web

LASTS = 300  # seconds. Later than that, "it" is something else


@dataclass(frozen=True)
class Past:
    """The last request, written out in full, and what came of it."""

    request: str
    said: str = ""  # what Tillu showed at the end
    app: str = ""  # the one in front then
    before: str = ""  # the one in front when it began
    guide: bool = False  # it was a question about the screen


@dataclass(frozen=True)
class Found:
    """`request` is the full one. When it is empty, `how` says what to do: merge, ask, tell or nothing."""

    request: str = ""
    how: str = ""
    instead: bool = False  # it corrects the one before


def _re(*parts: str) -> re.Pattern:
    return re.compile("".join(parts), re.I | re.S)


_IT = r"(?:it|that|this|them|those|these|that one|this one)"
_LEAD = r"(?:(?:oh|ok|okay)[ ,]+)?"
_ALSO_END = r"(?:,? (?:too|as well|also))?[ .!]*"
_AGAIN = _re(r"(?:(?:do|run|try) )?(?:(?:it|that|this|the same(?: thing)?) )?(?:again|once more|one more time|another time)",
             r"|repeat(?: (?:it|that|this))?|(?:the )?same again|another one|one more")
_MUCH = r"(?:(?:just |even |much |some |quite )*(?:a )?(?:little bit|bit|little|lot|tad) |even |much |some |still )*"
_MORE = _re(rf"(?:(?:and|no|now) )?{_MUCH}(?:more|further)")
_LESS = _re(rf"(?:(?:and|no|now) )?(?:{_MUCH}less|(?:that's |that is |it's |a bit |way )*too (?:much|far)",
            r"|not (?:that|so) much)")
_UNDO = _re(r"(?:undo|reverse|revert) (?:it|that|this)|(?:change|turn|switch|put) (?:it|that) back(?: again)?")
_TELL = _re(r"(?:so )?what (?:did you(?: just)? do|have you(?: just)? done|was that|just happened|happened",
            r"|was my last request|did i(?: just)? (?:say|ask)(?: you)?(?: (?:for|to do))?)(?: now)?")
_FINE = _re(r"(?:(?:no|ok|okay|great|good|perfect|cool|nice|yes)[ ,]+)*(?:thanks|thank you|well done|good job|perfect|great",
            r"|that's (?:all|it|fine|ok|okay|good|right|great|perfect)|it's (?:ok|okay|fine|good))",
            r"(?: (?:tillu|a lot|very much))*")
_WRONG = _re(r"(?:(?:no|nope|nah|not that(?: one)?|(?:that's |it's |that was )?(?:wrong(?: one)?|not (?:it|right",
             r"|what i (?:meant|said|asked for|wanted))))[ ,.]*)+")
_NOT = _re(r"(?:(?:no|nope|nah|actually|sorry|wait|oops|oh|hmm|not that(?: one)?|wrong(?: one)?)[ ,.]+)+(?P<rest>.+)")
_MEANT = _re(r"i (?:meant|mean|said|wanted|asked for)[ ,:]+(?P<rest>.+)")
_MAKE_IT = _re(r"(?:make|change|set) (?:it|that)(?: to)?[ ,:]+(?P<rest>.+)")
_CORE = _re(r"(?:i want|it's|it should be|rather|just|only the one)[ ,:]+(?P<rest>.+)")  # only after a "no"
_INSTEAD = _re(r"(?P<rest>.+?)[ ,]+(?:instead|rather|i (?:meant|mean|said))[ .!]*")
_NOT_THIS = _re(r"not (?:the |in |on )?[^,.]+?(?:[,.]+(?: but)?| but) (?P<rest>.+)")
_BUT_THIS = _re(r"(?P<rest>[^,]+), not .+")
_THEN = _re(rf"{_LEAD}(?:(?:and then|then|and now|now|after that|next)[ ,]+)(?P<rest>.+)")
_ALSO = _re(rf"{_LEAD}(?:(?:and also|and|also|plus)[ ,]+)(?P<rest>.+?){_ALSO_END}")
_TOO = _re(r"(?P<rest>.+?),? (?:too|as well|also)[ .!]*")
_SAME = _re(r"(?:(?:and|now|then)[ ,]+)*(?:(?:do )?(?:the )?same(?: thing)? (?:for|with|in|on)",
            rf"|do (?:it|that) (?:for|with)) (?P<rest>(?!me\b).+?){_ALSO_END}")
_TURN = _re(rf"(?:turn|switch) {_IT} (?:back )?(?P<how>on|off|up|down)(?: (?:again|now|for me))*")
_DO_IT = _re(r"(?P<verb>close|quit|exit|open|reopen|re-open|launch|start|show|go back to|switch back to|cancel|stop|end",
             rf"|delete|remove|rename|move|share) {_IT}",
             r"(?P<rest>(?: (?:again|back|up|now|for me|then|to|as|in|on|into|with)\b.*)?)")
_CALL_IT = _re(r"(?:(?:call|name|title) (?:it|that)|rename (?:it|that) (?:to|as)) (?P<name>.+?)[ .!]*")
_ONE = _re(r"(?:another )?one (?P<rest>(?:saying|that says|called|named|for|to|at|on|in|about|tomorrow|today)\b.+)")
_ADD = _re(r"(?:add|put|write|type) (?P<what>.+?)(?: (?:to|on|in) (?:it|that|this|there|the (?:list|note)))?")
_LAST_WORDS = re.compile(r"(?: (?:again|back|up|now|for me|then))+$")
_IN = _re(r"(?:do (?:it|that) |open (?:it|that) )?(?P<how>in|on|with|using) (?:the |my )?(?P<where>.+)")
_PLACES = "first|second|third|fourth|fifth|last|other|next|previous|top|bottom|left|right|upper|lower"
_ORDER = _re(rf"(?:the )?(?P<which>{_PLACES})(?: one)?")
_CLICK = _re(rf"(?P<verb>click(?: on)?|press|choose|select|pick|play|open|tap(?: on)?) (?:the )?(?:(?:{_PLACES}) )?",
             r"(?P<what>(?!.*\b(?:and|then)\b).+)")
_ONE_THING = _re(r"(?P<verb>(?:open|launch|start|go to|switch to|close|quit|play|watch|find|show me|show|search for|look up",
                 r"|google|type|call|run)(?: up)?) (?P<what>(?!.*(?:\b(?:and|then|in|on|with|using)\b|,)).+)")
# Whole sentences, or a part of one: "the one from last week", "of Zoom". No name of anything.
_TALK = _re(r"^(?:(?:the |that )?one|of|to|from|by|with|for|at|in|on)\b",
            r"|\b(?:i|i'm|you|we|he|she|it|it's|that's|is|are|was|did|didn't|not|can't|don't|isn't|there|here|because)\b")
_NUMBER = (r"(?:\d+(?:\.\d+)?|half|zero|(?:ten|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|a hundred|one hundred)"
           r"|(?:twenty|thirty|forty|fifty)[ -](?:one|two|three|four|five|six|seven|eight|nine)"
           r"|one|two|three|four|five|six|seven|eight|nine|eleven|twelve|fifteen)")
_UNIT = re.compile(r"(?:second|sec|minute|min|hour)s?\b")
_SWITCH = _re(r"(?:turn|switch) (?:on|off) (?P<a>.+)|(?:turn|switch) (?P<b>.+) (?:on|off)|(?:enable|disable) (?P<c>.+)")
_FOLDER = r"(?:the |my )?(?:desktop|documents|downloads)(?: folder)?"
_CLOCK = (r"(?:at )?(?:\d{1,2}(?:[:.]\d\d)?(?: ?[ap]\.?m\.?)?|noon|midnight)"
          r"(?: (?:in the )?(?:morning|afternoon|evening|at night))?")
_HOURS = {w: str(n) for n, w in enumerate(
    "one two three four five six seven eight nine ten eleven twelve".split(), 1)}
_DAY = (r"(?:on |this |next )*(?:today|tonight|tomorrow(?: (?:morning|afternoon|evening|night))?"
        r"|(?:mon|tues|wednes|thurs|fri|satur|sun)day)")
_WHEN = _re(rf"\b(?:{_DAY}(?:[ ,]+{_CLOCK})?|{_CLOCK.replace('(?:at )?', '(?:at )', 1)}(?:[ ,]+{_DAY})?",
            rf"|\d{{1,2}}(?:[:.]\d\d)? ?[ap]\.?m\.?(?:[ ,]+{_DAY})?|in (?:an?|{_NUMBER}) (?:minute|hour|day|week)s?)")
_OPPOSITE = {"volume up": "turn the volume down", "volume down": "turn the volume up", "mute": "unmute", "unmute": "mute",
             "brightness up": "turn the brightness down", "brightness down": "turn the brightness up",
             "dark on": "turn off dark mode", "dark off": "turn on dark mode", "next track": "previous song",
             "previous track": "next song"}


def complete(said: str, past: Past, have: dict[str, Path], front: str = "") -> Found | None:
    """The full request that `said` stands for after `past`. None when it is one by itself."""
    n = quick.normalise(said)
    if n in quick.STOP | quick.CONTINUE or len(n) < 2:
        return None
    if _FINE.fullmatch(n):
        return Found(how="nothing")
    if _TELL.fullmatch(n):
        return Found(how="tell")
    if _WRONG.fullmatch(n):
        return Found(how="ask", instead=True)
    if _AGAIN.fullmatch(n):
        return Found(past.request)
    if past.guide:
        return Found(how="merge") if re.fullmatch(rf"(?:(?:yes|ok|okay|then)[ ,]+)*(?:do|open|click|change|go)"
                                                  rf"(?: (?:{_IT}|there))?(?: for me)?", n) else None
    if found := _by_degrees(n, past) or _undone(n, past):
        return Found(found)
    if m := _SAME.fullmatch(said.strip()):
        return _more(m["rest"], past, have, front)
    if m := _NOT.fullmatch(said.strip()):
        rest = _core(m["rest"], corrects=True)
        if quick.normalise(rest) in quick.STOP or _FINE.fullmatch(quick.normalise(rest)):
            return Found(how="nothing")
        return _replaced(rest, past, have, front)
    if m := _INSTEAD.fullmatch(said.strip()) or _MEANT.fullmatch(said.strip()):
        return _replaced(_core(m["rest"]), past, have, front)
    if m := _MAKE_IT.fullmatch(said.strip()):
        found = _detail(m["rest"].strip(" .!"), past, have)
        return found and Found(found, instead=True)
    if m := _BUT_THIS.fullmatch(said.strip()) or _NOT_THIS.fullmatch(said.strip()):
        rest = _core(m["rest"])
        return _replaced(rest, past, have, front) if _places(rest, have) or _detail(rest, past, have) else None
    if m := _THEN.fullmatch(said.strip()):
        rest = m["rest"].strip()
        return _next(rest, past, have, front) if _begins(rest) else None
    if m := _ALSO.fullmatch(said.strip()):
        return _more(m["rest"], past, have, front)
    if (m := _TOO.fullmatch(said.strip())) and (_begins(m["rest"]) or _places(m["rest"], have)):
        return _more(m["rest"], past, have, front)
    # Without a word that points back, only what can be no request by itself.
    if order := n.endswith(" one") and _ORDER.fullmatch(n):
        visit, click = web.visit(quick.normalise(past.request)), _CLICK.fullmatch(past.request.strip(" .!?"))
        if visit and visit.query:
            return Found(f"open the {order['which']} result")
        if click and not _acted_on(quick.normalise(past.request), have) and click["verb"] not in {"open", "play"}:
            return Found(f"{click['verb']} the {order['which']} {click['what']}", instead=True)
        return None
    if found := _with_it(said, past, have, front):
        return Found(found)
    if not re.fullmatch(_NUMBER, n) and (found := _detail(said.strip(" .!"), past, have)):
        return Found(found, instead=True)
    return None


def _core(rest: str, corrects: bool = False) -> str:
    """ "I meant the red one" without "I meant", and "Notes, not Mail" without what it is not."""
    more = (_CORE, _MAKE_IT) if corrects else ()
    for shape in (_MEANT, *more, _NOT, _INSTEAD, _MEANT, *more, _NOT_THIS, _BUT_THIS):
        if m := shape.fullmatch(rest.strip()):
            rest = m["rest"]
    return rest.strip(" .!,")


def _begins(text: str) -> bool:
    return bool(routines.STARTS.match(quick.normalise(text)) or quick.match(text))


def _by_degrees(n: str, past: Past) -> str | None:
    """ "A bit more" after the volume, the brightness, scrolling or the next song."""
    action = quick.match(past.request)
    if action is None or not (more := _MORE.fullmatch(n)) and not _LESS.fullmatch(n):
        return None
    if action.kind == "scroll":
        other = {"down": "up", "up": "down"}.get(action.direction, action.direction)
        return f"scroll {action.direction if more else other}"
    if action.kind != "system":
        return None
    if re.fullmatch(r"volume \d+", action.text):
        return "turn the volume up" if more else "turn the volume down"
    if action.text.startswith(("volume", "brightness")):
        return past.request if more else _OPPOSITE[action.text]
    return None


def _undone(n: str, past: Past) -> str | None:
    """The opposite, where there is one. Else "undo that" stays what it is: ⌘Z in the app."""
    action = quick.match(past.request)
    if not _UNDO.fullmatch(n):
        return None
    if _closed_tab(past):
        return "reopen tab"
    if action is None:
        return None
    if action.kind == "open_app" and past.before and past.before != past.app:  # it may have been open, so do not close it
        return f"open {past.before}"
    if action.kind == "quit_app" and action.text:
        return f"open {action.text}"
    if action.kind == "system" and action.text.startswith("timer") and action.text != "timer 0":
        return "cancel the timer"
    return _OPPOSITE.get(action.text) if action.kind == "system" else None


def _closed_tab(past: Past) -> bool:
    """Did it close a tab of the browser in front? Only there "reopen tab" brings it back."""
    return past.app.lower() in web.BROWSERS and tabs.wanted(quick.normalise(past.request)) is not None


def _with_it(said: str, past: Past, have: dict[str, Path], front: str) -> str | None:
    """ "Close it" and "turn it off", with a name for "it". None when it may well be something on the screen."""
    made = making.new(past.request, have, past.app)
    if made and made.what != "event" and (name := _CALL_IT.fullmatch(said.strip())):
        return f"rename {_name_of(made)} to {name['name']}"
    n = quick.normalise(said)
    n = m["rest"] if (m := _THEN.fullmatch(n) or _ALSO.fullmatch(n)) else n
    before = quick.normalise(past.request)
    action = quick.match(before)
    if m := _TURN.fullmatch(n):
        if action and action.kind == "system":
            if action.text.startswith("dark"):
                return f"turn {m['how']} dark mode" if m["how"] in {"on", "off"} else None
            if action.text.startswith("brightness"):
                return f"turn the brightness {m['how']}" if m["how"] in {"up", "down"} else None
            if action.text.startswith("timer") and m["how"] == "off":
                return "cancel the timer"
            return None
        thing = _SWITCH.fullmatch(before)
        return f"turn {m['how']} {thing['a'] or thing['b'] or thing['c']}" if thing and m["how"] in {"on", "off"} else None
    m = _DO_IT.fullmatch(n)
    if m is None:
        return None
    verb, rest = m["verb"], _LAST_WORDS.sub("", m["rest"]).strip()
    closing, opening = verb in {"close", "quit", "exit"}, verb in {"open", "reopen", "re-open", "launch", "start", "show",
                                                                  "go back to", "switch back to"}
    if action and action.text.startswith("timer") and verb in {"cancel", "stop", "end", "delete", "remove", "close"}:
        return "cancel the timer"
    if named := _acted_on(before, have):
        if rest or not (closing or opening):
            return None
        return f"{'close' if closing else 'open'} {_listed(named)}"
    if opening and not rest and _closed_tab(past):
        return "reopen tab"
    if web.visit(before) and opening:
        return _swapped_place(past.request, rest, have) if rest else past.request
    if closing and past.app and past.app.lower() != front.lower() and (made or web.visit(before)):
        return f"close the {past.app} window"
    if made and made.what != "event" and not closing:
        whole = said.strip(" .!?")
        rest = whole[-len(rest):] if rest and whole.lower().endswith(rest) else rest  # with its capitals
        return f"{verb} {_name_of(made)}{' ' + rest if rest else ''}"
    return None


def _name_of(made: making.New) -> str:
    title = made.text.partition("\n")[0]
    name = f"the {made.what} “{title}”" if title else f"the new {made.what}"
    return name if made.what == "folder" else f"{name} in {made.app}"


def _acted_on(before: str, have: dict[str, Path]) -> list[str]:
    """The apps that a request opened or closed, and did nothing else with."""
    closed, rest = apps.to_close(before, have)
    if closed:
        return [] if rest else closed
    action = quick.match(before)
    if action and action.kind in {"open_app", "quit_app"} and action.text:
        try:
            return [apps.find(action.text, have)[0]]
        except LookupError:
            return []
    return []


def _places(text: str, have: dict[str, Path]) -> list[str]:
    """The apps and sites in a list of nothing else."""
    found = []
    for part in re.split(r"\s*,\s*(?:and )?|\s+and\s+", text.strip(" .!")):
        name = re.sub(r"^(?:the|my) | (?:app|website|site)$", "", part.strip(), flags=re.I)
        if name.lower() in web.SITES or re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}", name, re.I):
            found.append(name)
            continue
        try:
            found.append(apps.find(name, have)[0])
        except LookupError:
            return []
    return found


def _next(rest: str, past: Past, have: dict[str, Path], front: str) -> Found:
    """The request that follows. For "open it" after "download the PDF", the model has to say what "it" is."""
    if found := _with_it(rest, past, have, front):
        return Found(found)
    return Found(rest) if quick.match(rest) or not _DO_IT.fullmatch(quick.normalise(rest)) else Found(how="merge")


def _more(rest: str, past: Past, have: dict[str, Path], front: str) -> Found | None:
    """Only what is new, because the first request is done."""
    rest = re.sub(r",? (?:too|as well|also)$", "", rest.strip(" .!"), flags=re.I)
    made = making.new(past.request, have, past.app)
    add = _ADD.fullmatch(rest)
    if made and (one := _ONE.fullmatch(rest)):
        return Found(f"create a new {made.what} {one['rest']}")
    if made and "note" in made.what and add and not re.search(r" (?:to|in|on) (?:the|my|a) ", add["what"], re.I):
        note = f"this {made.what}" if past.app.lower() == front.lower() else f"the {made.what} in {made.app}"
        return Found(f"add {add['what']} to {note}")
    if found := _with_it(rest, past, have, front):
        return Found(found)
    before = quick.normalise(past.request)
    if made and made.what == "reminder" and not (quick.match(rest) or web.visit(quick.normalise(rest))
                                                 or making.new(rest, have) or apps.to_close(rest, have)[0]
                                                 or apps.meant(rest, have)):  # "and call mom"
        return Found(f"remind me to {rest}")
    if _begins(rest):
        return _next(rest, past, have, front)
    if places := _places(rest, have):
        closed = apps.to_close(before, have)[0]
        verb = "close" if closed else "open" if _acted_on(before, have) or web.visit(before) or quick.match(before) else ""
        if verb:
            return Found(f"{verb} {_listed(places)}")
    if made and "note" in made.what:
        return Found(f"add {rest} to this {made.what}") if past.app.lower() == front.lower() else Found(how="merge")
    if found := _swapped_place(past.request, rest, have) or _query(past.request, rest) or _switch(past.request, rest):
        return Found(found)
    return Found(how="merge")


def _listed(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _replaced(rest: str, past: Past, have: dict[str, Path], front: str) -> Found:
    """The last request with one part changed. For "no, open Notes" that is all of it."""
    if found := _with_it(rest, past, have, front):
        return Found(found, instead=True)
    if found := _detail(rest, past, have):
        return Found(found, instead=True)
    if _begins(rest):
        return Found(rest, instead=True)
    before, asked = quick.normalise(past.request), past.request.strip(" .!?")
    order, click = _ORDER.fullmatch(quick.normalise(rest)), _CLICK.fullmatch(asked)
    if order and click and not _acted_on(before, have):
        return Found(f"{click['verb']} the {order['which']} {click['what']}", instead=True)
    visit = web.visit(before)
    made = making.new(past.request, have, past.app)
    if made and made.what == "folder" and (there := re.fullmatch(rf"(?:in|on) {_FOLDER}", rest, re.I)):
        old = re.search(rf"(?:in|on) {_FOLDER}", asked, re.I)
        return Found(f"{asked[:old.start()]}{there[0]}{asked[old.end():]}" if old else f"{asked} {there[0]}", instead=True)
    if _IN.fullmatch(rest):  # a place that could not be put in
        return Found(how="merge", instead=True)
    if places := _places(rest, have):
        if apps.to_close(before, have)[0]:
            return Found(f"close {_listed(places)}", instead=True)
        if _acted_on(before, have) or visit and not visit.query or _opens(before):
            return Found(f"open {_listed(places)}", instead=True)
    if found := _switch(past.request, rest) or not places and not order and _query(past.request, rest):
        return Found(found, instead=True)
    if not visit and not order and (one := _ONE_THING.fullmatch(asked)) and len(rest.split()) < 6 and not _TALK.search(rest):
        return Found(f"{one['verb']} {rest}", instead=True)
    return Found(how="merge", instead=True)


def _query(request: str, rest: str) -> str | None:
    """The same search for something else."""
    visit, asked = web.visit(quick.normalise(request)), request.strip(" .!?")
    at = asked.lower().rfind(visit.query) if visit and visit.query else -1
    query = re.sub(r"^(?:search )?for ", "", rest, flags=re.I)
    return None if at < 0 else f"{asked[:at]}{query}{asked[at + len(visit.query):]}"


def _switch(request: str, rest: str) -> str | None:
    """The same for another switch: "Bluetooth" after "turn on Wi-Fi"."""
    asked = request.strip(" .!?")
    thing = _SWITCH.fullmatch(asked)
    if thing is None or quick.match(request) or len(rest.split()) > 4:
        return None
    which = next(name for name in "abc" if thing[name])
    return f"{asked[:thing.start(which)]}{rest}{asked[thing.end(which):]}"


def _opens(before: str) -> bool:
    action = quick.match(before)
    return action is not None and action.kind in {"open_app", "open_url"}


def _detail(rest: str, past: Past, have: dict[str, Path]) -> str | None:
    """The last request with another length, level, time or place: "10 minutes", "50", "tomorrow at 6", "in Safari"."""
    rest = re.sub(r"\b(ten|(?:thir|four|fif|six|seven|eigh|nine)teen)th\b", r"\1", rest, flags=re.I)  # "make it tenth"
    n, before, asked = quick.normalise(rest), quick.normalise(past.request), past.request.strip(" .!?")
    action = quick.match(before)
    if action and action.kind == "system":
        if action.text.startswith("timer") and action.text != "timer 0":
            unit = _UNIT.search(before)
            for length in (n, f"{n} {unit[0].rstrip('s')}s" if unit else n):
                if quick.match(f"set a timer for {length}"):
                    return f"set a timer for {length}"
        if action.text.startswith("volume") and re.fullmatch(rf"(?:to )?{_NUMBER}(?: ?%| percent)?", n):
            return f"set the volume to {n.removeprefix('to ')}"
        if action.text.startswith(("volume", "brightness")) and n in {"up", "down", "higher", "lower"}:
            thing = "volume" if action.text.startswith("volume") else "brightness"
            return f"turn the {thing} {'up' if n in {'up', 'higher'} else 'down'}"
        if action.text.startswith("dark") and (mode := re.fullmatch(r"(?:the )?(light|dark)(?: mode)?", n)):
            return f"turn on {mode[1]} mode"
        return None
    made = making.new(asked, have) or making.new(f"{asked} at 3", have)
    if made and made.what in {"reminder", "event"} or re.search(r"\b(?:alarm|meeting|appointment|wake me)\b", before):
        # "At seven" is often written down as "add seven" or "act 7".
        hour = rf"\b(?:at|add|act|had) (\d|(?:{'|'.join(_HOURS)})\b)"
        rest = re.sub(hour, lambda h: f"at {_HOURS.get(h[1].lower(), h[1])}", rest, flags=re.I)
        n = quick.normalise(rest)
        if _WHEN.fullmatch(n) or re.fullmatch(_CLOCK, n):
            # It began a sentence, and now it is inside of one. "Friday" keeps its capital.
            rest = re.sub(r"^(?:today|tonight|tomorrow|at|on|in|next|this)\b", lambda w: w[0].lower(), rest, flags=re.I)
            hour = re.fullmatch(_CLOCK, n)
            old, new = _WHEN.search(asked), f"at {re.sub('^at ', '', rest, flags=re.I)}" if hour else rest
            if old is None:
                return f"{asked} {new}"
            # "At 7" changes the hour of "tomorrow at 6" and leaves the day, and "Friday" the other way round.
            part = hour and re.search(_CLOCK.replace("(?:at )?", "(?:at )", 1), old[0], re.I) or (
                re.fullmatch(_DAY, n) and re.search(_DAY, old[0], re.I))
            at, end = (old.start() + part.start(), old.start() + part.end()) if part else old.span()
            if hour and not part:  # "tomorrow", and now the hour
                return f"{asked[:end]} {new}{asked[end:]}"
            return f"{asked[:at]}{new}{asked[end:]}"
    return _swapped_place(past.request, rest, have)


def _swapped_place(request: str, rest: str, have: dict[str, Path]) -> str | None:
    """ "In Safari" or "on Wikipedia" after a request that can be done there."""
    m = _IN.fullmatch(rest.strip(" .!"))
    if m is None:
        return None
    where, asked = _places(m["where"], have), request.strip(" .!?")
    if len(where) != 1:
        return None
    name, before = where[0], quick.normalise(request)
    visit = web.visit(before)
    if visit:
        browser = name.lower() in web.BROWSERS
        if browser and visit.browser or not browser and visit.site and name.lower() in web.SITES:
            old = visit.browser if browser else visit.site
            new, count = re.subn(rf"\b{re.escape(old)}\b", name, asked, count=1, flags=re.I)
            return new if count else None
        return f"{asked} in {name}" if browser else None
    apps_there = apps.meant(request, have)
    if apps_there:
        for said in apps.names_of(apps_there, have):
            new, count = re.subn(rf"\b(in|on|using|inside) (?:the |my )?{re.escape(said)}\b", rf"\1 {name}", asked, count=1,
                                 flags=re.I)
            if count:
                return new
    made = making.new(asked, have)
    if made and made.what == "note":
        called = re.search(making.NAMED, asked, re.I)
        at = called.start() if called else len(asked)
        return f"{asked[:at].rstrip()} in {name} {asked[at:]}".rstrip()
    if re.match(r"(?:play|search|look up|find|google|write|draft|send|call|message) ", before):
        return f"{asked} {m['how']} {name}"
    return None
