"""Draw every panel state with the design's example content and save screenshots to docs/screens."""
from __future__ import annotations

import os
import sys
import tkinter as tk
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))


def capture(folder: Path) -> dict[str, Path]:
    """Return one PNG per state: the panel, an 8 px gap, then the field."""
    import mss
    from PIL import Image
    from argus.ui import field, panel
    from argus.ui.mock import views
    from argus.ui.paint import Painter, WHITE, FAMILY
    root = tk.Tk()
    root.overrideredirect(True)
    root.geometry("380x601+0+0")
    root.configure(bg="black")
    top = tk.Canvas(root, width=380, height=560, highlightthickness=0, bg="black")
    top.place(x=0, y=0)
    low = tk.Canvas(root, width=340, height=28, highlightthickness=0, bg="black")
    low.place(x=40, y=573)
    folder.mkdir(parents=True, exist_ok=True)
    made = {}
    with mss.mss() as shot:
        for state, view in views().items():
            panel.draw(Painter(top), view, True, 0, "6.1/16G")
            painter = Painter(low)
            field.draw(painter, view)
            if field.accepts_text(view):
                painter.text(40, 14, field.placeholder(view), 12, False, WHITE)
            for _ in range(3):
                root.update()
            raw = shot.grab({"left": 0, "top": 0, "width": 380, "height": 601})
            made[state] = folder / f"{state}.png"
            Image.frombytes("RGB", raw.size, raw.rgb).save(made[state])
    root.destroy()
    return made


if __name__ == "__main__":
    from PIL import Image
    from argus.testing import Xvfb
    with Xvfb() as server:
        os.environ["DISPLAY"] = server.name
        shots = capture(ROOT / "docs/screens")
    sheet = Image.new("RGB", (6 * 400 + 20, 2 * 621 + 20), (90, 90, 90))
    for index, path in enumerate(shots.values()):
        sheet.paste(Image.open(path), (20 + index % 6 * 400, 20 + index // 6 * 621))
    sheet.save(ROOT / "docs/screens/all.png")
    print(f"{len(shots)} states saved")
