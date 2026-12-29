import io
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from conftest import FakeDriver
from PIL import Image, ImageDraw

from tillu import apps, config, quick, safety, sight
from tillu.actions import _ARGS, Action, parse
from tillu.driver import Element, Frame, Rect
from tillu.gestures import Hotkey, Takeover
from tillu.keys import parse_combo
from tillu.llm import Cancelled, ModelError, Ollama


@pytest.mark.parametrize("url", ["http://example.com:11434", "https://127.0.0.1", "http://192.168.1.5:11434",
                                 "http://127.0.0.1.evil.com", "http://localhost@evil.com"])
def test_only_loopback_is_allowed(url):
    with pytest.raises(ModelError):
        Ollama(url, "m")


@pytest.mark.parametrize("model", ["qwen3-vl:235b-cloud", "gemma4:cloud"])
def test_models_hosted_by_ollama_are_refused(model):
    with pytest.raises(ModelError):
        Ollama("http://127.0.0.1:11434", model)


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        body, sent = [], []

        def do_POST(self):
            Handler.sent.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()
            for part in Handler.body:
                self.wfile.write(json.dumps(part).encode() + b"\n")

        def log_message(self, *a): ...

    s = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield Ollama(f"http://127.0.0.1:{s.server_port}", "m"), Handler
    s.shutdown()


def test_streamed_reply_is_joined_and_can_be_cancelled(server):
    client, handler = server
    handler.body = [{"message": {"content": '{"a":'}}, {"message": {"content": "1}"}, "done": True, "eval_count": 2}]
    seen = []
    assert client.chat("s", "u", b"img", {}, on_text=seen.append) == {"a": 1}
    assert seen[-1] == '{"a":1}' and handler.sent[-1]["think"] is False
    with pytest.raises(Cancelled):
        client.chat("s", "u", None, {}, cancelled=lambda: True)
    handler.body = [{"message": {"content": "{oops"}, "done": True}]
    with pytest.raises(ModelError, match="JSON"):
        client.chat("s", "u", None, {})


def test_the_model_is_loaded_early_but_only_when_it_may_be_gone(server):
    client, _ = server
    hold, asked, real = threading.Event(), [], client._json

    def answer(*request):
        asked.append(request[1])
        hold.wait(5)
        return {}

    def idle():
        assert client._loading.acquire(timeout=5)
        client._loading.release()

    client._json = answer
    client.get_ready()  # returns at once
    client.get_ready()
    assert not hold.is_set() and client._loading.locked()
    hold.set()
    idle()
    client.get_ready()
    idle()
    assert asked == ["/api/generate"]
    client._used -= 1000
    client._json = MagicMock(side_effect=ModelError("Ollama is not answering"))
    client.get_ready()  # says nothing
    idle()
    client._json = real
    client.get_ready()  # and tries again
    idle()
    assert time.monotonic() - client._used < 5


def test_a_request_counts_as_using_the_model(server):
    client, handler = server
    handler.body = [{"message": {"content": "{}"}, "done": True}]
    client.chat("s", "u", None, {})
    client.get_ready()
    assert not client._loading.locked() and len(handler.sent) == 1


@pytest.mark.parametrize("text,keys", [("Cmd+Shift+T", ["cmd", "shift", "t"]), ("shift+cmd+t", ["cmd", "shift", "t"]),
                                       ("Return", ["enter"]), ("cmd++", ["cmd", "="]), ("ctrl+space", ["ctrl", "space"])])
def test_combos(text, keys):
    assert parse_combo(text) == keys


@pytest.mark.parametrize("text", ["cmd+a+b", "cmd+nope", "hello"])
def test_bad_combos(text):
    with pytest.raises(ValueError):
        parse_combo(text)


def test_every_action_parses_describes_and_is_judged(cfg):
    values = {"x": 1, "y": 2, "to_x": 3, "to_y": 4, "keys": "cmd+t", "enter": True, "direction": "up", "url": "https://a.b"}
    for kind, args in _ARGS.items():
        a = parse({"action": kind, "thought": "", **{n: values.get(n, "word") for n in args}})
        verdict = safety.check(a, FakeDriver().frame(), cfg, request="open a.b, quit word")
        assert a.describe() and verdict.decision == safety.ALLOW


@pytest.mark.parametrize("raw", [{"action": "click", "target": "x", "x": 1200, "y": 0}, {"action": "click", "x": 1, "y": 1},
                                 {"action": "click", "target": "x", "x": True, "y": 0}, {"action": "press", "keys": ""}, {}])
def test_bad_actions(raw):
    with pytest.raises(ValueError):
        parse(raw)


@pytest.mark.parametrize("action,app,decision", [
    (Action("click", target="Send"), "Mail", "ask"), (Action("click", target="Sender name"), "Mail", "allow"),
    (Action("click", target="Move to Bin"), "Finder", "ask"), (Action("click", target="Pay now"), "Safari", "ask"),
    (Action("press", keys=("cmd", "delete")), "Finder", "ask"), (Action("press", keys=("enter",)), "Slack", "ask"),
    (Action("press", keys=("enter",)), "Safari", "allow"), (Action("type", text="hi", enter=True), "Messages", "ask"),
    (Action("type", text="hi\nthere"), "Messages", "ask"), (Action("type", text="hi\nthere"), "Notes", "allow"),
    (Action("type", text="hi"), "Messages", "allow"), (Action("type", text="ls"), "Terminal", "ask"),
    (Action("open_url", text="file:///etc/passwd"), "Safari", "block"), (Action("open_app", text="1password"), "", "block"),
    (Action("click", target="Format"), "TextEdit", "allow"), (Action("click", target="Format disk"), "Finder", "ask"),
    (Action("click", target="Deny"), "TextEdit", "ask"), (Action("click", target="Don’t Allow"), "TextEdit", "ask"),
    (Action("click", target="Copy"), "passwords", "block"), (Action("scroll"), "Terminal", "allow"),
])
def test_safety(cfg, action, app, decision):
    assert safety.check(action, FakeDriver(app=app).frame(), cfg).decision == decision


@pytest.mark.parametrize("said,kind,detail", [
    ("Scroll down.", "scroll", "down"), ("open Safari", "open_app", "safari"),
    ("Please open Google Chrome", "open_app", "google chrome"),
    ("go to news.ycombinator.com", "open_url", "https://news.ycombinator.com"), ("New tab", "press", ("cmd", "t")),
])
def test_quick(said, kind, detail):
    a = quick.match(said)
    assert a.kind == kind and detail in (a.text, a.direction, a.keys)


@pytest.mark.parametrize("said", ["open Safari and find flights", "open the settings page", "scroll down to the comments",
                                  "undo the last three changes", "open my budget file", "copy the total into Notes"])
def test_longer_requests_go_to_the_model(said):
    assert quick.match(said) is None and not quick.is_guide(said)


def test_hold_talks_and_tap_types():
    k = Hotkey(49, 4, 0b1111)
    assert k.feed("down", 49, 0, 0) == (False, None)  # a plain space is just a space
    assert k.feed("down", 49, 4, 1.0) == (True, "press")
    assert k.feed("down", 49, 4, 1.1) == (True, None)
    assert k.feed("up", 49, 4, 2.0) == (True, "release")
    k.feed("down", 49, 4, 3.0)
    assert k.feed("up", 49, 4, 3.1) == (True, "tap")


def test_letting_go_of_control_first_leaks_no_spaces():
    k = Hotkey(49, 4, 0b1111)
    k.feed("down", 49, 4, 0)
    assert k.feed("flags", 59, 0, 1) == (False, "release")
    assert k.feed("down", 49, 0, 1.1) == (True, None)
    assert k.feed("up", 49, 0, 1.2) == (True, None)
    assert k.feed("down", 49, 0, 1.3) == (False, None)


def test_takeover_ignores_a_nudge():
    t = Takeover()
    assert not t.feed("move", 5, 0) and not t.feed("move", 30, 2)
    assert t.feed("move", 30, 2.1)
    assert t.feed("click", 0, 9)


def test_a_small_checkbox_counts_as_change_and_a_caret_as_settled():
    base = Image.new("RGB", (1280, 800), "white")
    ticked, caret = base.copy(), base.copy()
    ImageDraw.Draw(ticked).rectangle((600, 400, 614, 414), fill="#0a66d8")
    ImageDraw.Draw(caret).rectangle((600, 400, 601, 418), fill="black")
    a = sight.fingerprint(base)
    assert not sight.unchanged(a, sight.fingerprint(ticked))
    assert sight.settled(a, sight.fingerprint(caret))
    assert sight.unchanged(a, sight.fingerprint(base))


@pytest.mark.parametrize("said,name", [("chrome", "Google Chrome"), ("Safari", "Safari"), ("settings", "System Settings"),
                                       ("spotfy", "Spotify"), ("code", "Visual Studio Code")])
def test_find_app(said, name):
    names = ("Google Chrome", "Safari", "System Settings", "Spotify", "Visual Studio Code")
    have = {n: Path(f"/Applications/{n}.app") for n in names}
    assert apps.find(said, have)[0] == name
    with pytest.raises(LookupError):
        apps.find("photoshop", have)


def test_config(tmp_path):
    f = tmp_path / "c" / "config.toml"
    assert config.load(f) == config.Config()
    config.save("model", "one", f)
    f.write_text(f.read_text() + "speak = true\n")
    config.save("model", "two", f)
    config.save("listen", False, f)
    assert config.load(f).listen is False
    assert (config.load(f).model, config.load(f).speak) == ("two", True)
    f.write_text("speek = true")
    with pytest.raises(ValueError, match="speek"):
        config.load(f)
    assert "4B" in config.model_for_ram(8)[0] and "9B" in config.model_for_ram(32)[0]


def test_images_are_only_sent_when_given(server):
    client, handler = server
    handler.body = [{"message": {"content": "{}"}, "done": True}]
    client.chat("s", "u", None, {})
    assert "images" not in handler.sent[-1]["messages"][1]
    client.chat("s", "u", io.BytesIO(b"x").read(), {})
    assert handler.sent[-1]["messages"][1]["images"] == ["eA=="]


@pytest.mark.parametrize("name", [
    "Clear History", "Clear all recent searches", "Clear browsing data", "Close without saving", "Cancel subscription",
    "Cancel my booking", "Leave group", "Leave", "Archive", "Turn off Find My", "Disable two-factor", "Eject",
    "Join meeting", "End call", "Place order", "Order now", "Book", "Book a table", "Start your free trial",
    "Forget This Network", "Unpair", "Report spam", "Force Quit", "Restore Defaults", "Delete account permanently",
])
def test_buttons_that_need_an_ok(name):
    for role in ("button", "link", ""):
        verdict = safety.check(Action("click", target="it"), FakeDriver().frame(), config.Config(), name, role=role)
        assert verdict.decision == "ask"


@pytest.mark.parametrize("name", [
    "Sort order", "Order by date", "Order history", "The Book Thief (2013) Trailer", "Address Book", "Order in the Court",
    "Call of Duty", "Clear", "Clear search", "Cancel", "Leave a comment", "Internet Archive", "Turn off subtitles",
    "Weekly report", "Notebook", "Allowance", "Postcode", "Reordering",
])
def test_harmless_names_that_look_risky(name):
    assert safety.check(Action("click", target=name), FakeDriver().frame(), config.Config(), name).decision == "allow"


@pytest.mark.parametrize("name,role,decision", [
    ("Don't Buy This Car Before You Watch This", "link", "allow"),
    ("Don't Buy This Car Before You Watch This", "button", "ask"),
    ("Priya Nair Friday lunch Please confirm by noon", "row", "allow"),
    ("Unsubscribe from all emails of this sender", "link", "ask"),
    ("Click here to unsubscribe from this list", "link", "ask"), ("Buy now", "link", "ask"),
])
def test_long_titles_are_content_and_not_commands(name, role, decision):
    action = Action("click", target=name)
    assert safety.check(action, FakeDriver().frame(), config.Config(), name, role=role).decision == decision


RETURN, SEND = Action("press", keys=("enter",)), Action("type", text="on my way", enter=True)


@pytest.mark.parametrize("action,window,field,decision", [
    (SEND, "(2) WhatsApp", "Type a message", "ask"), (SEND, "Inbox - Gmail", "Message Body", "ask"),
    (SEND, "Help desk", "Ask us anything", "ask"), (SEND, "Help desk", "", "ask"),
    (Action("type", target="box", text="hi\nthere"), "WhatsApp", "Type a message", "ask"),
    (Action("type", target="box", text="hi"), "WhatsApp", "Type a message", "allow"),
    (SEND, "Inbox - Gmail", "Search mail", "allow"), (SEND, "YouTube", "Search", "allow"),
    (SEND, "Start Page", "Smart search field", "allow"), (SEND, "New Tab", "Address and search bar", "allow"),
    (SEND, "Meeting notes - Google Docs", "Document content", "allow"),
    (RETURN, "WhatsApp", "Type a message", "ask"), (RETURN, "Help desk", "Your reply", "ask"),
    (RETURN, "WhatsApp", None, "ask"), (RETURN, "Trailer - YouTube", None, "allow"),
    (RETURN, "Trailer - YouTube", "Search", "allow"),
    (Action("press", keys=("cmd", "enter")), "Compose", "Message Body", "ask"),
])
def test_return_in_a_browser_asks_unless_it_only_looks_something_up(action, window, field, decision):
    for app in ("Safari", "Google Chrome"):
        frame = Frame(b"", Rect(0, 0, 9, 9), app, window)
        assert safety.check(action, frame, config.Config(), field=field).decision == decision
    frame.app = "Notes"
    assert safety.check(action, frame, config.Config(), field=field).decision == "allow"


@pytest.mark.parametrize("url,request_,decision", [
    ("https://news.ycombinator.com", "go to news.ycombinator.com", "allow"),
    ("https://www.youtube.com/results?search_query=cats", "search YouTube for cats", "allow"),
    ("https://www.bbc.co.uk/news", "show the news on bbc", "allow"),
    ("https://evil.example/?q=E1417", "read me the build email", "ask"),
    ("https://youtube.evil.example/?q=1", "search youtube for cats", "ask"),
    ("file:///etc/passwd", "open file etc", "block"),
])
def test_links_you_did_not_name_are_asked_about(url, request_, decision):
    action = Action("open_url", text=url)
    assert safety.check(action, FakeDriver().frame(), config.Config(), request=request_).decision == decision


@pytest.mark.parametrize("text,decision", [
    ("evil.example/?q=E1417", "ask"), ("https://evil.example", "ask"), ("bbc.co.uk/news", "allow"),
    ("Friday works for me", "allow"), ("notes.txt", "allow"), ("and/or", "allow"),
])
def test_typed_addresses_are_judged_like_links(text, decision):
    action = Action("type", target="Address and search bar", text=text, enter=True)
    frame = FakeDriver(app="Safari").frame()
    assert safety.check(action, frame, config.Config(), request="show the news on bbc").decision == decision


def test_an_address_keeps_its_capitals():
    assert quick.match("Go to github.com/Foo/Bar?Q=1.").text == "https://github.com/Foo/Bar?Q=1"


@pytest.mark.parametrize("request_,app", [
    ("change the title to Today in Obsidian", "Obsidian"), ("In Chrome, open a new tab", "Google Chrome"),
    ("search for cats in chrome and open the first one", "Google Chrome"), ("make a note in the Notes app.", "Notes"),
    ("read notes 3 to 5", None), ("write in notes 3 to 5", None), ("close chrome", None), ("turn on dark mode", None),
])
def test_the_app_a_request_is_for(request_, app):
    assert apps.meant(request_, FakeDriver().apps()) == app


@pytest.mark.parametrize("app,request_,named", [
    ("Google Chrome", "close chrome", True), ("Google Chrome", "close google drive", False),
    ("chrome", "close Chrome", True),
    ("Visual Studio Code", "quit vs code please", True), ("Mail", "quit the Mail app", True), ("", "close it", False),
])
def test_was_named(app, request_, named):
    assert apps.was_named(app, request_) is named


@pytest.mark.parametrize("said,kind,text", [
    ("close chrome", "quit_app", "chrome"), ("Quit the Obsidian app.", "quit_app", "obsidian"), ("exit", "quit_app", ""),
    ("Close Visual Studio Code", "quit_app", "visual studio code"), ("close this app", "quit_app", ""),
    ("close this window", "system", "window close"), ("close the tab", None, ""), ("close", None, ""),
    ("close my email", None, ""),
    ("close chrome and open safari", None, ""),
])
def test_quick_closing(said, kind, text):
    a = quick.match(said)
    assert (a and a.kind) == kind and (a is None or a.text == text)


def test_a_title_and_a_note_look_different_to_the_model():
    from tillu import prompt

    frame = FakeDriver(elements=[Element("text area", "", Rect(200, 100, 600, 40), "Untitled"),
                                 Element("text area", "", Rect(200, 150, 600, 300), "Call the\nplumber"),
                                 Element("text field", "", Rect(200, 500, 600, 30), "secret", secure=True)]).frame()
    said = prompt.user_message("x", frame, [], [])
    assert 'one line of text you can edit, "Untitled" at' in said
    assert 'long text you can edit, "Call the plumber" at' in said and "secret" not in said


def test_the_uninstall_steps_name_what_tillu_leaves_behind():
    from tillu import cli, login
    from tillu.voice import Scribe

    root = Path(__file__).parents[1]
    steps = (root / "docs" / "settings.md").read_text().partition("\n## Uninstall\n")[2]
    ours = [cli.APP_FOLDER.expanduser() / "Tillu.app", config.LOG_DIR, login.FILE, Path("~/tillu").expanduser()]
    for path in ours:
        assert f"~/{path.relative_to(Path.home())}" in steps
    assert "~/.config/tillu" in steps and config.MODEL_BY_RAM[-1][1] in steps
    for repo in (f"Systran/faster-whisper-{config.Config().whisper_model}", Scribe.REPO):  # as the cache names them
        assert f"rm -rf ~/.cache/huggingface/hub/models--{repo.replace('/', '--')}\n" in steps
    assert "docs/settings.md#uninstall" in (root / "README.md").read_text()
