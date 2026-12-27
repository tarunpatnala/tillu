import pytest
from conftest import FakeDriver, FakeModel, FakeUI
from test_agent import click, done, run

from tillu import video
from tillu.agent import Agent
from tillu.config import Config
from tillu.driver import Element, Rect


class Player(FakeDriver):
    """A video page as macOS reports YouTube. With `loads`, the video starts by itself while the model thinks."""

    def __init__(self, playing=False, full=False, loads=False, works=True):
        super().__init__("Safari")
        self.playing, self.full, self.loads, self.works, self.history = playing, full, loads, works, []
        self.read()

    def read(self):
        play = "Play" if self.loads else "Pause (k)" if self.playing else "Play (k)"
        full = "Exit full screen keyboard shortcut f" if self.full else "Full screen (f)"
        self.elements = [Element("button", "this button also has an action to zoom the window", Rect(110, 55, 14, 14)),
                         Element("link", "Play Misty for Me", Rect(800, 200, 200, 30)),
                         Element("button", play, Rect(150, 450, 40, 30)), Element("button", full, Rect(700, 450, 40, 30))]

    def frame(self):
        frame = super().frame()
        if self.loads:  # the picture shows a player that is about to start
            self.loads, self.playing = False, True
            self.read()
        return frame

    def toggle(self, which):
        if self.works:
            setattr(self, which, not getattr(self, which))
            self.history.append((which, getattr(self, which)))
            self.read()

    def click(self, x, y, button="left", count=1):
        super().click(x, y, button, count)
        if 440 <= y <= 490 and (x < 200 or x > 690):
            self.toggle("playing" if x < 200 else "full")

    def press(self, keys):
        super().press(keys)
        if keys in (["f"], ["k"]):
            self.toggle("full" if keys == ["f"] else "playing")


PLAY, FULL = click("Play button in the center of the video player", 70, 830), click("Exit full screen", 620, 830)


def press(keys):
    return {"thought": "t", "action": "press", "keys": keys}


def test_a_video_that_started_by_itself_is_not_paused():
    d = Player(loads=True)
    r, _, _, m, _ = run("find a good trailer here and play it", [PLAY, done("It plays.")], driver=d)
    assert r.ok and d.playing and d.history == [] and "The video is playing already" in m.prompts[1]


def test_a_model_that_insists_is_told_once_then_the_task_ends_well():
    d = Player(loads=True)
    r, *_ = run("find a good trailer here and play it", [PLAY, PLAY], driver=d)
    assert r.ok and r.text == "The video is playing." and d.history == []


@pytest.mark.parametrize("step", [FULL, press("f"), press("esc")])
def test_full_screen_is_not_left_again_when_it_was_asked_for(step):
    d = Player(playing=True, full=True)
    r, *_ = run("I want to see this one in full screen please", [step, step], driver=d)
    assert r.ok and d.full and d.calls == []


def test_done_is_checked_against_the_player():
    d = Player()
    r, *_ = run("I feel like watching this trailer in full screen", [press("f"), done("It plays.")], driver=d)
    assert r.text == "It's playing in full screen." and d.history == [("full", True), ("playing", True)]


def test_full_screen_survives_a_search_for_the_video():
    d = Player(playing=True)
    r, _, _, m, _ = run("Open YouTube and play Doomsday trailer in full screen",
                        [click("DOOMSDAY | Official Trailer", 500, 300), done("It plays.")], driver=d)
    assert d.calls[0] == ("open_url", "https://www.youtube.com/results?search_query=doomsday+trailer")
    assert "best, in full screen\n" in m.prompts[0]
    assert r.text == "It's playing in full screen." and d.history == [("full", True)]


def test_a_play_button_that_is_not_a_video_is_never_pressed_unasked(button):
    d = FakeDriver(elements=[button("Play", 150, 450)])
    r, *_ = run("play a game of chess with me here", [done("It is your move.")], driver=d)
    assert r.text == "It is your move." and d.calls == []


def test_the_same_buttons_work_when_they_do_what_was_asked():
    d = Player(playing=True, full=True)
    r, *_ = run("I'm tired of it, so pause the trailer and exit full screen", [PLAY, FULL, done()], driver=d)
    assert r.ok and d.history == [("playing", False), ("full", False)]


def test_a_task_about_something_else_may_press_anything():
    d = Player(playing=True, full=True)
    run("tidy up this screen for me", [press("esc"), press("f"), done()], driver=d)
    assert [c[1] for c in d.calls] == ["esc", "f"]


@pytest.mark.parametrize("start, request_, history", [
    ({}, "Play it in full screen", [("playing", True), ("full", True)]),
    ({}, "Play it full screen", [("playing", True), ("full", True)]),
    ({}, "Watch the trailer in fullscreen", [("playing", True), ("full", True)]),
    ({}, "Play this on full screen", [("playing", True), ("full", True)]),
    ({"playing": True}, "Play it in full screen.", [("full", True)]),
    ({"playing": True, "full": True}, "Play it in full screen", []),
    ({"playing": True}, "Make the video full screen", [("full", True)]),
    ({"playing": True}, "Full screen", [("full", True)]),
    ({}, "I want to watch this trailer in full screen", [("playing", True), ("full", True)]),
    ({"playing": True}, "Can you make this video full screen please", [("full", True)]),
    ({"playing": True, "full": True}, "Exit full screen", [("full", False)]),
    ({"playing": True}, "Pause the video", [("playing", False)]),
    ({}, "Play the trailer", [("playing", True)]),
])
def test_plain_requests_about_a_video_need_no_model(start, request_, history):
    d = Player(**start)
    r, *_ = run(request_, [], driver=d)
    assert r.ok and d.history == history


def test_without_a_player_the_model_or_the_window_takes_over():
    r, *_ = run("Play it in full screen", [done("There is no video here.")])
    assert r.text == "There is no video here."
    _, d, *_ = run("Full screen", [])
    assert d.calls == [("press", "cmd", "ctrl", "f")]


def test_a_button_that_does_nothing_is_tried_twice_then_the_model_has_its_say():
    d = Player(works=False)
    agent = Agent(d, FakeModel(done("It won't play.")), FakeUI(), Config(), settle=0.1)
    assert agent.run("Play it").text == "It won't play." and len(d.calls) == 2


@pytest.mark.parametrize("request_, want", [
    ("open safari, go to youtube and play doom's tray trailer", {"play": True}),
    ("play the end credits in full screen", {"play": True, "full": True}),
    ("leave full screen and pause", {"play": False, "full": False}),
    ("play it, but not in full screen", {"play": True, "full": False}),
    ("exit full screen, then make the other one full screen", {}),
    ("play it for a minute and then pause it", {}),
    ("open the settings", {}),
])
def test_what_a_request_wants_in_the_end(request_, want):
    assert video.wanted(request_) == want


@pytest.mark.parametrize("request_", ["play jazz", "play the first video", "watch", "pause", "stop", "play next"])
def test_only_whole_requests_about_the_player_skip_the_model(request_):
    assert video.asked(request_) == ({"play": False} if request_ == "pause" else {})


def test_the_playing_video_wins_over_offers_to_play_others(button):
    p = video.player([button("Play", 0, 0), button("Pause keyboard shortcut k", 9, 9), button("Play video", 0, 0)])
    assert p.now("play") is True and p.now("full") is None


def test_a_slideshow_that_plays_does_not_hide_a_video_that_is_paused():
    d = Player()
    d.elements.insert(0, Element("button", "Pause", Rect(500, 100, 40, 30)))
    r, *_ = run("find a good trailer here and play it", [click("Play", 70, 830), done()], driver=d)
    assert r.ok and d.history == [("playing", True)]


def test_the_search_ends_once_both_buttons_are_found(button):
    found = video.finder()
    assert not found(button("Play", 0, 0)) and not found(button("Exit", 0, 0)) and found(button("Enter Full Screen", 0, 0))
