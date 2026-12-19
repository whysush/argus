"""Phase 1: config, registry, agent loop, streaming, stop, confirmation, and idle cost."""
from __future__ import annotations

import http.server
import json
import subprocess
import sys
import threading
import time

import pytest

from argus import config
from argus.client import DaemonClient
from argus.llm import Client, ModelError, StopToken, Stopped
from argus.registry import Registry, Result, Tool
from helpers import ask, start


def test_config_keeps_comments_and_types():
    config.load()
    config.save_value("ui", "reduce_motion", True)
    config.save_value("model", "name", "x:1b")
    text = config.CONFIG_PATH.read_text()
    assert "# true holds the cursor" in text and config.load()["ui"]["reduce_motion"] is True
    assert config.load()["model"]["name"] == "x:1b"
    config.CONFIG_PATH.unlink()


def test_destructive_tool_needs_a_preview():
    with pytest.raises(ValueError):
        Registry().add(Tool("x", "", {}, "shell", lambda s, a: Result(""), destructive=True))


def test_streamed_answer_reaches_the_client():
    start(['{"tool": "answer", "args": {}}', "hello there"])
    assert ask("hi") == {"ev": "done", "text": "hello there", "ok": True}


def test_command_runs_only_after_allow(box):
    target = box / "made"
    call = json.dumps({"tool": "run_command", "args": {"command": f"touch {target}"}})
    for value, exists in ((False, False), (True, True)):
        start([call, '{"tool": "answer", "args": {}}', "ok"])

        def decide(client, view, value=value):
            if view["state"] == "confirm":
                assert not target.exists() and view["data"]["command"] == f"touch {target}"
                client.send(cmd="answer", id="confirm-0", value=True)  # A stale id must not count.
                time.sleep(0.05)
                assert not target.exists()
                client.send(cmd="answer", id=view["data"]["id"], value=value)
        ask("make it", decide)
        assert target.exists() is exists


def test_stop_ends_an_open_question():
    start([json.dumps({"tool": "run_command", "args": {"command": "true"}})])
    event = ask("go", lambda c, v: c.send(cmd="stop") if v["state"] == "confirm" else None)
    assert event["ok"] is False and event["text"] == "stopped."


def test_stop_aborts_a_silent_model_within_200_ms():
    class Slow(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            time.sleep(3)

        def log_message(self, *a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = Client({**config.load()["model"], "endpoint": f"http://127.0.0.1:{server.server_port}"})
    token, when = StopToken(), []
    threading.Timer(0.3, lambda: (when.append(time.monotonic()), token.set())).start()
    with pytest.raises(Stopped):
        client.complete([{"role": "user", "content": "x"}], stop=token)
    assert time.monotonic() - when[0] < 0.2


def test_unreachable_model_is_reported_cleanly():
    start(None, model={"endpoint": "http://127.0.0.1:9"})
    event = ask("hi")
    assert not event["ok"] and "127.0.0.1:9" in event["text"]
    with pytest.raises(ModelError):
        Client({**config.load()["model"], "endpoint": "http://127.0.0.1:9"}).get("/api/tags")


def test_permission_off_blocks_the_tool():
    start(['{"tool": "find_files", "args": {"name": "x"}}', '{"tool": "answer", "args": {}}', "no"],
          permissions={"files": False})
    daemon_calls = ask("find x")
    assert daemon_calls["text"] == "no"


def test_daemon_start_imports_nothing_heavy():
    code = ("import argus.daemon, argus.tools, sys; argus.tools.build_registry();"
            "print([m for m in ('playwright','mss','PIL','docx','numpy','keyring','Xlib','tkinter') if m in sys.modules])")
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip() == "[]"
