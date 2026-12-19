"""Where the field and the panel go on the screen."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from typing import NamedTuple

FIELD_W, FIELD_H, PANEL_W, PANEL_H, GAP, BAR = 340, 28, 380, 560, 8, 38


class Rect(NamedTuple):
    x: int
    y: int
    w: int
    h: int


def position_file() -> str:
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "argus-field.json")


def monitors() -> list[Rect]:
    """Connected displays, the primary one first."""
    out = subprocess.run(["xrandr", "--current"], capture_output=True, text=True).stdout
    found = []
    for line in out.splitlines():
        match = re.search(r" connected (primary )?(\d+)x(\d+)\+(\d+)\+(\d+)", line)
        if match:
            w, h, x, y = (int(v) for v in match.groups()[1:])
            found.append((not match.group(1), Rect(x, y, w, h)))
    return [rect for _, rect in sorted(found)] or [Rect(0, 0, 1920, 1080)]


def field_rect(argument: str | None) -> Rect:
    """Position given by the taskbar module, else its last report, else a position computed from the bar's layout."""
    if argument:
        x, y = (int(float(v)) for v in argument.split(",")[:2])
        return Rect(x, y, FIELD_W, FIELD_H)
    try:
        with open(position_file()) as handle:
            report = json.load(handle)
        if time.time() - os.path.getmtime(position_file()) < 7 * 86400:
            return Rect(int(report["x"]), int(report["y"]), FIELD_W, FIELD_H)
    except (OSError, ValueError, KeyError):
        pass
    # The bar is 38 px high at the bottom of the primary display. On this machine the date, the tray icon and the system
    # menu take 364 px at its right end.
    screen = monitors()[0]
    return Rect(screen.x + screen.w - 364 - FIELD_W, screen.y + screen.h - BAR + (BAR - FIELD_H) // 2, FIELD_W, FIELD_H)


def panel_rect(field: Rect, corner: str, window: list[int] | None = None) -> Rect:
    """The panel's place. While Argus controls `window` (x, y, w, h), the corner that covers the least of it is used."""
    if not window:
        return corner_rect(field, corner)

    def covered(name: str) -> int:
        at = corner_rect(field, name)
        wide = min(at.x + at.w, window[0] + window[2]) - max(at.x, window[0])
        high = min(at.y + at.h, window[1] + window[3]) - max(at.y, window[1])
        return max(0, wide) * max(0, high)
    return corner_rect(field, min([corner, "br", "bl", "tr", "tl"], key=covered))


def corner_rect(field: Rect, corner: str) -> Rect:
    """'br' puts the panel above the field with equal right edges. The other corners use the same display's edges."""
    screen = next((m for m in monitors() if m.x <= field.x < m.x + m.w and m.y <= field.y < m.y + m.h), monitors()[0])
    bar_top = field.y - (BAR - FIELD_H) // 2
    x = field.x + FIELD_W - PANEL_W
    y = bar_top - GAP - PANEL_H
    if corner in ("tl", "bl"):
        x = screen.x + GAP
    elif corner == "tr":
        x = screen.x + screen.w - GAP - PANEL_W
    if corner in ("tl", "tr"):
        y = screen.y + GAP
    return Rect(max(screen.x, x), max(screen.y, y), PANEL_W, PANEL_H)
