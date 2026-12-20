"""The UI process: the field over the taskbar, the panel above it, and the screen edge. Exits when it is closed."""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import time
import tkinter as tk
import webbrowser
from typing import Any

from argus.client import DaemonClient
from argus.ui import edge, field, panel
from argus.ui.paint import BLACK, WHITE, Painter, FAMILY
from argus.ui.place import field_rect, panel_rect, position_file
from argus.ui.xfocus import KeyboardFocus, survive_x_errors
from argus.util import ram_text

BLINK_MS = 530


class App:
    def __init__(self, position: str | None, client: DaemonClient, hidden: bool = False) -> None:
        """With `hidden`, only the field is shown: voice input needs no panel."""
        self.client = client
        self.view: dict[str, Any] = {"state": "thread", "data": {}, "messages": [], "busy": False, "model": "",
                                     "quant": "", "online": False, "corner": "br", "reduce_motion": False, "voice": False}
        self.last_key = self.question_at = 0.0
        self.blink, self.scroll, self.overflow, self.hidden, self.dirty = True, 0, 0, hidden, False
        survive_x_errors()
        self.root = tk.Tk(className="argus")
        self.root.withdraw()
        self.field_at = field_rect(position)
        self.field_win, self.field_paint = self._window(field.W, field.H)
        self.panel_win, self.panel_paint = self._window(panel.W, panel.H)
        if hidden:
            self.panel_win.withdraw()
        self.field_win.geometry(f"+{self.field_at.x}+{self.field_at.y}")
        self.entry = tk.Entry(self.field_win, bg=BLACK, fg=WHITE, insertbackground=WHITE, relief="flat", bd=0,
                              highlightthickness=0, font=(FAMILY, -12), insertwidth=7, insertontime=BLINK_MS,
                              insertofftime=BLINK_MS, selectbackground=WHITE, selectforeground=BLACK)
        self.hint = tk.Label(self.field_win, bg=BLACK, fg=WHITE, font=(FAMILY, -12), bd=0, padx=0, pady=0, anchor="w")
        self.hint.bind("<Button-1>", lambda event: self.focus())
        self.edge = edge.Edge(self.root)
        self.keyboard = KeyboardFocus()
        if os.path.exists(position_file()):
            # The GNOME taskbar module is loaded. GNOME owns every click over the bar, so the field window lets clicks
            # through and the module sends them back as "click" events.
            edge.ClickThrough().apply(self.field_win)
        self._bind()
        self.root.tk.createfilehandler(client.sock, tk.READABLE, self.read)
        self.buffer = b""
        self.render()
        self.focus()
        self.tick()

    def _window(self, w: int, h: int) -> tuple[tk.Toplevel, Painter]:
        window = tk.Toplevel(self.root, bg=BLACK)
        window.overrideredirect(True)
        window.geometry(f"{w}x{h}")
        canvas = tk.Canvas(window, width=w, height=h, bg=BLACK, highlightthickness=0)
        canvas.pack()
        return window, Painter(canvas)

    def _bind(self) -> None:
        self.field_paint.canvas.bind("<Button-1>", lambda e: self.click(self.field_paint, e))
        self.panel_paint.canvas.bind("<Button-1>", lambda e: self.click(self.panel_paint, e))
        for number, step in ((4, 36), (5, -36)):
            self.panel_paint.canvas.bind(f"<Button-{number}>", lambda e, s=step: self.wheel(-s if self.view["state"] == "escalate" else s))
        for window in (self.field_win, self.panel_win):
            window.bind("<Escape>", lambda e: self.escape())
            window.bind("<Return>", lambda e: self.enter(bool(e.state & 1)))
            window.bind("<Up>", lambda e: self.move(-1))
            window.bind("<Down>", lambda e: self.move(1))
            window.bind("<KeyPress>", self.key)
        self.entry.bind("<KeyRelease>", lambda e: self.place_entry())

    # ---- drawing ----------------------------------------------------------------------------------------------
    def render(self) -> None:
        """Redraw both windows from the current view."""
        self.dirty = False
        self.overflow = panel.draw(self.panel_paint, self.view, self.blink, self.scroll, ram_text())
        self.scroll = min(self.scroll, self.overflow)
        at = panel_rect(self.field_at, self.view["corner"], self.view["data"].get("window"))
        self.panel_win.geometry(f"+{at.x}+{at.y}")
        field.draw(self.field_paint, self.view)
        self.place_entry()
        if self.view["state"] == "control":
            self.edge.show()
        else:
            self.edge.hide()

    def place_entry(self) -> None:
        """Show the text entry when typing makes sense, with the placeholder on top while it is empty."""
        if field.accepts_text(self.view):
            self.entry.configure(insertofftime=0 if self.view["reduce_motion"] else BLINK_MS)
            self.entry.place(x=40, y=4, width=232, height=20)
            if self.entry.get():
                self.hint.place_forget()
            else:
                self.hint.configure(text=field.placeholder(self.view))
                self.hint.place(x=50, y=4, width=222, height=20)
        else:
            self.entry.place_forget()
            self.hint.place_forget()

    def schedule(self) -> None:
        """Merge many updates into one redraw per frame."""
        if not self.dirty:
            self.dirty = True
            self.root.after(33, self.render)

    def tick(self) -> None:
        """Cursor blink, timers and the RAM number."""
        still = self.view["reduce_motion"]
        self.blink = True if still else not self.blink
        if self.view["state"] in ("control",):
            self.edge.lift()
        self.schedule()
        self.root.after(1000 if still else BLINK_MS, self.tick)

    # ---- daemon events ----------------------------------------------------------------------------------------
    def read(self, source: Any, mask: int) -> None:
        try:
            data = self.client.sock.recv(65536, socket.MSG_DONTWAIT)
        except BlockingIOError:
            return
        if not data:
            self.quit()
            return
        self.buffer += data
        *lines, self.buffer = self.buffer.split(b"\n")
        for line in lines:
            event = json.loads(line)
            if event["ev"] == "view":
                before = self.view["state"]
                self.view = event["view"]
                if self.view["state"] != before:
                    self.question_at = time.monotonic()
                    self.scroll = 0
                    if self.hidden and self.view["state"] in ("confirm", "escalate"):
                        self.show_panel()
                    if self.view["state"] in ("confirm", "escalate", "listening") or before in ("confirm", "escalate", "control", "listening"):
                        self.focus()
            elif event["ev"] == "click":
                # The taskbar receives clicks on the field's area and passes them on.
                action = self.field_paint.action_at(event["x"], field.H // 2)
                if action:
                    self.act(*action)
                else:
                    self.show_panel()
                    self.focus()
                return
            elif event["ev"] == "draft":
                self.add_draft(event["text"])
            elif event["ev"] == "open_panel":
                self.show_panel()
            elif event["ev"] == "capture":
                # Step aside while a screenshot is taken.
                (self.panel_win.withdraw if event["on"] or self.hidden else self.panel_win.deiconify)()
            elif event["ev"] == "token" and not event.get("included") and self.view["messages"]:
                self.view["messages"][-1]["text"] += event["text"]
        self.schedule()

    # ---- input ------------------------------------------------------------------------------------------------
    def focus(self) -> None:
        """Take the keyboard. GNOME may take it back while the overview or a menu closes, so ask again shortly after.
        During device control the keyboard belongs to the controlled window."""
        for delay in (1, 150, 400):
            self.root.after(delay, self.grab_focus)

    def add_draft(self, text: str) -> None:
        """Put spoken text into the text box, after anything that is typed there already. Enter sends it."""
        typed = self.entry.get().rstrip()
        self.entry.delete(0, "end")
        self.entry.insert(0, f"{typed} {text}".lstrip())
        self.entry.icursor("end")
        self.entry.xview_moveto(1.0)
        self.place_entry()
        self.focus()

    def grab_focus(self) -> None:
        if self.view["state"] == "control":
            return
        if self.view["state"] == "listening":
            self.keyboard.give(self.field_win)
            self.field_win.focus_set()  # Not the text box: space ends the recording and must not be typed.
            return
        question = self.view["state"] in ("confirm", "escalate")
        if field.accepts_text(self.view) or self.hidden:
            self.keyboard.give(self.field_win)
            (self.entry if not question else self.field_win).focus_set()
        else:
            self.keyboard.give(self.panel_win)  # Enter must reach the question, not the text entry.
            self.panel_win.focus_set()

    def show_panel(self) -> None:
        self.hidden = False
        self.panel_win.deiconify()
        self.panel_win.lift()

    def wheel(self, step: int) -> None:
        """Scroll. A thread counts up from its newest line. The text on the escalation panel counts down from its first."""
        self.scroll = max(0, min(self.overflow, self.scroll + step))
        self.schedule()

    def click(self, paint: Painter, event: Any) -> None:
        action = paint.action_at(event.x, event.y)
        if action is None:
            self.focus()
        else:
            self.act(*action)

    def act(self, name: str, *values: Any) -> None:
        """Run one action from a click or a key."""
        data = self.view["data"]
        if name == "close":
            self.quit()
        elif name == "minimise":
            self.hidden = True
            self.panel_win.withdraw()
        elif name == "settings":
            self.client.send(cmd="thread" if self.view["state"] == "settings" else "settings")
        elif name == "stop":
            self.client.send(cmd="stop")
        elif name == "set":
            self.client.send(cmd="set", key=values[0], value=values[1])
        elif name == "learn":
            self.client.send(cmd="learn", value=values[1])
        elif name in ("open", "reveal"):
            self.client.send(cmd=name, path=values[0])
        elif name == "answer":
            self.client.send(cmd="answer", id=data.get("id", ""), value=values[0])
        elif name == "cloud":
            data["selected"] = values[0]
            self.schedule()
        elif name == "row":
            if data.get("selected") == values[0]:
                self.client.send(cmd="open", path=data["rows"][values[0]]["path"])
            data["selected"] = values[0]
            self.schedule()
        elif name == "url":
            webbrowser.open(values[0])
        elif name == "mic":
            self.client.send(cmd="mic")

    def enter(self, shift: bool) -> str:
        state, data, text = self.view["state"], self.view["data"], self.entry.get().strip()
        if state == "confirm":
            self.act("answer", False)  # Enter always means Deny.
        elif state == "escalate":
            self.act("answer", None)  # Enter keeps the request local. Sending needs a click.
        elif state == "listening":
            self.client.send(cmd="mic_done")
        elif text:
            if not self.view["busy"]:
                self.client.send(cmd="ask", text=text)
                self.entry.delete(0, "end")
            self.show_panel()
        elif state == "files" and data["rows"]:
            self.client.send(cmd="reveal" if shift else "open", path=data["rows"][data.get("selected", 0)]["path"])
        self.schedule()
        return "break"

    def move(self, step: int) -> str:
        data = self.view["data"]
        if self.view["state"] == "files" and data["rows"]:
            data["selected"] = max(0, min(len(data["rows"]) - 1, data.get("selected", 0) + step))
            self.schedule()
        elif self.view["state"] == "escalate":
            self.wheel(39 * step)
        elif self.view["state"] not in ("control", "confirm"):
            self.wheel(-36 * step)
        return "break"

    def key(self, event: Any) -> str | None:
        now = time.monotonic()
        quiet, self.last_key = now - max(self.last_key, self.question_at), now
        if self.view["state"] == "confirm" and event.char == "a":
            # Only a lone "a" allows the action. An "a" inside a sentence that was being typed when the question opened
            # must not count, so there has to be a pause of 0.6 s before it.
            if quiet > 0.6:
                self.act("answer", True)
            return "break"
        if self.view["state"] == "listening" and event.keysym == "space":
            self.client.send(cmd="mic_done")
            return "break"
        return None

    def escape(self) -> str:
        state = self.view["state"]
        if state == "confirm":
            self.act("answer", False)
        elif state == "escalate":
            self.act("answer", None)
        elif state == "listening":
            self.client.send(cmd="mic_cancel")
        elif self.view["busy"] or self.view.get("speaking"):
            self.view["speaking"] = False
            self.client.send(cmd="stop")
        elif self.entry.get():
            self.entry.delete(0, "end")
            self.place_entry()
        elif state != "thread":
            self.client.send(cmd="thread")
        else:
            self.quit()
        return "break"

    def quit(self) -> None:
        self.root.destroy()


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="argus ui")
    parser.add_argument("--field", help="x,y of the taskbar field, as reported by the taskbar module")
    parser.add_argument("--click", type=int, help="x position of the click inside the field")
    parser.add_argument("--mic", action="store_true", help="start listening at once")
    args = parser.parse_args(arguments)
    try:
        client = DaemonClient("")
    except OSError:
        sys.exit("argus: the daemon is not running. start it with: systemctl --user start argus")
    mic = args.mic or (args.click is not None and args.click >= field.W - field.CELL)
    client.send(cmd="ui_open", click=args.click, mic=mic)
    if not client.wait("ui_open")["first"]:
        return  # A UI process is already open and has received the click.
    app = App(args.field, client, hidden=mic)
    client.send(cmd="hello", role="ui")
    if mic:
        client.send(cmd="mic")
    app.root.mainloop()


if __name__ == "__main__":
    main(sys.argv[1:])
