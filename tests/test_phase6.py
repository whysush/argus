"""Phase 6: the kill switch, tested before any control loop, and the rules for risky actions."""
from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest
from Xlib import X, XK, display as xdisplay

from argus.client import DaemonClient
from argus.hands import EscapeWatcher, Hands
from argus.llm import StopToken, Stopped


def held_now(server) -> tuple[bool, int]:
    """Whether any key is down, and the mouse-button mask, as the X server sees it."""
    keys = any(server.query_keymap())
    return keys, server.screen().root.query_pointer().mask & (X.Button1Mask | X.Button2Mask | X.Button3Mask)


def press(server, name="Escape"):
    from Xlib.ext import xtest
    code = server.keysym_to_keycode(XK.string_to_keysym(name))
    xtest.fake_input(server, X.KeyPress, code)
    xtest.fake_input(server, X.KeyRelease, code)
    server.sync()


@pytest.fixture
def server(display):
    connection = xdisplay.Display(display.name)
    yield connection
    connection.close()


def test_release_all_frees_keys_and_buttons(server):
    token = StopToken()
    hands = Hands(token)
    hands._send("key", server.keysym_to_keycode(XK.XK_Shift_L), True)
    hands._send("button", 1, True)
    assert held_now(server) == (True, X.Button1Mask)
    token.set()
    assert held_now(server) == (False, 0)
    with pytest.raises(Stopped):
        hands.click(10, 10)
    assert held_now(server) == (False, 0)


def test_double_escape_stops_a_drag_within_200_ms(server):
    token, fired = StopToken(), []
    watcher = EscapeWatcher(lambda: (fired.append(time.monotonic()), token.set()))
    hands = Hands(token)
    time.sleep(0.2)
    import threading
    ended = []

    def work():
        try:
            while True:
                hands.drag(100, 100, 900, 700)
        except Stopped:
            ended.append(time.monotonic())
    worker = threading.Thread(target=work)
    worker.start()
    time.sleep(0.33)
    press(server)
    time.sleep(0.15)
    second = time.monotonic()
    press(server)
    worker.join(2)
    watcher.close()
    print(f"stopped {1000 * (ended[0] - second):.0f} ms after the second Escape")
    assert ended and ended[0] - second < 0.2 and held_now(server) == (False, 0)


@pytest.mark.parametrize("gap,between", [(0.75, None), (0.1, "a")])
def test_slow_or_interrupted_escapes_do_not_stop(server, gap, between):
    fired = []
    watcher = EscapeWatcher(lambda: fired.append(1))
    time.sleep(0.2)
    press(server)
    time.sleep(gap)
    if between:
        press(server, between)
    press(server)
    time.sleep(0.2)
    watcher.close()
    assert not fired


def test_argus_cannot_trigger_its_own_kill_switch(server):
    fired = []
    watcher = EscapeWatcher(lambda: fired.append(1))
    hands = Hands(StopToken())
    time.sleep(0.2)
    hands.keys("Escape")
    hands.keys("Escape")
    time.sleep(0.2)
    watcher.close()
    assert not fired


# ---- rules of the game ----------------------------------------------------------------------------------------------
from argus.solitaire import Board, Card, Move, choose_move, fits_column, shows  # noqa: E402

H, D, C, S = "hearts", "diamonds", "clubs", "spades"


def board(*columns, foundations=(None,) * 4, waste=None):
    return Board([list(c) for c in columns] + [[] for _ in range(7 - len(columns))], list(foundations), waste, True)


def test_only_legal_targets_fit():
    assert fits_column(Card(9, H), [Card(10, S)]) and fits_column(Card(13, S), [])
    assert not fits_column(Card(9, H), [Card(10, D)]) and not fits_column(Card(12, H), []) and not fits_column(Card(9, H), [None])


def test_move_order():
    blocked = [Card(13, S)]
    full = [[Card(13, s)] for s in (H, D, C)]
    assert choose_move(board([None, Card(1, H)], [Card(2, S)])).kind == "foundation"
    assert choose_move(board([None, Card(9, H)], [Card(10, S)], blocked, *full)) == Move("tableau", 0, 1, 1)
    assert choose_move(board([Card(12, H)], blocked, *full, waste=Card(11, C))) == Move("tableau", -1, 0, 0)
    assert choose_move(board([Card(5, H)], [Card(5, D)])) is None


def test_a_move_counts_only_when_the_board_shows_it():
    before = board([None, Card(9, H)], [Card(10, S)])
    move = Move("tableau", 0, 1, 1)
    assert shows(before, move, board([Card(4, C)], [Card(10, S), Card(9, H)]))
    assert not shows(before, move, before)
    assert not shows(before, move, board([Card(4, C)], [Card(10, S)]))


# ---- risky actions and the control tool ------------------------------------------------------------------------------
import json  # noqa: E402

from argus.tools.control import is_risky  # noqa: E402
from helpers import ask, start  # noqa: E402


def step(action="click", target="OK button", text="", risky=False):
    return {"seen": "", "action": action, "target": target, "x": 500, "y": 500, "text": text, "risky": risky}


@pytest.mark.parametrize("action,title,program,expected", [
    (step(target="Delete file"), "Files", "nautilus", True), (step(target="Send"), "Inbox", "firefox", True),
    (step(target="Buy now"), "Shop", "firefox", True), (step(risky=True), "Files", "nautilus", True),
    (step("type", "", "rm -rf x"), "~", "gnome-terminal-server", True), (step("key", "", "Enter"), "~", "xterm", True),
    (step("key", "", "ctrl+Enter"), "Inbox - Gmail", "firefox", True), (step("key", "", "Delete"), "Files", "nautilus", True),
    (step("type", "", "hello"), "notes.txt", "gedit", False), (step(), "Files", "nautilus", False)])
def test_risky_actions_are_recognised(action, title, program, expected):
    assert is_risky(action, title, program) is expected


def control_call(task="press the button"):
    return json.dumps({"tool": "control_device", "args": {"task": task}})


@pytest.mark.parametrize("allow", [False, True])
def test_risky_click_waits_for_permission(display, server, allow):
    replies = [control_call(), json.dumps(step(target="Delete all")), json.dumps(step("done")),
               json.dumps({"evidence": "it is gone", "complete": True, "missing": ""}),
               json.dumps({"tool": "answer", "args": {}}), "ok."]
    start(replies if allow else [replies[0], replies[1], replies[4], replies[5]])
    from Xlib.ext import xtest
    xtest.fake_input(server, X.MotionNotify, x=5, y=5)
    server.sync()
    seen = []

    def on_view(client, view):
        seen.append(view["state"])
        if view["state"] == "confirm":
            time.sleep(0.3)
            assert server.screen().root.query_pointer().root_x == 5  # Nothing has moved yet.
            assert view["data"]["chip"] == "DELETE"
            client.send(cmd="answer", id=view["data"]["id"], value=allow)
    ask("press it", on_view)
    assert "confirm" in seen and seen[seen.index("confirm") + 1] == "control"
    assert (server.screen().root.query_pointer().root_x != 5) is allow


@pytest.mark.parametrize("how", ["escape", "argus stop"])
def test_kill_switch_ends_the_control_tool(display, server, how):
    start([control_call()] + [json.dumps(step(target=f"button {n}")) for n in range(50)])
    marks = {}

    def on_view(client, view):
        if view["state"] == "control" and len(view["data"]["steps"]) == 2 and not marks:
            if how == "escape":
                press(server)
                time.sleep(0.15)
            marks["at"] = time.monotonic()
            press(server) if how == "escape" else client.send(cmd="stop")
    result = ask("press it", on_view)
    assert time.monotonic() - marks["at"] < 0.2 and not result["ok"] and held_now(server) == (False, 0)


def test_input_permission_off_blocks_control(display, server):
    daemon = start([control_call(), json.dumps({"tool": "answer", "args": {}}), "it is off."], permissions={"input": False})
    ask("press it")
    assert "permission 'input' is off" in str(daemon.session.client.calls[-1][0])
