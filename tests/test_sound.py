import subprocess
import time
from unittest.mock import MagicMock

import pytest

from tillu.mac import sound
from tillu.mac.sound import Quieter


class Speaker:
    """An output that takes a moment to answer, and has steps of 3 as real ones do."""

    def __init__(self, level=60, muted=False, slow=0.01):
        self.level, self.muted, self.slow, self.set = level, muted, slow, []

    def get(self):
        time.sleep(self.slow)
        return self.level, self.muted

    def put(self, level, muted):
        time.sleep(self.slow)
        self.set.append(level)
        self.level, self.muted = level // 3 * 3, muted


def lowered(speaker):
    q = Quieter(speaker.get, speaker.put)
    q.down()
    q.settle()
    return q


def test_a_quarter_while_it_listens_and_back_after():
    speaker = Speaker(57)
    q = lowered(speaker)
    assert speaker.level == 12
    q.down()  # the name again
    q.up(wait=True)
    q.up(wait=True)
    assert speaker.level == 57 and speaker.set == [14, 57]
    for level in (2, 1):  # never down to silence
        speaker = Speaker(level)
        speaker.put = lambda level, _muted, s=speaker: setattr(s, "level", level)
        lowered(speaker)
        assert speaker.level == 1


def test_your_own_change_stays():
    speaker = Speaker(60)
    q = lowered(speaker)
    speaker.level = 30
    q.up(wait=True)
    assert speaker.level == 30 and speaker.set == [15]
    speaker = Speaker(60)
    q = lowered(speaker)
    speaker.muted = True  # back to what it was, for when you unmute it, and still muted
    q.up(wait=True)
    assert speaker.level == 60 and speaker.muted


@pytest.mark.parametrize("level,muted", [(None, False), (60, True), (0, False)])
def test_nothing_to_turn_down(level, muted):
    speaker = Speaker(level, muted)
    lowered(speaker).up(wait=True)
    assert speaker.set == [] and speaker.level == level


def test_a_step_that_did_not_work_is_done_again():
    speaker = Speaker(60)
    q = lowered(speaker)
    fails = [1]

    def put(level, muted):
        if fails:
            fails.pop()
        else:
            Speaker.put(speaker, level, muted)

    q.put = put
    q.up(wait=True)
    assert speaker.level == 60


def test_a_tap_changes_nothing_and_nobody_waits_for_it():
    speaker = Speaker(60, slow=0.1)
    q = Quieter(speaker.get, speaker.put)
    began = time.monotonic()
    q.down()
    q.up()
    assert time.monotonic() - began < 0.05
    q.settle()
    assert speaker.set == [] and speaker.level == 60


def test_done_means_done_whichever_thread_did_it():
    speaker = Speaker(60, slow=0.05)
    q = lowered(speaker)
    q.up()
    q.up(wait=True)
    assert speaker.level == 60
    speaker.level = 10  # by a request that began after this
    time.sleep(0.3)
    assert speaker.level == 10


def test_it_comes_back_even_when_nobody_asks(monkeypatch):
    monkeypatch.setattr(sound, "LONGEST", 0.05)
    speaker = Speaker(60)
    Quieter(speaker.get, speaker.put).down()
    end = time.monotonic() + 3
    while len(speaker.set) < 2 and time.monotonic() < end:
        time.sleep(0.01)
    assert speaker.set == [15, 60]


@pytest.mark.parametrize("said,level", [
    ("output volume:44, input volume:75, alert volume:100, output muted:false", (44, False)),
    ("output volume:44, input volume:75, alert volume:100, output muted:true", (44, True)),
    ("output volume:missing value, input volume:75, alert volume:100, output muted:missing value", (None, False)),
    ("", (None, False)),
])
def test_what_macos_says_about_the_volume(monkeypatch, said, level):
    monkeypatch.setattr(sound, "_tell", lambda line: said)
    assert sound.volume() == level


def test_what_macos_is_told(monkeypatch):
    lines = []
    monkeypatch.setattr(sound, "_tell", lines.append)
    sound.set_volume(15, False)
    sound.set_volume(60, True)  # setting it must not make a muted Mac loud
    assert lines == ["set volume output volume 15", "set volume output volume 60 with output muted"]


def test_a_mac_that_does_not_answer_holds_nothing_up(monkeypatch):
    monkeypatch.setattr(sound.subprocess, "run", MagicMock(side_effect=subprocess.TimeoutExpired("osascript", 1)))
    q = Quieter()
    q.down()
    q.up(wait=True)
    assert sound.volume() == (None, False)


def test_a_busy_mac_gets_its_sound_back_in_the_end(monkeypatch):
    speaker = Speaker(60)
    q = lowered(speaker)
    answers = iter([(None, False), (15, False), (None, False)])  # too slow to say, or to do it, for a while
    monkeypatch.setattr(q, "get", lambda: next(answers, None) or speaker.get())
    does = iter([False, False, True])
    monkeypatch.setattr(q, "put", lambda *a: next(does, True) and speaker.put(*a))
    q.up(wait=True)
    assert speaker.level == 60 and q._was is None


def test_a_sound_that_would_not_come_back_is_tried_again_later(monkeypatch):
    monkeypatch.setattr(sound, "PATIENCE", 0.1)
    speaker = Speaker(60)
    q = lowered(speaker)
    q.put, put = lambda *_: None, q.put
    q.up(wait=True)
    assert speaker.level == 15 and q._was
    q.put = put
    q.up(wait=True)
    assert speaker.level == 60
    speaker.level = 30  # yours now
    q.up(wait=True)
    assert speaker.level == 30


def test_a_volume_that_cannot_go_lower_takes_no_time():
    speaker = Speaker(3)
    speaker.put = lambda *_: None
    began = time.monotonic()
    lowered(speaker).up(wait=True)
    assert time.monotonic() - began < 1


def test_a_mac_that_does_not_say_how_low_it_is_gets_its_sound_back(monkeypatch):
    speaker = Speaker(58)
    answers = iter([(58, False), (None, False)])  # asked for 14, and with steps of 3 it is at 12
    q = Quieter(lambda: next(answers, None) or speaker.get(), speaker.put)
    q.down()
    q.settle()
    assert speaker.level == 12
    began = time.monotonic()
    q.up(wait=True)
    assert speaker.level == 57 and time.monotonic() - began < 1
