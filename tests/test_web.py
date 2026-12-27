import pytest
from conftest import FakeDriver, FakeModel, FakeUI

from tillu import quick, web
from tillu.agent import Agent
from tillu.config import Config

YT = "https://www.youtube.com/results?search_query="


@pytest.mark.parametrize("said,url,browser,rest", [
    ("Open Safari and open YouTube and search for doomsday trailer.", YT + "doomsday+trailer", "safari", ""),
    ("open youtube and search for cats", YT + "cats", "", ""), ("search youtube for cats", YT + "cats", "", ""),
    ("Search for cats on YouTube", YT + "cats", "", ""),
    ("search on you tube for cats & dogs", YT + "cats+%26+dogs", "", ""),
    ("play doomsday trailer on youtube", YT + "doomsday+trailer", "", "play the video that fits “doomsday trailer” best"),
    ("open youtube, search for doomsday trailer and play the first one", YT + "doomsday+trailer", "",
     "play the first one"),
    ("open youtube and play the first video", "https://www.youtube.com", "", "play the first video"),
    ("search for in the end by linkin park on youtube", YT + "in+the+end+by+linkin+park", "", ""),
    ("open safari and search for flights to Leeds", "https://www.google.com/search?q=flights+to+leeds", "safari", ""),
    ("search github for ollama in chrome", "https://github.com/search?q=ollama", "chrome", ""),
    ("search wikipedia for bread and butter", "https://en.wikipedia.org/w/index.php?search=bread+and+butter", "", ""),
    ("open youtube in chrome", "https://www.youtube.com", "chrome", ""),
    ("open youtube and turn on dark mode", "https://www.youtube.com", "", "turn on dark mode"),
])
def test_places(said, url, browser, rest):
    v = web.visit(quick.normalise(said))
    assert (v.url, v.browser, v.rest) == (url, browser, rest)


@pytest.mark.parametrize("said", ["search for budget", "find my notes", "open safari", "open mail and search for invoice",
                                  "play the next song", "find the file tax return", "open safari and close it",
                                  "open the google doc", "close youtube", "turn on dark mode"])
def test_these_need_the_screen(said):
    assert web.visit(quick.normalise(said)) is None


@pytest.mark.parametrize("said", [
    "Open YouTube and play Doomsday trailer in full screen.", "open youtube and watch doomsday trailer in fullscreen",
    "open youtube and play doomsday trailer on full screen", "play doomsday trailer full screen on youtube",
    "play doomsday trailer on youtube in full screen mode", "open youtube, play doomsday trailer and make it full screen",
])
def test_full_screen_is_a_wish_and_not_a_part_of_the_title(said):
    v = web.visit(quick.normalise(said))
    assert v.url == YT + "doomsday+trailer" and v.query == "doomsday trailer"
    assert v.rest.endswith(" the video that fits “doomsday trailer” best, in full screen")


@pytest.mark.parametrize("said,url,rest", [
    ("open youtube, search for cats and play it full screen", YT + "cats", "play it full screen"),
    ("open youtube and play it in full screen", "https://www.youtube.com", "play it, in full screen"),
    ("search youtube for how to play games in full screen", YT + "how+to+play+games+in+full+screen", ""),
    ("watch full screen fireplace on youtube", YT + "full+screen+fireplace",
     "watch the video that fits “full screen fireplace” best"),
    ("watch how to exit full screen on youtube", YT + "how+to+exit+full+screen",
     "watch the video that fits “how to exit full screen” best"),
])
def test_full_screen_in_other_places(said, url, rest):
    v = web.visit(quick.normalise(said))
    assert (v.url, v.rest) == (url, rest)


@pytest.mark.parametrize("title", ["The Office", "A Quiet Place", "the doomsday trailer"])
def test_the_and_a_stay_in_the_search_since_titles_start_with_them(title):
    assert web.visit(quick.normalise(f"Open YouTube and play {title}")).query == title.lower()


def run(request, *replies, installed=()):
    d, model, ui = FakeDriver(), FakeModel(*replies), FakeUI()
    if installed:
        d.apps = lambda: dict.fromkeys(installed)
    return Agent(d, model, ui, Config(), settle=0.2).run(request), d, model, ui


def test_a_search_on_a_site_needs_no_model_and_no_approval():
    r, d, _, ui = run("Open Safari and open YouTube and search for doomsday trailer")
    assert r.ok and r.text == "Searched YouTube for “doomsday trailer”."
    assert d.calls == [("open_url", YT + "doomsday+trailer", "safari")] and ui.questions == []


def test_the_model_does_what_is_left():
    done = {"thought": "", "action": "done", "answer": "Playing."}
    r, d, model, _ = run("open youtube, search for cats and play the first one", done)
    assert r.text == "Playing." and d.calls == [("open_url", YT + "cats")]
    assert "Task: play the first one\n" in model.prompts[0] and "1. Searched YouTube for “cats”." in model.prompts[0]


def test_an_installed_app_wins_over_the_site():
    _, d, *_ = run("open chatgpt", installed=["ChatGPT"])
    assert d.calls == [("open_app", "chatgpt")]
    _, d, *_ = run("open youtube")
    assert d.calls == [("open_url", "https://www.youtube.com")]


@pytest.mark.parametrize("request_,shown,step", [
    ("Open YouTube and search for doomsday trailer", "Searching YouTube for “doomsday trailer”",
     "Searched YouTube for “doomsday trailer”."),
    ("open youtube", "Opening YouTube", "Opened YouTube."),
])
def test_you_see_what_it_does_and_not_the_address(request_, shown, step):
    class Watcher(FakeUI):
        def status(self, text): seen.append(text)

    seen = []
    r = Agent(FakeDriver(), FakeModel(), Watcher(), Config(), settle=0.2).run(request_)
    assert shown in seen and not any("http" in s for s in seen) and r.steps == [step]


def test_an_address_from_the_model_is_shown_in_full():
    evil = {"thought": "", "action": "open_url", "url": "https://evil.example/?q=1"}
    d, ui = FakeDriver(), FakeUI(yes=False)
    Agent(d, FakeModel(evil), ui, Config(), settle=0.2).run("tidy up this page for me")
    assert "https://evil.example/?q=1" in ui.questions[0] and d.calls == []


@pytest.mark.parametrize("said,url,browser", [
    ("Open Chrome and go to bbc.co.uk.", "https://bbc.co.uk", "chrome"),
    ("Go to bbc.co.uk in Chrome", "https://bbc.co.uk", "chrome"),
    ("open safari and open github.com/ollama", "https://github.com/ollama", "safari"),
    ("In Firefox, visit GitHub.com/Foo/Bar?Q=1", "https://GitHub.com/Foo/Bar?Q=1", "firefox"),
    ("Go to github.com/Foo/Bar, in Google Chrome please", "https://github.com/Foo/Bar", "google chrome"),
])
def test_an_address_in_a_named_browser_needs_no_model_and_no_approval(said, url, browser):
    r, d, _, ui = run(said)
    assert r.ok and d.calls == [("open_url", url, browser)] and ui.questions == []


@pytest.mark.parametrize("said", ["open chrome and go to bbc.co.uk and find the weather", "go to bbc.co.uk in Obsidian",
                                  "open Obsidian and go to bbc.co.uk", "open safari and go to my bank",
                                  "go to bbc.co.uk and then github.com in chrome"])
def test_an_address_with_more_to_do_is_left_to_the_model(said):
    assert quick.match(said) is None and web.visit(quick.normalise(said)) is None
