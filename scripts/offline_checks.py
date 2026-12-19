"""The four offline checks. scripts/offline_test.sh starts this inside a network namespace."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "scripts")]
box = os.environ["ARGUS_BOX"]
assert os.environ["XDG_RUNTIME_DIR"].startswith(box)
os.environ.update(ARGUS_CONFIG=f"{box}/config.toml", ARGUS_NO_UI="1", GSETTINGS_BACKEND="memory",
                  NO_AT_BRIDGE="1", PULSE_SERVER="none")

import helpers  # noqa: E402
from argus.testing import Xvfb  # noqa: E402
from live_screen import windows  # noqa: E402

results = []


def check(name: str, passed: bool, detail: str) -> None:
    results.append(passed)
    print(f"{'PASS' if passed else 'FAIL'} {name}: {detail[:150]!r}", flush=True)


with Xvfb("1920x1200x24") as screen:
    os.environ["DISPLAY"] = screen.name
    daemon = helpers.start()
    text = helpers.ask("what is the capital of france?")["text"]
    check("chat", "paris" in text.lower(), text)
    Path(f"{box}/note.txt").write_text("the zorblatt gear is in drawer 4\n")
    text = helpers.ask(f"find the file with the word zorblatt in {box}")["text"]
    check("file search", "note.txt" in text + str(daemon.session.data), text + str(daemon.session.data))
    text = helpers.ask("open the calculator")["text"]
    title = ""
    for _ in range(50):
        title = subprocess.run(["xdotool", "search", "--name", "^Calculator$", "getwindowname"],
                               capture_output=True, text=True).stdout.strip()
        if title:
            break
        time.sleep(0.2)
    check("app opening", "Calculator" in title, f"{text} window: {title}")
    root = windows()
    text = helpers.ask("what is the total on the invoice on my screen?")["text"]
    check("screen description", "1,284" in text, text)
    root.destroy()
    text = helpers.ask("what is the latest news about spacex?")["text"]
    check("web request fails politely", bool(text) and not daemon.session.busy, text)
sys.exit(not all(results))
