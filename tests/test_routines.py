"""Routines: several requests under one name, saved, run, changed and deleted by voice."""

import pytest
from conftest import FakeModel, FakeUI
from test_apps import DONE, HAVE, Mac

from tillu import quick, routines
from tillu.agent import Agent
from tillu.config import Config
from tillu.driver import NoControl
from tillu.llm import Cancelled
from tillu.routines import Command, Routines, picked, split, understand

NAMES = ["morning", "deep work", "good night", "music"]


class Desk(Mac):
    """Remembers what is asked of macOS, and has some apps that cannot be opened."""

    def __init__(self, front="Claude", missing=()):
        super().__init__(front)
        self.missing = missing

    def open_app(self, name):
        if name.lower() in self.missing:
            raise LookupError(f"no app called “{name}” is installed")
        return super().open_app(name)

    def did(self, *kinds):
        return [c for c in self.calls if c[0] in kinds]


class Answers(FakeUI):
    def __init__(self, *answers):
        super().__init__()
        self.answers, self.said, self.ended = list(answers), [], []

    def ask(self, question):
        self.questions.append(question)
        return self.answers.pop(0) if self.answers else None

    def status(self, text): self.said.append(text)
    def finished(self, text, ok): self.ended.append((text, ok))


def tillu(*answers, driver=None, model=None, path=None, saved=None):
    a = Agent(driver or Desk(), model or FakeModel(), Answers(*answers), Config(), settle=0, routines_file=path)
    for name, steps in (saved or {}).items():
        a.routines.put(name, steps)
    return a


# --- what a request means ---

@pytest.mark.parametrize("said,name,text", [
    ("When I say morning, open Chrome, Obsidian and Gmail", "morning", "open Chrome, Obsidian and Gmail"),
    ("when i say movie time open netflix", "movie time", "open netflix"),
    ("When I say, morning, open Chrome.", "morning", "open Chrome."),
    ("Whenever I say deep work: close Mail", "deep work", "close Mail"),
    ("When I say good morning, I want you to open Chrome", "good morning", "open Chrome"),
    ("From now on, when I say work then open Mail", "work", "open Mail"),
    ("Create a routine called evening that opens Spotify and turns the volume down", "evening",
     "open Spotify and turn the volume down"),
    ("Make a morning routine: open Safari, open Gmail", "morning", "open Safari, open Gmail"),
    ("Create a new routine", "", ""),
    ("create a routine called focus", "focus", ""), ("Let's make a routine", "", ""), ("set up a work routine", "work", ""),
    ("I want a routine called gym that opens Music", "gym", "open Music"),
    ("When I say morning. Open Chrome. Open Obsidian.", "morning", "Open Chrome. Open Obsidian."),
    ("make me a routine for work that opens Chrome", "work", "open Chrome"),
])
def test_saying_what_a_routine_does(said, name, text):
    assert understand(said, []) == Command("define", name, text)


@pytest.mark.parametrize("said,name,last,plain", [
    ("Save this as morning", "morning", 0, False), ("Save that as my evening routine", "evening", 0, True),
    ("Save the last three things as work", "work", 3, False), ("save the last request as mail", "mail", 1, False),
    ("Remember this as a routine called start work", "start work", 0, True),
    ("save what we did as setup", "setup", 0, False), ("save this as a routine", "", 0, True),
    ("save this routine as morning", "morning", 0, True), ("save the previous two requests as work", "work", 2, False),
])
def test_saving_what_was_just_done(said, name, last, plain):
    assert understand(said, []) == Command("save", name, last=last, plain=plain)


@pytest.mark.parametrize("said,name", [
    ("morning", "morning"), ("Morning.", "morning"), ("Mourning", "morning"), ("Run my morning routine", "morning"),
    ("start deep work", "deep work"), ("time for deep work", "deep work"), ("Good night!", "good night"),
    ("play my music routine", "music"), ("deep work now", "deep work"), ("deep work mode", "deep work"),
])
def test_running_one(said, name):
    assert understand(said, NAMES) == Command("run", name)


@pytest.mark.parametrize("said", [
    "open music", "play music", "open Safari", "delete this file", "add milk to my to-do list", "save this file as report",
    "save", "when I say hello, what happens", "when I say hello", "what is a routine in Python", "good morning everyone",
    "play the morning show on YouTube", "remind me when I say so", "add a morning meeting to my calendar", "work",
    "remind me to run in the morning", "set an alarm for tomorrow morning", "add steps to a routine", "save this",
    "rename this file to morning", "change the title to morning", "save it as", "good morning",
])
def test_requests_that_are_about_something_else(said):
    assert understand(said, NAMES) is None


@pytest.mark.parametrize("said,what,name", [
    ("What routines do I have?", "list", ""), ("list my routines", "list", ""), ("my routines", "list", ""),
    ("what does morning do", "show", "morning"), ("show me my morning routine", "show", "morning"),
    ("edit my routines", "how", ""), ("change my morning routine", "how", "morning"),
    ("rename my morning routine to sunrise", "rename", "morning"), ("Delete the morning routine", "delete", "morning"),
    ("forget my deep work routine", "delete", "deep work"),
])
def test_asking_about_them(said, what, name):
    c = understand(said, NAMES)
    assert (c.what, c.name, c.plain) == (what, name, True)


def test_without_the_word_routine_a_deletion_may_mean_a_file():
    assert not understand("delete morning", NAMES).plain


@pytest.mark.parametrize("said,steps", [
    ("open Chrome, Obsidian and Notes", ["open Chrome", "open Obsidian", "open Notes"]),
    ("open Chrome, Obsidian, and Notes.", ["open Chrome", "open Obsidian", "open Notes"]),
    ("Chrome, Obsidian and Notes", ["open Chrome", "open Obsidian", "open Notes"]),
    ("open Safari, go to YouTube and play doomsday trailer, then open Notes",
     ["open Safari, go to YouTube and play doomsday trailer", "open Notes"]),
    ("create a note called Shopping and add milk and eggs and open Safari",
     ["create a note called Shopping and add milk and eggs", "open Safari"]),
    ("close WhatsApp and Mail and open VS Code", ["close WhatsApp and Mail", "open VS Code"]),
    ("open Notes and go to the shopping list, then open Mail", ["open Notes and go to the shopping list", "open Mail"]),
    ("turn on dark mode, set the volume to 30 and open notes and obsidian",
     ["turn on dark mode", "set the volume to 30", "open notes", "open obsidian"]),
    ("open Netflix and turn on dark mode", ["open Netflix", "turn on dark mode"]),
    ("mute, open Safari. Open Mail.", ["mute", "open Safari", "Open Mail"]),
    ("open example.com and youtube", ["open example.com", "open youtube"]),
    ("set a timer for 25 minutes and open Obsidian", ["set a timer for 25 minutes", "open Obsidian"]),
    ("open Safari\nopen Mail", ["open Safari", "open Mail"]),
    ("open Frobnicator and Mail", ["open Frobnicator", "open Mail"]),
])
def test_one_sentence_into_steps(said, steps):
    assert split(said, tillu()._knows) == steps


@pytest.mark.parametrize("answer,got", [
    ("all", "abc"), ("All of them.", "abc"), ("yes", "abc"), ("everything", "abc"), ("the last two", "bc"),
    ("only the last one", "c"), ("just the last", "c"), ("two", "bc"), ("the first two", "ab"), ("only the first one", "a"),
    ("the last 3", "abc"), ("Chrome and Mail", "ac"), ("the last nine", None), ("all but the last", None), ("hmm", None),
])
def test_which_of_the_last_requests(answer, got):
    steps = dict(a="open Chrome", b="open Obsidian", c="open Mail")
    assert picked(answer, list(steps.values())) == (got and [steps[k] for k in got])


# --- the file ---

def test_the_file_can_be_read_and_changed_by_hand(tmp_path):
    path = tmp_path / "new" / "routines.toml"
    r = Routines(path)
    assert r.all() == {} and r.names() == []
    r.put("deep work", ['open "Notes"', "type naïve \\ end"])
    r.put("morning", ["open Mail"])
    assert Routines(path).all() == {"deep work": ['open "Notes"', "type naïve \\ end"], "morning": ["open Mail"]}
    path.write_text(path.read_text() + '\n"My Evening" = ["open Music"]\n')
    assert Routines(path).names() == ["deep work", "morning", "evening"]
    r.put("deep work", ["mute"])
    assert list(r.all()) == ["deep work", "morning", "evening"]  # in its place
    r.put("morning", [])
    assert r.names() == ["deep work", "evening"] and [p.name for p in path.parent.iterdir()] == ["routines.toml"]


@pytest.mark.parametrize("text", ['morning = ["open Mail"\n', 'morning = "open Mail"\n', "morning = [1]\n"])
def test_a_mistake_in_the_file_is_named_and_stops_nothing_else(tmp_path, text):
    path = tmp_path / "routines.toml"
    path.write_text(text)
    a = tillu(path=path)
    assert a.run("open Mail").ok
    result = a.run("morning")
    assert not result.ok and "mistake" in result.text and str(path) in result.text
    a.run("when I say evening, open Mail")
    assert path.read_text() == text  # never written over


def test_the_file_to_edit_has_an_example(tmp_path):
    r = Routines(tmp_path / "routines.toml")
    assert "morning" in r.file().read_text() and r.all() == {}


# --- saving ---

def test_say_it_once_and_then_only_its_name():
    a = tillu()
    said = a.run("When I say morning, open Obsidian, Mail and Notes")
    assert said.ok and "open Obsidian, open Mail, open Notes" in said.text
    assert a.driver.calls == [] and a.ui.questions == []
    assert a.run("Morning.").text == "Morning is done."
    assert [c[1] for c in a.driver.did("open_app")] == ["Obsidian", "Mail", "Notes"]
    assert a.ui.said[0].startswith("Morning, 1 of 3") and len(a.ui.ended) == 2  # the app is told once per request


def test_saving_what_was_just_done_asks_which():
    a = tillu("the last two")
    for said in ("open Mail", "open Obsidian", "open Notes"):
        a.run(said)
    assert a.run("Save this as morning").ok
    assert a.routines.all() == {"morning": ["open Obsidian", "open Notes"]}
    assert a.ui.questions == ["Should the routine morning do all 3 of these, or only the last ones? Or do you mean the "
                              "document? open Mail, open Obsidian, open Notes."]
    assert not a.run("save that as my evening routine").ok  # those are saved, and nothing was done since
    assert "evening" not in a.routines.all()


def test_no_question_when_it_is_clear():
    a = tillu()
    a.run("open Mail")
    a.run("open Notes")
    a.run("Save the last two things as work")
    a.run("open Obsidian")
    a.run("save this as my evening routine")
    assert a.routines.all() == {"work": ["open Mail", "open Notes"], "evening": ["open Obsidian"]} and not a.ui.questions


def test_an_unclear_answer_is_asked_about_once_more():
    a = tillu("hmm", "all")
    a.run("open Mail")
    a.run("open Notes")
    a.run("save this as morning")
    assert len(a.ui.questions) == 2 and a.routines.all() == {"morning": ["open Mail", "open Notes"]}


@pytest.mark.parametrize("answer", [None, "no", "never mind"])
def test_nothing_is_saved_without_an_answer(answer):
    a = tillu(answer)
    a.run("open Mail")
    a.run("open Notes")
    assert not a.run("save this as morning").ok and a.routines.all() == {}


def test_save_this_as_report_can_mean_the_document():
    model = FakeModel(DONE)
    a = tillu(model=model)
    a.run("Save this as report")  # nothing was done before, so it goes to the model
    assert len(model.prompts) == 1 and not a.ui.questions
    model.replies = [DONE]
    a = tillu("the file", model=model)
    a.run("open Mail")
    a.run("save this as report")
    assert len(model.prompts) == 2 and a.routines.all() == {} and len(a.ui.ended) == 2


def test_failed_and_answered_requests_are_not_saved():
    a = tillu(driver=Desk(missing=("frobnicator",)))
    a.run("open Frobnicator")
    a.run("what is 5 plus 5")
    a.run("open Mail")
    a.run("save this as my work routine")
    assert a.routines.all() == {"work": ["open Mail"]}


def test_what_tillu_had_to_ask_for_is_saved_too():
    a = tillu("5 minutes")
    a.run("set a timer")
    a.run("save this as my tea routine")
    assert a.routines.all() == {"tea": ["set a timer for 5 minutes"]}


def test_it_asks_for_what_is_missing():
    a = tillu("open Mail and Notes", "Work.")
    assert a.run("create a routine").ok
    assert a.ui.questions == ["What should it do?", "What do you want to say to run it?"]
    assert a.routines.all() == {"work": ["open Mail", "open Notes"]}


@pytest.mark.parametrize("name", ["stop", "continue", "Mail", "close Mail", "mute", "open Notes"])
def test_a_name_that_means_something_already(name):
    a = tillu("start the day")
    a.run(f"create a routine called {name} to open Obsidian")
    assert "already does something else" in a.ui.questions[0]
    assert a.routines.all() == {"start the day": ["open Obsidian"]}


@pytest.mark.parametrize("answer,left", [("yes", {"morning": ["open Notes"]}), (None, {"morning": ["open Mail"]}),
                                         ("no", {"morning": ["open Mail"]}),
                                         ("no, evening", {"morning": ["open Mail"], "evening": ["open Notes"]})])
def test_a_routine_is_not_replaced_unasked(answer, left):
    a = tillu(answer, saved={"morning": ["open Mail"]})
    a.run("when I say morning, open Notes")
    assert a.routines.all() == left


def test_not_too_long():
    a = tillu()
    a.run("when I say morning, " + ", ".join(["open Mail"] * (routines.MOST + 1)))
    assert a.routines.all() == {}


# --- running ---

def test_every_kind_of_step():
    d = Desk()
    steps = ["set the volume to 30", "open youtube", "open Notes", "set a timer for 5 minutes"]
    a = tillu(driver=d, saved={"morning": steps})
    assert a.run("run my morning routine").ok
    assert [c[0] for c in d.calls] == ["system", "open_url", "open_app", "system"]


def test_the_next_steps_are_done_when_one_fails_but_not_those_that_need_it():
    d = Desk(missing=("slack",))
    model = FakeModel()
    a = tillu(driver=d, model=model, saved={"work": ["open Slack", "scroll to the general channel", "new tab", "open Mail"]})
    result = a.run("work")
    assert not result.ok and "2 of 4" not in result.text and "1 of 4 done" in result.text
    assert "open Slack: I can't find" in result.text and "general channel: left out" in result.text
    assert [c[1] for c in d.did("open_app")] == ["Mail"] and not d.did("press") and not model.prompts


@pytest.mark.parametrize("step", ["quit this app", "close this window", "close tab", "type hello", "scroll down"])
def test_nothing_is_done_to_the_wrong_app_when_the_right_one_did_not_open(step):
    d = Desk(missing=("slack",))
    a = tillu(driver=d, saved={"work": ["open Slack", step]})
    assert f"{step}: left out" in a.run("work").text and not d.calls


def test_a_stop_ends_all_of_it_and_continue_goes_on():
    d = Desk()
    a = tillu(driver=d, saved={"morning": ["open Mail", "open Notes", "open Obsidian"]})
    usual = d.open_app

    def open_app(name):
        if name.lower() == "notes":
            a.stop()
            a._check()
        return usual(name)

    d.open_app = open_app
    first = a.run("morning")
    assert first.stopped and [c[1] for c in d.did("open_app")] == ["Mail"]
    d.open_app = usual
    assert a.run("continue").text == "Morning is done."
    assert [c[1] for c in d.did("open_app")] == ["Mail", "Notes", "Obsidian"]


def test_a_new_request_forgets_the_rest_of_a_stopped_routine():
    d = Desk()
    a = tillu(driver=d, model=FakeModel(DONE), saved={"morning": ["open Mail", "open Obsidian"]})
    usual, d.open_app = d.open_app, lambda name: (a.stop(), a._check())
    a.run("morning")
    d.open_app = usual
    a.run("open Notes")
    a.run("continue")
    assert [c[1] for c in d.did("open_app")] == ["Notes"]


def test_a_stop_in_a_step_of_the_model_goes_on_in_the_middle_of_it():
    d = Desk("Notes")
    a = tillu(driver=d, saved={"tidy": ["sort the list by date", "open Mail"]})

    def stops(*_a, **_k):
        a.stop()
        raise Cancelled

    a.llm.chat, usual = stops, a.llm.chat
    assert a.run("tidy").stopped
    a.llm.chat, a.llm.replies = usual, [DONE]
    assert a.run("continue").ok
    assert "sort the list by date" in a.llm.prompts[0] and [c[1] for c in d.did("open_app")] == ["Mail"]


def test_when_macos_refuses_it_ends_at_once():
    class Shut(Desk):
        def open_app(self, name):
            raise NoControl("macOS does not let me")

    a = tillu(driver=Shut(), saved={"morning": ["open Mail", "open Notes"]})
    result = a.run("morning")
    assert result.refused and len(a.ui.ended) == 1


def test_risky_steps_still_wait_for_the_mouse():
    a = tillu(saved={"evening": ["empty the bin"]})
    a.ui.yes = False
    assert not a.run("evening").ok
    assert any("Bin" in q for q in a.ui.questions) and ("system", "empty bin") not in a.driver.calls


def test_a_routine_that_was_misheard_at_first():
    a = tillu("no, run my morning routine", saved={"morning": ["open Mail", "open Notes"]})
    assert a.run("run mine warning rotten", sure=False).text == "Morning is done."
    assert [c[1] for c in a.driver.did("open_app")] == ["Mail", "Notes"] and len(a.ui.ended) == 1


def test_a_name_from_the_file_with_signs_in_it(tmp_path):
    path = tmp_path / "routines.toml"
    path.write_text('"Work/Home ☀" = ["open Mail"]')
    assert tillu(path=path).run("Work/home ☀").ok


def test_a_routine_can_run_another_but_not_itself():
    a = tillu(saved={"apps": ["open Mail"], "morning": ["apps", "morning", "open Notes"]})
    assert a.run("morning").ok
    assert [c[1] for c in a.driver.did("open_app")] == ["Mail", "Notes"]


# --- looking and changing ---

def test_list_show_change_and_delete():
    a = tillu("yes")
    assert "no routines yet" in a.run("what routines do I have").text
    a.run("when I say morning, open Mail and Notes")
    assert "morning: open Mail, open Notes" in a.run("list my routines").text
    assert "open Obsidian" in a.run("add Obsidian to my morning routine").text
    assert a.run("take Mail out of my morning routine").ok
    assert a.run("what does morning do").text == "Morning: open Notes, open Obsidian."
    assert not a.run("remove Photoshop from the morning routine").ok
    a.run("add mute to the start of my morning routine")
    assert a.routines.all() == {"morning": ["mute", "open Notes", "open Obsidian"]}
    a.run("remove the last step from my morning routine")
    a.run("rename my morning routine to sunrise")
    assert a.routines.all() == {"sunrise": ["mute", "open Notes"]}
    a.run("rename the sunrise routine to morning")
    assert "Edit…" in a.run("change my morning routine").text
    assert not a.ui.questions
    assert a.run("delete morning").ok and a.ui.questions == ["Delete the routine morning?"] and a.routines.all() == {}


def test_adding_a_step_without_saying_which():
    a = tillu("Obsidian", saved={"morning": ["open Mail"]})
    a.run("add a step to my morning routine")
    assert a.ui.questions == ["What should it do?"] and a.routines.all() == {"morning": ["open Mail", "open Obsidian"]}


def test_a_routine_keeps_at_least_one_step():
    a = tillu(saved={"morning": ["open Mail"]})
    assert "delete the morning routine" in a.run("remove Mail from my morning routine").text
    assert a.routines.all() == {"morning": ["open Mail"]}


def test_a_list_elsewhere_may_have_the_same_name():
    model = FakeModel(DONE)
    a = tillu(model=model, saved={"groceries": ["open Mail"]})
    a.run("add milk to groceries")
    assert len(model.prompts) == 1 and a.routines.all() == {"groceries": ["open Mail"]}


def test_speech_prefers_the_wording_that_is_a_routine():
    a = tillu(saved={"movie time": ["open youtube"]})
    assert a.makes_sense("movie time") == 2 and a.makes_sense("moo we time") == 0
    assert a.makes_sense("when I say work, open Mail") == 2


def test_no_routine_gets_in_the_way_of_ordinary_requests():
    a = tillu(saved={n: ["open Mail"] for n in NAMES})
    for said in ("open Notes", "close Mail", "mute", "new tab", "play music", "open youtube", "set a timer for 5 minutes"):
        assert understand(said, a.routines.names()) is None, said
        assert quick.match(said) or said in {"close Mail"}, said
    assert set(HAVE) >= {"Mail", "Notes"}
