"""Timers that Tillu keeps itself."""

import subprocess
import time

import pytest
from test_system import Keys, mac  # noqa: F401

from tillu import quick, timers


@pytest.mark.parametrize("request_, length", [
    ("Set a timer for ten minutes", 600), ("Set a timer for 10 minutes.", 600), ("Start a 5 minute timer", 300),
    ("Set a twenty-five minute timer", 1500), ("Timer for 90 seconds", 90), ("Set a timer for an hour", 3600),
    ("Set a timer for half an hour", 1800), ("Set a timer for one and a half hours", 5400),
    ("Set a timer for an hour and a half", 5400), ("Set a timer for 1 hour and 20 minutes", 4800),
    ("Set a timer for two hours 5 minutes", 7500), ("Hey, set a timer for forty five seconds please", 45),
    ("Cancel the timer", 0), ("Stop my timers", 0)])
def test_how_long(request_, length):
    assert timers.seconds(quick.normalise(request_)) == length
    assert quick.match(request_).text == f"timer {length}"


@pytest.mark.parametrize("request_", ["Set a timer", "Set an alarm for 7 am", "Set a timer for 3 pm", "Open the timer",
                                      "Play the ten minute timer video", "Set a timer for 90 hours", "Ten minutes"])
def test_not_a_timer(request_):
    assert timers.seconds(quick.normalise(request_)) is None


@pytest.mark.parametrize("length, words", [
    (600, "10 minutes"), (60, "1 minute"), (5400, "1 hour and 30 minutes"), (3725, "1 hour, 2 minutes and 5 seconds")])
def test_in_words(length, words):
    assert timers.in_words(length) == words


def test_it_rings_when_the_time_is_up_and_not_after_it_was_cancelled(mac, monkeypatch, tmp_path):  # noqa: F811
    """With the real shell. Only the sound and the message are replaced by a line in a file."""
    rang = tmp_path / "rang"
    ring = mac._RING.replace("/usr/bin/afplay /System/Library/Sounds/Glass.aiff", "true").replace(
        "exec /usr/bin/osascript -e", f"echo >> {rang}")
    monkeypatch.setattr(mac, "_RING", ring)
    monkeypatch.setattr(mac, "_MARK", f"tillu-timer-{tmp_path.name}")
    assert "until" in mac.run("timer 1", Keys())
    end = time.monotonic() + 5
    while not rang.exists() and time.monotonic() < end:
        subprocess.run(["sleep", "0.05"])
    assert "Time is up: 1 second." in rang.read_text()
    mac.run("timer 60", Keys())
    subprocess.run(["sleep", "0.2"])
    assert mac.run("timer 0", Keys()) == "The timer is cancelled."
    subprocess.run(["sleep", "0.2"])
    assert mac.run("timer 0", Keys()) == "No timer is running."
