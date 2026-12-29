"""The icon of Tillu.app, and how an app that has none gets one without losing its permissions."""

import importlib
import sys
from unittest.mock import MagicMock

import pytest
from PIL import Image
from test_mac_app import Framework

from tillu import bundle


@pytest.fixture
def icon(monkeypatch):
    monkeypatch.setitem(sys.modules, "AppKit", Framework("AppKit"))
    monkeypatch.delitem(sys.modules, "tillu.mac.icon", raising=False)
    module = importlib.import_module("tillu.mac.icon")
    put = module.NSWorkspace.sharedWorkspace().setIcon_forFile_options_ = MagicMock(return_value=True)
    yield module, put
    sys.modules.pop("tillu.mac.icon")


def test_the_icon_is_there_in_every_size_that_matters():
    image = Image.open(bundle.ICON)
    assert image.format == "ICNS" and {s[0] * s[2] for s in image.info["sizes"]} >= {32, 64, 128, 256, 512, 1024}
    assert image.convert("RGBA").getpixel((0, 0))[3] == 0  # the corners are clear


def test_a_new_app_is_built_with_it(monkeypatch, tmp_path):
    monkeypatch.setattr(bundle.shutil, "which", lambda _name: "clang")
    monkeypatch.setattr(bundle, "compile_launcher", lambda out: out.write_text(""))
    monkeypatch.setattr(bundle.subprocess, "run", MagicMock())
    app = bundle.build(tmp_path)
    inside = app / "Contents" / "Resources" / bundle.info_plist()["CFBundleIconFile"]
    assert inside.read_bytes() == bundle.ICON.read_bytes()


def test_an_older_app_gets_it_from_outside_and_only_once(icon, tmp_path):
    module, put = icon
    app = tmp_path / "Tillu.app"
    (app / "Contents").mkdir(parents=True)
    assert module.wear(app) and put.call_args.args[1:] == (str(app), 0)
    assert list(app.rglob("*")) == [app / "Contents"]  # nothing of the app itself is touched
    (app / "Icon\r").write_text("")
    assert not module.wear(app) and put.call_count == 1


def test_an_app_that_has_one_is_left_alone(icon, tmp_path):
    module, put = icon
    inside = tmp_path / "Tillu.app" / "Contents" / "Resources"
    inside.mkdir(parents=True)
    (inside / bundle.ICON.name).write_text("")
    assert not module.wear(tmp_path / "Tillu.app") and not put.called
