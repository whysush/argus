"""Drawing primitives. Only #000000 and #FFFFFF are used, and every line lies exactly on the pixel grid."""
from __future__ import annotations

import textwrap
import tkinter as tk
import tkinter.font as tkfont
from typing import Any

BLACK, WHITE = "#000000", "#FFFFFF"
FAMILY = "JetBrainsMono Nerd Font"
BARS = "▁▂▃▄▅▆▇█"


def wrap(text: str, columns: int) -> list[str]:
    """Wrap monospace text and keep the author's own line breaks."""
    lines: list[str] = []
    for paragraph in text.split("\n"):
        lines += textwrap.wrap(paragraph, columns, break_long_words=True, break_on_hyphens=False) or [""]
    return lines


def cut(text: str, columns: int) -> str:
    return text if len(text) <= columns else text[:columns - 1] + "…"


class Painter:
    """Draws on one Tk canvas and remembers the clickable areas."""

    def __init__(self, canvas: tk.Canvas) -> None:
        self.canvas = canvas
        self.fonts: dict[tuple[int, bool], tkfont.Font] = {}
        self.hits: list[tuple[int, int, int, int, Any]] = []

    def clear(self) -> None:
        self.canvas.delete("all")
        self.hits.clear()

    def font(self, size: int, bold: bool = False) -> tkfont.Font:
        key = (size, bold)
        if key not in self.fonts:
            self.fonts[key] = tkfont.Font(self.canvas, family=FAMILY, size=-size, weight="bold" if bold else "normal")
        return self.fonts[key]

    def width(self, text: str, size: int, bold: bool = False, track: int = 0) -> int:
        return self.font(size, bold).measure(text) + track * len(text)

    def text(self, x: int, y: int, text: str, size: int = 12, bold: bool = False, ink: str = WHITE,
             anchor: str = "w", track: int = 0) -> int:
        """Draw one line centred vertically on y. Returns the x position after the text."""
        width = self.width(text, size, bold, track)
        left = x - width if anchor == "e" else x - width // 2 if anchor == "center" else x
        font = self.font(size, bold)
        if track:
            for letter in text:
                self.canvas.create_text(left, y, text=letter, font=font, fill=ink, anchor="w")
                left += font.measure(letter) + track
            return left
        self.canvas.create_text(left, y, text=text, font=font, fill=ink, anchor="w")
        return left + width

    def fill(self, x: int, y: int, w: int, h: int, colour: str = WHITE) -> None:
        """A solid rectangle that covers exactly w by h pixels."""
        self.canvas.create_rectangle(x, y, x + w, y + h, fill=colour, width=0)

    def box(self, x: int, y: int, w: int, h: int, colour: str = WHITE) -> None:
        """A one-pixel outline."""
        self.fill(x, y, w, 1, colour)
        self.fill(x, y + h - 1, w, 1, colour)
        self.fill(x, y, 1, h, colour)
        self.fill(x + w - 1, y, 1, h, colour)

    def rule(self, x: int, y: int, w: int) -> None:
        self.fill(x, y, w, 1)

    def hit(self, x: int, y: int, w: int, h: int, action: Any) -> None:
        self.hits.append((x, y, x + w, y + h, action))

    def action_at(self, x: int, y: int) -> Any:
        for x0, y0, x1, y1, action in reversed(self.hits):
            if x0 <= x < x1 and y0 <= y < y1:
                return action
        return None

    def button(self, x: int, y: int, w: int, h: int, label: str, action: Any, filled: bool = False, size: int = 12) -> None:
        if filled:
            self.fill(x, y, w, h)
        else:
            self.box(x, y, w, h)
        self.text(x + w // 2, y + h // 2, label, size, True, BLACK if filled else WHITE, "center")
        self.hit(x, y, w, h, action)

    def bars(self, x: int, base: int, levels: list[int], bar: int, height: int, ink: str = WHITE) -> None:
        """Block-bar waveform. Each level runs from 0 to 7, like the glyphs ▁ to █."""
        for index, level in enumerate(levels):
            tall = max(1, round(height * (level + 1) / 8))
            self.fill(x + index * bar, base - tall, bar, tall, ink)
