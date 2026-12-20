"""Read and operate the controls of other programs through AT-SPI, the accessibility system of Linux desktops. It works for
GTK, Qt, Firefox, LibreOffice and Chromium programs, on X11 and Wayland, and needs no root. Pure D-Bus, through jeepney."""
from __future__ import annotations

import re
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Iterable

from jeepney import DBusAddress, HeaderFields, MessageType, new_method_call
from jeepney.io.blocking import DBusConnection, open_dbus_connection

A11Y = "org.a11y.atspi."
ROOT = "/org/a11y/atspi/accessible/root"
NULL = "/org/a11y/atspi/null"
# Numbers of AtspiStateType.
STATES = {1: "active", 4: "checked", 5: "collapsed", 7: "editable", 8: "enabled", 9: "expandable", 10: "expanded",
          11: "focusable", 12: "focused", 20: "pressed", 23: "selected", 24: "sensitive", 25: "showing", 30: "visible",
          16: "modal", 17: "multi-line", 41: "checkable", 43: "read-only"}
PRESSABLE = {"push button", "toggle button", "check box", "radio button", "menu item", "check menu item", "radio menu item",
             "menu", "page tab", "link", "combo box", "list item", "table cell", "tree item", "icon", "button", "switch",
             "push button menu", "toggle switch", "canvas", "column header", "table column header"}
WRITABLE = {"text", "entry", "password text", "spin button", "spin box", "paragraph", "terminal", "document text", "document web",
            "editbar", "edit bar", "combo box"}
SKIP_INSIDE = {"icon", "image", "separator", "scroll bar"}


def writable(control: "Control") -> bool:
    """Web pages and paragraphs are fields only when the program says that they can be edited."""
    return control.role in WRITABLE and (control.role not in ("document web", "document text", "paragraph") or "editable" in control.states)


def is_cell(control: "Control") -> bool:
    """A cell of a spreadsheet, which can be filled in. The rows of ordinary lists are table cells as well, but not fields."""
    return control.role == "table cell" and ("Value" in control.interfaces or "editable" in control.states)


class AccessError(RuntimeError):
    """The program does not answer, or does not describe its controls."""


@dataclass
class Control:
    bus: str
    path: str
    role: str
    name: str
    states: set[str]
    box: tuple[int, int, int, int]
    interfaces: set[str]
    text: str = ""
    hint: str = ""  # Its description, often the tooltip.
    shortcut: str = ""
    parents: tuple[str, ...] = ()  # Names of the menus, dialogs and groups around it.
    secret: bool = False
    around: "Control | None" = None  # The control that contains this one.
    in_menu: bool = False  # An entry of a menu, which may be closed at the moment.

    @property
    def shown(self) -> bool:
        return "showing" in self.states and self.box[2] > 0 and self.box[3] > 0

    def label(self) -> str:
        """One line for the model."""
        parts = [self.role, repr(self.name) if self.name else "(no name)"]
        if self.text and self.text != self.name:
            parts.append(f"contains {self.text[:80]!r}")
        marks = [s for s in ("focused", "checked", "selected", "pressed", "expanded") if s in self.states]
        if "sensitive" not in self.states and "enabled" not in self.states and self.role != "canvas":
            marks.append("disabled")
        if marks:
            parts.append(f"[{', '.join(marks)}]")
        if self.parents:
            parts.append("in " + " > ".join(self.parents[-2:]))
        return " ".join(parts)


@dataclass
class Window:
    bus: str
    path: str
    title: str
    program: str
    active: bool
    pid: int = 0


def number_twins(controls: list[Control]) -> None:
    """Buttons with the same name get a number, such as 'Menu (2 of 3)', so that they can be told apart."""
    twins: dict[tuple[str, str], list[Control]] = {}
    for c in controls:
        if c.shown and "button" in c.role and c.name and not c.in_menu:
            twins.setdefault((c.role, c.name), []).append(c)
    for same in twins.values():
        for number, c in enumerate(same, 1):
            if len(same) > 1:
                c.name = f"{c.name} ({number} of {len(same)})"


class Access:
    """One connection to the accessibility bus. `session` is the address of a session bus, or "SESSION" for the current one."""

    def __init__(self, session: str = "SESSION") -> None:
        bus = open_dbus_connection(session)
        self.bus = bus
        address = DBusAddress("/org/a11y/bus", "org.a11y.Bus", "org.a11y.Bus")
        reply = bus.send_and_get_reply(new_method_call(address, "GetAddress"), timeout=5)
        if reply.header.message_type is MessageType.error:
            raise AccessError("this desktop has no accessibility service")
        self.link: DBusConnection = open_dbus_connection(reply.body[0])

    def enable(self, on: bool = True) -> bool:
        """Ask programs to describe their controls. Returns the old value, so that it can be put back."""
        address = DBusAddress("/org/a11y/bus", "org.a11y.Bus", "org.freedesktop.DBus.Properties")
        old = self.bus.send_and_get_reply(new_method_call(address, "Get", "ss", ("org.a11y.Status", "IsEnabled")), timeout=5).body[0][1]
        self.bus.send_and_get_reply(new_method_call(address, "Set", "ssv", ("org.a11y.Status", "IsEnabled", ("b", on))), timeout=5)
        return bool(old)

    def close(self) -> None:
        self.link.close()
        self.bus.close()

    def _many(self, calls: Iterable[tuple[str, str, str, str, str, tuple[Any, ...]]], timeout: float = 4.0) -> list[Any]:
        """Send many calls at once and return the replies in order. None stands for an error or no answer."""
        waiting: dict[int, int] = {}
        results: list[Any] = []
        for bus, path, interface, method, signature, body in calls:
            message = new_method_call(DBusAddress(path, bus, interface), method, signature or None, body)
            serial = next(self.link.outgoing_serial)
            self.link.send(message, serial=serial)
            waiting[serial] = len(results)
            results.append(None)
        end = time.monotonic() + timeout
        while waiting:
            try:
                reply = self.link.receive(timeout=max(0.01, end - time.monotonic()))
            except TimeoutError:
                break
            index = waiting.pop(reply.header.fields.get(HeaderFields.reply_serial, -1), None)
            if index is not None and reply.header.message_type is MessageType.method_return:
                results[index] = reply.body
        return results

    def one(self, bus: str, path: str, interface: str, method: str, signature: str = "", body: tuple[Any, ...] = ()) -> Any:
        return self._many([(bus, path, A11Y + interface, method, signature, body)])[0]

    @staticmethod
    def _get(bus: str, path: str, interface: str, name: str) -> tuple[str, str, str, str, str, tuple[Any, ...]]:
        return bus, path, "org.freedesktop.DBus.Properties", "Get", "ss", (A11Y + interface, name)

    # ---- reading ----------------------------------------------------------------------------------------------------
    def windows(self) -> list[Window]:
        """Every open window of every program that answers."""
        programs = self.one("org.a11y.atspi.Registry", ROOT, "Accessible", "GetChildren")
        programs = [tuple(p) for p in (programs[0] if programs else []) if p[1] != NULL]
        replies = self._many([call for bus, path in programs for call in (
            self._get(bus, path, "Accessible", "Name"), (bus, path, A11Y + "Accessible", "GetChildren", "", ()))], 2.0)
        places = [(tuple(child), replies[2 * i][0][1] if replies[2 * i] else "") for i in range(len(programs))
                  for child in (replies[2 * i + 1][0] if replies[2 * i + 1] else []) if child[1] != NULL]
        replies = self._many([call for (bus, path), _ in places for call in (
            self._get(bus, path, "Accessible", "Name"), (bus, path, A11Y + "Accessible", "GetState", "", ()),
            ("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "GetConnectionUnixProcessID", "s", (bus,)))], 2.0)
        return [Window(bus, path, replies[3 * i][0][1] if replies[3 * i] else "", program,
                       "active" in self._states(replies[3 * i + 1]), replies[3 * i + 2][0] if replies[3 * i + 2] else 0)
                for i, ((bus, path), program) in enumerate(places)]

    @staticmethod
    def _states(reply: Any) -> set[str]:
        if not reply:
            return set()
        low, high = (*reply[0], 0)[:2]
        bits = low | high << 32
        return {name for number, name in STATES.items() if bits >> number & 1}

    def controls(self, window: Window, limit: int = 3000, seconds: float = 4.0, menus: bool = True) -> list[Control]:
        """Read the window's tree level by level. Parts that are not visible are skipped, except closed menus when `menus`."""
        end = time.monotonic() + seconds
        level: deque[tuple[str, str, tuple[str, ...], bool, Control | None]] = deque([(window.bus, window.path, (), False, None)])
        seen: set[tuple[str, str]] = {(window.bus, window.path)}
        found: list[Control] = []
        visited, gtk4 = 0, False
        while level and visited < limit and time.monotonic() < end:
            batch = [level.popleft() for _ in range(min(len(level), 150))]
            visited += len(batch)
            replies = self._many([call for bus, path, *_ in batch for call in (
                (bus, path, A11Y + "Accessible", "GetRoleName", "", ()), self._get(bus, path, "Accessible", "Name"),
                (bus, path, A11Y + "Accessible", "GetState", "", ()), (bus, path, A11Y + "Accessible", "GetInterfaces", "", ()),
                (bus, path, A11Y + "Component", "GetExtents", "u", (0,)),
                self._get(bus, path, "Accessible", "ChildCount"))], max(0.2, end - time.monotonic()))
            fresh: list[Control] = []
            inside: list[tuple[Control, tuple[str, ...], bool, int]] = []
            for index, (bus, path, parents, in_menu, outer) in enumerate(batch):
                role, name, state, interfaces, extents, count = replies[6 * index:6 * index + 6]
                if not role:
                    continue
                kind, title, states = role[0], (name[0][1] if name else "").strip(), self._states(state)
                menu = in_menu or kind in ("menu bar", "menu", "popup menu")
                place = tuple(extents[0]) if extents else (0, 0, 0, 0)
                if path == window.path:
                    # GTK 4 never says "showing" about the parts of a window. What is drawn there has a size.
                    gtk4 = self._is_gtk4(bus)
                if gtk4 and place[2] > 0 and place[3] > 0:
                    states.add("showing")
                # Rows that are scrolled out of view are kept, because pressing one brings it into view.
                below = kind in ("list item", "table cell", "tree item") and "visible" in states and outer and outer.shown
                if "showing" not in states and path != window.path and not (menu and menus) and not gtk4 and not below:
                    continue
                control = Control(bus, path, kind, self._clean(title), states, place,  # type: ignore[arg-type]
                                  {i.removeprefix(A11Y) for i in (interfaces[0] if interfaces else [])}, parents=parents,
                                  secret=kind == "password text", in_menu=in_menu and "menu" in kind, around=outer)
                fresh.append(control)
                if kind in SKIP_INSIDE:
                    continue
                around = (*parents, control.name) if control.name and kind in (
                    "menu", "dialog", "alert", "panel", "frame", "page tab", "tool bar", "grouping", "combo box") \
                    and path != window.path else parents
                if count and count[0][1]:
                    inside.append((control, around, menu, int(count[0][1])))
            for (control, around, menu, _), children in zip(inside, self._children(inside, max(0.2, end - time.monotonic()))):
                for key in children:
                    if key[1] != NULL and key not in seen:
                        seen.add(key)
                        level.append((key[0], key[1], around, menu, control))
            self._details(fresh, max(0.2, end - time.monotonic()))
            found += fresh
        self._name_by_content(found)
        # A combo box with a text field inside is that field. Listing both confuses the model.
        outer = {id(c.around) for c in found if c.role in ("text", "entry") and c.around and c.around.role == "combo box"}
        found = [c for c in found if id(c) not in outer]
        number_twins(found)
        return found

    @staticmethod
    def _name_by_content(controls: list[Control]) -> None:
        """A row or button without a name gets the first label inside it, and a field the label in front of it."""
        for control in controls:
            words = control.name or control.text
            if control.role in ("label", "static", "heading", "text") and words:
                outer, depth = control.around, 0
                while outer and depth < 5:
                    if outer.role in PRESSABLE:
                        if not outer.name or outer.name == outer.hint:
                            outer.name = words[:120]
                        break
                    outer, depth = outer.around, depth + 1
        for control in controls:
            if control.role in ("text", "entry") and control.around and control.around.role == "combo box":
                control.name = ""  # Otherwise it is called after its own contents.
        rows = [c for c in controls if c.role == "label" and c.name and c.shown]
        for control in controls:
            if control.name or not control.shown or control.role not in WRITABLE | {"slider", "check box", "toggle button", "switch"}:
                continue
            x, y, _, height = control.box
            left = [c for c in rows if abs(c.box[1] + c.box[3] / 2 - y - height / 2) < 14 and 0 <= x - c.box[0] < 500]
            above = [c for c in rows if 0 <= y - c.box[1] - c.box[3] < 14 and abs(c.box[0] - x) < 40]
            near = max(left, key=lambda c: c.box[0], default=None) or max(above, key=lambda c: c.box[1], default=None)
            if near:
                control.name = near.name.rstrip(":")
            elif control.around and control.around.role == "combo box" and control.around.name != control.text:
                control.name = control.around.name

    def _children(self, inside: list[tuple[Control, tuple[str, ...], bool, int]], seconds: float) -> list[list[tuple[str, str]]]:
        """The parts of each control. A program is never asked for everything at once when that is much: a spreadsheet has billions of
        cells, and LibreOffice freezes when it has to list them."""
        calls: list[tuple[str, str, str, str, str, tuple[Any, ...]]] = []
        owner: list[int] = []
        for index, (control, _, _, count) in enumerate(inside):
            if 0 < count <= 300:
                new = [(control.bus, control.path, A11Y + "Accessible", "GetChildren", "", ())]
            elif "Table" in control.interfaces:
                new = [(control.bus, control.path, A11Y + "Table", "GetAccessibleAt", "ii", (row, column)) for row in range(16) for column in range(8)]
            else:
                new = [(control.bus, control.path, A11Y + "Accessible", "GetChildAtIndex", "i", (i,)) for i in range(150)]
            calls += new  # type: ignore[arg-type]
            owner += [index] * len(new)
        out: list[list[tuple[str, str]]] = [[] for _ in inside]
        for index, reply in zip(owner, self._many(calls, seconds)):
            if reply:
                out[index] += [tuple(c) for c in reply[0]] if isinstance(reply[0], list) else [tuple(reply[0])]
        return out

    def counts_from_window(self, bus: str) -> bool:
        """GTK 4 gives positions from the corner of its own window, because it does not know where the window is."""
        return self._is_gtk4(bus)

    def _is_gtk4(self, bus: str) -> bool:
        reply = self._many([self._get(bus, ROOT, "Application", "ToolkitName"), self._get(bus, ROOT, "Application", "Version")])
        return bool(reply[0] and reply[1] and str(reply[0][0][1]).lower() == "gtk" and str(reply[1][0][1]).startswith("4"))

    @staticmethod
    def _clean(title: str) -> str:
        """Without the marks for underlined letters. GTK 4 says '_Close Close' for a button named Close."""
        title = " ".join(title.split())[:120]
        half = re.fullmatch(r"(.+?) (.+)", title)
        while half:
            if half[1].replace("_", "") == half[2].replace("_", ""):
                return half[2]
            half = re.fullmatch(rf"(.{{{len(half[1]) + 1},}}?) (.+)", title)
        return title

    def _details(self, controls: list[Control], seconds: float) -> None:
        """Add the text inside text fields and labels, and the shortcuts of menu entries."""
        texts = [c for c in controls if "Text" in c.interfaces and not c.secret and (c.role in WRITABLE or c.role == "table cell" or not c.name)]
        values = [c for c in controls if "Value" in c.interfaces and c.role in ("slider", "spin button", "spin box", "progress bar", "level bar", "dial")]
        bare = [c for c in controls if not c.name and (c.role in PRESSABLE or c.role in WRITABLE)]
        keys = [c for c in controls if "Action" in c.interfaces and "menu item" in c.role]
        # LibreOffice answers with an error when the end lies behind the text, so the length comes first.
        sizes = self._many([self._get(c.bus, c.path, "Text", "CharacterCount") for c in texts], seconds)
        ends = [min(400, size[0][1]) if size else 0 for size in sizes]
        replies = self._many([(c.bus, c.path, A11Y + "Text", "GetText", "ii", (0, end)) for c, end in zip(texts, ends)]
                             + [self._get(c.bus, c.path, "Value", "CurrentValue") for c in values]
                             + [(c.bus, c.path, A11Y + "Action", "GetKeyBinding", "i", (0,)) for c in keys]
                             + [self._get(c.bus, c.path, "Accessible", "Description") for c in bare], seconds)
        for control, reply in zip(texts, replies):
            lines = [" ".join(line.split()) for line in reply[0].replace("\ufffc", " ").strip("\n").split("\n")] if reply else []
            control.text = " ⏎ ".join(lines)[:400].strip()  # The model must see where lines end.
        for control, reply in zip(values, replies[len(texts):]):
            control.text = f"{reply[0][1]:g}" if reply else ""
        for control, reply in zip(keys, replies[len(texts) + len(values):]):
            control.shortcut = reply[0].split(";")[-1].replace("<Primary>", "<Control>") if reply else ""
        for control, reply in zip(bare, replies[len(texts) + len(values) + len(keys):]):
            control.name = control.hint = self._clean(reply[0][1]) if reply else ""  # Often the tooltip of a button that shows only a picture.

    # ---- acting -----------------------------------------------------------------------------------------------------
    def press(self, control: Control) -> bool:
        """Run the control's own main action. Returns False when it has none. An entry that cannot be used while its menu is closed is
        pressed again with the menu open."""
        if self._act(control):
            return True
        menus, outer = [], control.around
        while outer:
            if outer.role == "menu":
                menus.insert(0, outer)
            outer = outer.around
        if not control.in_menu or not menus:
            return False
        for menu in menus:
            self._act(menu)
            time.sleep(0.25)
        return self._act(control)

    def _act(self, control: Control) -> bool:
        if "Action" not in control.interfaces:
            return False
        # Never call Action.GetActions: in at-spi2-atk 2.38 (Ubuntu 22.04) a bug in that call crashes every GTK 3 program.
        count = self._many([self._get(control.bus, control.path, "Action", "NActions")])[0]
        total = min(8, int(count[0][1])) if count else 0
        if not total:
            return False
        replies = self._many([(control.bus, control.path, A11Y + "Action", "GetName", "i", (i,)) for i in range(total)])
        names = [r[0].lower() if r else "" for r in replies]
        best = next((names.index(n) for n in ("click", "press", "activate", "toggle", "jump", "open", "select", "showmenu")
                     if n in names), 0)
        # A button that opens a dialog may answer only when the dialog closes, so no answer counts as pressed.
        message = new_method_call(DBusAddress(control.path, control.bus, A11Y + "Action"), "DoAction", "i", (best,))
        try:
            answer = self.link.send_and_get_reply(message, timeout=1.5)
        except TimeoutError:
            return True
        return answer.header.message_type is MessageType.method_return and bool(answer.body[0])

    def select(self, control: Control) -> bool:
        """Select a row or cell through the list around it. Returns False when the list does not support that."""
        outer = control.around
        if not outer or "Selection" not in outer.interfaces:
            return False
        index = self.one(control.bus, control.path, "Accessible", "GetIndexInParent")
        reply = self.one(outer.bus, outer.path, "Selection", "SelectChild", "i", (index[0],)) if index else None
        return bool(reply and reply[0])

    def refresh(self, control: Control) -> None:
        """Read the place and the states again, for example after scrolling."""
        state, extents = self._many([(control.bus, control.path, A11Y + "Accessible", "GetState", "", ()),
                                     (control.bus, control.path, A11Y + "Component", "GetExtents", "u", (0,))])
        if state and extents:
            control.states, control.box = self._states(state), tuple(extents[0])  # type: ignore[assignment]
            if control.box[2] > 0 and self.counts_from_window(control.bus):
                control.states.add("showing")  # GTK 4 never says it.

    def focus(self, control: Control) -> bool:
        reply = self.one(control.bus, control.path, "Component", "GrabFocus")
        return bool(reply and reply[0])

    def add(self, control: Control, text: str) -> bool:
        """Put text at the end of a field and keep what is there. A document gets it on a new line."""
        if "EditableText" not in control.interfaces or control.secret:
            return False
        reply = self.one(control.bus, control.path, "Text", "GetText", "ii", (0, -1))
        if not reply:
            return False
        old: str = reply[0]
        if "multi-line" in control.states and old.strip() and not old.endswith("\n") and not text.startswith("\n"):
            text = "\n" + text
        self.one(control.bus, control.path, "EditableText", "InsertText", "isi", (len(old), text, len(text.encode())))
        reply = self.one(control.bus, control.path, "Text", "GetText", "ii", (0, -1))
        return bool(reply and reply[0].strip() == (old + text).strip())

    def write(self, control: Control, text: str) -> bool:
        """Replace the contents of a text field or set a number."""
        if "Value" in control.interfaces and re.fullmatch(r"\s*-?\d+([.,]\d+)?\s*%?\s*", text):
            number = float(text.strip().rstrip("% ").replace(",", "."))
            self._many([(control.bus, control.path, "org.freedesktop.DBus.Properties", "Set", "ssv",
                         (A11Y + "Value", "CurrentValue", ("d", number)))])
            reply = self._many([self._get(control.bus, control.path, "Value", "CurrentValue")])[0]
            if reply and abs(reply[0][1] - number) < 1e-6:
                return True
        if "EditableText" not in control.interfaces:
            return False
        self.one(control.bus, control.path, "EditableText", "SetTextContents", "s", (text,))
        if control.secret:
            return False
        reply = self.one(control.bus, control.path, "Text", "GetText", "ii", (0, -1))
        return bool(reply and reply[0].strip() == text.strip())  # Some programs say yes and change nothing.
