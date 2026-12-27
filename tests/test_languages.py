"""What Parakeet wrote for synthetic Telugu and Hindi voices, unless a test says otherwise."""

from unittest.mock import MagicMock

import pytest
from conftest import FakeDriver, FakeModel, FakeUI

from tillu import config, quick, safety
from tillu.agent import Agent
from tillu.languages import COMMANDS, in_english
from tillu.voice import Speech

APPS = ["Safari", "Google Chrome", "Notes", "Obsidian", "Spotify", "WhatsApp", "Siri", "TV", "zoom.us"]


@pytest.mark.parametrize("language,wrote,english", [
    ("te", "Tillu Safari Open C.", "open Safari"), ("te", "Tillu, Watsapopenchei.", "open WhatsApp"),
    ("te", "Tillo Notes app open chai", "open Notes"), ("te", "Till YouTube open chai", "open youtube"),
    ("te", "Hejtillu pajki skrolčeji.", "scroll up"), ("te", "Tilluk Kindiki scroll Chayi.", "scroll down"),
    ("te", "Tillu Apu.", "stop"), ("te", "Tillup kotta tjab open chiii.", "open a new tab"),
    ("te", "Tillu Ityab Musei.", "close this tab"), ("te", "Tillu venne ki vellu.", "go back"),
    ("te", "Killu ye window closed chai.", "close this window"), ("te", "Pilu continued Chi.", "continue"),
    ("te", "Tillo de ni full screen lo plechei.", "play it in full screen"),
    ("hi", "Tillu, Safari Kolo.", "open Safari"), ("hi", "Telu Dark mode on Karoo.", "turn on dark mode"),
    ("hi", "Tilu Nietzsche Scrollkaro.", "scroll down"), ("hi", "Tillu Ruco.", "stop"),
    ("hi", "Tell you Wapas Jau.", "go back"), ("hi", "Tillu, Yaha windu bandakaro.", "close this window"),
    ("hi", "Tillu, video chalao.", "play the video"), ("hi", "Tello, Jari Rako.", "continue"),
])
def test_commands_as_they_come_out(language, wrote, english):
    assert in_english(wrote, language, APPS) == english


@pytest.mark.parametrize("language,wrote", [
    ("te", "Tillu ji notlok Palu konali għani raj."), ("te", "Tillu email ki riplyvu repu vasta."), ("te", "Tillu."),
    ("te", "Budavaram Džergina event Kumundu Karpanido Championship"), ("te", "Safari open chei"),  # without the name
    ("te", "Tillu Figma open chei"),  # not an app here
    ("hi", "Televizion reporthomi plant in ikalne vala save"), ("hi", "Telu Google per Hedrabatka Mossam searchkov."),
    ("hi", "Tillugha Sareb Kolo."), ("hi", ""),
    *((language, f"Tillu, {english}") for language in COMMANDS for english in (
        "open Safari and search for cats", "reply to Priya saying Friday works for me", "delete this file", "do it")),
])
def test_anything_else_is_not_a_command(language, wrote):
    assert in_english(wrote, language, APPS) is None


def test_the_name_is_not_needed_with_the_talk_key():
    assert in_english("Safari open chei", "te", APPS, named=False) == "open Safari"
    assert in_english("Tillu Safari open chei", "te", APPS, named=False) == "open Safari"


@pytest.mark.parametrize("english", sorted({english for ways in COMMANDS.values() for english in ways}))
def test_commands_need_no_model_and_nothing_in_them_is_risky(english):
    said, agent = english.format("Notes"), Agent(FakeDriver(), FakeModel(), FakeUI(), config.Config())
    assert agent.makes_sense(said) == 2 or said in quick.STOP | quick.CONTINUE
    assert not safety.RISKY.search(said) and quick.normalise(said) == said.lower()


def speech(whisper, parakeet, language="te"):
    s = Speech("small.en", language, apps=lambda: APPS)
    s.whisper, s.scribe = MagicMock(text=lambda audio, hint=None: whisper), MagicMock(text=lambda audio: parakeet)
    return s


@pytest.mark.parametrize("whisper,parakeet,request_", [
    ("Tillu, good morning. Tillu, good morning.", "Tilo Obsidian open chai.", "open Obsidian"),
    ("Tillu, change the title to today.", "Tilu, change the title to Today.", "change the title to Today"),
    ("Tillu.", "Tillu.", ""), ("So he said good morning.", "Tillu Safari open chei", None),
    ("Tillu, Google Maps Low, Charmanaar Vethku.", "Tillu, Google Maps lod charbnar vet.", ""),  # heard alike, not English
    ("Tillu, close call.", "Haiti W Glass Quam.", ""),  # English, but the two disagree
])
def test_commands_and_english_get_through_and_the_rest_does_not(whisper, parakeet, request_):
    assert speech(whisper, parakeet).request(None) == request_


def test_the_models_still_listen_for_english():
    s = speech("change the title to today.", "Change the title to Today.", "hi")
    assert s.text(None) == "Change the title to Today" and Speech("small.en", "hi").whisper.language == "en"
    s.scribe.text = MagicMock(side_effect=OSError("not downloaded"))
    assert s.text(None) == "change the title to today" and s.scribe is None


def test_other_languages_get_a_model_that_knows_them(tmp_path):
    f = tmp_path / "config.toml"
    for language, model in (("en", "small.en"), ("te", "small.en"), ("es", "small")):
        config.save("language", language, f)
        assert config.load(f).whisper_model == model
    config.save("whisper_model", "medium", f)
    assert config.load(f).whisper_model == "medium"
