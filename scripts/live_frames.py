"""Watch a three-slide talk on a private display with the real model, and print the notes and the summary."""
import os, subprocess, sys, tkinter as tk
from pathlib import Path
ROOT = Path(__file__).parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
SLIDES = ["Lecture: how honey bees navigate", "1. Bees use the sun as a compass", "2. The waggle dance tells others\nthe direction and distance of food"]
if sys.argv[1:] == ["slides"]:
    root = tk.Tk(); root.geometry("1280x720+0+0"); root.overrideredirect(True)
    label = tk.Label(root, font=("DejaVu Sans", -44), bg="#ffffff", fg="#203040"); label.pack(fill="both", expand=True)
    def show(i: int) -> None:
        label.configure(text=SLIDES[i % 3], bg=("#ffffff", "#ffe9a8", "#c8e6c9")[i % 3]); root.after(7000, show, i + 1)
    show(0); root.mainloop(); sys.exit()
import tests.conftest  # noqa: E402,F401  Uses a private config, data folder and socket.
from argus.testing import Xvfb  # noqa: E402
from helpers import ask, start  # noqa: E402
from argus import browser  # noqa: E402
browser.online = lambda host="": False
with Xvfb("1280x720x24") as display:
    os.environ["DISPLAY"] = display.name
    slides = subprocess.Popen([sys.executable, __file__, "slides"])
    daemon = start(None, limits={"watch_seconds": 22})
    notes: list[str] = []
    event = ask("summarise the video that is playing on my screen", lambda c, v: notes.__setitem__(slice(None), v["data"].get("notes", notes)))
    slides.terminate()
    print("FRAMES notes:", notes, "\nFRAMES summary:", event["text"])
