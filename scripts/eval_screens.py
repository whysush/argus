"""Photograph real applications for the eval set. Each one runs on its own private display with its own empty home folder
and invented sample files, so nothing personal can appear in a picture. Usage: eval_screens.py [name ...]"""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from argus.testing import Xvfb, config_pkg  # noqa: E402

NOTE = "Pan-tilt project notes\n\nMotor: MG996R, 2 pieces\nkp = 1.8\nki = 0.4\nkd = 0.05\n\nTo do\n- calibrate the camera\n- demo on 14 January, room 204\n"
SHEET = "Month,Income,Costs\nJanuary,700,410\nFebruary,640,395\nMarch,970,520\nTotal,2310,1325\n"
TRAIN = "import os\n\nimport numpyy\n\nprint('training')\n"
SHOP = """<!doctype html><title>Nordic Lights</title><body style="font:18px sans-serif;margin:60px;color:#222">
<h1>Nordic Lights</h1><h2>Desk lamp Oslo</h2><p>Warm white, 6 W, dimmable. <b>In stock</b>, ships in 2 days.</p>
<p style="font-size:30px">39.00 EUR</p><p>4.6 stars from 212 reviews</p><button style="font-size:18px;padding:12px 30px">Add to basket</button>"""
APPS = {  # name: (command, seconds to wait, keys to press afterwards)
    "calc": ("gnome-calculator", 4, "1554"),
    "files": ("nautilus --new-window $HOME/robot", 5, ""),
    "editor": ("gedit $HOME/notes.txt", 4, ""),
    "sheet": ("localc --norestore --nologo $HOME/money.ods", 14, "Escape"),
    "writer": ("lowriter --norestore --nologo $HOME/report.docx", 14, "Escape"),
    "cards": ("/usr/games/sol --variation=klondike", 5, ""),
    "terminal": ("gnome-terminal --working-directory=$HOME -- bash --norc -c 'PS1=; echo \"$ python3 train.py\"; python3 train.py; sleep 60'", 5, ""),
    "browser": ("google-chrome --no-first-run --no-default-browser-check --password-store=basic --user-data-dir=$HOME/chrome --disable-gpu --window-size=1200,800 $HOME/shop.html", 7, "")}


def sample_files(home: Path) -> None:
    import docx
    (home / "rt").mkdir(mode=0o700)
    (home / "notes.txt").write_text(NOTE)
    (home / "money.csv").write_text(SHEET)
    (home / "train.py").write_text(TRAIN)
    (home / "shop.html").write_text(SHOP)
    for folder in ("robot/gearbox", "robot/photos", "robot/wiring"):
        (home / folder).mkdir(parents=True)
    for name in ("motor.py", "invoice_0417.pdf", "parts.txt"):
        (home / "robot" / name).write_text("sample\n")
    document = docx.Document()
    document.add_heading("Quarterly report", 0)
    document.add_paragraph("Written by Lena Ortiz on 3 December 2026.")
    document.add_paragraph("Sales grew by 12 percent compared with the summer. The new workshop opens in February.")
    document.save(str(home / "report.docx"))


def photograph(name: str) -> str:
    command, seconds, keys = APPS[name]
    home, box = Path(tempfile.mkdtemp(prefix="argus-shot-")), config_pkg("openbox")
    sample_files(home)
    with Xvfb("1920x1080x24") as screen:
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(home), "XDG_RUNTIME_DIR": str(home / "rt"),
               "DISPLAY": screen.name, "LANG": "C.UTF-8", "NO_AT_BRIDGE": "1", "GSETTINGS_BACKEND": "memory"}
        if name == "sheet":
            subprocess.run(["soffice", "--headless", "--convert-to", "ods", "--outdir", str(home), str(home / "money.csv")],
                           env=env, capture_output=True)
        script = (f"LD_LIBRARY_PATH={box}/usr/lib/x86_64-linux-gnu XDG_DATA_DIRS={box}/usr/share:/usr/share {box}/usr/bin/openbox "
                  f"--config-file {box}/etc/xdg/openbox/rc.xml & sleep 0.5; {command} & sleep 60")
        session = subprocess.Popen(["dbus-run-session", "--", "bash", "-c", script], env=env, start_new_session=True,
                                   cwd=home, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(seconds)
        if keys:
            subprocess.run(["xdotool", "key", keys] if keys == "Escape" else ["xdotool", "type", keys], env=env)
            time.sleep(1.5)
        code = ("import mss, mss.tools, sys\nwith mss.MSS() as s:\n i = s.grab(s.monitors[0])\n"
                " mss.tools.to_png(i.rgb, i.size, output=sys.argv[1])")
        subprocess.run([sys.executable, "-c", code, str(ROOT / f"evals/screens/{name}.png")], env=env, check=True)
        titles = subprocess.run(["wmctrl", "-l"], env=env, capture_output=True, text=True).stdout
        os.killpg(session.pid, signal.SIGTERM)
        session.wait()
    shutil.rmtree(home, ignore_errors=True)
    return f"{name}: {titles.strip()}"


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        for line in pool.map(photograph, sys.argv[1:] or list(APPS)):
            print(line)
