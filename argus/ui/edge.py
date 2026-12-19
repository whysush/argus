"""Screen-edge indicator: a 2 px border on every display and a label, shown while Argus controls the device.
All of its windows let clicks through."""
from __future__ import annotations

import ctypes
import ctypes.util
import tkinter as tk

from argus.ui.paint import BLACK, WHITE, Painter
from argus.ui.place import monitors

THICK = 2
LABEL_W, LABEL_H = 398, 22
SHAPE_INPUT, SHAPE_SET = 2, 0


class ClickThrough:
    """Gives a window an empty input region with the X SHAPE extension."""

    def __init__(self) -> None:
        self.x11 = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
        self.ext = ctypes.CDLL(ctypes.util.find_library("Xext") or "libXext.so.6")
        self.x11.XOpenDisplay.restype = ctypes.c_void_p
        self.x11.XFlush.argtypes = [ctypes.c_void_p]
        self.ext.XShapeCombineRectangles.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
                                                     ctypes.c_int, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        self.display = self.x11.XOpenDisplay(None)

    def apply(self, window: tk.Toplevel) -> None:
        window.update_idletasks()
        for xid in {window.winfo_id(), int(window.wm_frame(), 16)}:
            self.ext.XShapeCombineRectangles(self.display, xid, SHAPE_INPUT, 0, 0, None, 0, SHAPE_SET, 0)
        self.x11.XFlush(self.display)


class Edge:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.windows: list[tk.Toplevel] = []
        self.tag: tk.Toplevel | None = None
        self.through: ClickThrough | None = None

    def _window(self, x: int, y: int, w: int, h: int, colour: str = WHITE) -> tk.Toplevel:
        window = tk.Toplevel(self.root, bg=colour)
        window.overrideredirect(True)
        window.geometry(f"{w}x{h}+{x}+{y}")
        assert self.through is not None
        self.through.apply(window)
        self.windows.append(window)
        return window

    def show(self) -> None:
        if self.windows:
            return
        self.through = self.through or ClickThrough()
        for m in monitors():
            self._window(m.x, m.y, m.w, THICK)
            self._window(m.x, m.y + m.h - THICK, m.w, THICK)
            self._window(m.x, m.y, THICK, m.h)
            self._window(m.x + m.w - THICK, m.y, THICK, m.h)
            window = self._window(m.x + (m.w - LABEL_W) // 2, m.y, LABEL_W, LABEL_H)
            canvas = tk.Canvas(window, width=LABEL_W, height=LABEL_H, bg=WHITE, highlightthickness=0)
            canvas.pack()
            p = Painter(canvas)
            end = p.text(15, 11, "● ARGUS IS CONTROLLING THIS DEVICE", 10, True, BLACK, track=1)
            p.text(end + 14, 11, "ESC ESC TO STOP", 10, True, BLACK, track=1)
            self.through.apply(window)
        self.tag = self._window(0, 0, 48, 16)
        canvas = tk.Canvas(self.tag, width=48, height=16, bg=WHITE, highlightthickness=0)
        canvas.pack()
        Painter(canvas).text(24, 8, "ARGUS", 10, True, BLACK, "center")
        self.through.apply(self.tag)
        self.follow()

    def follow(self) -> None:
        """Keep the ARGUS tag just below the pointer."""
        if self.tag:
            x, y = self.root.winfo_pointerxy()
            self.tag.geometry(f"+{x + 14}+{y + 14}")
            self.root.after(60, self.follow)

    def lift(self) -> None:
        for window in self.windows:
            window.lift()

    def hide(self) -> None:
        for window in self.windows:
            window.destroy()
        self.windows, self.tag = [], None
