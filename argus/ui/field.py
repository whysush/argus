"""Draws the 340x28 taskbar field. The text entry itself is a Tk widget placed over the middle."""
from __future__ import annotations

from typing import Any

from argus.ui.paint import BLACK, WHITE, Painter, cut

W, H, CELL = 340, 28, 28
PLACEHOLDERS = {"thinking": "type to add…", "watching": "ask about this video…", "web": "ask a follow-up…",
                "confirm": "waiting for your decision…", "escalate": "waiting for your choice…",
                "settings": "ask argus…", "files": "search again…"}


def placeholder(view: dict[str, Any]) -> str:
    return PLACEHOLDERS.get(view["state"], "reply…" if view["messages"] else "ask argus…")


def accepts_text(view: dict[str, Any]) -> bool:
    return view["state"] not in ("control", "listening", "confirm", "escalate")


def draw(p: Painter, view: dict[str, Any]) -> None:
    p.clear()
    state = view["state"]
    if state == "control":
        p.fill(0, 0, W, H)
        x = p.text(12, 14, "▶ CONTROLLING", 10, True, BLACK, track=1)
        p.text(x + 6, 14, cut(view["data"]["task"], (270 - x - 6) // 7), 11, False, BLACK)
        p.fill(273, 0, 2, H, BLACK)
        p.text(285, 14, "■ STOP", 10, True, BLACK)
        p.hit(273, 0, W - 273, H, ("stop",))
        return
    p.fill(0, 0, W, H, BLACK)
    p.box(0, 0, W, H)
    p.fill(0, 0, CELL, H)
    p.text(CELL // 2, 14, "●", 10, True, BLACK, "center")
    p.hit(0, 0, CELL, H, ("close",))
    hot = state == "listening"
    if hot:
        p.fill(W - CELL, 0, CELL, H)
        p.bars(CELL + 10, 21, (view["data"].get("levels") or [0] * 10)[-10:], 8, 16)
        data = view["data"]
        words = "writing…" if data.get("finishing") else data.get("partial") or "listening"
        p.text(CELL + 98, 14, words if len(words) <= 19 else "…" + words[-18:], 11)
    else:
        p.fill(W - CELL, 0, 1, H)
        if not accepts_text(view):
            p.text(40, 14, placeholder(view), 11)
    p.text(W - CELL // 2, 14, "◉", 12, False, BLACK if hot else WHITE, "center")
    p.hit(W - CELL, 0, CELL, H, ("mic",))
    if state not in ("confirm", "escalate"):
        p.text(W - CELL - 10, 14, "⏎" if state == "files" else "space" if hot else "esc", 10, anchor="e")
