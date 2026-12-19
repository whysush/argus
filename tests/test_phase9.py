"""Phase 9: the offer to use a cloud model. A local mock server stands in for all providers, and a keyring in memory
stands in for the real one."""
from __future__ import annotations

import json
import logging
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import keyring
import keyring.backend
import pytest

from argus import cloud
from argus.client import DaemonClient
from helpers import ask, start

SECRET = "sk-test-0123456789"
CALL = json.dumps({"tool": "escalate", "args": {"reason": "refactoring 41k lines is too much for this model."}})
ANSWER = json.dumps({"tool": "answer", "args": {}})


class MemoryKeyring(keyring.backend.KeyringBackend):
    priority = 1

    def __init__(self):
        self.entries, self.read = {}, []

    def get_password(self, service, username):
        self.read.append((service, username))
        return self.entries.get((service, username))

    def set_password(self, service, username, password):
        self.entries[(service, username)] = password

    def delete_password(self, service, username):
        self.entries.pop((service, username))


@pytest.fixture
def keys():
    old, fake = keyring.get_keyring(), MemoryKeyring()
    for name in cloud.PROVIDERS:
        fake.set_password("argus", name, SECRET)
    keyring.set_keyring(fake)
    yield fake
    keyring.set_keyring(old)


@pytest.fixture
def mock():
    """Records every request. Answers in the format of the provider that the path belongs to."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            server.requests.append((self.path, dict(self.headers), json.loads(body)))
            time.sleep(server.delay)
            text = "cloud says hello"
            reply = {"content": [{"type": "text", "text": text}]} if self.path == "/claude" else \
                {"choices": [{"message": {"content": text}}]}
            self.send_response(server.status)
            self.end_headers()
            self.wfile.write(json.dumps(reply).encode())

        def log_message(self, *values):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.requests, server.delay, server.status = [], 0, 200
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    server.config = {f"{name}_url": f"{base}/{name}" for name in cloud.PROVIDERS}
    yield server
    server.shutdown()


@pytest.mark.parametrize("provider", list(cloud.PROVIDERS))
def test_only_send_sends_and_it_sends_exactly_what_was_shown(mock, keys, caplog, provider):
    caplog.set_level(logging.DEBUG)
    daemon, shown = start([CALL], cloud=mock.config), {}

    def on_view(client, view):
        assert SECRET not in json.dumps(view)
        if view["state"] == "escalate":
            shown.update(view["data"])
            time.sleep(0.3)
            assert not mock.requests  # Nothing has left yet.
            client.send(cmd="answer", id=view["data"]["id"], value=provider)
    result = ask("refactor my codebase", on_view)
    (path, headers, body), = mock.requests
    assert path == f"/{provider}" and body["messages"] == [{"role": "user", "content": shown["payload"]}]
    assert shown["payload"] == "refactor my codebase" and shown["keys"][provider] is True
    assert (headers.get("x-api-key") or headers.get("Authorization", "").removeprefix("Bearer ")) == SECRET
    assert "cloud says hello" in result["text"] and SECRET not in caplog.text + json.dumps(daemon.session.messages)


@pytest.mark.parametrize("value", [None, True, "yes", "other"])
def test_every_other_answer_keeps_it_local(mock, keys, value):
    start([CALL, ANSWER, "my own answer."], cloud=mock.config)

    def on_view(client, view):
        if view["state"] == "escalate":
            client.send(cmd="answer", id=view["data"]["id"], value=value)
    assert ask("refactor it", on_view)["text"] == "my own answer." and not mock.requests


def test_stop_at_the_question_and_during_the_request(mock, keys):
    start([CALL], cloud=mock.config)
    assert ask("refactor it", lambda c, v: v["state"] == "escalate" and c.send(cmd="stop"))["text"] == "stopped."
    assert not mock.requests
    mock.delay = 5
    start([CALL], cloud=mock.config)

    def on_view(client, view):
        if view["state"] == "escalate":
            client.send(cmd="answer", id=view["data"]["id"], value="claude")
            time.sleep(0.4)
            client.send(cmd="stop")
    begun = time.monotonic()
    assert ask("refactor it", on_view)["text"] == "stopped." and time.monotonic() - begun < 2


def test_missing_key_error_status_and_fallback_off(mock, keys):
    def on_view(client, view):
        if view["state"] == "escalate":
            client.send(cmd="answer", id=view["data"]["id"], value="claude")
    mock.status = 401
    daemon = start([CALL, ANSWER, "ok"], cloud=mock.config)
    ask("refactor it", on_view)
    assert "Claude answered with status 401" in str(daemon.session.client.calls[-1][0])
    keys.entries.clear()
    daemon, before = start([CALL, ANSWER, "ok"], cloud=mock.config), len(mock.requests)
    ask("refactor it", on_view)
    assert "argus key claude" in str(daemon.session.client.calls[-1][0]) and len(mock.requests) == before
    daemon = start([CALL, ANSWER, "ok"], cloud={**mock.config, "fallback": False})
    ask("refactor it", lambda c, v: pytest.fail("asked") if v["state"] == "escalate" else None)


def test_plain_http_is_refused_for_other_hosts(keys):
    from argus.llm import StopToken
    with pytest.raises(ValueError, match="https"):
        cloud.send("claude", "x", {"claude_url": "http://example.com/v1", "claude_model": "m"}, StopToken())


def test_a_request_that_is_too_long_is_offered_without_asking_the_model(mock, keys):
    daemon = start([ANSWER, "ok"], cloud=mock.config)
    reasons = []

    def on_view(client, view):
        if view["state"] == "escalate":
            reasons.append(view["data"]["reason"])
            client.send(cmd="answer", id=view["data"]["id"], value=None)
    ask("word " * 12000, on_view)
    assert "tokens long" in reasons[0] and not mock.requests and len(daemon.session.client.calls) == 2


def test_enter_in_the_panel_keeps_it_local(mock, keys, display):
    from conftest import ROOT
    start([CALL, ANSWER, "my own answer."], cloud=mock.config)
    ui = subprocess.Popen([sys.executable, "-m", "argus.ui", "--field", "1334,1042"], cwd=ROOT)
    try:
        time.sleep(1.5)
        pressed = []

        def on_view(client, view):
            if view["state"] == "escalate" and not pressed:
                pressed.append(1)
                threading.Timer(0.8, subprocess.run, (["xdotool", "key", "Return"],)).start()
        assert ask("refactor it", on_view, 15)["text"] == "my own answer." and not mock.requests
    finally:
        ui.terminate()
        ui.wait()


def test_cli_stores_a_key_without_showing_it(keys, monkeypatch, capsys):
    import getpass
    from argus import cli
    keys.entries.clear()
    monkeypatch.setattr(getpass, "getpass", lambda prompt="": SECRET)
    monkeypatch.setattr(sys, "argv", ["argus", "key", "gemini"])
    cli.main()
    assert keys.entries == {("argus", "gemini"): SECRET} and SECRET not in capsys.readouterr().out
