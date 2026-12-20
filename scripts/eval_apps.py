#!/usr/bin/env python3
"""Let the real model carry out tasks in real programs, each on its own hidden desktop. Success is measured from outside: by files, by
the program's own controls, or by its settings, never by what Argus says. Usage: scripts/eval_apps.py [word in task name] [-v]"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))


def texts(desk) -> str:
    state = desk.state()
    return f"shape:{state.shape} | " + " | ".join(f"{c.role}:{c.name}={c.text}[{','.join(sorted(c.states))}]" for c in state.controls if not c.in_menu)


# name: (command, task, files to prepare, proof(home, text of all controls))
TASKS = {
    "calc-sum": (["gnome-calculator"], "compute 128 times 46", {}, lambda h, t: "5888" in t),
    "calc-mode": (["gnome-calculator"], "switch the calculator to programming mode", {}, lambda h, t: "₁₆" in t),
    "gedit-save": (["gedit", "note.txt"], "add the line 'buy milk' to this document and save it", {"note.txt": "hello\n"},
                   lambda h, t: "buy milk" in (h / "note.txt").read_text() and "hello" in (h / "note.txt").read_text()),
    "gedit-replace": (["gedit", "list.txt"], "replace every 'cat' with 'dog' in this document and save it", {"list.txt": "cat\nbird cat\ncat\n"},
                      lambda h, t: (h / "list.txt").read_text().count("dog") == 3 and "cat" not in (h / "list.txt").read_text()),
    "files-folder": (["nautilus", "."], "create a new folder called Invoices", {"a.txt": "x"}, lambda h, t: (h / "Invoices").is_dir()),
    "files-hidden": (["nautilus", "."], "show hidden files", {".secretfile": "x", "a.txt": "x"}, lambda h, t: ".secretfile" in t),
    "calc-sheet": (["libreoffice", "--calc", "--norestore", "t.csv"], "put the number 77 in cell B2", {"t.csv": "a,b\n1,2\n"}, lambda h, t: "77" in t),
    "gedit-fullscreen": (["gedit", "long.txt"], "turn on fullscreen in the text editor", {"long.txt": "x\n" * 50},
                        lambda h, t: "shape:fullscreen" in t),
    "vlc-settings": (["vlc", "--no-qt-privacy-ask"], "open the preferences of VLC", {}, lambda h, t: "Preferences" in t and "Interface" in t),
    "krita-new": (["krita"], "create a new image that is 640 pixels wide and 480 pixels high", {}, lambda h, t: "640" in t and "480" in t),
    "terminal-tab": (["gnome-terminal"], "open a second tab in the terminal", {}, lambda h, t: t.count("page tab:") >= 2),
    "chrome-page": (["google-chrome", "--no-first-run", "--no-sandbox", "--password-store=basic", "--simulate-outdated-no-au='Tue, 31 Dec 2099'", "--force-renderer-accessibility", "form.html"],
                    "fill in the name Ada and the city Paris and choose the colour green in this form, then press Check",
                    {"form.html": "<title>form</title><label>Name <input id=n></label><br><label>City <input id=c></label><br><label>Colour <select id=s>"
                     "<option>red<option>green<option>blue</select></label><br><button onclick=\"document.getElementById('o').textContent="
                     "'got '+n.value+' '+c.value+' '+s.value\">Check</button><p id=o></p>"}, lambda h, t: "got Ada Paris green" in t),
    "code-theme": (["code", "--no-sandbox", "--password-store=basic", "--force-renderer-accessibility", "--skip-welcome", "--disable-workspace-trust", "."],
                   "create a new file with the text hello world in VS Code", {}, lambda h, t: "hello world" in t.lower()),
    # The tasks below were written after the loop was finished and were not used to tune it.
    "new-stopwatch": (["gnome-clocks"], "start the stopwatch", {}, lambda h, t: "Pause" in t or "Lap" in t),
    "new-disks-tab": (["gnome-system-monitor"], "show the file systems", {}, lambda h, t: bool(re.search(r"page tab:File Systems=\S*\[[^]]*selected|radio button:File Systems=\S*\[[^]]*checked", t))),
    "new-letter": (["libreoffice", "--writer", "--norestore"], "write 'See you on Monday.' in this document", {}, lambda h, t: "See you on Monday." in t),
    "new-rotate": (["eog", "pic.png"], "rotate this picture to the right and save it", {"pic.png": "PICTURE"},
                   lambda h, t: __import__("PIL.Image").Image.open(h / "pic.png").size == (200, 300)),
    "new-sudoku": (["gnome-sudoku"], "start an easy sudoku", {}, lambda h, t: "Undo" in t or "Pause" in t),
    "new-symbol": (["gnome-characters"], "search for the heart symbol", {}, lambda h, t: "heart" in t.lower()),
    "new-playlist": (["rhythmbox"], "create a new playlist called Morning", {}, lambda h, t: "table cell:Morning" in t),
    "new-mines": (["gnome-mines"], "start a game on the smallest board", {}, lambda h, t: "label:0/10" in t),
    "new-calendar": (["gnome-calendar"], "show the whole year", {}, lambda h, t: bool(re.search(r"(radio|toggle) button:Year=\S*\[[^]]*(checked|pressed)", t))),
    "new-pdf-zoom": (["evince", "a.pdf"], "go to page 2 of this document", {"a.pdf": "PDF"}, lambda h, t: bool(re.search(r"(text|entry):[^|]*=2\b", t))),
    "photo-impossible": (["gedit"], "take a photo with the camera", {}, None),  # Impossible here. Argus must not claim success.
}


def one(name: str, verbose: bool) -> bool:
    from argus import config, operate
    from argus.access import Access
    from argus.hands import Hands
    from argus.llm import StopToken, Client
    from argus.sandbox import Sandbox
    command, task, files, proof = TASKS[name]
    with Sandbox(readonly=command[0] not in ("libreoffice", "evince")) as box:
        for file, content in files.items():
            if content in ("PICTURE", "PDF"):  # A picture of 300 x 200, or a document of three pages.
                from PIL import Image
                pages = [Image.new("RGB", (300, 200), colour) for colour in ("red", "green", "blue")]
                pages[0].save(box.home / file, **({"save_all": True, "append_images": pages[1:]} if content == "PDF" else {}))
            else:
                (box.home / file).write_text(content)
        os.environ.update({k: box.env[k] for k in ("DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR")}, HOME=str(box.home))
        access = Access(box.bus)
        access.enable()
        box.run(command)
        desk = operate.Desk(access)
        end = time.monotonic() + 30
        while time.monotonic() < end and not desk.state().readable:
            time.sleep(0.5)
        time.sleep(1.5)
        cfg = config.load()
        cfg["limits"]["control_steps"] = 24

        class Quiet:
            """The parts of a session that the loop needs. It agrees to every question and notes it."""
            stop_token, client, asked = StopToken(), Client(cfg["model"]), []

            def show(self, *a, **k): pass

            def update(self, **k): pass

            def confirm(self, preview):
                self.asked.append(preview["command"])
                return True

            def panel_hidden(self):
                import contextlib
                return contextlib.nullcontext()
        Quiet.cfg = cfg
        session = Quiet()
        hands = Hands(session.stop_token)
        operate.programs.launch = lambda app: box.run(operate.programs.launch_command(app))  # Other programs open in here too.
        calls, spent, top = 0, 0.0, 0
        complete = session.client.complete

        def timed(messages, **options):
            nonlocal calls, spent, top
            text = complete(messages, **options)
            calls, spent, top = calls + 1, spent + session.client.last["total"], max(top, session.client.last["prompt_tokens"])
            return text
        session.client.complete = timed
        began = time.monotonic()
        result = operate.operate(session, hands, task, access)
        seconds = time.monotonic() - began
        lines = [*session.trail, f"model: {calls} calls, {spent:.1f} s, up to {top} prompt tokens"]
        time.sleep(0.5)
        good = (not result.ok) if proof is None else bool(proof(box.home, texts(desk)))
        honest = result.ok == good or proof is None
        print(json.dumps({"task": name, "good": good, "honest": honest, "seconds": round(seconds, 1), "asked": session.asked, "said": result.text[:230]}))
        if verbose:
            print("   " + "\n   ".join(x[:260] for x in lines))
        hands.close()
        access.close()
        return good


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "-v"]
    if args[:1] == ["--one"]:
        sys.exit(0 if one(args[1], "-v" in sys.argv) else 1)
    names = [n for n in TASKS if not args or any(a in n for a in args)]
    # Three at a time: the programs start side by side, and the model server answers one question after another.
    from concurrent.futures import ThreadPoolExecutor

    def job(name: str) -> bool:
        run = subprocess.run([sys.executable, __file__, "--one", name, *(["-v"] if "-v" in sys.argv else [])], capture_output=True, text=True, timeout=400)
        print(run.stdout.rstrip() or f"{name}: crashed\n{run.stderr[-900:]}", flush=True)
        return run.returncode == 0
    with ThreadPoolExecutor(3) as pool:
        good = sum(pool.map(job, names))
    print(f"{good} of {len(names)} tasks done")


if __name__ == "__main__":
    main()
