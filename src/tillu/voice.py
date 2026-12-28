"""Microphone to text, on this Mac. The speech model is downloaded once by `tillu setup` and then used offline."""

from __future__ import annotations

import logging
import re
import tempfile
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path

import numpy as np

from .languages import COMMANDS, in_english, is_english
from .spelling import corrected, distance

RATE = 16000
log = logging.getLogger("tillu")


def choose(devices: list[dict], wanted: str = "") -> int | None:
    """The microphone called `wanted`, else the Mac's own, else None for whatever macOS uses.

    The Mac's own comes first because holding a Bluetooth headset's microphone open turns its music into phone quality.
    """
    inputs = [(i, d["name"].lower()) for i, d in enumerate(devices) if d["max_input_channels"] > 0]
    if wanted == "system":
        return None
    for name in ([wanted.lower()] if wanted else ["macbook", "built-in", "imac", "studio display"]):
        for i, have in inputs:
            if name in have:
                return i
    return None


class Mic:
    """One microphone, shared by the talk key and by the listening for the name.

    Opening it can block until the user has allowed its use, so a separate thread does that. `add` and `remove` return at
    once.
    """

    def __init__(self, wanted: str = "", on_error: Callable[[str], None] = lambda _text: None):
        self.wanted, self.on_error = wanted, on_error
        self._ears: list[Callable[[np.ndarray], None]] = []
        self._lock = threading.Lock()  # for the list only
        self._change = threading.Event()
        self._keeper: threading.Thread | None = None
        self._stream = None
        self._last = 0.0  # when sound last arrived
        # Seconds of exact zeros. The Mac's own microphone gives those with the lid shut, and any microphone does until
        # you have allowed its use.
        self._silent = 0.0
        self._other = False  # use the system's microphone in place of the chosen one
        self._stale = False  # look for new devices before opening
        self._failed = False  # the error was reported

    def add(self, ear: Callable[[np.ndarray], None]) -> None:
        with self._lock:
            self._ears = [*self._ears, ear]
        self._notify()

    def remove(self, ear: Callable[[np.ndarray], None]) -> None:
        with self._lock:
            self._ears = [e for e in self._ears if e != ear]
        self._notify()

    def _notify(self) -> None:
        if self._keeper is None:
            self._keeper = threading.Thread(target=self._keep, name="microphone", daemon=True)
            self._keeper.start()
        self._change.set()

    def _keep(self) -> None:
        while True:
            self._change.wait(3)
            self._change.clear()
            self.tend()

    def tend(self) -> None:
        """Open, close or reopen it: after sleep, unplugging, a shut lid, or when its use has just been allowed."""
        if not self._ears:
            self._close()
            self._failed = False
            return
        if self._stream is not None:
            if time.monotonic() - self._last < 3 and self._silent < 5:
                return
            if self._silent >= 5:
                self._other = not self._other  # alternate between the two until one has sound
            self._close()
            self._stale = True
        try:
            self._open()
            self._failed = False
        except Exception as e:  # sounddevice raises its own type for a missing or refused microphone
            self._stale = True
            if not self._failed:
                self._failed = True
                log.warning("microphone: %s", e)
                self.on_error(str(e))

    def _open(self) -> None:
        import sounddevice as sd

        if self._stale:
            sd._terminate()  # PortAudio lists devices once, so a new one is seen only after starting it again
            sd._initialize()
            self._stale = False
        device = choose(list(sd.query_devices()), "system" if self._other else self.wanted)
        stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=RATE // 25, device=device,
                                callback=self._hear)
        stream.start()
        self._stream, self._last, self._silent = stream, time.monotonic(), 0.0

    def _close(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception as e:  # the device may have been unplugged
                log.debug("closing the microphone: %s", e)

    def _hear(self, data, _frames, _time, _status) -> None:
        block = data[:, 0].copy()
        self._last = time.monotonic()
        self._silent = 0.0 if block.any() else self._silent + len(block) / RATE
        for ear in self._ears:
            ear(block)


class Recorder:
    def __init__(self, mic: Mic):
        self.mic = mic
        self.level = 0.0
        self._parts: list[np.ndarray] = []

    def start(self) -> None:
        self._parts, self.level = [], 0.0
        self.mic.add(self._hear)

    def _hear(self, block) -> None:
        self._parts.append(block)
        self.level = min(1.0, float(np.sqrt(np.mean(block**2))) * 12)

    def stop(self) -> np.ndarray:
        self.mic.remove(self._hear)
        self.level = 0.0
        return np.concatenate(self._parts) if self._parts else np.zeros(0, "float32")


class Transcriber:
    """Speech that it can't make out can make Whisper repeat itself, and it then tries again five times, for up to a minute.

    What it makes up in the later tries is no better, so it gets one more. With `once`, for a language it doesn't know, none.
    """

    def __init__(self, model: str, language: str, download: bool = False, words: list[str] | None = None,
                 once: bool = False):
        self.name, self.language, self.download = model, language, download
        # 200 tokens are more than anyone says in the 30 seconds it takes at a time.
        self.limits = {"temperature": 0.0 if once else (0.0, 0.4), "max_new_tokens": 100 if once else 200}
        self.words = ", ".join(words) + "." if words else ""
        self._model = None
        self._lock = threading.Lock()

    def load(self):
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel

                self._model = WhisperModel(self.name, device="cpu", compute_type="int8",
                                           local_files_only=not self.download)
            return self._model

    def text(self, audio: np.ndarray, hint: str | None = None) -> str:
        """`hint` is an example of what may be said. Whisper then spells the names in it the same way."""
        if len(audio) < RATE * 0.3 or float(np.abs(audio).max()) < 0.004:
            return ""
        told = f"{hint or ''} {self.words}".strip() or None  # the words come last, because the end of a hint counts most
        segments, _ = self.load().transcribe(audio, language=self.language, beam_size=1, vad_filter=hint is None,
                                             condition_on_previous_text=False, initial_prompt=told, **self.limits)
        return " ".join(s.text.strip() for s in segments).strip()


class Scribe:
    """Parakeet, which writes requests down faster and with fewer errors than Whisper `small.en`.

    It takes no hint about which name to expect, so Whisper confirms the name.
    """

    REPO = "csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-ultra-int8"
    FILES = ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt")

    def __init__(self, download: bool = False, words: list[str] | None = None):
        self.download, self.words = download, words or []
        self._model = None
        self._lock = threading.Lock()

    def load(self):
        with self._lock:
            if self._model is None:
                import sherpa_onnx
                from huggingface_hub import snapshot_download

                folder = Path(snapshot_download(self.REPO, allow_patterns=self.FILES, local_files_only=not self.download))
                encoder, decoder, joiner, tokens = (str(folder / f) for f in self.FILES)
                with tempfile.TemporaryDirectory() as extra:
                    self._model = sherpa_onnx.OfflineRecognizer.from_transducer(
                        encoder=encoder, decoder=decoder, joiner=joiner, tokens=tokens, num_threads=4,
                        model_type="nemo_transducer", **self._favour(Path(tokens), Path(extra)))
            return self._model

    def _favour(self, tokens: Path, folder: Path) -> dict:
        """Settings that make it lean towards your words. For that it needs its word pieces in order, most common first.

        With 4 paths, the default, it sometimes dropped the word after one of yours.
        """
        if not self.words:
            return {}
        pieces = [line.rsplit(" ", 1) for line in tokens.read_text("utf-8").split("\n") if line]
        known = {piece for piece, _ in pieces}
        words = [w for w in self.words if set(w.replace(" ", "")) <= known]  # one it cannot write would switch off all
        (folder / "pieces").write_text("".join(f"{piece}\t-{place}\n" for piece, place in pieces), "utf-8")
        (folder / "words").write_text("\n".join(words) + "\n", "utf-8")
        return {"decoding_method": "modified_beam_search", "max_active_paths": 8, "hotwords_file": str(folder / "words"),
                "hotwords_score": 3.0, "modeling_unit": "bpe", "bpe_vocab": str(folder / "pieces")} if words else {}

    def text(self, audio: np.ndarray) -> str:
        if len(audio) < RATE * 0.3 or float(np.abs(audio).max()) < 0.004:
            return ""
        model = self.load()
        with self._lock:
            stream = model.create_stream()
            stream.accept_waveform(RATE, audio)
            model.decode_stream(stream)
            text = stream.result.text.strip()
        # The model is multilingual. An answer in Cyrillic or Greek means it misheard, so Whisper takes over.
        return "" if re.search(r"[\u0370-\u052f]", text) else text


def uses_scribe(language: str, accurate: bool) -> bool:
    return language in COMMANDS or (accurate and language == "en")


class Speech:
    """What you said, from two models. `makes_sense` scores a wording, and settles it when they differ.

    `words` are names you use often, which both models would otherwise write as ordinary words. With Telugu or Hindi, both
    models still listen for English, and short commands are found in what Parakeet wrote. `apps` are the ones to open.
    """

    def __init__(self, whisper: str, language: str, accurate: bool = True, makes_sense: Callable[[str], int] = lambda _t: 0,
                 words: list[str] | None = None, apps: Callable[[], Iterable[str]] = tuple):
        self.makes_sense, self.words, self.apps = makes_sense, words or [], apps
        self.mixed = language if language in COMMANDS else ""
        self.whisper = Transcriber(whisper, "en" if self.mixed else language, words=words, once=bool(self.mixed))
        self.scribe = Scribe(words=words) if uses_scribe(language, accurate) else None
        self.unsure = False  # the last request may have been misheard, so it is worth asking

    def load(self) -> None:
        self.whisper.load()
        self._write(np.zeros(RATE, "float32") + 0.01)  # the first run is slow, so do it at startup

    def _write(self, audio: np.ndarray) -> str:
        if self.scribe is None:
            return ""
        try:
            return corrected(self.scribe.text(audio), self.words)
        except Exception as e:  # not downloaded or not installed: fall back to Whisper
            log.warning("Parakeet is not there, so Whisper does all of it. Run: tillu setup --no-app (%s)", e)
            self.scribe = None
            return ""

    def text(self, audio: np.ndarray) -> str:
        """Speech you held the talk key for."""
        text, self.unsure = self._write(audio), False
        if self.mixed:
            return self._mixed(text, lambda: corrected(self.whisper.text(audio), self.words), named=False)
        if not (text and self.makes_sense(text)):  # else there is no need to wait for the slower one
            other = corrected(self.whisper.text(audio), self.words)
            self.unsure = self._doubtful(text, other)
            text = self._pick(text, other)
        return _as_said(text)

    def request(self, audio: np.ndarray) -> str | None:
        """What follows the name, "" when nothing does, None when Whisper did not hear the name."""
        from .wake import HINT, after_name

        self.unsure = False
        request = after_name(self.whisper.text(audio, hint=HINT))
        request = request and corrected(request, self.words)
        if self.mixed and request is not None:
            return self._mixed(self._write(audio), lambda: request, named=True)
        if not request:
            return request
        wrote = self._write(audio)
        better = reworded(request, wrote)
        self.unsure = self._doubtful(better or wrote, request)
        return _as_said(self._pick(better, request))

    def _mixed(self, scribe: str, whisper: Callable[[], str], named: bool) -> str:
        """A command in your language, or else English that both models heard alike. "" for anything else.

        Neither model knows the language, so what they make of a longer sentence in it has nothing to do with what you said.
        """
        if command := in_english(scribe, self.mixed, self.apps(), named):
            return command
        request = whisper()
        if self.scribe is None:  # not downloaded, so there is only English
            return _as_said(request)
        better = reworded(request, scribe)
        return _as_said(self._pick(better, request)) if better and is_english(request, better, self.mixed) else ""

    def _doubtful(self, scribe: str, whisper: str) -> bool:
        """Did the two write down mostly different words, and neither of them a command that it knows?"""
        return differ(scribe, whisper) and not self.makes_sense(scribe) and not self.makes_sense(whisper)

    def _pick(self, scribe: str, whisper: str) -> str:
        """Prefer Parakeet, unless only Whisper's wording makes sense as a command."""
        if not scribe or not whisper:
            return scribe or whisper
        return whisper if self.makes_sense(whisper) > self.makes_sense(scribe) else scribe


def differ(a: str, b: str) -> bool:
    """Did two models write down mostly different words for the same sound?"""
    one, two = _plain(a), _plain(b)
    return bool(one and two) and distance(one, two) > max(1, 0.4 * max(len(one), len(two)))


def _as_said(text: str) -> str:
    """Without the full stop that the models put after a single sentence, because nobody said it."""
    return text[:-1] if re.fullmatch(r"[^.!?]*[^.!?\s]\.", text) else text


def reworded(request: str, better: str) -> str:
    """The part of `better` that matches `request`, without the wake word at the start.

    Parakeet may spell the name in any way, so the cut is made where the rest matches best.
    """
    want, words = _plain(request), better.split()
    if not want or not words:
        return ""
    cost, cut = min((distance(want, _plain(" ".join(words[k:]))), k) for k in range(min(7, len(words))))
    # Mostly different words: the two models disagree too much to align.
    return "" if cost > 0.6 * len(want) else " ".join(words[cut:]).strip(" ,.!?-")


def _plain(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).split()
