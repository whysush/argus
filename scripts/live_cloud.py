"""Run the escalation with the real local model against a mock cloud server on this machine. No real key is read."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, f"{ROOT}/tests"]
os.environ["ARGUS_CONFIG"] = tempfile.mkdtemp(prefix="argus-cloud-") + "/config.toml"
os.environ["ARGUS_NO_UI"] = "1"

import keyring  # noqa: E402
import keyring.backend  # noqa: E402


class Fake(keyring.backend.KeyringBackend):
    priority = 1

    def get_password(self, service: str, username: str) -> str:
        return "mock-key"

    def set_password(self, service: str, username: str, password: str) -> None:
        raise NotImplementedError

    def delete_password(self, service: str, username: str) -> None:
        raise NotImplementedError


keyring.set_keyring(Fake())
received = []


class Mock(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"content": [{"type": "text", "text": "mock cloud answer"}]}).encode())

    def log_message(self, *values: object) -> None:
        pass


server = HTTPServer(("127.0.0.1", 0), Mock)
threading.Thread(target=server.serve_forever, daemon=True).start()
import helpers  # noqa: E402

for choice in (None, "claude"):
    helpers.start(cloud={"claude_url": f"http://127.0.0.1:{server.server_port}/v1/messages"})

    def on_view(client: object, view: dict) -> None:
        if view["state"] == "escalate":
            print("shown:", view["data"]["reason"], "|", view["data"]["sends"])
            client.send(cmd="answer", id=view["data"]["id"], value=choice)  # type: ignore[attr-defined]
    result = helpers.ask("ask Claude to refactor my whole 40,000 line codebase into modules", on_view)
    print(f"answer {choice!r}: {len(received)} requests received, reply: {result['text'][:90]!r}\n")
assert len(received) == 1
