"""Hands-free: notice the word "Tillu", then hear the request that follows it.

Two stages. A small detector runs all the time and costs next to nothing. When it fires, Whisper writes down what was
said, and that has to start with the name too. All of it runs on this Mac, and no audio is kept.
"""

from __future__ import annotations

import queue
import re
import threading
from collections.abc import Callable
from pathlib import Path

import numpy as np

RATE = 16000
HOP = 1280  # 80 ms, what the detector takes at a time
EARS = Path(__file__).parent / "ears"

BEFORE = 1.6  # seconds kept from before the detector fired: the name itself, and "hey"
PAUSE = 0.8  # this much quiet after your words ends the request
WAIT = 4.0  # how long it waits for a request after the name alone
LONGEST = 20.0
ANSWER = 8.0  # how long it waits for you to start answering a question
THINKING = 1.2  # and this much quiet ends the answer. More than PAUSE, because people think while they answer
# Full sentences work better as a hint than the name alone. They ask for nothing, so an echo of the hint is harmless.
HINT = "Tillu, good morning. Hey Tillu, thank you. Tillu, well done."
_SMALL_TALK = re.compile(r"(?:(?:good (?:morning|afternoon|evening|night|day)|thank you|thanks|well done|hello|hey|hi|okay"
                         r"|ok)[ ,.!?]*)*", re.I)


def _name_like(word: str) -> bool:
    """Accept the ways Whisper may spell the name, such as "Tilu", "Tilloo" or "Till you"."""
    return re.fullmatch(r"[td]h?(?:i|ee|ie|y)l+(?:u|uu|oo|o|ou|ew|ue|yu|you|lu|loo)h?", word) is not None


def _find_name(words: list[str], within: int) -> tuple[int, int] | None:
    for i in range(min(within, len(words))):
        for n in (1, 2):
            if _name_like(re.sub(r"[^a-z]", "", "".join(words[i:i + n]).lower())):
                return i, i + n
    return None


def after_name(text: str) -> str | None:
    """What follows the name, "" when that asks for nothing, or None when the name is not among the first few words."""
    words = text.split()
    at = _find_name(words, 4)
    if at is None or re.search(r"\b(i.?m|am|is|called|about) *$", " ".join(words[:at[0]]), re.I):
        return None  # no name, or someone talking about it
    parts, words = [], words[at[1]:]
    while at := _find_name(words, len(words)):  # "Tillu. Hey Tillu, open Safari"
        parts.append(words[:at[0]])
        words = words[at[1]:]
    if len(parts) > 3:
        return ""  # Whisper repeating the hint
    parts = [re.sub(r"[ ,.!?-]+(?:hey|hi|okay|ok)$", "", " ".join(p), flags=re.I) for p in [*parts, words]]
    parts = [p.lstrip(" ,.!?-–—") for p in parts]
    return " ".join(p for p in parts if not _SMALL_TALK.fullmatch(p))


class Detector:
    """How sure it is, from 0 to 1, that the name was just said."""

    def __init__(self, folder: Path = EARS):
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        self._mel = ort.InferenceSession(str(folder / "melspectrogram.onnx"), options, providers=["CPUExecutionProvider"])
        self._embed = ort.InferenceSession(str(folder / "embedding.onnx"), options, providers=["CPUExecutionProvider"])
        self._w = dict(np.load(folder / "tillu.npz"))
        self._span = (self._w["f1_weight"].shape[1] // self._w["c2_weight"].shape[0]) + 4
        self.reset()

    def reset(self) -> None:
        self._audio = np.zeros(0, "float32")
        self._frames = np.zeros((0, 32), "float32")
        self._heard = np.zeros((0, 96), "float32")
        self._last = 0.0

    def feed(self, audio: np.ndarray) -> float:
        """Takes any amount of sound and returns the highest score in it, or the last score when it is too short for one."""
        self._audio = np.concatenate([self._audio, audio])
        scores = []
        while len(self._audio) >= HOP + 480:
            chunk, self._audio = self._audio[:HOP + 480], self._audio[HOP:]
            mel = self._mel.run(None, {self._mel.get_inputs()[0].name: (chunk * 32767)[None]})[0].reshape(-1, 32) / 10 + 2
            self._frames = np.concatenate([self._frames, mel])[-76:]
            if len(self._frames) == 76:
                got = self._embed.run(None, {self._embed.get_inputs()[0].name: self._frames[None, ..., None]})[0]
                self._heard = np.concatenate([self._heard, got.reshape(1, 96)])[-self._span:]
                if len(self._heard) == self._span:
                    scores.append(self._score(self._heard))
        self._last = max(scores, default=self._last)
        return self._last

    def _score(self, x: np.ndarray) -> float:
        w = self._w
        x = ((x - w["mean"]) / w["std"]).T
        for layer in ("c1", "c2"):
            windows = np.lib.stride_tricks.sliding_window_view(x, 3, axis=1)
            x = np.maximum(0, np.einsum("ock,ctk->ot", w[layer + "_weight"], windows) + w[layer + "_bias"][:, None])
        x = np.maximum(0, w["f1_weight"] @ x.reshape(-1) + w["f1_bias"])
        return float(1 / (1 + np.exp(-(w["f2_weight"] @ x + w["f2_bias"])[0])))


def last_speech(audio: np.ndarray) -> float:
    """When, in seconds, the last speech in this ends. 0 when there is none."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    found = get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=200, speech_pad_ms=0, min_speech_duration_ms=60))
    return found[-1]["end"] / RATE if found else 0.0


class Listener:
    """Feeds the microphone to the detector, and after the name collects the request until you stop talking.

    `on_name` is called only when the detector is sure. When it is not, the request is collected silently and Whisper
    decides. The detector goes on listening meanwhile, because that may have been a video, and you may speak next.
    """

    def __init__(self, detector: Detector, on_name: Callable[[], None], on_request: Callable[[np.ndarray], None],
                 sensitivity: float = 0.5, last_speech: Callable[[np.ndarray], float] = last_speech):
        self.detector, self.on_name, self.on_request, self.last_speech = detector, on_name, on_request, last_speech
        self.threshold = 0.98 - 0.56 * min(1.0, max(0.0, sensitivity))  # 0.7 in the middle
        self.doubt = self.threshold - 0.2
        self.level = 0.0
        self.paused = False  # the talk key has the microphone
        self._sound: queue.SimpleQueue[np.ndarray | None] = queue.SimpleQueue()
        self._past = np.zeros(0, "float32")
        self._request: np.ndarray | None = None
        self._looked = 0
        self._told = False
        self._best = 0.0  # the score that started the request
        self._fresh = True  # the score was low since the last name, so a high one is a new name and not the same one
        self._drop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="listener", daemon=True).start()

    def hear(self, block: np.ndarray) -> None:
        """From the audio thread, so it only hands over."""
        self._sound.put(block)

    def forget(self) -> None:
        """Drop the request being collected."""
        self._drop.set()

    def stop(self) -> None:
        self._sound.put(None)

    def _run(self) -> None:
        while (block := self._sound.get()) is not None:
            self.take(block)

    def take(self, block: np.ndarray) -> None:
        if self._drop.is_set() or self.paused:
            self._drop.clear()
            self._request, self._fresh = None, False
        if self.paused:
            self._past = self._past[:0]
            self.detector.reset()
            return
        self._past = np.concatenate([self._past, block])[-int(BEFORE * RATE):]
        score = self.detector.feed(block)
        if score < self.doubt:
            self._fresh = True
        elif self._fresh and (self._request is None or (score > self._best and not self._told)):
            self._request, self._looked, self._named_at = self._past, len(self._past), len(self._past)
            self._fresh, self._told, self._best = False, False, score
            self._tell(score)
            return
        if self._request is not None:
            if not self._fresh:  # the score may still be rising
                self._best = max(self._best, score)
                self._tell(score)
            self._collect(block)

    def _tell(self, score: float) -> None:
        if score >= self.threshold and not self._told:
            self._told = True
            self.on_name()

    def _collect(self, block: np.ndarray) -> None:
        self.level = min(1.0, float(np.sqrt(np.mean(block**2))) * 12)
        self._request = np.concatenate([self._request, block])
        now = len(self._request)
        if now - self._looked < 0.2 * RATE:
            return
        self._looked = now
        named, ended = self._named_at / RATE, self.last_speech(self._request)
        quiet = now / RATE - max(ended, named)
        said_more = ended > named + 0.2
        if quiet > (PAUSE if said_more else WAIT) or now / RATE > LONGEST:
            request, self._request, self._fresh, self.level = self._request, None, False, 0.0
            self.on_request(request)


class Reply:
    """Hears the answer to a question. It needs no name, because Tillu has just asked, and it ends when you stop talking."""

    def __init__(self, last_speech: Callable[[np.ndarray], float] = last_speech):
        self.last_speech = last_speech
        self.level = 0.0
        self.over = threading.Event()  # it was answered in another way, or is not wanted any more
        self._sound: queue.SimpleQueue[np.ndarray] = queue.SimpleQueue()

    def hear(self, block: np.ndarray) -> None:
        """From the audio thread, so it only hands over."""
        self._sound.put(block)

    def wait(self) -> np.ndarray | None:
        """What you said, or None when you said nothing for a while or it is over."""
        while not self._sound.empty():  # from before, such as the end of the question itself
            self._sound.get()
        said, looked = np.zeros(0, "float32"), 0
        while not self.over.is_set():
            try:
                block = self._sound.get(timeout=0.2)
            except queue.Empty:
                continue
            self.level = min(1.0, float(np.sqrt(np.mean(block**2))) * 12)
            said = np.concatenate([said, block])
            if len(said) - looked < 0.2 * RATE:
                continue
            looked, now, ended = len(said), len(said) / RATE, self.last_speech(said)
            if ended and now - ended > THINKING or now > LONGEST:
                return said if ended else None
            if not ended and now > ANSWER:
                return None
        return None


def without_name(answer: str) -> str:
    """People say the name in an answer as well: "Tillu, the second one"."""
    return after_name(answer) or answer
