import sys
import threading
import time
import wave
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest
from conftest import FakeDriver, FakeModel, FakeUI

from tillu import wake
from tillu.agent import Agent
from tillu.config import Config
from tillu.voice import Mic, Recorder, Speech, Transcriber, choose, reworded
from tillu.wake import RATE, Detector, Listener, after_name


@pytest.mark.parametrize("wrote,request_", [
    ("Tillu, open Safari.", "open Safari."), ("Hey Tillu! Scroll down", "Scroll down"),
    ("Till you open Safari", "open Safari"),
    ("Tilu", ""), ("Hey, Tilloo.", ""), ("so anyway Tillu, stop", "stop"), ("TILLU - new tab", "new tab"),
    ("Open Safari", None), ("", None), ("The tiller is on the hill", None), ("Till Friday", None), ("Hello there", None),
    ("I was saying to them that Tillu is a film", None), ("Tilly went home", None),
    ("Hello, I am Tillu. I am from Poland.", None), ("I'm Tillu, good morning. I'm Tillu", None),
    ("Tillu. Hey, Tillu, open Safari", "open Safari"), ("Tillu, good morning. Tillu, good morning.", ""),
    ("Hello Tillu, thank you.", ""), ("Tillu, thank you. Hey Tillu", ""),
    ("Tillu, search for thank you cards", "search for thank you cards"), ("Tillu, good evening. " * 6, ""),
])
def test_after_name(wrote, request_):
    assert after_name(wrote) == request_


BLOCK = np.full(RATE // 25, 0.1, "float32")  # 40 ms
QUIET = np.zeros(RATE // 25, "float32")


class Scripted:
    """Fires on the block that follows `after` seconds."""

    def __init__(self, after=2.0, score=1.0):
        self.after, self.score, self.fed = after, score, 0

    def feed(self, block):
        self.fed += len(block)
        return self.score if self.fed / RATE >= self.after else 0.0

    def reset(self):
        self.fed = -10**9


def loud_until(audio):
    loud = np.nonzero(np.abs(audio) > 0.01)[0]
    return (loud[-1] + 1) / RATE if len(loud) else 0.0


def listen(sounds, score=1.0):
    names, requests = [], []
    ear = Listener(Scripted(score=score), lambda: names.append(1), requests.append, last_speech=loud_until)
    for block, seconds in sounds:
        for _ in range(round(seconds * 25)):
            ear.take(block)
    return ear, names, requests


def test_a_request_ends_when_you_stop_talking():
    _, names, (request,) = listen([(QUIET, 1.4), (BLOCK, 2.6), (QUIET, 2)])
    assert names == [1]
    # 1.6 s from before the name was noticed at 2 s, 2 s more of talking, and the pause
    assert 4.3 < len(request) / RATE < 4.7 and loud_until(request) == pytest.approx(3.6, abs=0.05)


def test_it_waits_a_while_after_the_name_alone():
    _, names, requests = listen([(QUIET, 1.4), (BLOCK, 0.6), (QUIET, 2.5), (BLOCK, 1), (QUIET, 1.5)])
    assert names == [1] and len(requests) == 1 and loud_until(requests[0]) > 4
    _, names, requests = listen([(QUIET, 1.4), (BLOCK, 0.6), (QUIET, 3)])
    assert names == [1] and requests == []
    _, names, requests = listen([(QUIET, 1.4), (BLOCK, 0.6), (QUIET, 5)])
    assert len(requests) == 1


def test_a_doubtful_name_is_passed_on_without_a_sign():
    sounds = [(QUIET, 1.4), (BLOCK, 2.6), (QUIET, 2)]
    for score, signs, passed in ((0.95, 1, 1), (0.6, 0, 1), (0.4, 0, 0)):
        _, names, requests = listen(sounds, score)
        assert (len(names), len(requests)) == (signs, passed)


def test_it_does_not_listen_for_ever():
    _, _, requests = listen([(BLOCK, 30)])
    assert len(requests) == 1 and len(requests[0]) / RATE < 21


def test_the_talk_key_takes_over():
    ear, _, requests = listen([(QUIET, 1.4), (BLOCK, 1)])
    ear.paused = True
    ear.take(BLOCK)
    ear.paused = False
    for _ in range(100):
        ear.take(QUIET)
    assert requests == []


class Scores:
    """Gives each score between its two times, and 0 for ever once it was reset."""

    def __init__(self, *scores):
        self.scores, self.now = scores, 0.0

    def feed(self, block):
        self.now += len(block) / RATE
        return max((score for start, end, score in self.scores if start <= self.now < end), default=0.0)

    def reset(self):
        self.now = 10**9


def hear_scores(sounds, *scores):
    names, requests, at = [], [], 0.0
    ear = Listener(Scores(*scores), lambda: names.append(round(at, 1)),
                   lambda request: requests.append((round(at, 1), round(len(request) / RATE, 1))), last_speech=loud_until)
    for block, seconds in sounds:
        for _ in range(round(seconds * 25)):
            at += 0.04
            ear.take(block)
    return names, requests


def test_the_name_is_heard_while_a_video_talks():
    # The detector is unsure about the video at 2 s. You say the name at 5 s, and stop talking at 7 s.
    video_then_you = [(BLOCK, 7), (QUIET, 2)]
    names, (request,) = hear_scores(video_then_you, (2, 2.4, 0.6), (5, 5.6, 0.95))
    assert names == [5.0] and request[1] == pytest.approx(4.4, abs=0.1)  # from 1.6 s before the name
    # Still unsure, but more like the name than before: from there, without a sign. Less like it: from the first.
    names, (request,) = hear_scores(video_then_you, (2, 2.4, 0.6), (5, 5.6, 0.65))
    assert names == [] and request[1] == pytest.approx(4.4, abs=0.1)
    names, (request,) = hear_scores(video_then_you, (2, 2.4, 0.6), (5, 5.6, 0.55))
    assert names == [] and request[1] == pytest.approx(7.4, abs=0.1)
    # The score of one name goes up and down, and the request still starts where it began.
    names, (request,) = hear_scores(video_then_you, (2, 2.2, 0.55), (2.2, 2.8, 0.9), (2.8, 3, 0.6))
    assert names == [2.2] and request[1] == pytest.approx(7.4, abs=0.1)


def test_a_name_you_repeat_stays_in_the_request():
    names, (request,) = hear_scores([(BLOCK, 5), (QUIET, 2)], (2, 2.6, 0.8), (3, 3.6, 0.95))
    assert names == [2.0] and request[1] == pytest.approx(5.4, abs=0.1)


def test_the_name_is_heard_right_after_a_request():
    sounds = [(BLOCK, 3), (QUIET, 1), (BLOCK, 2), (QUIET, 2)]
    names, requests = hear_scores(sounds, (2, 2.6, 0.6), (4.1, 4.7, 0.95))
    assert names == [4.1] and [end for end, _ in requests] == [pytest.approx(3.9, abs=0.15), pytest.approx(6.9, abs=0.15)]
    names, requests = hear_scores(sounds, (2, 4.2, 0.95))  # the same name, however long its score stays up
    assert names == [2.0] and len(requests) == 1


def test_a_dropped_name_does_not_come_back():
    ear, names, _ = listen([(QUIET, 1.4), (BLOCK, 1)])
    ear.forget()
    for _ in range(25):
        ear.take(BLOCK)
    assert names == [1]


def test_choose_the_macs_own_microphone_before_a_headset():
    devices = [{"name": "AirPods", "max_input_channels": 1}, {"name": "MacBook Pro Speakers", "max_input_channels": 0},
               {"name": "MacBook Pro Microphone", "max_input_channels": 1}]
    assert choose(devices) == 2 and choose(devices, "airpods") == 0 and choose(devices, "system") is None
    assert choose(devices[:1]) is None and choose(devices, "not here") is None


@pytest.fixture
def sd(monkeypatch):
    fake = MagicMock()
    fake.query_devices.return_value = [{"name": "MacBook Pro Microphone", "max_input_channels": 1}]
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    monkeypatch.setattr(Mic, "_notify", Mic.tend)  # at once, without its thread
    return fake


def silence(mic, seconds):
    for _ in range(round(seconds * 25)):
        mic._hear(np.zeros((640, 1), "float32"), 640, None, None)


def test_one_microphone_for_both(sd):
    mic, heard = Mic(), []
    recorder, ear = Recorder(mic), heard.append
    mic.add(ear)
    recorder.start()
    mic._hear(np.ones((640, 1), "float32"), 640, None, None)
    assert sd.InputStream.call_count == 1 and len(heard) == 1
    assert len(recorder.stop()) == 640
    assert not sd.InputStream().close.called
    mic.remove(ear)
    assert sd.InputStream().close.called


def test_a_silent_microphone_is_swapped_for_the_systems_and_back(sd):
    mic = Mic()
    mic.add(print)
    used = [sd.InputStream.call_args.kwargs["device"]]
    for seconds in (4, 2, 6):
        silence(mic, seconds)
        mic.tend()
        used.append(sd.InputStream.call_args.kwargs["device"])
    assert used == [0, 0, None, 0] and sd.InputStream.call_count == 3


def test_a_microphone_plugged_in_later_is_found(sd):
    sd.InputStream.side_effect = [OSError("no device"), OSError("no device"), MagicMock()]
    said = []
    mic = Mic(on_error=said.append)
    mic.add(print)
    mic.tend()
    assert said == ["no device"] and mic._stream is None
    mic.tend()
    assert mic._stream is not None and sd._initialize.called


def test_nobody_waits_for_a_microphone_that_will_not_open(monkeypatch):
    hold = threading.Event()
    monkeypatch.setitem(sys.modules, "sounddevice", MagicMock(query_devices=lambda: hold.wait(5) and []))
    mic = Mic()
    began = time.monotonic()
    mic.add(print)
    recorder = Recorder(mic)
    recorder.start()
    assert len(recorder.stop()) == 0 and time.monotonic() - began < 0.5
    hold.set()


def recording(name):
    with wave.open(str(Path(__file__).parent / "sounds" / f"{name}.wav")) as f:
        sound = np.frombuffer(f.readframes(f.getnframes()), "<i2").astype("float32") / 32768
    return np.concatenate([np.zeros(2 * RATE, "float32"), sound, np.zeros(RATE, "float32")])


def test_the_real_detector_knows_its_name():
    d = Detector()
    score = d.feed(recording("tillu-open-safari"))
    assert score > 0.8 and d.feed(QUIET[:100]) == score  # too short for a new one
    d.reset()
    assert d.feed(recording("tell-you-later")) < 0.3


def test_the_real_detector_hears_the_next_request_at_once():
    sound = recording("tillu-open-safari")[2 * RATE:]  # with a second of quiet at the end
    names, requests = [], []
    ear = Listener(Detector(), lambda: names.append(1), requests.append, last_speech=loud_until)
    whole = np.concatenate([np.zeros(2 * RATE, "float32"), sound, sound])
    for i in range(0, len(whole) - 639, 640):
        ear.take(whole[i:i + 640])
    assert len(names) == len(requests) == 2


@pytest.mark.parametrize("whisper,parakeet,request_", [
    ("open Safari and search for dume state trailer", "Tilu, open Safari and search for Doomsday trailer.",
     "open Safari and search for Doomsday trailer"),
    ("close call", "Hey Tillu, close Chrome.", "close Chrome"), ("scroll down", "scroll down", "scroll down"),
    ("change the title to today", "Till we change the title to today.", "change the title to today"),
    ("open the Downloads folder", "", ""), ("open the Downloads folder", "I had a lovely time in Leeds.", ""),
])
def test_the_better_wording_without_its_name(whisper, parakeet, request_):
    assert reworded(whisper, parakeet) == request_


def test_whisper_judges_the_name_and_parakeet_writes_the_request():
    s = Speech("small.en", "en")
    s.whisper = MagicMock(text=lambda audio, hint=None: "Tillu, close call")
    s.scribe = MagicMock(text=lambda audio: "Hello, close Chrome.")
    assert s.request(BLOCK) == "close Chrome" and s.text(BLOCK) == "Hello, close Chrome"
    s.whisper = MagicMock(text=lambda audio, hint=None: "I had to close Chrome")
    assert s.request(BLOCK) is None
    s.whisper, s.scribe = MagicMock(text=lambda audio, hint=None: "Tillu, close Chrome"), None
    assert s.request(BLOCK) == "close Chrome"


def test_a_missing_parakeet_leaves_whisper(monkeypatch):
    s = Speech("small.en", "en")
    s.whisper = MagicMock(text=lambda audio, hint=None: "Tillu, close Chrome")
    s.scribe = MagicMock(text=MagicMock(side_effect=OSError("not downloaded")))
    assert s.request(BLOCK) == "close Chrome"
    assert s.scribe is None and Speech("small", "es").scribe is None


@pytest.mark.parametrize("whisper,parakeet,heard", [
    ("close Chrome", "close crime", "close Chrome"), ("close crone", "close Chrome", "close Chrome"),
    ("change the title to today in Obsidian", "change the title to today an Obsidian",
     "change the title to today in Obsidian"),
    ("search for dume state trailer on YouTube", "search for doomsday trailer on YouTube",
     "search for doomsday trailer on YouTube"),
    ("reply to pre-saying Friday", "reply to Priya saying Friday", "reply to Priya saying Friday"),
])
def test_the_wording_that_makes_sense_wins(whisper, parakeet, heard):
    agent = Agent(FakeDriver(), FakeModel(), FakeUI(), Config())
    s = Speech("small.en", "en", makes_sense=agent.makes_sense)
    s.whisper = MagicMock(text=lambda audio, hint=None: f"Tillu, {whisper}" if hint else whisper)
    s.scribe = MagicMock(text=lambda audio: f"Tilu, {parakeet}")
    assert s.request(BLOCK) == heard
    s.scribe = MagicMock(text=lambda audio: parakeet)
    assert s.text(BLOCK) == heard


@pytest.mark.parametrize("wrote, text", [
    ("Type see you at five.", "Type see you at five"), ("Type hello. See you.", "Type hello. See you."),
    ("Is it raining?", "Is it raining?"), ("Type wait...", "Type wait..."), ("Open bbc.co.uk.", "Open bbc.co.uk."), ("", ""),
])
def test_a_full_stop_that_nobody_said_is_left_out(monkeypatch, wrote, text):
    s = Speech("small.en", "en")
    monkeypatch.setattr(s.scribe, "text", lambda _audio: wrote)
    monkeypatch.setattr(s.whisper, "text", lambda _audio, hint=None: f"Tillu, {wrote}" if hint else wrote)
    assert s.text(BLOCK) == text
    s.scribe = None
    assert s.request(BLOCK) == text


@pytest.mark.parametrize("once, tries, most", [(False, 2, 200), (True, 1, 100)])
def test_whisper_does_not_try_for_a_minute(once, tries, most):
    t = Transcriber("small.en", "en", once=once)
    t._model = MagicMock()
    t._model.transcribe.return_value = [], None
    t.text(np.full(16000, 0.1, "float32"))
    asked = t._model.transcribe.call_args.kwargs
    assert np.size(asked["temperature"]) == tries and asked["max_new_tokens"] == most


def test_a_request_that_whisper_only_repeats_asks_for_nothing():
    assert after_name("Tillu, good morning. " * 30) == ""


def answer(*parts, over_at=None):
    """Feeds a reply with (seconds, loud) parts, 80 ms at a time, and says what came of it."""
    reply = wake.Reply(last_speech=lambda audio: (np.flatnonzero(audio)[-1] + 1) / RATE if audio.any() else 0.0)
    out = []
    listening = threading.Thread(target=lambda: out.append(reply.wait()))
    listening.start()
    time.sleep(0.05)
    for seconds, loud in parts:
        for _ in range(int(seconds / 0.08)):
            reply.hear(np.full(int(0.08 * RATE), float(loud), "float32"))
    if over_at:
        reply.over.set()
    listening.join(5)
    return "still listening" if listening.is_alive() else out[0]


def test_an_answer_ends_when_you_stop_talking():
    heard = answer((1.0, 0), (1.5, 1), (2.0, 0))
    assert 3 < len(heard) / RATE < 4.5


def test_a_pause_to_think_does_not_end_it():
    heard = answer((0.5, 0), (0.6, 1), (0.9, 0), (0.6, 1), (2.0, 0))
    assert np.count_nonzero(heard) / RATE > 1.0


def test_no_answer_ends_it_after_a_while():
    assert answer((9.0, 0)) is None


def test_it_stops_listening_when_you_type():
    assert answer((1.0, 0), over_at=1) is None


@pytest.mark.parametrize("said, meant", [
    ("Tillu, the second one", "the second one"), ("ten minutes", "ten minutes"), ("Tillu.", "Tillu."), ("", "")])
def test_an_answer_may_start_with_the_name(said, meant):
    assert wake.without_name(said) == meant
