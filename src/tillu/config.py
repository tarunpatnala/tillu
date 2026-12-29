"""Settings: ~/.config/tillu/config.toml, every key optional."""

from __future__ import annotations

import json
import os
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from .languages import COMMANDS

PATH = Path(os.environ.get("TILLU_CONFIG", "~/.config/tillu/config.toml")).expanduser()
ROUTINES = PATH.parent / "routines.toml"
LOG_DIR = Path("~/Library/Logs/Tillu").expanduser()

HF = "hf.co/mradermacher/"
# (minimum RAM in GB, Ollama name, download in GB). First row that fits wins.
MODEL_BY_RAM = [
    (24, HF + "Holo-3.1-9B-GGUF:Q4_K_M", 6.3),
    (0, HF + "Holo-3.1-4B-GGUF:Q4_K_M", 3.4),
]


def model_for_ram(gb: float) -> tuple[str, float]:
    for minimum, name, size in MODEL_BY_RAM:
        if gb >= minimum:
            return name, size
    raise AssertionError("the last row has no minimum")


@dataclass
class Config:
    model: str = MODEL_BY_RAM[-1][1]
    ollama_url: str = "http://127.0.0.1:11434"
    # Longest screenshot edge sent to the model. Bigger reads small text better and is slower.
    max_edge: int = 1280
    max_steps: int = 25
    context: int = 8192
    use_accessibility: bool = True
    hotkey: str = "ctrl+space"
    # Hands-free: say "Tillu" and then what you want. Off means the microphone opens only while you hold the talk key.
    listen: bool = True
    # From 0 to 1. Higher hears you more easily, and wakes by mistake more often.
    sensitivity: float = 0.5
    # Part of a microphone's name, "system" for the one macOS uses, or empty for the Mac's own.
    microphone: str = ""
    whisper_model: str = "small.en"
    # Write requests down with Parakeet too, which gets more words right. English only.
    accurate: bool = True
    # "te" or "hi" adds short commands in Telugu or Hindi to English.
    language: str = "en"
    # Names you say often, spelled as you want them: people, films, places, notes.
    words: list[str] = field(default_factory=list)
    # Turn the Mac's sound down while you speak to it, so that a video does not end up in the request.
    quieter: bool = True
    # Say questions aloud when it needs something from you, and hear your answer without its name. Never thoughts or steps.
    ask_aloud: bool = True
    # Read every answer aloud as well.
    speak: bool = False
    # A name from `say -v '?'`, or empty for the voice macOS uses.
    voice: str = ""
    # The apps you prefer where several can do the same. Empty: it asks once and then writes your answer here.
    note_app: str = ""
    message_app: str = ""
    mail_app: str = ""
    music_app: str = ""
    call_app: str = ""
    # Days to keep the logs of your requests. 0 keeps them all.
    keep_logs: int = 14
    # Ask before actions in these apps, whatever the action is.
    ask_in_apps: list[str] = field(
        default_factory=lambda: ["Terminal", "iTerm2", "Ghostty", "Warp", "kitty", "Script Editor", "System Settings"]
    )
    # Never act in these.
    blocked_apps: list[str] = field(
        default_factory=lambda: ["Passwords", "Keychain Access", "1Password", "Bitwarden", "KeePassXC", "Dashlane"]
    )


def load(path: Path = PATH) -> Config:
    if not path.exists():
        return Config()
    data = tomllib.loads(path.read_text())
    known = {f.name for f in fields(Config)}
    unknown = sorted(set(data) - known)
    if unknown:
        raise ValueError(f"{path}: unknown setting {', '.join(unknown)}. Known: {', '.join(sorted(known))}")
    cfg = Config(**data)
    if cfg.language not in {"en", *COMMANDS} and cfg.whisper_model.endswith(".en"):
        cfg.whisper_model = "small"  # those know only English, and turn any other language into nonsense
    return cfg


def save(key: str, value: str | bool, path: Path = PATH) -> None:
    """Set one key, leaving every other line of the file as it is."""
    lines = path.read_text().splitlines() if path.exists() else []
    lines = [ln for ln in lines if ln.split("=")[0].strip() != key]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join([f"{key} = {json.dumps(value)}", *lines]) + "\n")
