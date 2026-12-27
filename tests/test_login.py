import plistlib

import pytest

from tillu import login


@pytest.fixture
def file(monkeypatch, tmp_path):
    monkeypatch.setattr(login, "FILE", tmp_path / "LaunchAgents" / "local.tillu.login.plist")
    return login.FILE


def test_it_is_opened_at_login_only_while_switched_on(file, tmp_path):
    app = tmp_path / "My Apps" / "Tillu.app"
    app.mkdir(parents=True)
    assert not login.on()
    for _ in range(2):
        login.switch(True, app)
    assert login.on()
    assert plistlib.loads(file.read_bytes()) == {
        "Label": "local.tillu.login", "ProgramArguments": ["/usr/bin/open", "-g", str(app)], "RunAtLoad": True}
    for _ in range(2):
        login.switch(False, app)
    assert not login.on() and list(file.parent.iterdir()) == []


def test_without_the_app_nothing_is_written(file, tmp_path):
    with pytest.raises(OSError, match="tillu bundle"):
        login.switch(True, tmp_path / "Tillu.app")
    assert not file.parent.exists()
