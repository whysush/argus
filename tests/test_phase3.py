"""Phase 3: application matching, file search, opening files, and the limits on what can be touched."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest

from argus.tools import apps, files
from helpers import ask, start


def test_app_matching():
    pool = [apps.App(f"{n}.desktop", n, n.lower(), w) for n, w in (
        ("Firefox Web Browser", "firefox"), ("Files", "org.gnome.nautilus folder manager"), ("Visual Studio Code", "code"),
        ("AisleRiot Solitaire", "sol cards"), ("Calculator", "org.gnome.calculator math"))]
    for asked, expected in (("firefox", "Firefox Web Browser"), ("vs code", "Visual Studio Code"), ("browser", "Firefox Web Browser"),
                            ("solitaire", "AisleRiot Solitaire"), ("calculater", "Calculator"), ("the files app", "Files")):
        assert apps.find_app(asked, pool).name == expected, asked
    assert apps.find_app("photoshop", pool) is None


def test_real_apps_are_found():
    for name in ("firefox", "terminal", "files", "solitaire"):
        assert apps.find_app(name), name


def test_exec_codes_are_removed():
    assert apps.launch_command(apps.App("x", "x", 'env A=1 "/opt/my app/run" --new %U @@u %f @@', "")) == \
        ["env", "A=1", "/opt/my app/run", "--new"]


def test_dawg(box):
    word = f"dawg{uuid.uuid4().hex[:6]}"
    (box / "note.txt").write_text(f"first line\nwhat's up Ünï {word.upper()} friend\n")
    daemon = start([json.dumps({"tool": "search_content", "args": {"text": word, "folder": str(box)}}),
                    '{"tool": "answer", "args": {}}', "found it."])
    ask("find the file")
    assert daemon.session.state == "files"
    row = daemon.session.data["rows"][0]
    assert row["name"] == "note.txt" and row["line"] == 2
    assert row["text"][row["start"]:row["end"]] == word.upper()


def test_name_search_prefers_exact_names(box):
    (box / "deep/er").mkdir(parents=True)
    for name in ("deep/er/report.pdf", "old-report-final.pdf"):
        (box / name).write_text("x")
    assert Path(files.by_name("report", box)[0]).name == "report.pdf"


def test_search_words_are_not_options(box):
    (box / "a.txt").write_text("use --files here")
    assert files.by_content("--files", box)[0][0]["line"] == 1


@pytest.mark.parametrize("path", ["/etc/passwd", "~/../../etc/passwd", "/root"])
def test_paths_outside_home_are_refused(path):
    with pytest.raises(ValueError):
        files.resolve(path)


def test_delete_asks_first(box):
    target = box / "keep.txt"
    target.write_text("x")
    start([json.dumps({"tool": "delete_file", "args": {"path": str(target)}}), '{"tool": "answer", "args": {}}', "ok"])
    seen = []

    def deny(client, view):
        if view["state"] == "confirm":
            seen.append(view["data"])
            client.send(cmd="answer", id=view["data"]["id"], value=False)
    ask("delete it", deny)
    assert target.exists() and seen[0]["chip"] == "DELETE" and "keep.txt" in seen[0]["command"]


def test_cloud_chats_open_in_the_browser(monkeypatch):
    started = []
    monkeypatch.setattr(apps.subprocess, "Popen", lambda command, **options: started.append(command))
    for name in ("claude", "Claude AI", "chatgpt", "chat gpt", "chatghpt", "chatgpt.com", "Gemini"):
        assert "in the web browser" in apps.open_app(None, {"name": name}).text, name
    assert [c[1] for c in started] == ["https://claude.ai"] * 2 + ["https://chatgpt.com"] * 4 + ["https://gemini.google.com"]
    assert all(c[0] == "xdg-open" for c in started)
    for name in ("claude code", "firefox", "cloud", "geany"):
        assert apps.find_site(name) is None, name


def test_only_plain_requests_to_open_a_chat_skip_the_model():
    from argus.agent import site_call
    for request in ("open claude", "Open ChatGPT.", "open chatghpt", "please open up gemini", "launch claude in my browser",
                    "can you open gemini for me?", "go to chatgpt"):
        assert site_call(request), request
    for request in ("ask claude to review this", "open claude and ask it for a recipe", "open firefox", "send this to chatgpt",
                    "what is gemini?", "open the file claude.txt"):
        assert site_call(request) is None, request
