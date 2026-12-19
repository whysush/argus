"""Open files with the same command as the file card's Open button, on a private display, and report the window titles.
Usage: live_open.py FILE..."""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from argus.testing import Xvfb, config_pkg  # noqa: E402

files = [os.path.abspath(name) for name in sys.argv[1:]]
home, box = tempfile.mkdtemp(prefix="argus-open-"), config_pkg("openbox")
os.mkdir(f"{home}/rt", 0o700)
with Xvfb() as screen:
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": home, "XDG_RUNTIME_DIR": f"{home}/rt", "DISPLAY": screen.name,
           "LANG": "C.UTF-8", "NO_AT_BRIDGE": "1", "GSETTINGS_BACKEND": "memory", "GIO_USE_VFS": "local"}
    code = ("import sys; sys.path.insert(0, sys.argv[1])\nfrom argus.tools.files import open_path\n"
            "import argus.tools.files as f; from pathlib import Path; f.resolve = Path\n[open_path(p) for p in sys.argv[2:]]")
    script = (f'LD_LIBRARY_PATH={box}/usr/lib/x86_64-linux-gnu XDG_DATA_DIRS={box}/usr/share:/usr/share {box}/usr/bin/openbox '
              f'--config-file {box}/etc/xdg/openbox/rc.xml & "$@"; sleep 60')
    session = subprocess.Popen(["dbus-run-session", "--", "bash", "-c", script, "open", sys.executable, "-c", code,
                                os.path.dirname(os.path.dirname(os.path.abspath(__file__))), *files],
                               env=env, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    missing = {os.path.basename(name) for name in files}
    for _ in range(50):
        time.sleep(0.5)
        titles = subprocess.run(["wmctrl", "-l"], env=env, capture_output=True, text=True).stdout
        # GNOME's Image Viewer shows the file name only in its header bar, so its window counts for pictures.
        missing = {name for name in missing if name not in titles and not (name.endswith(".png") and "Image Viewer" in titles)}
        if not missing:
            break
    shot = os.path.join(tempfile.gettempdir(), "argus-open.png")
    subprocess.run([sys.executable, "-c", "import mss, mss.tools, sys\nwith mss.MSS() as s:\n i = s.grab(s.monitors[0])\n"
                    " mss.tools.to_png(i.rgb, i.size, output=sys.argv[1])", shot], env=env)
    print("screenshot:", shot)
    print(titles, "PASS" if not missing else f"FAIL: no window for {missing}")
    os.killpg(session.pid, signal.SIGTERM)
    session.wait()
shutil.rmtree(home, ignore_errors=True)
sys.exit(bool(missing))
