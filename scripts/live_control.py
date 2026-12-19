"""Play Solitaire through the real daemon, model and panel, on a private display with nothing but AisleRiot on it.
Usage: live_control.py [solitaire|menu|stop]. The real screen, pointer and keyboard are never touched."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time

sys.path[:0] = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests")]
folder = tempfile.mkdtemp(prefix="argus-live-")
os.environ["ARGUS_CONFIG"] = f"{folder}/config.toml"

from argus.testing import PrivateGame  # noqa: E402

TASKS = {"solitaire": "play solitaire for me", "stop": "play solitaire for me",
         "menu": "use the mouse to open the Game menu of the Klondike window and click Statistics there"}


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "solitaire"
    with PrivateGame("1920x1080x24") as game:
        os.environ["DISPLAY"] = game.name
        import helpers
        daemon = helpers.start()
        ui = subprocess.Popen([sys.executable, "-m", "argus.ui"], env=os.environ.copy())
        time.sleep(1.5)
        seen: dict[str, float] = {}

        def on_view(client: object, view: dict) -> None:
            data = view["data"]
            if view["state"] != "control":
                return
            for step in data["steps"][-1:]:
                if not step["done"] and step["text"] not in seen:
                    print(f"  {step['text']}", flush=True)
                seen[step["text"]] = time.time()
            if len(data["steps"]) >= (2 if mode == "menu" else 8) and "shot" not in seen:
                seen["shot"] = time.time()
                subprocess.run([sys.executable, "-c", "import mss, mss.tools\nwith mss.MSS() as s:\n i = s.grab(s.monitors[0])\n"
                                f" mss.tools.to_png(i.rgb, i.size, output={folder + '/control.png'!r})"])
                if mode == "stop":
                    from Xlib import XK, X, display
                    from Xlib.ext import xtest
                    server = display.Display()
                    code = server.keysym_to_keycode(XK.XK_Escape)
                    for pause in (0.2, 0):
                        xtest.fake_input(server, X.KeyPress, code)
                        xtest.fake_input(server, X.KeyRelease, code)
                        server.sync()
                        seen["escape"] = time.time()
                        time.sleep(pause)
        started = time.time()
        result = helpers.ask(TASKS[mode], on_view, 170)
        if mode == "stop":
            print(f"request ended {1000 * (time.time() - seen['escape']):.0f} ms after the second Escape")
        print(f"{time.time() - started:.0f} s, ok={result['ok']}: {result['text']}")
        time.sleep(0.5)
        subprocess.run([sys.executable, "-c", "import mss, mss.tools\nwith mss.MSS() as s:\n i = s.grab(s.monitors[0])\n"
                        f" mss.tools.to_png(i.rgb, i.size, output={folder + '/end.png'!r})"])
        print("pictures:", folder)
        ui.terminate()
        ui.wait()
        daemon.session.stop()


if __name__ == "__main__":
    main()
