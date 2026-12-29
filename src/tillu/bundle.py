"""Build Tillu.app, so macOS grants permissions to Tillu and not to everything you run in Terminal.

The app is a few lines of C that start this checkout's Python inside the app's own process. Code changes need no
rebuild, and that matters: macOS ties each permission to the exact launcher binary.
"""

from __future__ import annotations

import json
import plistlib
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

from . import __version__

ID = "local.tillu.app"
ICON = Path(__file__).parent / "mac" / "Tillu.icns"  # drawn in docs/images/icon.svg

LAUNCHER = """#include <stdio.h>
#include <stdlib.h>
#include <sys/stat.h>
int Py_BytesMain(int argc, char **argv);
int main(void) {
    char log[2048];
    const char *home = getenv("HOME");
    if (home) {
        snprintf(log, sizeof log, "%%s/Library/Logs/Tillu", home);
        mkdir(log, 0700);
        snprintf(log, sizeof log, "%%s/Library/Logs/Tillu/app.log", home);
        freopen(log, "a", stdout);
        freopen(log, "a", stderr);
    }
    setenv("HF_HUB_OFFLINE", "1", 1);
    char *argv[] = {%s, "-m", "tillu", "app", NULL};
    return Py_BytesMain(4, argv);
}
"""


def compile_launcher(out: Path, python: str = sys.executable, cc: str = "clang") -> None:
    libdir = sysconfig.get_config_var("LIBDIR")
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "launcher.c"
        source.write_text(LAUNCHER % json.dumps(python))
        subprocess.run([cc, "-O2", str(source), "-o", str(out), f"-L{libdir}",
                        f"-lpython{sysconfig.get_config_var('LDVERSION')}", f"-Wl,-rpath,{libdir}"], check=True)


def info_plist() -> dict:
    return {
        "CFBundleName": "Tillu", "CFBundleDisplayName": "Tillu", "CFBundleIdentifier": ID,
        "CFBundleExecutable": "Tillu", "CFBundleIconFile": ICON.name, "CFBundlePackageType": "APPL",
        "CFBundleVersion": __version__, "CFBundleShortVersionString": __version__, "LSMinimumSystemVersion": "14.0",
        "LSUIElement": True, "LSMultipleInstancesProhibited": True, "NSHighResolutionCapable": True,
        "NSMicrophoneUsageDescription": "Tillu listens for its name and your requests. Audio stays on this Mac, unsaved.",
    }


def build(folder: Path) -> Path:
    if not shutil.which("clang"):
        raise RuntimeError("The Command Line Tools are missing. Run: xcode-select --install")
    app = folder.expanduser() / "Tillu.app"
    if app.exists():
        shutil.rmtree(app)
    (app / "Contents" / "MacOS").mkdir(parents=True)
    (app / "Contents" / "Resources").mkdir()
    shutil.copy(ICON, app / "Contents" / "Resources")
    with (app / "Contents" / "Info.plist").open("wb") as f:
        plistlib.dump(info_plist(), f)
    compile_launcher(app / "Contents" / "MacOS" / "Tillu")
    subprocess.run(["codesign", "--force", "--sign", "-", str(app)], check=True)
    return app
