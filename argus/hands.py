"""Mouse and keyboard through the XTest extension. Every held key and button is tracked, so STOP can release all of them."""
from __future__ import annotations

import subprocess
import threading
import time
from typing import TYPE_CHECKING

from Xlib import XK, X, display
from Xlib.ext import record, xtest
from Xlib.protocol import rq

from argus.llm import Stopped

if TYPE_CHECKING:
    from argus.llm import StopToken

BUTTONS = {"left": 1, "middle": 2, "right": 3}
KEY_NAMES = {"enter": "Return", "return": "Return", "esc": "Escape", "escape": "Escape", "tab": "Tab", "space": "space",
             "backspace": "BackSpace", "delete": "Delete", "up": "Up", "down": "Down", "left": "Left", "right": "Right",
             "home": "Home", "end": "End", "pageup": "Prior", "pagedown": "Next", "ctrl": "Control_L", "control": "Control_L",
             "alt": "Alt_L", "shift": "Shift_L", "super": "Super_L"}


class Hands:
    def __init__(self, stop: "StopToken") -> None:
        self.display = display.Display()
        self.stop = stop
        self.held: set[tuple[str, int]] = set()
        self._lock = threading.RLock()
        self._last_escape = 0.0
        stop.on_set(self.release_all)

    def _send(self, kind: str, code: int, down: bool) -> None:
        """One press or release. After STOP nothing new can be pressed."""
        with self._lock:
            if down and self.stop.is_set():
                raise Stopped()
            event = {("key", True): X.KeyPress, ("key", False): X.KeyRelease,
                     ("button", True): X.ButtonPress, ("button", False): X.ButtonRelease}[(kind, down)]
            xtest.fake_input(self.display, event, code)
            self.display.sync()
            (self.held.add if down else self.held.discard)((kind, code))

    def release_all(self) -> None:
        with self._lock:
            for kind, code in list(self.held):
                self._send(kind, code, False)

    def move(self, x: int, y: int, seconds: float = 0.12) -> None:
        """Glide to the position in small steps, as drag and drop needs to see movement."""
        pointer = self.display.screen().root.query_pointer()
        steps = max(1, int(seconds / 0.012))
        for step in range(1, steps + 1):
            self.stop.check()
            with self._lock:
                xtest.fake_input(self.display, X.MotionNotify, x=round(pointer.root_x + (x - pointer.root_x) * step / steps),
                                 y=round(pointer.root_y + (y - pointer.root_y) * step / steps))
                self.display.sync()
            time.sleep(0.012)

    def click(self, x: int, y: int, button: str = "left", count: int = 1) -> None:
        self.move(x, y)
        for _ in range(count):
            self._send("button", BUTTONS[button], True)
            self.stop.wait(0.03)
            self._send("button", BUTTONS[button], False)
            self.stop.wait(0.05)

    def drag(self, x0: int, y0: int, x1: int, y1: int) -> None:
        self.move(x0, y0)
        self._send("button", 1, True)
        self.stop.wait(0.05)
        self.move(x1, y1, 0.2)
        self.stop.wait(0.05)
        self._send("button", 1, False)

    def scroll(self, amount: int) -> None:
        for _ in range(min(20, abs(amount))):
            button = 5 if amount > 0 else 4
            self._send("button", button, True)
            self._send("button", button, False)
            self.stop.wait(0.02)

    def keys(self, combination: str) -> None:
        """Press a combination such as 'ctrl+s'. Escape is spaced out, so Argus never triggers its own kill switch."""
        names = [KEY_NAMES.get(part.strip().lower(), part.strip()) for part in combination.split("+") if part.strip()]
        codes = [self.display.keysym_to_keycode(XK.string_to_keysym(name)) for name in names]
        if not codes or 0 in codes:
            raise ValueError(f"unknown key in {combination!r}")
        if "Escape" in names:
            self.stop.wait(max(0.0, 0.8 - (time.monotonic() - self._last_escape)))
            self._last_escape = time.monotonic()
        for code in codes:
            self._send("key", code, True)
        self.stop.wait(0.03)
        for code in reversed(codes):
            self._send("key", code, False)

    def type(self, text: str) -> None:
        """xdotool types any character. It gets short pieces, so STOP takes effect between them."""
        for start in range(0, len(text), 8):
            self.stop.check()
            subprocess.run(["xdotool", "type", "--delay", "6", "--", text[start:start + 8]], check=False, timeout=5)

    def close(self) -> None:
        self.release_all()
        self.display.close()


class EscapeWatcher:
    """Calls `action` when Escape is pressed twice within 600 ms, whichever window has the keyboard (XRecord)."""

    def __init__(self, action: object) -> None:
        self.action = action
        self.control, self.data = display.Display(), display.Display()
        self.code = self.control.keysym_to_keycode(XK.XK_Escape)
        self.last = 0
        self.context = self.data.record_create_context(0, [record.AllClients], [{
            "core_requests": (0, 0), "core_replies": (0, 0), "ext_requests": (0, 0, 0, 0), "ext_replies": (0, 0, 0, 0),
            "delivered_events": (0, 0), "device_events": (X.KeyPress, X.KeyPress), "errors": (0, 0),
            "client_started": False, "client_died": False}])
        self.thread = threading.Thread(target=self._run, daemon=True, name="escape-watcher")
        self.thread.start()

    def _run(self) -> None:
        self.data.record_enable_context(self.context, self._event)
        self.data.record_free_context(self.context)
        self.data.close()

    def _event(self, reply: object) -> None:
        data = reply.data  # type: ignore[attr-defined]
        while reply.category == record.FromServer and data:  # type: ignore[attr-defined]
            event, data = rq.EventField(None).parse_binary_value(data, self.data.display, None, None)
            if event.type != X.KeyPress:
                continue
            if event.detail != self.code:
                self.last = 0  # Another key in between means this is not a double press.
            elif self.last and event.time - self.last <= 600:
                self.last = 0
                self.action()  # type: ignore[operator]
            else:
                self.last = event.time

    def close(self) -> None:
        self.control.record_disable_context(self.context)
        self.control.sync()
        self.thread.join(1)
        self.control.close()
