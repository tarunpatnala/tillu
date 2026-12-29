from __future__ import annotations

import argparse
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

from . import config
from .llm import ModelError, Ollama
from .ollama import Starter

APP_FOLDER = Path("~/Applications")


def _need_mac() -> None:
    if sys.platform != "darwin":
        sys.exit("Tillu runs on macOS.")


def _client(cfg: config.Config) -> Ollama:
    start = Starter(cfg.ollama_url, lambda: print("Starting Ollama…"))
    return Ollama(cfg.ollama_url, cfg.model, cfg.context, start=start)


def ram_gb() -> float:
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30


def _has(model: str, installed: list[str]) -> bool:
    names = {n.lower() for n in installed}
    return model.lower() in names or f"{model.lower()}:latest" in names


def cmd_app(cfg, _args) -> int:
    _need_mac()
    from .mac.app import main as run

    run(cfg)
    return 0


def cmd_setup(cfg, args) -> int:
    """Pick a model for this Mac's memory, download it and the speech model, build the app."""
    _need_mac()
    gb = ram_gb()
    model, size = config.model_for_ram(gb)
    if args.model or cfg.model != config.Config().model:  # yours, now or from an earlier setup
        model, size = args.model or cfg.model, 0
    print(f"This Mac has {gb:.0f} GB of memory. Screen model: {model}" + (f" ({size} GB download)" if size else ""))
    cfg.model = model
    client = _client(cfg)
    if _has(model, client.installed()):
        print("  already downloaded")
    else:
        subprocess.run(["ollama", "pull", model], check=True)
    if "vision" not in client.capabilities():
        print(f"{model} cannot see images, so it cannot use a screen. Pick a vision model.")
        return 1
    config.save("model", model)
    print(f"Speech model: {cfg.whisper_model}")
    from .voice import Scribe, Transcriber, uses_scribe

    Transcriber(cfg.whisper_model, cfg.language, download=True).load()
    if uses_scribe(cfg.language, cfg.accurate):
        print("Parakeet, for writing requests down (670 MB download)")
        Scribe(download=True).load()
    if not args.no_app:
        cmd_bundle(cfg, args)
    return 0


def cmd_bundle(_cfg, _args) -> int:
    _need_mac()
    from .bundle import build

    try:
        app = build(APP_FOLDER)
    except (RuntimeError, subprocess.CalledProcessError) as e:
        print(f"Could not build the app: {e}\nYou can still run it from Terminal: uv run tillu")
        return 1
    print(f"Built {app}\nIf an older Tillu is listed in Privacy & Security, turn it off and on again.")
    return 0


def cmd_update(_cfg, _args) -> int:
    """Show what is new, ask, install it and restart the app."""
    _need_mac()
    from . import update
    from .mac.restart import restart_running  # now, while the code on disk is the version that is running

    updater = update.Updater()
    try:
        new = updater.check()
        if not new:
            print("Tillu is up to date.")
            return 0
        print("\n  ".join([update.counted(new), *new]))
        if not TerminalUI().confirm("Update now?"):
            print("Nothing was changed.")
            return 0
        updater.apply(print)
    except update.UpdateError as e:
        print(e)
        return 1
    print("Updated, and Tillu is opening again." if restart_running() else "Updated.")
    return 0


def cmd_doctor(cfg, _args) -> int:
    bad = 0

    def line(ok: bool, text: str, fix: str = "") -> None:
        nonlocal bad
        bad += not ok
        print(("  ok   " if ok else "  FIX  ") + text + (f"\n       {fix}" if fix and not ok else ""))

    if sys.platform == "darwin":
        version = platform.mac_ver()[0]
        line(int(version.split(".")[0]) >= 14, f"macOS {version}", "Tillu needs macOS 14 or later.")
        line(platform.machine() == "arm64", f"{platform.machine()}, {ram_gb():.0f} GB memory",
             "Intel Macs will be too slow.")
    client = None
    try:
        client = _client(cfg)
        installed = client.installed()
        version = client.version()
        line(tuple(int(n) for n in version.split("-")[0].split(".")[:2]) >= (0, 40), f"Ollama {version}",
             "Tillu was tested with 0.40. Update Ollama.")
        have = _has(cfg.model, installed)
        line(have, cfg.model, f"Run: ollama pull {cfg.model}")
        if have:
            line("vision" in client.capabilities(), "the model can see images", "Pick a vision model.")
            print("       timing one look at a test screen…")
            line(*_time_step(client))
    except ModelError as e:
        line(False, "local model", str(e))
    if sys.platform == "darwin":
        try:
            from .voice import Scribe, Transcriber, uses_scribe

            Transcriber(cfg.whisper_model, cfg.language).load()
            line(True, f"speech model {cfg.whisper_model}")
            if uses_scribe(cfg.language, cfg.accurate):
                Scribe().load()
                line(True, "speech model Parakeet")
        except Exception as e:
            line(False, "speech models", f"Run: uv run tillu setup --no-app ({e})")
        from .mac import permissions
        from .mac.events import Input

        gone = permissions.missing(Input().works)
        print("  Permissions of this Terminal (Tillu.app has its own, and tells you what it lacks when it opens):")
        print("       " + (f"off: {', '.join(gone)}" if gone else "all on"))
    return 1 if bad else 0


def _time_step(client: Ollama) -> tuple[bool, str, str]:
    import io

    from PIL import Image, ImageDraw

    from .actions import ACT_SCHEMA, parse
    from .driver import Frame, Rect
    from .prompt import ACT, user_message

    img = Image.new("RGB", (1280, 800), "#e8e8e8")
    draw = ImageDraw.Draw(img)
    for x, text in ((240, "Cancel"), (860, "Continue")):
        draw.rounded_rectangle((x, 520, x + 200, 580), 10, fill="#0a66d8")
        draw.text((x + 100, 550), text, fill="white", anchor="mm", font_size=26)
    out = io.BytesIO()
    img.save(out, "PNG")
    client.warm()
    t = time.monotonic()
    frame = Frame(out.getvalue(), Rect(0, 0, 1280, 800))
    a = parse(client.chat(ACT, user_message("Click the Continue button", frame, [], []), frame.image, ACT_SCHEMA))
    took = time.monotonic() - t
    hit = a.kind == "click" and 672 <= a.x <= 828 and 650 <= a.y <= 725
    return hit, f"one step takes {took:.1f} s" + ("" if hit else f", but it aimed at {a.x},{a.y}"), "Try a larger model."


def cmd_hear(cfg, _args) -> int:
    """Show what the hands-free listening hears, to try the name out and set `sensitivity`."""
    _need_mac()
    import queue

    from .apps import installed
    from .voice import Mic, Speech
    from .wake import HINT, Detector, Listener

    speech = Speech(cfg.whisper_model, cfg.language, cfg.accurate, words=cfg.words, apps=installed)
    done = queue.SimpleQueue()
    speech.load()
    listener = Listener(Detector(), lambda: print("\n● heard the name, go on…"), done.put, cfg.sensitivity)
    mic = Mic(cfg.microphone)
    listener.start()
    mic.add(listener.hear)
    print('Say "Tillu, open Safari". Nothing is carried out here. Control+C stops.')
    try:
        while True:
            audio = done.get()
            print(f"  Whisper wrote: {speech.whisper.text(audio, hint=HINT)!r}")
            if speech.scribe is not None:
                print(f"  Parakeet wrote: {speech.scribe.text(audio)!r}")
            request = speech.request(audio)
            print("  not the name, so ignored" if request is None else f"  request: {request!r}")
    except KeyboardInterrupt:
        mic.remove(listener.hear)
        return 0


class TerminalUI:
    def status(self, text): ...
    def aim(self, x, y, label): print(f"  → {label or 'point'} at {x:.0f},{y:.0f}")

    def marks(self, marks, text):
        for x, y, label in marks:
            print(f"  ◎ {label} at {x:.0f},{y:.0f}")

    def confirm(self, question): return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    def ask(self, question): return input(f"{question} ").strip() or None
    def finished(self, text, ok): print(text)


def cmd_do(cfg, args) -> int:
    """Run one request from Terminal, using Terminal's own permissions."""
    _need_mac()
    from .agent import Agent
    from .mac.driver import MacDriver

    driver = MacDriver(cfg)
    agent = Agent(driver, _client(cfg), TerminalUI(), cfg, config.LOG_DIR, remember=config.save,
                  routines_file=config.ROUTINES)
    try:
        return 0 if agent.run(" ".join(args.request)).ok else 1
    except KeyboardInterrupt:
        print("Stopped.")
        return 130
    finally:
        driver.close()


def main() -> None:
    p = argparse.ArgumentParser(prog="tillu", description="Talk to your Mac and it clicks, on local models only.")
    sub = p.add_subparsers(dest="command")
    sub.add_parser("app", help="run the menu bar app (the default)")
    s = sub.add_parser("setup", help="download the models for this Mac and build Tillu.app")
    s.add_argument("--model", help="an Ollama name, or hf.co/OWNER/REPO-GGUF:QUANT")
    s.add_argument("--no-app", action="store_true")
    sub.add_parser("bundle", help="rebuild Tillu.app")
    sub.add_parser("update", help="show what is new and install it")
    sub.add_parser("doctor", help="check everything and time one step")
    sub.add_parser("hear", help="try out the hands-free listening")
    d = sub.add_parser("do", help="run one request from Terminal")
    d.add_argument("request", nargs="+")
    args = p.parse_args()
    commands = {"app": cmd_app, "setup": cmd_setup, "bundle": cmd_bundle, "update": cmd_update, "doctor": cmd_doctor,
                "hear": cmd_hear, "do": cmd_do}
    try:
        sys.exit(commands[args.command or "app"](config.load(), args))
    except (ModelError, ValueError) as e:
        sys.exit(str(e))
    except FileNotFoundError as e:
        sys.exit(f"{e.filename} is not installed.")
    except subprocess.CalledProcessError as e:
        sys.exit(f"{e.cmd[0]} failed with status {e.returncode}.")
