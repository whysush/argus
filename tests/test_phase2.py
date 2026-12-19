"""Phase 2: every panel state draws correctly, and the real UI process handles keys, questions and the screen edge."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from helpers import ask, start

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


def sh(command: str) -> str:
    return subprocess.run(command, shell=True, capture_output=True, text=True).stdout.strip()


def until(check, seconds=6.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(0.03)
    raise AssertionError("timed out")


@pytest.fixture(scope="module")
def shots(display, tmp_path_factory):
    from gallery import capture
    return capture(tmp_path_factory.mktemp("shots"))


@pytest.fixture
def ui(display):
    processes = []

    def run(daemon):
        processes.append(subprocess.Popen([sys.executable, "-m", "argus.ui", "--field", "1334,1042"], cwd=ROOT))
        until(lambda: any(c.role == "ui" and c.subscribed for c in daemon.connections))
        time.sleep(0.6)
        return processes[-1]
    yield run
    for process in processes:
        process.kill()
        process.wait()


def test_all_states_are_drawn(shots):
    assert len(shots) == 11


def test_lines_are_pure_and_one_pixel(shots):
    from PIL import Image
    for path in shots.values():
        image = Image.open(path).convert("RGB")
        for y in (0, 36, 536, 559):
            assert all(image.getpixel((x, y)) == (255, 255, 255) for x in range(380)), (path, y)
        for x in (0, 379):
            assert all(image.getpixel((x, y)) == (255, 255, 255) for y in range(560)), (path, x)
        assert image.getpixel((5, 1)) == image.getpixel((5, 35)) == image.getpixel((5, 537)) == (0, 0, 0)


def test_there_is_no_colour(shots):
    from PIL import Image
    for path in shots.values():
        assert all(r == g == b for _, (r, g, b) in Image.open(path).convert("RGB").getcolors(1 << 20))


def test_typed_question_is_answered(ui):
    daemon = start(['{"tool": "answer", "args": {}}', "a lock."])
    ui(daemon)
    sh("xdotool type 'what is a mutex'; xdotool key Return")
    until(lambda: len(daemon.session.messages) == 2)
    assert daemon.session.messages[0]["text"] == "what is a mutex"


def test_the_ui_starts_every_time_under_load(display):
    """The UI once ended at start-up when the X server was busy, so start many at the same time."""
    outputs = []
    for _ in range(3):
        started = [subprocess.Popen([sys.executable, "-c", "import argus.ui.__main__ as m, argus.ui.edge as e, tkinter as tk\n"
                                     "from argus.ui.xfocus import KeyboardFocus, survive_x_errors\nsurvive_x_errors()\n"
                                     "root = tk.Tk(); w = tk.Toplevel(root); w.overrideredirect(True)\n"
                                     "f = KeyboardFocus(); e.ClickThrough().apply(w); f.give(w)\n"
                                     "f.x11.XQueryTree.restype = None\n"
                                     "from argus.ui import xfocus; i = w.winfo_id(); w.destroy(); root.update()\n"
                                     "import ctypes; a, b, n = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_uint()\n"
                                     "c = ctypes.POINTER(ctypes.c_ulong)()\n"
                                     "f.x11.XQueryTree(f.display, i, *map(ctypes.byref, (a, b, c, n)))\n"
                                     "print('alive')"], cwd=ROOT, stdout=subprocess.PIPE, text=True) for _ in range(8)]
        outputs += [process.communicate(timeout=30)[0].strip() for process in started]
    assert outputs == ["alive"] * 24


@pytest.mark.parametrize("key,made", [("Return", False), ("Escape", False), ("a", True)])
def test_confirm_keys(ui, box, key, made):
    target = box / "made"
    daemon = start([json.dumps({"tool": "run_command", "args": {"command": f"touch {target}"}}),
                    '{"tool": "answer", "args": {}}', "ok"])
    ui(daemon)
    daemon.session.ask("make it")
    until(lambda: daemon.session.state == "confirm")
    time.sleep(0.7)
    sh(f"xdotool key {key}")
    until(lambda: not daemon.session.busy)
    assert target.exists() is made


def test_typing_in_the_field_never_answers_a_question(ui, box):
    target = box / "made"
    daemon = start([json.dumps({"tool": "run_command", "args": {"command": f"touch {target}"}})])
    ui(daemon)
    daemon.session.ask("make it")
    until(lambda: daemon.session.state == "confirm")
    time.sleep(0.7)
    sh("xdotool type 'yes please'")  # Contains the letter a.
    time.sleep(0.5)
    assert daemon.session.state == "confirm" and not target.exists()
    daemon.session.stop()


def test_escape_closes_an_idle_panel(ui):
    process = ui(start([]))
    sh("xdotool key Escape")
    assert process.wait(4) == 0


def test_edge_is_shown_and_lets_clicks_through(ui, display):
    daemon = start([])
    ui(daemon)
    daemon.session.show("control", task="playing Solitaire", detail="", steps=[], started=time.time())
    time.sleep(0.8)
    sh(f"import -window root {os.environ['ARGUS_DATA']}.png")
    from PIL import Image
    image = Image.open(f"{os.environ['ARGUS_DATA']}.png").convert("RGB")
    for point in ((0, 500), (1, 500), (1919, 500), (1918, 500), (600, 0), (600, 1), (600, 1079), (960, 3)):
        assert image.getpixel(point) == (255, 255, 255), point
    assert image.getpixel((2, 500)) == image.getpixel((600, 2)) == (0, 0, 0)
    sh("xdotool mousemove 960 10")
    root = int(sh("xwininfo -root | awk '/Window id/{print $4}'"), 16)
    assert int(sh("xdotool getmouselocation --shell | sed -n 's/WINDOW=//p'")) in (0, root)
    daemon.session.show("thread")


def test_ui_memory(ui):
    process = ui(start([]))
    rss = int(open(f"/proc/{process.pid}/statm").read().split()[1]) * 4 // 1024
    print("ui rss", rss)
    assert rss < 60
