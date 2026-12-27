import sys
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from tillu import config
from tillu.spelling import corrected
from tillu.voice import Scribe, Speech, Transcriber

NAMES = ["Doomsday", "Obsidian", "Tarun", "Priya", "Notion", "Discord", "Evernote", "Inception", "Pinterest", "WhatsApp",
         "Lakshmi", "Priya Sharma", "Lord of the Rings", "Singh", "Carter", "Steele"]


@pytest.mark.parametrize("wrote,meant", [
    ("play doom's tray trailer", "play Doomsday trailer"), ("play Doom Stray Trailer.", "play Doomsday Trailer."),
    ("search for dooms day, then stop", "search for Doomsday, then stop"), ("Dumsday", "Doomsday"),
    ("open obsidion's settings", "open Obsidian's settings"),
    ("call Taroon", "call Tarun"), ("text “Preeya” and Laxmi", "text “Priya” and Lakshmi"),
    ("call Priya Charma now", "call Priya Sharma now"), ("play lord of the wrings", "play Lord of the Rings"),
    ("show pin trest", "show Pinterest"),
])
def test_a_misheard_name_is_put_right(wrote, meant):
    assert corrected(wrote, NAMES) == meant


@pytest.mark.parametrize("wrote", [
    "move it to Tuesday", "what do I do today", "do my day plan", "a doomed day", "the room's day rate", "play it on Sunday",
    "show me how to run this", "the file is not in Downloads", "turn off motion", "discard changes", "an obsession",
    "delete every note", "open the reception desk page", "in section two", "show my interest rate",
    "what's up with this page", "a prior request", "seeing is believing", "the last quarter", "change the style",
    "read it from the top  please",     "play Doomsday a few times", "to Doomsday and Obsidian", "Priya's phone",
    "that sounds like doom. Stray cats", "open Safari, go to YouTube and play it in full screen", "text Priya Sharma", "",
])
def test_ordinary_words_and_right_names_stay(wrote):
    assert corrected(wrote, NAMES) == wrote


def test_without_names_nothing_changes(tmp_path):
    assert corrected("play doom's tray  trailer", []) == "play doom's tray  trailer"
    assert config.Config().words == []
    (tmp_path / "config.toml").write_text('words = ["Doomsday"]')
    assert config.load(tmp_path / "config.toml").words == ["Doomsday"]


SOUND = np.full(16000, 0.1, "float32")


def test_both_ways_of_speaking_use_the_names():
    s = Speech("small.en", "en", words=["Doomsday"])
    s.whisper = MagicMock(text=lambda audio, hint=None: ("Tillu, " if hint else "") + "play Doom Stray Trailer.")
    s.scribe = MagicMock(text=lambda audio: "Hey Tillo, play Doom's tray trailer.")
    assert s.request(SOUND) == "play Doomsday trailer"
    assert s.text(SOUND) == "Hey Tillo, play Doomsday trailer."
    s.scribe = None
    assert s.request(SOUND) == "play Doomsday Trailer." == s.text(SOUND)


@pytest.mark.parametrize("words,hint,told", [
    ([], None, None), ([], "Tillu, thank you.", "Tillu, thank you."), (["Doomsday", "Priya"], None, "Doomsday, Priya."),
    (["Doomsday", "Priya"], "Tillu, thank you.", "Tillu, thank you. Doomsday, Priya."),
])
def test_whisper_is_told_the_names(words, hint, told):
    t = Transcriber("small.en", "en", words=words)
    t._model = MagicMock()
    t._model.transcribe.return_value = [], None
    t.text(SOUND, hint=hint)
    asked = t._model.transcribe.call_args.kwargs
    assert asked["initial_prompt"] == told and asked["vad_filter"] == (hint is None)


def test_parakeet_leans_towards_the_names(monkeypatch, tmp_path):
    pieces = ["<unk>", "▁d", "oom", *"Domsday"]
    (tmp_path / "tokens.txt").write_text("".join(f"{piece} {i}\n" for i, piece in enumerate(pieces)))
    asked = {}

    def build(**settings):
        asked.clear()
        asked.update({k: Path(v).read_text() if k in ("hotwords_file", "bpe_vocab") else v for k, v in settings.items()})

    fake = MagicMock()
    fake.OfflineRecognizer.from_transducer = build
    monkeypatch.setitem(sys.modules, "sherpa_onnx", fake)
    monkeypatch.setitem(sys.modules, "huggingface_hub", MagicMock(snapshot_download=lambda *a, **k: str(tmp_path)))
    Scribe(words=["Doomsday", "తిల్లు"]).load()  # one that Parakeet has no letters for would switch off the others
    assert asked["hotwords_file"] == "Doomsday\n" and asked["decoding_method"] == "modified_beam_search"
    assert asked["bpe_vocab"].startswith("<unk>\t-0\n▁d\t-1\n")
    for words in ([], ["తిల్లు"]):
        Scribe(words=words).load()
        assert "decoding_method" not in asked and "hotwords_file" not in asked
