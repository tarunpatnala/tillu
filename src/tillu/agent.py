"""Look, decide, check, act, look again."""

from __future__ import annotations

import difflib
import json
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

from . import (
    apps,
    followups,
    longtext,
    making,
    prompt,
    questions,
    quick,
    routines,
    safety,
    sight,
    sums,
    switches,
    tabs,
    video,
    web,
)
from .actions import ACT_SCHEMA, GUIDE_SCHEMA, MERGE_SCHEMA, Action, parse, pick_schema
from .config import Config
from .driver import UI, Driver, Element, Frame, NoControl, Rect
from .llm import Cancelled, ModelError, Ollama

MOST_REPLACED = 300  # characters: longer than any title, shorter than most paragraphs
ONE_LINE = 90  # points: a field no higher than this is a title or a value, even in large type over two lines
ADDING = re.compile(r"\b(add|append|insert|continue|extend|at the end|after|before)\b", re.I)
RETURN_KEEPS_IT = {"obsidian", "finder"}  # a new name counts in these only once Return is pressed
NO_WORK = re.compile(r"uninstall|installer|updater|helper|^tillu$", re.I)  # apps in which nothing is ever to be done
MOST_QUESTIONS = 5  # in one task. More would be a conversation and no help
# "I can't find the button": the model gives up, though a word from the user may be all it needs.
GIVES_UP = re.compile(r"\b(?:can(?:no|')t|could ?n[o']t|could not|unable to|not (?:found|visible|available|possible)|no such"
                      r"|(?:does|do|did)(?: not|n't) (?:exist|appear|show|contain|have))\b", re.I)
# Words that say which of several is meant.
WHICH = re.compile(r"\b(?:first|second|third|fourth|last|next|previous|top|bottom|left|right|upper|lower|under|below|above"
                   r"|beside|next to|near|for|from|of|by|\d+)\b", re.I)
AGAIN = re.compile(r"\b(?:re-?open|re-?start|re-?launch|open .* again|and (?:then )?(?:open|start|launch))\b", re.I)
# These ask for more than one tab or window to be closed.
SEVERAL = re.compile(r"\b(?:all|every|everything|both|tabs|windows|them|others?|rest|two|three|four|five|\d+)\b", re.I)
AIMED = {"click", "double_click", "right_click", "drag", "type"}  # these do harm in the wrong place


@dataclass
class Result:
    ok: bool
    text: str
    steps: list[str] = field(default_factory=list)
    stopped: bool = False
    refused: bool = False  # macOS does not let Tillu click or type


class Unanswered(Exception):
    """Tillu asked and got no answer."""


def snap(action: Action, frame: Frame) -> tuple[float, float, str]:
    """Aim at the control macOS reports when it clearly is the one the model named.

    Small models read labels better than they place points. The name has to match exactly one control, and the
    model's own point has to be on or near it, so a wrong name cannot drag a good click across the screen.
    """
    px, py = frame.to_screen(action.x, action.y)
    if action.kind == "type" and (field := _text_named(action.target, frame, px, py)):
        return *field.rect.center, field.label or " ".join(field.value.split())[:60]
    under = [e for e in frame.elements if e.rect.contains(px, py)]
    here = min(under, key=lambda e: e.rect.w * e.rect.h, default=None)
    want = action.target.lower().strip(" .\"'“”")
    if want:
        named = [e for e in frame.elements if _same_name(want, e)]
        near = [e for e in named if _distance(e, px, py) <= 0.06 * frame.bounds.w]
        if here in named:
            near = [here]
        if len(near) == 1:
            x, y = near[0].rect.center
            # In a wide field or row, keep the exact point: one end may have been chosen on purpose.
            if near[0] is here and near[0].rect.w > 0.25 * frame.bounds.w:
                x, y = px, py
            return x, y, near[0].label
    return px, py, here.label if here else ""


def _text_named(target: str, frame: Frame, x: float, y: float) -> Element | None:
    """The one-line text called or saying `target`, when the model aimed at something else of that name.

    A note's title and its entry in the sidebar say the same. Only one of them can be typed in.
    """
    texts = [e for e in frame.elements if "text" in e.role and not e.secure]
    if any(e.rect.contains(x, y) for e in texts):
        return None  # already aimed at text
    want = target.lower().strip(" .\"'“”")
    named = [e for e in texts if want and e.rect.h <= ONE_LINE and _same_name(want, e)]
    return min(named, key=lambda e: _distance(e, x, y), default=None)


def _same_name(want: str, e: Element) -> bool:
    label = e.label.lower().strip()
    if not label and "text" in e.role:  # editable titles often have a value but no name
        label = e.value.lower().strip()
    if not label:
        return False
    return label == want or (len(label) > 2 and label in want) or difflib.SequenceMatcher(None, want, label).ratio() > 0.85


def _distance(e: Element, x: float, y: float) -> float:
    r = e.rect
    return max(r.x - x, 0, x - r.x - r.w) + max(r.y - y, 0, y - r.y - r.h)


def _name(e: Element) -> str:
    return e.label or " ".join(e.value.split())[:60]


def _low(name: str) -> str:
    return name.lower().strip(" .\"'“”")


def _under(x: float, y: float, elements: list[Element], name: str = "") -> Element | None:
    """The control at this point: the one of that name, or else the smallest."""
    there = [e for e in elements if e.rect.contains(x, y)]
    return min(there, key=lambda e: (_name(e) != name, e.rect.w * e.rect.h), default=None)


def _bare(text: str) -> str:
    """Letters and digits only, because apps turn quotes into curly ones and break lines."""
    return re.sub(r"\W+", "", text).lower()


class Agent:
    def __init__(self, driver: Driver, llm: Ollama, ui: UI, cfg: Config, log_dir: Path | None = None,
                 settle: float = 1.5, remember: Callable[[str, str], None] = lambda _setting, _app: None,
                 routines_file: Path | None = None):
        """`remember` keeps which app the user prefers for a job, as `config.save` does."""
        self.driver, self.llm, self.ui, self.cfg, self.log_dir, self.settle = driver, llm, ui, cfg, log_dir, settle
        self.remember = remember
        self._questions = 0  # asked in this task
        self._cancel = threading.Event()
        self.stop_reason = ""
        self.request = ""  # everything the user said about this task
        self._amend_until = 0.0
        self._sent = False
        self._typed: tuple[str, float, float] | None = None  # the last text typed, and where
        self._pressed: set[str] = set()  # the buttons of a video player that this task pressed
        self._home = ""  # the app that this task is for, "" when that is whichever is in front
        self._came_from = ""  # the app that was in front before
        self._closed: set[str] = set()  # the apps that this task closed, which must not come back
        self._done_first = ""  # what came of closing them, when there was more to do
        self._shut = 0  # tabs and windows that the model closed for this task
        self.acting = False  # true only while taking over the pointer would be a conflict
        self.last: tuple[str, list[str], str] | None = None  # the unfinished task, its steps, and the user's own words
        self.routines = routines.Routines(routines_file)
        self._whole = ""  # this request with all that Tillu asked for, "" for a mere question
        self._recent: list[tuple[float, str]] = []  # what was done lately, for "save this as morning"
        self._left: tuple[str, list[str]] | None = None  # a routine that was stopped, and what it still has to do
        self._past: followups.Past | None = None  # the last request, which "make it 10" goes on from
        self._past_until = 0.0
        self._asked_the_way = False
        self._log = None

    # --- control ---

    def stop(self, reason: str = "Stopped.", listening: bool = False) -> None:
        """Stop the task. With `listening`, the next request is treated as a change to it."""
        self.stop_reason = reason
        self._amend_until = time.monotonic() + 60 if listening else 0.0
        self._cancel.set()

    def _check(self) -> None:
        if self._cancel.is_set():
            raise Cancelled

    def _ask(self, question: str) -> str:
        """The user's answer, "" when there is none. The answer counts as the user's own words, the question does not."""
        self._questions += 1
        answer = (self.ui.ask(question) or "").strip()
        self._check()
        self._write(asked=question, answer=answer)
        if quick.normalise(answer) in quick.STOP:
            raise Cancelled
        if answer:
            self.request += f"\n{answer}"
        return answer

    def run(self, request: str, guide: bool | None = None, sure: bool = True) -> Result:
        """`sure` is False when the request may have been misheard."""
        self._cancel.clear()
        self.stop_reason = ""
        amending, self._amend_until = time.monotonic() < self._amend_until, 0.0
        before, self._whole, self._asked_the_way = self.driver.front()[0], "", False
        found, result = None, None if guide else self._about_routines(request)
        changes = amending and self.last  # a task that was cut short, and the model works the change into it
        if result is None and not guide and not changes and (found := self._follow_up(request)):
            result = self._complete(request, found)  # else it is `_whole` now, the full request
            request, sure = self._whole or request, True
            result = result or self._about_routines(request)  # "again"
        if result is None:
            self._left = None
            several = None if guide or amending else self._several(request)
            result = self._run_all("", several) if several else self._one(request, guide, sure, amending)
            self._whole = request if several else self._whole
            if result.ok and self._whole:
                kept = self._recent[:-1] if found and found.instead else self._recent
                self._recent = [*kept, (time.monotonic(), self._whole)][-routines.MOST:]
            result = self._first_stays(request, found, result)
        if self._whole or self._asked_the_way:
            there = self.driver.front()[0]
            self._past = followups.Past(self._whole or request, result.text, there, before, self._asked_the_way)
            self._past_until = time.monotonic() + followups.LASTS
        self.ui.finished(result.text, result.ok)
        return result

    # --- follow-ups ---

    def _follow_up(self, request: str) -> followups.Found | None:
        """What the request means after the last one, None when it is complete by itself."""
        if self._past is None or time.monotonic() > self._past_until:
            return None
        return followups.complete(request, self._past, self.driver.apps(), self.driver.front()[0])

    def _complete(self, request: str, found: followups.Found) -> Result | None:
        """Put the full request into `_whole`. A result when there is nothing more to do."""
        past, whole, have = self._past, found.request, self.driver.apps()

        def work(_steps: list[str]) -> Result:
            nonlocal whole
            if found.how == "nothing":
                return Result(True, "You're welcome." if re.search(r"\bthank", request, re.I) else "OK.")
            if found.how == "tell":
                return Result(True, f"You asked: “{past.request}”. {past.said}")
            said = request
            if found.how == "ask":
                answer = self._ask("What did you mean?")
                again = followups.complete(f"no, {answer}", past, have, self.driver.front()[0]) if answer else None
                if again is None or again.how in {"ask", "nothing", "tell"}:
                    raise Unanswered
                whole, said = again.request, f"no, {answer}"
            if not whole:
                self.ui.status("Thinking…")
                both = f'"{past.request}", then "{said}"'
                raw = self.llm.chat(prompt.FOLLOW, both, None, MERGE_SCHEMA, self._cancel.is_set)
                whole = str(raw.get("request", "")).strip() or said
            self._write(after=past.request, whole=whole)
            self.ui.status(f"“{whole}”")
            return Result(True, "")

        result = self._attempt(request, work)
        self._whole = whole if result.ok and not result.text else ""
        return None if self._whole else result

    def _first_stays(self, request: str, found: followups.Found | None, result: Result) -> Result:
        """A corrected note or reminder is a new one, so say that the first is still there."""
        have = self.driver.apps()
        old = making.new(self._past.request, have) if found and found.instead and result.ok else None
        if old is None or making.new(request, have) is None:
            return result
        return replace(result, text=f"{result.text} The first {old.what} is still there.")

    def _several(self, request: str) -> list[str] | None:
        """ "Open Chrome, Obsidian and Gmail" as the single requests, when none of them needs a look at the screen."""
        if self._knows(request):
            return None
        steps, have = routines.split(request, self._knows), self.driver.apps()
        plain = all(self._knows(s) and self._on_its_own(s) and not making.new(s, have) for s in steps)
        return steps if len(steps) > 1 and plain else None

    def _one(self, request: str, guide: bool | None = None, sure: bool = True, amending: bool = False) -> Result:
        """Do a single request."""
        going_on = quick.normalise(request) in quick.CONTINUE
        self._home = self._home if amending or going_on else ""
        self._shut = self._shut if amending or going_on else 0
        self.driver.dock = re.search(r"\b(?:dock|icons?)\b", request, re.I) is not None
        self._whole = self._whole if going_on else request
        return self._attempt(request, lambda steps: self._do(request, steps, guide, sure, amending))

    def _attempt(self, request: str, work: Callable[[list[str]], Result]) -> Result:
        """Run `work` with a log of its own, and turn all that can end it into a result. It adds to the steps it gets."""
        self.request = request
        self._typed = None
        self._pressed = set()
        self._questions = 0
        self._closed = set()
        self._done_first = ""
        self._open_log(request)
        steps: list[str] = []
        try:
            result = work(steps)
        except Cancelled:
            result = Result(False, self.stop_reason or "Stopped.", steps, stopped=True)
        except Unanswered:
            result = Result(False, "Waiting for your answer. Ask me again when you're ready.", steps)
        except (ModelError, OSError) as e:
            result = Result(False, str(e), steps, refused=isinstance(e, NoControl))
        finally:
            self.acting = False
        if self._done_first:
            result = replace(result, text=f"{self._done_first} {result.text}")
        self._write(result=result.text, ok=result.ok)
        if self._log:
            self._log.close()
            self._log = None
        return result

    def _do(self, request: str, steps: list[str], guide: bool | None, sure: bool, amending: bool) -> Result:
        if quick.normalise(request) in quick.CONTINUE and self.last:
            request, done, self.request = self.last
            steps[:] = done
            amending = False
        elif not sure:
            request = self.request = self._whole = self._heard_right(request)
            if request and (done := self._about_routines(request)):  # "no, run my morning routine"
                self._whole = ""
                return done
        if guide is None:
            guide = quick.is_guide(request) and quick.match(request) is None and (
                quick.asks_the_way(request) or not self._elsewhere(request))
        asked = request
        if request and not guide:
            filled = self._fill_in(request)
            if filled != request:
                request = self._whole = filled
        if not guide and (name := apps.window_of(request, self.driver.apps())):  # "close the Chrome window"
            self.driver.open_app(name)
            request = "close this window"
        closing, rest = ([], "") if guide else apps.to_close(request, self.driver.apps())
        if closing:
            result = self._close(closing, steps)
            if not (rest and result.ok):
                return result
            self._done_first = result.text
            steps.clear()  # the rest is a request of its own
            return self._carry_out(rest, rest, steps, guide, amending)
        return self._carry_out(request, asked, steps, guide, amending)

    def _carry_out(self, request: str, asked: str, steps: list[str], guide: bool, amending: bool) -> Result:
        """Everything but closing apps. `asked` is the request without the answers to Tillu's questions."""
        action = quick.match(request)
        if not request:
            return Result(False, "Waiting for your answer. Ask me again when you're ready.", steps)
        if not guide and (want := tabs.wanted(quick.normalise(request))) and (closed := self._close_tabs(want, steps)):
            if not (want.rest and closed.ok):
                return closed
            self._done_first = f"{self._done_first} {closed.text}".strip()
            rest = request[-len(want.rest):] if request.lower().endswith(want.rest) else want.rest
            return self._carry_out(rest, rest, [], guide, amending)
        if total := sums.answer(quick.normalise(request)):
            self._whole = ""
            return Result(True, total)
        if guide:
            self._whole, self._asked_the_way = "", True
            return self._guide(request)
        if (want := video.asked(quick.normalise(request))) and (watched := self._watch(want, steps)):
            return watched
        if (place := web.visit(quick.normalise(request))) and not self._is_app(place):
            return self._visit(request, place, steps)
        if action and not self._pressed:  # else the player was asked already, and the model looks what came of it
            return self._quick(request, action)
        if not (steps or amending and self.last) and (typed := self._dictate(request)):
            return typed
        if amending and self.last:
            before, done, said = self.last
            steps[:] = done
            self.request = f"{said}\n{request}"  # safety checks use the user's words, not the model's
            request = asked = self._whole = self._merge(before, request)
        self.last = (request, steps, self.request)
        new = None if steps else making.new(request, self.driver.apps(), self.driver.front()[0])
        if new and new.what == "note" and not apps.meant(request, self.driver.apps()):
            new = replace(new, app=self._preferred(request) or new.app)
        # The words to write may name an app too, and that is not the one to go to.
        return (new and self._make(new, steps) or self._go_to_app(asked, steps)
                or self._act(new and new.rest or request, steps))

    # --- routines ---

    def _about_routines(self, request: str) -> Result | None:
        """Run, save, show or change a routine. None when the request is about something else."""
        if quick.normalise(request) in quick.CONTINUE and self._left:
            return self._run_all(*self._left)
        command = routines.understand(request, self.routines.names())
        if command is None:
            return None
        try:
            every = self.routines.all()
        except ValueError as e:
            return Result(False, str(e))
        if command.what == "run":
            result = self._run_all(command.name, self._unfold(command.name, every))
            self._whole = command.name
            return result
        meant_else = False

        def work(_steps: list[str]) -> Result:
            nonlocal meant_else
            result = self._keep(command, every)
            meant_else = result is None
            return result or Result(True, "")

        result = self._attempt(request, work)
        return None if meant_else else result

    def _unfold(self, name: str, every: dict[str, list[str]], inside: tuple[str, ...] = ()) -> list[str]:
        """The requests of a routine, and of the routines that it runs. One that runs itself does so only once."""
        steps = []
        for step in every[name]:
            other = routines.understand(step, list(every))
            if other and other.what == "run":
                steps += self._unfold(other.name, every, (*inside, name)) if other.name not in (*inside, name) else []
            else:
                steps.append(step)
        return steps

    def _run_all(self, name: str, steps: list[str]) -> Result:
        """One request after the other. When one fails, those that build on it are left out and the others still done."""
        self._left, failed, broken, said = None, [], False, []
        title = f"{name.capitalize()}, " if name else ""
        for n, step in enumerate(steps):
            if broken and not self._on_its_own(step):
                failed.append(f"{step}: left out")
                continue
            self.ui.status(f"{title}{n + 1} of {len(steps)}: {step}")
            before = self.last
            result = self._one(step)
            if result.refused:
                return result
            if result.stopped or self._cancel.is_set():
                again = "continue" if self.last and self.last is not before else step  # go on in the middle of it
                self._left = name, [again, *steps[n + 1:]] if not result.ok else steps[n + 1:]
                return Result(False, self.stop_reason or result.text, stopped=True)
            broken = not result.ok
            said.append(result.text.rstrip(".") + ".")
            if broken:
                failed.append(f"{step}: {result.text}")
        if failed:
            done = f"{len(steps) - len(failed)} of {len(steps)} done"
            return Result(False, "\n".join([f"{name.capitalize() + ': ' if name else ''}{done}. Not done:", *failed]))
        return Result(True, f"{name.capitalize()} is done." if name else " ".join(said))

    def _on_its_own(self, request: str) -> bool:
        """Does it say where, or does it need what the request before it has opened?"""
        action = quick.match(request)
        if action:  # "close this window" and "quit this app" are about what is in front
            return action.kind in {"open_app", "quit_app", "open_url", "system"} and action.text not in {"", "window close"}
        have = self.driver.apps()
        return bool(web.visit(quick.normalise(request)) or making.new(request, have) or apps.meant(request, have)
                    or apps.to_close(request, have)[0])

    def _knows(self, request: str) -> bool:
        """Is this a whole command, which needs no model to be understood?"""
        return self._score(request) == 2 or bool(apps.to_close(request, self.driver.apps())[0])

    def _keep(self, c: routines.Command, every: dict[str, list[str]]) -> Result | None:
        """Everything about routines but running them. None when it was not about a routine after all."""
        name, have = c.name, every.get(c.name, [])
        if c.what == "list":
            said = "\n".join(f"{n}: {', '.join(steps)}" for n, steps in every.items())
            return Result(True, said or "You have no routines yet. Say “when I say morning, open Chrome and Mail”.")
        if c.what == "show":
            return Result(True, f"{name.capitalize()}: {', '.join(have)}.")
        if c.what == "delete":
            if not c.plain and not questions.yes(self._ask(f"Delete the routine {name}?")):
                return Result(False, "Nothing was deleted.")
            self.routines.put(name, [])
            return Result(True, f"Deleted {name}. It was: {', '.join(have)}.")
        if c.what in {"add", "remove"}:
            return self._change(c, have)
        if c.what == "how":
            name = name or "morning"
            return Result(True, f"Say “add Mail to my {name} routine” or “remove Mail from my {name} routine”. To see and "
                                "change them all, choose Routines > Edit… in Tillu's menu.")
        if c.what == "rename":
            if not c.plain and not questions.yes(self._ask(f"Rename the routine {name} to {c.text}?")):
                return Result(False, "Nothing was renamed.")
            new = self._name_for(c.text, every)
            if not new or new == name:
                return Result(False, "Nothing was renamed.")
            self.routines.put(name, [])
            self.routines.put(new, have)
            return Result(True, f"{name.capitalize()} is called {new} now.")
        steps = self._steps_of(c.text) if c.what == "define" else self._lately(c)
        if steps is None:
            how = f"Say “when I say {name or 'morning'}, open Chrome and Mail” instead."
            return Result(False, f"I have done nothing yet that I could save. {how}") if c.plain else None
        if not steps:
            return Result(False, "Nothing was saved.")
        name = self._name_for(name, every)
        if not name:
            return Result(False, "Nothing was saved.")
        return self._save(name, steps)

    def _save(self, name: str, steps: list[str]) -> Result:
        if len(steps) > routines.MOST:
            return Result(False, f"That is {len(steps)} steps, and a routine can have {routines.MOST}. Nothing was saved.")
        self.routines.put(name, steps)
        self._recent = []
        return Result(True, f"Saved. Say “{name}” to run it: {', '.join(steps)}.")

    def _steps_of(self, text: str) -> list[str]:
        text = text or self._ask("What should it do?")
        return routines.split(text, self._knows) if text and not questions.no(text) == "" else []

    def _lately(self, c: routines.Command) -> list[str] | None:
        """The last requests. None when there are none, or when "save this as report" means the document."""
        since = time.monotonic() - 600
        done = [said for at, said in self._recent if at > since]
        if not done:
            return None
        if c.last:
            return done[-c.last:]
        if len(done) == 1 and c.plain:
            return done
        name = f"the routine {c.name}".strip()
        question = f"Save this as {name}?"
        if len(done) > 1:
            question = f"Should {name} do all {len(done)} of these, or only the last ones?"
        if not c.plain:  # "save this as report"
            question += " Or do you mean the document?"
        question += f" {', '.join(done)}."
        for ask in (question, "Please say “all”, or how many of the last, such as “the last two”."):
            answer = self._ask(ask)
            if not answer or questions.no(answer) == "":
                return []
            if not c.plain and re.search(r"\b(?:file|document|page)\b", answer, re.I):
                return None
            if steps := routines.picked(answer, done):
                return steps
        return []

    def _name_for(self, name: str, every: dict[str, list[str]]) -> str:
        """A name that can be said to run it. "" when there is none."""
        for _ in range(3):
            if not name:
                name = routines.tidy(self._ask("What do you want to say to run it?"))
            elif name in every:
                answer = self._ask(f"You already have a routine {name}. Replace it?")
                if questions.yes(answer):
                    return name
                name = routines.tidy(questions.no(answer) or "")
            elif routines.unusable(name, self._taken):
                name = routines.tidy(self._ask(f"“{name.capitalize()}” already does something else. What should I call it?"))
            else:
                return name
            if not name:
                return ""
        return ""

    def _taken(self, name: str) -> bool:
        """Is this a command already, or the name of an app?"""
        return self._knows(name) or name in {n.lower() for n in self.driver.apps()}

    def _change(self, c: routines.Command, have: list[str]) -> Result | None:
        """Add steps to a routine, or take some out. None for "add milk to groceries" when that is a list elsewhere."""
        if c.what == "add":
            if re.fullmatch(r"(?:an?|another|one more|some) (?:new )?steps?|something(?: else)?", c.text, re.I):
                c = replace(c, text=self._ask("What should it do?"))
                if not c.text or questions.no(c.text) == "":
                    return Result(False, "Nothing was changed.")
            text = c.text if self._knows(c.text) or not self._knows(f"open {c.text}") else f"open {c.text}"
            steps = routines.split(text, self._knows)
            if not c.plain and not all(map(self._knows, steps)):
                return None
            return self._save(c.name, [*steps, *have] if c.first else [*have, *steps])
        words = set(re.findall(r"\w+", c.text.lower())) - {"open", "the", "step", "and"}
        if last := re.fullmatch(r"(?:the )?(last|first)(?: (?:one|step))?", c.text, re.I):
            words = set(re.findall(r"\w+", have[-1 if last[1].lower() == "last" else 0].lower()))
        out = [s for s in have if words and words <= set(re.findall(r"\w+", s.lower()))]
        if not out:
            return Result(False, f"{c.name.capitalize()} has no such step. It does: {', '.join(have)}.") if c.plain else None
        if len(out) == len(have):
            return Result(False, f"That is all that {c.name} does. Say “delete the {c.name} routine” instead.")
        return self._save(c.name, [s for s in have if s not in out])

    def makes_sense(self, text: str) -> int:
        """Score what was heard: 2 for a command that needs no model, 1 if it names an installed app, 0 otherwise."""
        if found := self._follow_up(text):
            return 1 if found.how == "merge" else 2
        return self._score(text)

    def _score(self, text: str) -> int:
        have = self.driver.apps()
        action = quick.match(text)
        if action and action.text and action.kind in {"open_app", "quit_app"}:
            try:
                apps.find(action.text, have)
            except LookupError:
                action = None
        said = quick.normalise(text)
        if routines.understand(text, self.routines.names()) or tabs.wanted(said):
            return 2
        if (action or web.visit(said) or video.asked(said) or quick.dictated(text) or sums.answer(said)
                or making.new(text, have)):
            return 2
        return 1 if apps.meant(text, have) or apps.made_in(text, have) else 0

    def _fill_in(self, request: str) -> str:
        """Ask for what a request leaves out, one thing after the other. "" when there is no answer.

        Without this the model makes it up, or writes down the request itself: "take a note".
        """
        have, chatting = self.driver.apps(), safety.is_chat(*self.driver.front())
        for _ in range(3):
            said = quick.normalise(request)
            if gap := questions.missing(said, chatting):
                question, whole = gap
            elif what := quick.unsaid(request):
                question, whole = f"What should the {what} say?", said.replace("{", "(").replace("}", ")") + ": {}"
            elif making.has_no_time(request, have):
                question, whole = "When is it?", request.rstrip(" .!").replace("{", "(").replace("}", ")") + " {}"
            else:
                break
            answer = self._ask(question)
            if not answer:
                return ""
            request = self.request = whole.replace("{}", answer)  # all of it is the user's own words
            self._write(filled=request)
        return request

    def _heard_right(self, request: str) -> str:
        """Two speech models wrote down different things and neither is a command it knows. "" when there is no answer."""
        answer = self._ask(f"Did you say: {request}?")
        if not answer or questions.yes(answer):
            return answer and request
        other = questions.no(answer)
        if other is None:
            return answer  # said again, which is what most people do
        return other or self._ask("What should I do then?")

    def _preferred(self, request: str) -> str:
        """The app for a job that several can do. It asks once and remembers. "" when this is no such job."""
        found = questions.job(request, self.driver.apps())
        if found is None:
            return ""
        job, there = found
        if len(there) == 1 or self.driver.front()[0] in there:
            return self.driver.front()[0] if self.driver.front()[0] in there else there[0]
        if (usual := getattr(self.cfg, job.setting)) in there:
            return usual
        for question in (f"In {questions.listed(there)}?", f"Please say {questions.listed(there)}."):
            answer = self._ask(question)
            if not answer:
                break
            if app := questions.chosen(answer, there):
                setattr(self.cfg, job.setting, app)
                self.remember(job.setting, app)
                self.ui.status(f"I'll use {app} for that from now on.")
                return app
        raise Unanswered

    def _merge(self, before: str, change: str) -> str:
        """Turn a request and a change to it into one plain request, which small models follow more reliably."""
        raw = self.llm.chat(prompt.MERGE, f'"{before}", then "{change}"', None, MERGE_SCHEMA, self._cancel.is_set)
        merged = str(raw.get("request", "")).strip() or change
        self._write(before=before, change=change, merged=merged)
        self.ui.status(f"“{merged}”")
        return merged

    # --- modes ---

    def _guide(self, request: str) -> Result:
        self.ui.status("Looking…")
        frame = self.driver.frame()
        raw = self.llm.chat(prompt.GUIDE, prompt.user_message(request, frame, [], []), frame.image, GUIDE_SCHEMA,
                            self._cancel.is_set)
        answer = str(raw.get("answer", "")).strip() or "I don't see that on this screen."
        marks = []
        for m in raw.get("marks", []):
            x, y, _ = snap(Action("click", target=str(m["label"]), x=m["x"], y=m["y"]), frame)
            marks.append((x, y, str(m["label"])))
        self._write(guide=raw)
        self.ui.marks(marks, answer)
        return Result(True, answer)

    def _is_app(self, place: web.Visit) -> bool:
        """ "Open ChatGPT" means the app when there is one."""
        return not (place.query or place.browser) and place.site in {n.lower() for n in self.driver.apps()}

    def _visit(self, request: str, place: web.Visit, steps: list[str]) -> Result:
        self.request += f"\n{place.url}"  # built from the user's words, so it counts as named
        self._perform(Action("open_url", text=place.url, browser=place.browser, shown=place.doing), self.driver.frame())
        steps.append(place.said)
        if not place.rest:
            return Result(True, place.said, steps)
        self._cancel.wait(self.settle)  # give the page a moment to load before the first screenshot
        at = request.lower().rfind(place.rest)
        rest = request[at:] if at >= 0 else place.rest  # with its capitals, which text to write needs
        task = f"{rest}\nThe page for it is open: {place.said}"
        self.last = (task, steps, self.request)
        return self._act(task, steps, {video.PLAY: True} | video.wanted(self.request) if place.plays else {})

    def _watch(self, want: dict[str, bool], steps: list[str]) -> Result | None:
        """Play, pause or fill the screen with the player's own buttons. None when that is left to the model.

        Each is pressed once. macOS can be late to rename a button, and a second press would undo the first.
        """
        for which, on in want.items():
            player = self._player()
            if player.now(which) is None:
                return None
            if self._is(which, player) is on:
                continue
            if which in self._pressed:
                return None
            self._pressed.add(which)
            frame, button = self.driver.frame(), player.buttons[which]
            x, y = frame.to_grid(*button.rect.center)
            done = self._perform(Action("click", target=button.label, x=x, y=y), frame)
            if done.startswith("Not done"):
                return Result(False, done, steps)
            steps.append(done)
            if not self._comes_to(which, on):
                return None
        return Result(True, f"It's {' '.join(video.SAID[w, on] for w, on in want.items())}.", steps)

    def _opened(self, want: dict[str, bool], steps: list[str]) -> Result | None:
        """Finish once a video has opened. Its buttons tell sooner and better than another look of the model."""
        deadline = time.monotonic() + self.settle + 1.5
        while len(self._player().buttons) < 2:  # still loading, or it did not open
            if time.monotonic() > deadline:
                return None
            if self._cancel.wait(0.2):
                raise Cancelled
        self._comes_to(video.PLAY, True)  # most start by themselves
        return self._watch(want, steps)

    def _player(self, spot: list[float] | None = None) -> video.Player:
        """The player's buttons now. Those at `spot` count first, since a slideshow may have a Pause button too."""
        controls = self.driver.controls()
        there = video.player([e for e in controls if spot and e.rect.contains(*spot)])
        return video.Player(video.player(controls).buttons | there.buttons)

    def _comes_to(self, which: str, on: bool) -> bool:
        """Give the player a moment to change, since full screen is animated."""
        deadline = time.monotonic() + self.settle + 1.5
        while (player := self._player()).now(which) is not on:
            if time.monotonic() > deadline:
                return self._is(which, player) is on
            if self._cancel.wait(0.2):
                raise Cancelled
        return True

    def _is(self, which: str, player: video.Player) -> bool | None:
        """How the video is. A picture that moves plays, even while its button still says "Play"."""
        now = player.now(which)
        return True if which == video.PLAY and now is False and self._moves(player.picture()) else now

    def _moves(self, area: Rect | None) -> bool:
        if area is None:
            return False
        bounds, before = self.driver.frame().bounds, self.driver.peek()
        for _ in range(4):
            if self._cancel.wait(self.settle / 5):
                raise Cancelled
            if sight.share_changed(before, self.driver.peek(), area, bounds) > 0.02:  # more than a spinner
                return True
        return False

    def _make(self, new: making.New, steps: list[str]) -> Result | None:
        """Make a new note, reminder, event or folder the way its app does. None to let the model go on from there."""
        self._home, self._came_from = new.app, self.driver.front()[0]
        if new.folder:
            steps.append(self.driver.system(f"folder {new.folder}"))
        elif not self.driver.in_front(new.app):
            steps.append(done := self._open_home())
            if not self.driver.in_front(new.app):
                return Result(False, done, steps)
        made = self._perform(Action("press", keys=new.keys), self.driver.frame())
        if made.startswith("Not done"):
            return Result(False, made, steps)
        steps.append(f"Made a new {new.what} with {'+'.join(new.keys)}")
        if not self._is_new():
            self._write(making="there is no empty field")
            return None
        if new.text:
            frame, field = self.driver.frame(), self.driver.focus()
            x, y = frame.to_grid(*field.rect.center)
            a = Action("type", target=new.what, x=x, y=y, text=new.text, enter=new.enter, here=True)
            try:
                done = self._perform(a, frame)
            except LookupError as e:
                done = f"Not done: {e}."
            if done != a.describe():  # it was refused, or the text did not arrive as it should
                return Result(False, done, steps)
            steps.append(done)
        if new.rest:
            return None
        said = f": “{longtext.brief(' / '.join(new.text.splitlines()))}”" if new.text else ""
        when = f" {self._set_time(new.text)}" if new.timed else ""
        return Result(True, f"Made a new {new.what}{said}.{when}", steps)

    def _set_time(self, text: str) -> str:
        """Reminders offers a time for the words just typed, and Down and Return accept it. Then they leave the name. Say
        when it goes off, as the app itself shows it. A reminder that stays silent is worse than none."""
        self._cancel.wait(self.settle)
        for key in ("down", "enter"):
            self._perform(Action("press", keys=(key,)), self.driver.frame())
        field = self.driver.focus()
        name = field.value.strip() if field else ""
        if not name or making.has_time(name) or not text.lower().startswith(name.lower()):
            return "But I could not set its time, so it may not go off. Please set it in Reminders."
        y = field.rect.center[1]
        rows = [e.label for e in self.driver.controls() if e.rect.y <= y <= e.rect.y + e.rect.h]
        at = next((m[1] for label in rows if (m := re.match(r"Incomplete, (.+)", label))), "")
        self.driver.press(["esc"])
        return f"It goes off {at[0].lower()}{at[1:]}." if at else "Please check its time in Reminders."

    def _is_new(self) -> bool:
        """Is the cursor in a field that is empty, or whose name is selected to be typed over? An app takes a moment."""
        deadline = time.monotonic() + self.settle + 1.5
        while True:
            field = self.driver.focus()
            if field is not None and not field.secure:
                value = field.value.strip()
                if not value or value == (self.driver.selected() or "").strip():
                    return True
            if time.monotonic() > deadline:
                return False
            if self._cancel.wait(0.1):
                raise Cancelled

    def _close(self, names: list[str], steps: list[str]) -> Result:
        """Close apps and believe macOS that they are, not the picture: their icons can stay in the Dock."""
        shut, other = [], []
        for name in names:
            done = self._perform(Action("quit_app", text=name), self.driver.frame())
            steps.append(done)
            if done.startswith("Closed "):
                shut.append(done.removeprefix("Closed ").rstrip("."))
            else:
                other.append(done)
        said = [f"Closed {' and '.join(shut)}."] if shut else []
        fine = all(done.endswith("isn't open.") for done in other)
        return Result(fine, " ".join(said + other), steps)

    def _close_tabs(self, want: tabs.Want, steps: list[str]) -> Result | None:
        """Close the tabs that are meant and no other. None when macOS does not tell which tabs there are."""
        if want.this and not want.others:
            return self._quick("close this tab", quick.match("close this tab"))
        there = self.driver.tabs(want.browser)
        browsers = list(dict.fromkeys(t.app for t in there))
        found = next((fit for app in browsers if (fit := tabs.fitting(want, [t for t in there if t.app == app]))), [])
        if not there:
            return None
        if not found and not want.browser and want.name and self.driver.front()[0] not in browsers and (
                self._shows(want.name, self.driver.frame())):
            return None  # the app in front has tabs of its own kind
        if not found:
            called = f"a tab called {want.name}" if want.name else "that tab" if want.place else "other tabs"
            if not want.name and not want.place:
                return Result(True, "There are no other tabs.")
            answer = self._ask(f"I don't see {called}. Which one do you mean?\n{tabs.listed(there)}")
            found = tabs.picked(answer, there) if answer and questions.no(answer) is None else []
        if len(found) > 1 and not want.every and not tabs.one_each(want.name, found):
            of = f" with {want.name}" if want.name else ""
            answer = self._ask(f"I see {len(found)} tabs{of}. Which one?\n{tabs.listed(found)}")
            found = tabs.picked(answer, found) if answer and questions.no(answer) is None else []
        elif len(found) > 3 and not want.name:
            found = found if questions.yes(self._ask(f"Close {len(found)} tabs?\n{tabs.listed(found)}")) else []
        if not found:
            return Result(False, "I closed nothing.")
        shut = []
        for tab in found:
            title = tabs.brief(tab.title)
            self.ui.status(f"Close “{title}”")
            self._check()
            self.acting = True
            try:
                why = self.driver.close_tab(tab)
            finally:
                self.acting = False
            self._write(close_tab=tab.title, app=tab.app, came_of_it=why or "closed")
            if why:
                done = f"Closed {len(shut)} tabs. " if shut else ""
                return Result(False, f"{done}“{title}” is still open: {why}.", steps)
            shut.append(title)
            steps.append(f"Closed the tab “{title}”")
        return Result(True, f"Closed the tab “{shut[0]}”." if len(shut) == 1 else f"Closed {len(shut)} tabs.", steps)

    def _tab_wanted(self) -> tabs.Want | None:
        """The tab that this task is to close, when that is a single one."""
        said = quick.normalise(self.request.partition("\n")[0])
        want, action = tabs.wanted(said), quick.match(said)
        if want is None and action and action.kind == "quit_app" and action.text.lower() in web.SITES:
            want = tabs.Want(name=action.text)
        return None if want is None or want.every else want

    def _shuts(self, a: Action) -> bool:
        """Does this close a tab or a window?"""
        if a.kind == "press":
            return "cmd" in a.keys and a.keys[-1:] == ("w",)
        about = re.search(r"\b(?:tabs?|windows?)\b", self.request, re.I)
        return a.kind == "click" and about is not None and re.fullmatch(
            r"(?:the )?(?:close(?: (?:this |the )?(?:tab|window))?|[x×])(?: button)?", _low(a.target)) is not None

    def _shut_already(self, a: Action) -> tuple[str, str] | None:
        """⌘W closes whatever is in front, and there is always another one. Once is enough, unless more are asked for."""
        if not self._shut or not self._shuts(a) or SEVERAL.search(self.request):
            return None
        return "It is closed.", "You have closed a tab or window for this task already, and only one was asked for."

    def _wrong_tab(self, a: Action, frame: Frame) -> str:
        """Why this would close something else than the tab that was asked for, "" when it would not."""
        want = self._tab_wanted()
        if want is None:
            return ""
        all_of_them = a.kind == "press" and (a.keys[-1:] == ("q",) or self._shuts(a) and a.keys != ("cmd", "w"))
        if a.kind == "quit_app" or all_of_them:
            return "That closes all tabs, and only one was asked for, so I closed nothing."
        if a.kind != "press" or not self._shuts(a) or self._shut or not want.name or not frame.window:
            return ""
        return "" if tabs.named(want.name, [tabs.Tab(frame.window, frame.app)]) else (
            f"The tab in front is “{tabs.brief(frame.window)}”, and not {want.name}, so I closed nothing.")

    def _elsewhere(self, request: str) -> bool:
        """Is this about another app than the one in front?"""
        have = self.driver.apps()
        name = apps.meant(request, have) or apps.made_in(request, have)
        return name is not None and not self.driver.in_front(name)

    def _left_home(self, led: bool) -> bool:
        """Is another app in front than the one this task is for? After a step of its own the task may go on there, as when
        a link opens the browser, but never in the app that you came from."""
        if not self._home or self.driver.in_front(self._home):
            return False
        if led and self.driver.front()[0] != self._came_from:
            self._home = ""
            return False
        return True

    def _go_to_app(self, request: str, steps: list[str]) -> Result | None:
        """Bring the app that the request is for to the front, before the model sees another one it could click in."""
        if steps:  # resuming, so stay where the task left off
            return None
        have, (self._came_from, title) = self.driver.apps(), self.driver.front()
        if apps.starts_here(request):
            return None
        self._home = apps.meant(request, have) or apps.made_in(request, have) or ""
        if not self._home and not apps.about_screen(request):
            self._home = self._preferred(request) or self._pick_app(request, have, title)
        if not self._home or self.driver.in_front(self._home):
            return None
        done = self._open_home()
        steps.append(done)
        return None if self.driver.in_front(self._home) else Result(False, done, steps)

    def _open_home(self) -> str:
        """Bring the app that this task is for to the front, and say what came of it."""
        try:
            done = self._perform(Action("open_app", text=self._home), self.driver.frame())
        except LookupError as e:
            return f"Not done: {e}."
        if done.startswith("Not done") or self.driver.in_front(self._home):
            return done
        return f"{self._home} does not come to the front."

    def _pick_app(self, request: str, have: dict[str, Path], title: str) -> str:
        """Ask the model which of the installed apps a request is for, when it does not say so. "" to stay in this one."""
        names = sorted(n for n in have if not NO_WORK.search(n))
        here = f"Open now: {self._came_from}" + (f", window “{title[:80]}”" if title else "")
        self.ui.status("Thinking…")
        try:
            raw = self.llm.chat(prompt.PICK + ", ".join(names), f"{here}\nRequest: {request}", None, pick_schema(names),
                                self._cancel.is_set)
        except ValueError:
            return ""
        name = raw.get("app")
        self._write(picked=name)
        both_browsers = {str(name).lower(), self._came_from.lower()} <= safety.BROWSERS  # the one that is open will do
        return "" if name not in have or both_browsers else name

    def _quick(self, request: str, action: Action) -> Result:
        if action.kind == "system":
            return self._system(action)
        frame = self.driver.frame()
        if action.kind == "quit_app" and not action.text:  # "quit this app"
            action.text = frame.app
            self.request += f"\n{frame.app}"
        try:
            # An app of exactly this name is closed before it comes to this. Gmail is not Mail.
            if action.kind == "quit_app" and action.text.lower() in web.SITES:
                raise LookupError(f"{action.text} is a site")
            done = self._perform(action, frame)
        except LookupError as e:
            if action.kind == "open_app" and not self._shows(action.text, frame):
                return self._other_app(request, action.text)
            site = tabs.Want(name=action.text)  # "close YouTube"
            if action.kind == "quit_app" and tabs.fitting(site, self.driver.tabs()):
                return self._close_tabs(site, [])
            if action.kind in {"open_app", "quit_app"}:  # not an app, so let the model look at the screen
                steps: list[str] = []
                self.last = (request, steps, self.request)
                return self._act(request, steps)
            return Result(False, str(e))
        return Result(not done.startswith("Not done"), done, [done])

    def _other_app(self, request: str, name: str) -> Result:
        """No app of this name is there. Perhaps it was misheard, or it has another name."""
        gone = f"I can't find an app called {name}."
        answer = self._ask(f"{gone} Which app do you mean?")
        meant = apps.names_in(answer, self.driver.apps()) if answer else []
        if not answer or questions.no(answer) == "":
            return Result(False, gone)
        if not meant:  # "the icon on the left"
            steps: list[str] = []
            self.last = (request, steps, self.request)
            return self._act(f"{request}\nThe user adds: {answer}", steps)
        done = self._perform(Action("open_app", text=meant[0]), self.driver.frame())
        return Result(not done.startswith("Not done"), done, [done])

    @staticmethod
    def _shows(name: str, frame: Frame) -> bool:
        """Is there something of this name to open on the screen?"""
        words = name.lower().split()
        return any(all(w in _name(e).lower() for w in words) for e in frame.elements)

    def _system(self, a: Action) -> Result:
        """Volume, music, lock and the like. They touch no app, so there is no screen to look at and nothing to approve.

        The Bin is the exception, because what is in it cannot come back.
        """
        if a.text == "bin empty":
            if self.driver.system("bin look") == "empty":
                return Result(True, "The Bin is empty already.")
            if not self.ui.confirm("Empty the Bin?\nWhat is in it is gone for good."):
                self._check()
                return Result(False, "Not done: the Bin stays as it is.")
        self.ui.status("" if a.text == "screenshot" else a.describe())  # a caption would be in the picture
        self._check()
        try:
            done = self.driver.system(a.text)
        except LookupError as e:
            return Result(False, f"{e}.")
        return Result(True, done, [done])

    def _dictate(self, request: str) -> Result | None:
        """Type the user's own words where the cursor is. None when it asks for more or no text field has the cursor."""
        if (a := quick.dictated(request)) is None:
            return None
        if self._cancel.wait(min(self.settle, 0.2)):  # the focus comes back from the box this may have been typed in
            raise Cancelled
        field = self.driver.focus()
        # "Type hello into Slack" is not for the app in front.
        if field is None or apps.meant(re.sub(r"\binto\b", "in", request, flags=re.I), self.driver.apps()):
            return None
        frame = self.driver.frame()
        a.target = "search" if field.role == "search field" else field.label
        a.x, a.y = frame.to_grid(*field.rect.center)
        try:
            done = self._perform(a, frame)
        except LookupError as e:
            done = f"Not done: {e}."
        as_said = done == a.describe()
        return Result(as_said, a.describe(brief=True) if as_said else done, [done])

    def _type_here(self, a: Action) -> str | None:
        """Type at the cursor without a click, which would move it."""
        field = self.driver.focus()
        if field is None:  # it was there before the question on the screen
            raise LookupError("the cursor is no longer in a text field")
        if (why := self.driver.typing_blocked()) or field.secure:
            raise LookupError(why or "that is a password field, and I never type in those")
        text = a.text
        if "\n" in text and field.rect.h <= ONE_LINE:  # where a new line could send it
            text = " ".join(text.split())
        self.driver.type_text(text)
        shows = self._shows_instead(text, *field.rect.center)
        if a.enter:
            time.sleep(0.05)
            self.driver.press(["enter"])
        return f"{a.describe()}, but the field says “{' '.join(shows.split())[-60:]}”" if shows else None

    def _act(self, task: str, steps: list[str], want: dict[str, bool] | None = None) -> Result:
        """Look, decide and act until the task is done. `want` is how a video should end up when that is all of it."""
        last_key, repeats, still = None, 0, False
        errors, looked, checked = 0, False, False
        told: set[str] = set()  # what the model has been told is done already
        known: dict[str, Element] = {}  # switches, as they were seen last
        notes: list[str] = []
        led, returned = False, 0
        picked: set[str] = set()  # names that several controls had, and the user said which
        trail: list[tuple] = []  # what was done since the last question
        task, texts = longtext.take_out(task, self.request)
        left = self.cfg.max_steps
        while True:
            if not left:
                if not self._may_ask() or not questions.yes(self._ask("This takes longer than I thought. Shall I go on?")):
                    return Result(False, f"Stopped after {len(steps)} steps. Say “continue” to go on.", steps)
                left = self.cfg.max_steps
            left -= 1
            self._check()
            self.ui.status("Thinking…")
            if self._left_home(led):
                returned += 1
                if returned > 2:
                    return Result(False, f"{self._home} does not stay in front, so I stopped.", steps)
                self._open_home()
            frame = self.driver.frame()
            t0 = time.monotonic()
            try:
                raw = self.llm.chat(prompt.ACT, prompt.user_message(task, frame, steps, notes), frame.image, ACT_SCHEMA,
                                    self._cancel.is_set, self._show_thought)
                action = parse(raw)
            except ValueError as e:
                errors += 1
                self._write(unusable=str(e))
                if errors >= 3:
                    return Result(False, f"The model kept writing actions I could not use ({e}).", steps)
                notes = [f"Your last reply was not usable: {e}"]
                continue
            self._write(action=raw, seconds=round(time.monotonic() - t0, 2), stats=self.llm.last_stats)
            notes = []
            talks = action.kind in {"done", "ask"}  # to the user, who knows no placeholders
            action.text = longtext.put_back(action.text, [longtext.brief(t) for t in texts] if talks else texts)
            if action.kind == "done":
                # The screenshot is seconds old, and a switch can be slow, so one that looks wrong is read again.
                wrong = switches.wrong(task, frame.elements) and switches.wrong(task, self.driver.controls(quick=True))
                shows = [f"macOS shows “{e.label}” as {e.value}." for e in wrong]
                if shows and not checked:
                    checked = True
                    notes = [f"{' '.join(shows)} If the task asks for the other state, change it before you use done."]
                    continue
                if self._may_ask() and GIVES_UP.search(action.text) and not quick.is_question(task):
                    task, notes = self._advised(task, f"{action.text.rstrip()} What should I do?", steps)
                    continue
                self.last = None
                want = video.wanted(self.request)
                if want and self._player().lacks(want) and (watched := self._watch(want, steps)):
                    return watched  # the model took a paused video for one that plays
                return Result(True, " ".join([action.text or "Done.", *shows]), steps)
            if self._home and not self.driver.in_front(self._home):  # another app came to the front meanwhile
                self._write(away=action.describe())
                continue
            led = False
            if action.kind == "ask":
                task, notes = self._advised(task, action.text, steps)
                continue
            if wrong := self._wrong_tab(action, frame):
                if wrong in told:
                    return Result(False, wrong, steps)
                told.add(wrong)
                notes = [f"{wrong} Click the tab that was asked for, and then press cmd+w."]
                continue
            if already := (self._typed_already(action, frame) or self._closed_already(action) or self._shut_already(action)
                           or self._would_undo(action, frame)):
                state, why = already
                if state in told:
                    return Result(True, state, steps)
                told.add(state)
                notes = [longtext.hide(f"{why} If every part of the task is done, use done.", texts)]
                continue
            stale = action.kind in AIMED and not self._still_there(action, frame)
            if stale and not looked:  # only once in a row, because some pages never stop changing
                looked = True
                self._write(stale=action.describe())
                self._settle()
                notes = ["The screen changed while you were thinking, so nothing was done. Look at it again."]
                continue
            looked = False
            key = action.signature()
            repeats = repeats + 1 if key == last_key and still else 0
            last_key = key
            if repeats >= 2:
                tried = action.describe(brief=True)
                if not self._may_ask():
                    return Result(False, f"I'm stuck: “{tried}” changes nothing.", steps)
                task, notes = self._advised(task, f"I'm stuck. “{tried}” changes nothing. What should I do?", steps)
                last_key, repeats = None, 0
                continue
            trail.append(key)
            if len(trail) > 4 and trail[-1] == trail[-3] == trail[-5] != trail[-2] == trail[-4] and self._may_ask():
                again = f"“{action.describe(brief=True)}”"
                said = self._ask(f"I keep going back and forth, and would do {again} again. Is it done?")
                if questions.yes(said):
                    self.last = None
                    return Result(True, "Done.", steps)
                if not said:
                    raise Unanswered
                steps.append(f"Asked whether it is done. The user answered: {said}")
                task, notes, trail = f"{task}\nThe user adds: {said}", [f"The user just said: “{said}”."], []
                continue
            if action.kind.endswith("click") and (alike := self._alike(action, frame)) and _low(action.target) not in picked:
                picked.add(_low(action.target))
                self._point_out(action, alike, frame)
            try:
                outcome = self._perform(action, frame)
            except LookupError as e:
                outcome = f"{action.describe()}: failed, {e}"
            except Cancelled:
                if self._sent:  # it was carried out, so "continue" must not repeat it
                    steps.append(longtext.hide(action.describe(), texts))
                raise
            if outcome.startswith("Not done"):
                return Result(False, outcome, steps)
            led = self._sent
            notes = []
            if action.kind != "wait" and sight.unchanged(self.driver.peek(), frame.fingerprint):
                ready = action.kind == "click" and self.driver.focus() is not None
                outcome += " (the text there is ready for you to type)" if ready else " (the screen did not change)"
                still = True
                if action.kind == "click" and not ready:
                    notes = ["That click changed nothing, so do something else. To change a text, use type on it."]
            else:
                still = False
            steps.append(longtext.hide(outcome, texts))
            if self._shuts(action) and not still:
                self._shut += 1
                if (tab := self._tab_wanted()) and not tab.rest:
                    self.last = None
                    return Result(True, "Closed the tab.", steps)
            if want and action.kind in {"click", "double_click"} and not still and (watched := self._opened(want, steps)):
                self.last = None
                return watched
            if action.kind == "click" and not still:
                if state := switches.settled(task, lambda: self.driver.controls(quick=True), known):
                    self.last = None
                    return Result(True, state, steps)

    def _may_ask(self) -> bool:
        return self._questions < MOST_QUESTIONS

    def _advised(self, task: str, question: str, steps: list[str]) -> tuple[str, list[str]]:
        """Ask in the middle of a task. The answer becomes a part of the task, which small models follow best."""
        answer = self._ask(question)
        if not answer:
            raise Unanswered
        steps.append(f"Asked: {question} The user answered: {answer}")
        return f"{task}\nThe user adds: {answer}", [f"The user just said: “{answer}”. Do that next."]

    def _alike(self, a: Action, frame: Frame) -> list[Element]:
        """All controls of the name that this click is for, when the request names it and does not say which one."""
        want = _low(a.target)
        said = " ".join(self.request.lower().split())
        if len(want) < 3 or want not in said or WHICH.search(said.replace(want, " ")):
            return []
        found: list[Element] = []
        for e in sorted(frame.elements, key=lambda e: e.rect.w * e.rect.h):
            if _low(_name(e)) == want and "text" not in e.role and not any(e.rect.contains(*f.rect.center) for f in found):
                found.append(e)  # a link and the button in it are one thing
        found.sort(key=lambda e: (round(e.rect.y / 20), e.rect.x))  # as one reads them
        return found if 1 < len(found) <= 6 and self._may_ask() else []

    def _point_out(self, a: Action, alike: list[Element], frame: Frame) -> None:
        """Number the controls on the screen, ask which one is meant, and aim there."""
        name = _name(alike[0])
        self.ui.marks([(*e.rect.center, name) for e in alike], "")
        for question in (f"I see {len(alike)} called {name}. Which one? I numbered them.", "Please say its number."):
            answer = self._ask(question)
            if not answer:
                break
            if n := questions.number(answer, len(alike)):
                a.x, a.y = frame.to_grid(*alike[n - 1].rect.center)
                return
        raise Unanswered

    # --- one action ---

    def _perform(self, a: Action, frame: Frame) -> str:
        self._sent = False
        what = a.describe(brief=True)
        x = y = 0.0
        label = ""
        if a.points:
            x, y, label = snap(a, frame) if a.kind != "scroll" else (*frame.to_screen(a.x, a.y), "")
        if a.kind == "type" and (why := self._typing_problem(x, y, frame)):
            return f"Not done: {why}."
        role = next((e.role for e in frame.elements if label and e.label == label and e.rect.contains(x, y)), "")
        verdict = safety.check(a, frame, self.cfg, label, self.request, self._field(a, x, y, frame), role)
        self._write(verdict=verdict.decision, reason=verdict.reason, at=[round(x), round(y)], element=label)
        if verdict.decision == safety.BLOCK:
            return f"Not done: {verdict.reason}."
        if a.points:
            self.ui.aim(x, y, label or a.target)
        if verdict.decision == safety.ASK:
            self.ui.status("Waiting for your OK")
            if not self.ui.confirm(f"{what}?\n{verdict.reason[:1].upper()}{verdict.reason[1:]}."):
                self._check()
                return f"Not done: you said no to “{what}”."
            self._check()
        self.ui.status(what)
        self._check()
        self.acting = True
        try:
            came_of_it = self._send(a, x, y, frame)
            self._sent = True
        finally:
            self.acting = False
        self._settle()
        return came_of_it or a.describe()

    def _field(self, a: Action, x: float, y: float, frame: Frame) -> str | None:
        """The name of the text field this step works in, by macOS or else by the model. None when there is none."""
        if a.kind == "type":
            fields = [e for e in frame.elements if "text" in e.role and e.rect.contains(x, y)]
            return min(fields, key=lambda e: e.rect.w * e.rect.h).label or a.target if fields else a.target
        if a.kind != "press" or (field := self.driver.focus()) is None:
            return None
        return "search" if field.role == "search field" else field.label

    def _send(self, a: Action, x: float, y: float, frame: Frame) -> str | None:
        """Carry out the action. Returns a description of the outcome when it differs from the request."""
        d = self.driver
        if a.kind in {"click", "double_click", "right_click"}:
            d.click(x, y, "right" if a.kind == "right_click" else "left", 2 if a.kind == "double_click" else 1)
        elif a.kind == "type":
            return self._type_here(a) if a.here else self._type(a, x, y, frame)
        elif a.kind == "press":
            d.press(list(a.keys))
        elif a.kind == "scroll":
            d.scroll(x, y, a.direction, 10)
        elif a.kind == "drag":
            d.drag(x, y, *frame.to_screen(a.to_x, a.to_y))
        elif a.kind == "open_app":
            a.text = d.open_app(a.text)
        elif a.kind == "quit_app":
            done = d.quit_app(a.text)
            if not done.endswith("unsaved work."):  # it is closed now, or was before
                name = next(iter(apps.names_in(a.text, d.apps())), a.text)
                self._closed.add(name)
                self._home = "" if self._home == name else self._home
            return done
        elif a.kind == "open_url":
            d.open_url(a.text, a.browser)
        elif a.kind == "wait":
            self._cancel.wait(1.5)

    def _type(self, a: Action, x: float, y: float, frame: Frame) -> str | None:
        """Type into a field. The field itself decides between replacing and adding, since small models confuse the two."""
        d = self.driver
        d.click(x, y)
        time.sleep(0.15)
        self._check()
        if why := d.typing_blocked():  # the click may have landed in a password field
            raise LookupError(why)
        field = d.focus()
        holds = field.value.strip() if field else ""
        one_line = field is not None and field.rect.h <= ONE_LINE
        replace = a.replace or (one_line and holds != "" and not ADDING.search(self.request))
        text, enter, old = a.text, a.enter, ""
        if one_line and "\n" in text:
            enter, text = enter or text.endswith("\n"), " ".join(text.split())
        if replace:
            # A triple click selects one line or paragraph. Cmd+A could select a whole document.
            d.click(x, y, count=3)
            time.sleep(0.15)
            old = (d.selected() or "").strip()
            if len(old) > MOST_REPLACED:
                raise LookupError("that selected a whole passage, not a title or a field")
            enter = enter or (one_line and frame.app.lower() in RETURN_KEEPS_IT)
        elif holds:
            d.press(["cmd", "down"])  # move to the end first
            if not one_line and not text.startswith("\n"):
                self._new_line(frame.app)
        if text:
            d.type_text(text)
        elif replace:
            d.press(["delete"])
        shows = self._shows_instead(text, x, y)  # before Return, which may send the text or leave the field
        if enter:
            time.sleep(0.05)
            d.press(["enter"])
        # When nothing arrived, the same text may be typed again.
        self._typed = None if shows and _bare(shows) == _bare(holds) else (a.text.strip(), x, y)
        if shows:
            return f"{a.describe()}, but the field says “{' '.join(shows.split())[-60:]}”"
        return f"Changed “{old[:60]}” to “{text}”" if old else None

    def _shows_instead(self, text: str, x: float, y: float) -> str:
        """What the field says when the text just typed is not in it, or "" when it is there or cannot be read."""
        before, same = "", 0
        for _ in range(20):  # an app takes a moment to catch up
            field = self.driver.focus()
            if field is None or field.secure or not field.value.strip() or not field.rect.contains(x, y):
                return ""
            if _bare(text) in _bare(field.value):
                return ""
            same = same + 1 if field.value == before else 0
            if same == 4:
                break
            before = field.value
            if self._cancel.wait(0.1):
                self._sent = True  # the text is typed, so "continue" must not type it again
                raise Cancelled
        return field.value.strip()

    def _new_line(self, app: str) -> None:
        """Start a new line, except where Return runs a command or sends a message."""
        if app.lower() in safety.CHAT_APPS or app.lower() in {n.lower() for n in self.cfg.ask_in_apps}:
            return
        self.driver.press(["shift", "enter"] if app.lower() in safety.BROWSERS else ["enter"])  # it may be a chat

    def _typed_already(self, a: Action, frame: Frame) -> tuple[str, str] | None:
        """How things are, and what to tell the model, if this text is in this place already."""
        if a.kind != "type" or not a.text.strip() or self._typed is None:
            return None
        text, x, y = self._typed
        nx, ny, _ = snap(a, frame)
        if a.text.strip() != text or abs(nx - x) >= 60 or abs(ny - y) >= 60:
            return None
        return f"“{longtext.brief(text)}” is in place.", f"“{text}” is typed there already."

    def _closed_already(self, a: Action) -> tuple[str, str] | None:
        """The same for an app that this task closed. Models take its icon in the Dock for a sign that it is open."""
        if a.kind not in {"open_app", "quit_app", "click", "double_click"} or not self._closed or AGAIN.search(self.request):
            return None
        name = next(iter(apps.names_in(a.text or a.target, {n: Path(n) for n in self._closed})), None)
        if name is None or a.kind not in {"open_app", "quit_app"} and _low(a.target) not in {
                _low(n) for n in apps.names_of(name, {name: Path(name)})}:
            return None
        return f"{name} is closed.", f"{name} is closed, even if its icon is still in the Dock."

    def _would_undo(self, a: Action, frame: Frame) -> tuple[str, str] | None:
        """How the video is, and what to tell the model, if it is as asked for and this step would undo that.

        The player is read again, because a video can start by itself while the model thinks.
        """
        which = spot = None
        if a.kind == "press":
            which = video.KEYS.get(frozenset(a.keys))
        elif a.kind in {"click", "double_click"}:
            *spot, label = snap(a, frame)
            which = video.part(label, a.target)
        on = video.wanted(self.request).get(which) if which else None
        if a.keys == ("esc",) and not on:  # it only ever leaves full screen, and it closes other things too
            return None
        if on is None or self._is(which, self._player(spot)) is not on:
            return None
        state = f"The video is {video.SAID[which, on]}"
        return f"{state}.", f"{state} already, and “{a.describe()}” would undo that."

    def _still_there(self, a: Action, frame: Frame) -> bool:
        """Is what this step aims at still where the screenshot showed it? The model thinks for seconds after it was taken.

        A control that only moved is aimed at in its new place.
        """
        now = self.driver.peek()
        if sight.settled(now, frame.fingerprint):
            return True

        def looks_the_same(x: int, y: int) -> bool:
            return sight.settled(sight.around(now, x, y), sight.around(frame.fingerprint, x, y))

        if a.kind == "drag" and not looks_the_same(a.to_x, a.to_y):
            return False
        x, y, label = snap(a, frame)
        aimed = _under(x, y, frame.elements, label)
        if aimed and _name(aimed):
            def same(e: Element) -> bool:
                return (e.role, _name(e)) == (aimed.role, _name(aimed))

            seen = self.driver.controls(quick=True)
            found = [e for e in seen if same(e)]
            if any(e.rect.contains(x, y) for e in found):
                return True
            if len(found) == 1 and a.kind != "drag" and sum(map(same, frame.elements)) == 1:
                a.x, a.y = frame.to_grid(*found[0].rect.center)
                frame.elements = seen
                return True
            if found or _under(x, y, seen):
                return False
        # It has no name, or the quick look missed it.
        return looks_the_same(*frame.to_grid(x, y))

    def _typing_problem(self, x: float, y: float, frame: Frame) -> str:
        if any(e.secure and e.rect.contains(x, y) for e in frame.elements):
            return "that is a password field, and I never type in those"
        return ""

    def _settle(self) -> None:
        """Wait until the screen stops changing, so the next look is not mid-animation."""
        deadline = time.monotonic() + self.settle
        before = None
        while time.monotonic() < deadline:
            if self._cancel.wait(0.12):
                raise Cancelled
            now = self.driver.peek()
            if before is not None and sight.settled(now, before):
                return
            before = now

    # --- reporting ---

    def _show_thought(self, partial: str) -> None:
        head = '"thought":'
        at = partial.replace('": "', '":"').find(head)
        if at >= 0:
            text = partial.replace('": "', '":"')[at + len(head):].lstrip(' "').split('"')[0]
            if text:
                self.ui.status(text)

    def _open_log(self, request: str) -> None:
        if self.log_dir:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            self._log = (self.log_dir / time.strftime("%Y%m%d-%H%M%S.jsonl")).open("a")
            self._write(request=request, model=self.llm.model)

    def _write(self, **data) -> None:
        if self._log:
            self._log.write(json.dumps({"t": round(time.time(), 2), **data}, ensure_ascii=False) + "\n")
            self._log.flush()
