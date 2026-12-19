"""Draws the 380x560 panel for every state. Reads only the view sent by the daemon."""
from __future__ import annotations

import re
import time
from typing import Any

from argus.ui.paint import BLACK, WHITE, Painter, cut, wrap
from argus.util import clock

W, H, HEAD, FOOT, M = 380, 560, 36, 24, 16
RIGHT, INNER = W - M, W - 2 * M
TOP, BOTTOM = HEAD + 1, H - FOOT
TAGS = {"thread": "~ thread", "thinking": "· thinking", "listening": "· listening", "watching": "· watching screen",
        "control": "· controlling", "web": "· web search", "files": "· file search", "created": "· file created",
        "confirm": "· confirm", "escalate": "· escalate", "settings": "· settings"}
CLOUDS = (("claude", "Claude"), ("chatgpt", "ChatGPT"), ("gemini", "Gemini"))


def plain(text: str) -> str:
    """Markdown as plain monospace text: markers go, code and list structure stay."""
    text = re.sub(r"^```.*$\n?", "", text, flags=re.M)
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.M)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)([^*\n]+)\*", r"\1", text)
    text = re.sub(r"`([^`\n]+)`", r"\1", text)
    return re.sub(r"^(\s*)[*+-]\s+", r"\1– ", text, flags=re.M)


def cursor(p: Painter, x: int, y: int, blink: bool) -> None:
    if blink:
        p.fill(x, y - 8, 8, 15)


def label(p: Painter, y: int, text: str) -> int:
    return p.text(M, y, text, 10, True, track=1)


def message_lines(view: dict[str, Any]) -> list[dict[str, Any]]:
    """Lay the thread out as lines with y offsets, measured from the top of the content."""
    rows: list[dict[str, Any]] = []
    y = 20
    messages = view["messages"]
    for index, message in enumerate(messages):
        you = message["role"] == "user"
        meta = message["time"] if you else ""
        sources = view["data"].get("sources")
        if view["state"] == "web" and not you and index == len(messages) - 1 and sources:
            meta = f"⌕ web · {len(sources)} sources"
        rows.append({"y": y, "kind": "label", "text": "› YOU" if you else "● ARGUS", "meta": meta})
        y += 21
        for line in wrap(plain(message["text"]).strip(), 49):
            rows.append({"y": y, "kind": "text", "text": line})
            y += 18
        y += 13
    if view["state"] == "thinking":
        rows.append({"y": y, "kind": "label", "text": "● ARGUS", "meta": ""})
        rows.append({"y": y + 22, "kind": "cursor", "text": ""})
        seconds = time.time() - view["data"].get("started", time.time())
        rows.append({"y": y + 44, "kind": "hint", "text": f"thinking · {seconds:.1f}s · esc to cancel"})
        y += 64
    elif view["state"] == "web" and view["data"].get("sources"):
        rows.append({"y": y, "kind": "label", "text": "SOURCES", "meta": ""})
        y += 15
        rows.append({"y": y, "kind": "rule", "text": ""})
        for source in view["data"]["sources"]:
            rows.append({"y": y + 14, "kind": "source", "text": source["site"], "n": source["n"], "url": source["url"]})
            rows.append({"y": y + 31, "kind": "title", "text": cut(source["title"], 45)})
            y += 48
            rows.append({"y": y, "kind": "rule", "text": ""})
        y += 14
    elif view["state"] == "created":
        rows.append({"y": y - 2, "kind": "card", "text": ""})
        y += 126
    rows.append({"y": y, "kind": "end", "text": ""})
    return rows


def thread(p: Painter, view: dict[str, Any], blink: bool, scroll: int) -> int:
    """Draw the conversation, newest at the bottom. Returns the largest possible scroll distance."""
    rows = message_lines(view)
    overflow = max(0, rows[-1]["y"] - (BOTTOM - TOP))
    offset = TOP - overflow + min(scroll, overflow)
    for row in rows:
        y, kind = row["y"] + offset, row["kind"]
        if kind == "card":
            card(p, view["data"], y)
        if not TOP + 6 <= y <= BOTTOM - 7:
            continue
        if kind == "label":
            label(p, y, row["text"])
            if row["meta"]:
                p.text(RIGHT, y, row["meta"], 10, anchor="e", track=1)
        elif kind == "text":
            p.text(M, y, row["text"])
        elif kind == "cursor":
            cursor(p, M, y, blink)
        elif kind == "hint":
            p.text(M, y, row["text"], 10)
        elif kind == "rule":
            p.rule(M, y, INNER)
        elif kind == "source":
            p.text(M, y, f"[{row['n']}]", 11, True)
            p.text(M + 30, y, row["text"], 11)
            p.hit(M, y - 8, INNER, 40, ("url", row["url"]))
        elif kind == "title":
            p.text(M + 30, y, row["text"], 11)
    return overflow


def card(p: Painter, data: dict[str, Any], y: int) -> None:
    """The file-created card with its two buttons."""
    p.box(M, y, INNER, 116)
    p.box(M + 14, y + 12, 39, 47)
    p.text(M + 34, y + 45, data["kind"].upper()[:4], 8, True, anchor="center")
    p.text(M + 65, y + 23, cut(data["name"], 32), 12, True)
    p.text(M + 65, y + 45, cut(f"{data['size']} · {data['folder']} · just now", 38), 11)
    p.button(M + 14, y + 70, 64, 34, "Open", ("open", data["path"]), True)
    p.button(M + 84, y + 70, 134, 34, "Show in folder", ("reveal", data["path"]))


def listening(p: Painter, data: dict[str, Any], blink: bool) -> None:
    p.text(W // 2, 223, f"LISTENING · {clock(time.time() - data.get('started', time.time()))}", 10, True,
           anchor="center", track=2)
    levels = data.get("levels") or [0] * 22
    p.bars((W - 22 * 14) // 2, 276, levels[-22:], 14, 28)
    lines = wrap(data.get("partial", ""), 40)[-4:]
    for index, line in enumerate(lines):
        left = (W - p.width(line, 14)) // 2
        end = p.text(left, 307 + 22 * index, line, 14)
        if index == len(lines) - 1:
            cursor(p, end, 307 + 22 * index, blink)
    p.text(W // 2, 350 + 22 * (len(lines) - 1), "space to send · esc to cancel", 10, anchor="center")


def watching(p: Painter, data: dict[str, Any], blink: bool) -> None:
    label(p, 57, "◎ WATCHING SCREEN")
    p.text(RIGHT, 57, clock(time.time() - data.get("started", time.time())), 10, anchor="e", track=1)
    p.text(M, 89, cut(data["title"], 42), 14, True)
    y = 114
    for line in wrap(data.get("source", ""), 49)[:2]:
        p.text(M, y, line, 11)
        y += 16
    y += 13
    p.rule(M, y + 1, INNER)
    p.fill(M, y, round(INNER * min(1.0, max(0.0, data.get("progress", 0.0)))), 3)
    p.text(M, y + 16, data.get("progress_text", ""), 10)
    p.text(RIGHT, y + 16, data.get("mode", ""), 10, anchor="e")
    y += 45
    label(p, y, "NOTES SO FAR")
    y += 23
    lines: list[tuple[str, bool]] = []
    for note in data.get("notes", []):
        pieces = wrap("— " + note, 49)
        lines += [(piece, index == len(pieces) - 1) for index, piece in enumerate(pieces)]
    for index, (line, last) in enumerate(lines[-11:]):
        end = p.text(M, y, line)
        if index == len(lines[-11:]) - 1:
            cursor(p, end + 4, y, blink)
        y += 23 if last else 18
    p.button(M, 488, 141, 30, "× stop watching", ("stop",))


def control(p: Painter, data: dict[str, Any], blink: bool) -> None:
    p.fill(1, TOP, W - 2, 30)
    p.text(M, TOP + 14, "▶ CONTROLLING DEVICE", 10, True, BLACK, track=1)
    p.text(RIGHT, TOP + 14, clock(time.time() - data.get("started", time.time())), 10, True, BLACK, "e", 1)
    p.text(M, 90, cut(data["task"], 42), 14, True)
    p.text(M, 114, cut(data.get("detail", ""), 49), 11)
    y = 149
    steps = data.get("steps", [])[-12:]
    for index, step in enumerate(steps):
        done = step.get("done", True)
        end = p.text(M, y, f"{'✓' if done else '▸'} {cut(step['text'], 44)}")
        if index == len(steps) - 1 and not done:
            cursor(p, end + 4, y, blink)
        y += 20
    for line in ("mouse and keyboard are under argus control.", "press esc twice to take them back."):
        p.text(M, y + 12, line, 11)
        y += 16
    p.fill(M, 462, INNER, 57)
    p.text(M + 17, 490, "■ STOP", 16, True, BLACK, track=2)
    p.text(RIGHT - 18, 492, "esc esc", 11, False, BLACK, "e")
    p.hit(M, 462, INNER, 57, ("stop",))


def files(p: Painter, data: dict[str, Any]) -> None:
    rows, selected = data["rows"], data.get("selected", 0)
    p.text(M, 59, cut(f'⌕ "{data["query"]}" in {data["folder"]}', 47), 12, True)
    count = f"{len(rows)} match" + ("" if len(rows) == 1 else "es")
    if data.get("searched"):
        count += f" · {data['searched']:,} files"
    p.text(M, 82, f"{count} · {data['seconds']:.2f}s", 10)
    has_lines = any("line" in row for row in rows)
    height = 77 if has_lines else 55
    visible = (500 - 106) // height
    first = max(0, min(selected - visible + 1, len(rows) - visible))
    for slot, index in enumerate(range(first, min(len(rows), first + visible))):
        row, y, active = rows[index], 106 + slot * height, index == selected
        ink, ground = (BLACK, WHITE) if active else (WHITE, BLACK)
        if active:
            p.fill(8, y, W - 16, height - 1)
        elif index != selected - 1:
            p.rule(M, y + height - 1, INNER)
        p.text(M, y + 17, cut(row["name"], 48), 12, True, ink)
        p.text(M, y + 37, cut(row["folder"], 49), 11, False, ink)
        if "line" in row:
            x = p.text(M, y + 56, f"L{row['line']} ", 11, False, ink)
            room = (RIGHT - x) // 7
            text, start, end = row["text"], row["start"], min(row["end"], room)
            x = p.text(x, y + 56, text[:start], 11, False, ink)
            width = p.width(text[start:end], 11)
            p.fill(x, y + 47, width + 4, 17, WHITE)
            if active:
                p.box(x, y + 47, width + 4, 17, BLACK)
            x = p.text(x + 2, y + 56, text[start:end], 11, False, BLACK) + 2
            p.text(x, y + 56, text[end:room], 11, False, ink)
        p.hit(8, y, W - 16, height, ("row", index))
    p.text(M, 514, "↑↓ select · ⏎ open · ⇧⏎ show in folder", 10)


def confirm(p: Painter, data: dict[str, Any]) -> None:
    label(p, 64, "⚠ CONFIRM ACTION")
    x = 239
    for chip, width in (("DELETE", 51), ("SEND", 39), ("RUN", 36)):
        active = chip == data["chip"]
        if active:
            p.fill(x, 54, width, 20)
        else:
            p.box(x, 54, width, 20)
        p.text(x + width // 2, 63, chip, 10, True, BLACK if active else WHITE, "center")
        x += width - 1
    p.text(M, 100, cut(data["intro"], 49))
    # The whole command is always shown. A long command gets smaller type rather than being cut.
    size, columns, step = (12, 44, 18) if len(data["command"]) <= 350 else (10, 54, 13)
    lines = wrap("$ " + data["command"], columns)
    height = 28 + step * len(lines)
    p.box(M, 125, INNER, height)
    for index, line in enumerate(lines):
        p.text(M + 14, 139 + step // 2 + index * step, line, size, True)
    y = 125 + height + 22
    for name, value in (("affects", data["affects"]), ("undo", data["undo"]), ("asked by", data["asked_by"])):
        if y > 440:
            break
        p.text(M, y, name, 11, True)
        for line in wrap(value, 37)[:2]:
            p.text(M + 84, y, line, 11)
            y += 16
        y += 5
    p.button(M, 458, 170, 41, "Allow once", ("answer", True))
    p.button(M + 178, 458, 170, 41, "Deny", ("answer", False), True)
    p.text(M, 514, "⏎ deny · a allow once · argus never remembers this choice", 10)


def escalate(p: Painter, data: dict[str, Any], scroll: int) -> int:
    label(p, 61, "◇ BEYOND LOCAL MODEL")
    p.text(M, 91, "This is beyond the local model. Send to", 14, True)
    p.text(M, 112, "Claude / ChatGPT / Gemini?", 14, True)
    y = 147
    for line in wrap(data["reason"], 49)[:4]:
        p.text(M, y, line, 11)
        y += 16
    y += 10
    chosen = data.get("selected", "claude")
    p.box(M, y, INNER, 106)
    for index, (key, name) in enumerate(CLOUDS):
        top, active = y + index * 35, key == chosen
        if active:
            p.fill(M, top, INNER, 36)
        elif index:
            p.rule(M, top, INNER)
        ink = BLACK if active else WHITE
        p.text(M + 14, top + 18, f"({'●' if active else ' '}) {name}", 12, True, ink)
        p.text(RIGHT - 14, top + 18, "key set" if data["keys"].get(key) else "no key", 11, False, ink, "e")
        p.hit(M, top, INNER, 35, ("cloud", key))
    y += 130
    for line in wrap(data["sends"], 49)[:3]:
        p.text(M, y, line, 11)
        y += 16
    preview, overflow = data.get("payload", ""), 0
    if preview:
        rows = wrap(preview, 54)
        room = (456 - y - 14) // 13
        first = min(scroll // 13, max(0, len(rows) - room))
        overflow = 13 * max(0, len(rows) - room)
        p.box(M, y, INNER, 14 + 13 * min(room, len(rows)))
        for index, line in enumerate(rows[first:first + room]):
            p.text(M + 10, y + 13 + 13 * index, line, 10)
        if overflow:
            p.text(M, 466, f"lines {first + 1}-{min(len(rows), first + room)} of {len(rows)} · ↑↓ to read all", 10)
    name = dict(CLOUDS)[chosen]
    p.button(M, 481, 170, 39, f"Send to {name}", ("answer", chosen), True)
    p.button(M + 178, 481, 170, 39, "Keep local", ("answer", None))
    return overflow


def toggle(p: Painter, y: int, name: str, key: str, data: dict[str, Any], note: str = "") -> None:
    on = bool(data.get(key))
    p.text(M, y, name)
    if note:
        p.text(308, y, note, 11, anchor="e")
    if on:
        p.fill(317, y - 11, 47, 22)
    else:
        p.box(317, y - 11, 47, 22)
    p.text(340, y, "ON" if on else "OFF", 10, True, BLACK if on else WHITE, "center")
    p.hit(317, y - 13, 47, 26, ("set", key, not on))


def settings(p: Painter, data: dict[str, Any]) -> None:
    label(p, 61, "MODEL")
    p.text(M, 85, "local model")
    name = cut(data["model"], 20) + " ▾"
    width = p.width(name, 11) + 22
    p.box(RIGHT - width, 73, width, 25)
    p.text(RIGHT - 11, 85, name, 11, anchor="e")
    p.hit(RIGHT - width, 73, width, 25, ("set", "model", "next"))
    toggle(p, 115, "cloud fallback", "cloud", data, "ask each time")
    p.rule(M, 142, INNER)
    label(p, 163, "VOICE")
    toggle(p, 188, "voice input", "voice_input", data)
    toggle(p, 216, "spoken replies", "spoken_replies", data)
    p.rule(M, 243, INNER)
    label(p, 264, "PANEL")
    p.text(M, 288, "position")
    for index, (corner, glyph) in enumerate((("tl", "↖"), ("tr", "↗"), ("bl", "↙"), ("br", "↘"))):
        x, active = 260 + index * 26, data["corner"] == corner
        if active:
            p.fill(x, 277, 26, 23)
        else:
            p.box(x, 277, 27 if index < 3 else 26, 23)
        p.text(x + 13, 288, glyph, 11, True, BLACK if active else WHITE, "center")
        p.hit(x, 277, 26, 23, ("set", "corner", corner))
    toggle(p, 317, "start on login", "start_on_login", data)
    p.rule(M, 345, INNER)
    label(p, 364, "PERMISSIONS")
    toggle(p, 390, "screen", "perm_screen", data)
    toggle(p, 418, "input control", "perm_input", data, "confirm risky")
    toggle(p, 446, "file access", "perm_files", data, "~/ only")
    toggle(p, 474, "web", "perm_web", data)


def draw(p: Painter, view: dict[str, Any], blink: bool, scroll: int, ram: str) -> int:
    """Draw the whole panel. Returns how far the thread can be scrolled."""
    p.clear()
    state, data, overflow = view["state"], view["data"], 0
    p.fill(0, 0, W, H, BLACK)
    if state == "listening":
        listening(p, data, blink)
    elif state == "watching":
        watching(p, data, blink)
    elif state == "control":
        control(p, data, blink)
    elif state == "files":
        files(p, data)
    elif state == "confirm":
        confirm(p, data)
    elif state == "escalate":
        overflow = escalate(p, data, scroll)
    elif state == "settings":
        settings(p, data)
    else:
        overflow = thread(p, view, blink, scroll)
    # The header and the status line are drawn last, so scrolled content never covers them.
    p.fill(0, 0, W, HEAD, BLACK)
    p.rule(0, HEAD, W)
    p.text(M, 18, "●", 12, True)
    p.text(34, 18, "ARGUS", 12, True, track=2)
    p.text(89, 18, TAGS[state], 11)
    for x, glyph, action in ((299, "≡", "settings"), (329, "–", "minimise"), (359, "×", "close")):
        p.text(x, 18, glyph, 12, True, anchor="center")
        p.hit(x - 15, 2, 30, 32, (action,))
    p.fill(0, BOTTOM, W, FOOT, BLACK)
    p.rule(0, BOTTOM, W)
    p.text(M, BOTTOM + 12, cut(f"{view['model']} · {view['quant']}", 24), 10)
    p.text(W // 2 + 12, BOTTOM + 12, "● online" if view["online"] else "○ offline", 10, anchor="center")
    p.text(RIGHT, BOTTOM + 12, f"RAM {ram}", 10, anchor="e")
    p.box(0, 0, W, H)
    return overflow
