"""Control of any program: reading controls, acting on them, proof before success, and learning. Real programs, hidden desktops."""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pytest

from argus import learn, operate
from argus.access import Access, Control
from argus.llm import StopToken
from argus.operate import State
from argus.sandbox import Sandbox
from argus.testing import ScriptedClient
from argus.tools.apps import App


def control(role="push button", name="OK", text="", states=("enabled", "showing", "sensitive"), path="/1", **more) -> Control:
    return Control(":1.1", path, role, name, set(states), (10, 10, 50, 20), {"Action"}, text, **more)


def choice(*actions) -> str:
    return json.dumps({"thought": "", "actions": [{"do": a[0], "id": a[1], "text": a[2] if len(a) > 2 else "", "risky": False} for a in actions]})


def verdict(complete: bool, evidence: str = "it is there now") -> str:
    return json.dumps({"evidence": evidence, "complete": complete, "missing": "" if complete else "the rest"})


class FakeSession:
    def __init__(self, replies, allow=True):
        from argus import config
        self.cfg, self.client, self.stop_token, self.asked, self.allow = config.load(), ScriptedClient(replies), StopToken(), [], allow

    def show(self, *a, **k): pass

    def update(self, **k): pass

    def panel_hidden(self):
        import contextlib
        return contextlib.nullcontext()

    def confirm(self, preview):
        self.asked.append(preview["command"])
        return self.allow


@pytest.fixture
def editor(monkeypatch):
    """gedit with a small document on a hidden desktop."""
    from argus.hands import Hands
    with Sandbox() as box:
        (box.home / "note.txt").write_text("hello\n")
        for key in ("DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR"):
            monkeypatch.setenv(key, box.env[key])
        access = Access(box.bus)
        access.enable()
        box.process = box.run(["gedit", "note.txt"])
        desk = operate.Desk(access)
        for _ in range(60):
            time.sleep(0.25)
            if desk.state().readable:
                break
        time.sleep(0.5)
        hands = Hands(StopToken())
        yield box, access, desk, hands
        hands.close()
        access.close()


def number(desk, task, role, name=None) -> int:
    _, numbered = operate.listing(desk.state(), task)
    return next(n for n, c in enumerate(numbered, 1) if c.role == role and (name is None or c.name == name))


def test_a_document_is_edited_and_saved_by_its_controls(editor):
    box, access, desk, hands = editor
    task = "add the line buy milk and save"
    text, save = number(desk, task, "text"), number(desk, task, "push button", "Save")
    session = FakeSession([choice(("add", text, "buy milk"), ("press", save)), choice(("done", 0)), verdict(True)])
    result = operate.operate(session, hands, task, access)
    assert result.ok and not session.asked
    assert (box.home / "note.txt").read_text().splitlines() == ["hello", "buy milk"]
    assert "the document is saved now" in str(session.client.calls[-1][0])  # The check sees the effects, not only the claim.
    assert box.process.poll() is None  # The calls did not crash the program (a bug in at-spi2-atk makes that possible).


def test_replacing_a_document_asks_first(editor):
    box, access, desk, hands = editor
    session = FakeSession([choice(("write", number(desk, "x", "text"), "gone"))], allow=False)
    result = operate.operate(session, hands, "rewrite it", access)
    assert result.denied and session.asked and desk.state().title == "note.txt (~/) - gedit"


def test_done_without_proof_is_not_accepted(editor):
    _, access, _, hands = editor
    session = FakeSession([choice(("done", 0)), verdict(False)] * 3)
    result = operate.operate(session, hands, "take a photo", access)
    assert not result.ok and "could not confirm" in result.text


def test_windows_of_another_desktop_are_never_read(editor, display, monkeypatch):
    """The programs on the accessibility bus are ignored when the focused window on this display is not theirs."""
    _, access, desk, _ = editor
    assert desk.state().controls
    monkeypatch.setenv("DISPLAY", display.name)
    assert not desk.state().controls


def test_the_hidden_desktop_is_shut_in():
    mark = Path.home() / f".argus-probe-{os.getpid()}"
    with Sandbox() as box:
        if not box.closed:
            pytest.skip("no bubblewrap here")
        box.run(["sh", "-c", f"touch {mark}; ls /run > {box.home}/run; cat /proc/net/route | wc -l > {box.home}/net; echo ok > {box.home}/own"]).wait(10)
        assert not mark.exists()
        assert (box.home / "run").read_text() == "" and (box.home / "net").read_text().strip() == "1"
        assert (box.home / "own").read_text() == "ok\n"
    assert not box.home.exists()


def test_the_call_that_crashes_gtk_is_never_used():
    import argus
    for path in Path(argus.__file__).parent.rglob("*.py"):
        assert '"GetActions"' not in path.read_text()


def test_text_without_a_field_is_refused():
    state = State("form", "firefox", controls=[control("entry", "Name", path="/2"), control()])
    assert "entry 'Name'" in operate.blind(state, state.controls)
    assert not operate.blind(State("", "", controls=[control("terminal", "Terminal")]), [])


def test_passwords_are_neither_read_nor_written():
    access = Access.__new__(Access)
    access.refresh = lambda control: None
    secret = control("password text", "Password", secret=True)
    worker = operate.Operator(FakeSession([]), None, operate.Desk(access))
    assert "password" in worker.run({"do": "write", "id": 1, "text": "x"}, secret, State("", ""))
    assert operate.PASSWORD_WINDOWS.search("gcr-prompter") and operate.PASSWORD_WINDOWS.search("Authentication Required")


def test_changes_are_described_in_plain_words():
    before = State("*a.txt - gedit", "gedit", controls=[control("label", "Width", path="/3"), control("text", "Width", "1", path="/2")])
    after = State("a.txt - gedit", "gedit", controls=[control("label", "Width", path="/3"), control("text", "Width", "2", path="/2")])
    assert operate.difference(before, after) == "the document is saved now; text 'Width' is now '2', before '1'"
    assert operate.difference(before, before) == ""
    one, two = [State("t", "t", controls=[control("page tab", "Terminal", path=f"/{i}") for i in range(n)]) for n in (1, 2)]
    assert operate.difference(one, two) == "there are now 2 of page tab 'Terminal', before 1"


@pytest.mark.parametrize("task,expected", [
    ("use the calculator to add 2 and 3", "Calculator"), ("open a file in Text Editor", "Text Editor"),
    ("write a letter in LibreOffice Writer", "LibreOffice Writer"), ("close all files", None), ("change my settings", None),
    ("turn on night light in settings", "Settings")])
def test_the_program_is_found_in_the_task(task, expected):
    pool = [App(n.lower() + ".desktop", n, n.lower(), "") for n in ("Calculator", "Files", "Settings", "Text Editor", "LibreOffice Writer")]
    found = operate.named_app(task, pool)
    assert (found.name if found else None) == expected


@pytest.mark.parametrize("command,entry,reason", [
    ("pkexec gparted", {}, "root"), ("htop", {"terminal": "true"}, "terminal"), ("/snap/bin/firefox %u", {}, "missing"),
    ("nosuchprogram-x", {}, "missing"), ("ls", {}, "")])
def test_some_programs_are_not_opened_for_learning(command, entry, reason):
    why = learn.why_not(App("x.desktop", "X", command, ""), entry)
    assert (reason in why or "snap" in why) if reason else why == ""


def test_learning_and_hints(monkeypatch, tmp_path):
    monkeypatch.setattr(learn, "FOLDER", tmp_path / "apps")
    notes = {"about": "a calculator", "tasks": [{"task": "undo a step", "how": "press 'Undo'"}, {"task": "fly", "how": "press 'Wings'"}]}
    app = next(a for a in learn.programs.load_apps() if a.desktop_id == "org.gnome.Calculator.desktop")
    profile = learn.learn_app(app, ScriptedClient([json.dumps(notes)]))
    assert profile["mode"] == "controls" and len(profile["controls"]) > 15
    assert [t["task"] for t in profile["tasks"]] == ["undo a step"]  # A control that does not exist is thrown away.
    assert "press 'Undo'" in learn.hints("undo the last step", 'gnome-calculator "gnome-calculator"', "Calculator")
    assert "Calculator" in learn.hints("undo a step please", "firefox", "Firefox")  # Suggested from another program.
    learn.remember("compute 2+3", State("", "gnome-calculator"), ["click 2", "click ="])
    assert "click 2, then click =" in learn.hints("compute 4+5 2+3", "gnome-calculator", "")
    assert learn.path_of(app.desktop_id).stat().st_mode & 0o077 == 0


def test_the_playable_card_of_a_three_card_fan_is_found():
    """The game deals 5, 4 and 7 of which only the 7, at the right end, can be moved."""
    from PIL import Image
    from argus.solitaire import Card, Reader

    class Names(Reader):
        def __init__(self): self.places = []

        def name(self, image, x, y, w, h, visible, likely):
            self.places.append((x, y))
            return Card(1 + len(self.places) % 13, "hearts" if len(self.places) < 13 else "spades")
    reader = Names()
    board = reader.read(Image.open(Path(__file__).parent / "data/klondike-three.png").convert("RGB"))
    assert abs(board.slot(1)[0] - 273) <= 3 and abs(board.lefts[1] - 219) <= 3
    assert any(abs(x - 273) <= 3 and y < 200 for x, y in reader.places)


def test_learning_runs_in_a_process_of_its_own(monkeypatch):
    from argus import daemon as module
    from argus import config
    started = []

    class Process:
        code = None

        def __init__(self, command, **options): started.append(command)
        def poll(self): return self.code
        def wait(self, timeout=None): return self.code
        def terminate(self): self.code = 0
    daemon = module.Daemon(config.load())
    monkeypatch.setattr(module.subprocess, "Popen", Process)
    monkeypatch.setattr(daemon, "_watch_learning", lambda process: None)
    daemon.learn(True)
    daemon.learn(True)  # A second press does not start it twice.
    assert len(started) == 1 and started[0][-2:] == ["-m", "argus.learn"] and daemon.learning()
    daemon.learn(False)
    assert not daemon.learning()


@pytest.mark.parametrize("evidence,good", [
    ("The text 'hello world' is present (implied by the action)", False), ("the label says 'Saved'", True), ("none", False),
    ("text is now 'hello' and 'hello world' was typed", False), ("the window is 'Untitled-1'", True), ("it shows '1 text a contains hello'", True)])
def test_proof_must_be_visible(evidence, good):
    history = ["1. type 'hello world' -> no visible effect", "2. press 'Save' -> appeared: label 'Saved'"]
    assert operate.proven(evidence, "write hello world in a file", history, "Window: Untitled-1\n1 text 'a' contains 'hello'") is good


def test_a_button_is_never_written_to():
    access = Access.__new__(Access)
    access.refresh = lambda control: None
    worker = operate.Operator(FakeSession([]), None, operate.Desk(access))
    assert "not a field" in worker.run({"do": "write", "id": 1, "text": "480"}, control(name="Undo"), State("", ""))
