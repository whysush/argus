"""Client side of the daemon socket, shared by the CLI, the UI process and the tests."""
from __future__ import annotations

import json
import socket
from typing import Any, Iterator

from argus.config import socket_path


class DaemonClient:
    def __init__(self, role: str, timeout: float | None = None) -> None:
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(timeout)
        self.sock.connect(socket_path())
        self._lines = self.sock.makefile("r", encoding="utf-8")
        if role:
            self.send(cmd="hello", role=role)

    def send(self, **message: Any) -> None:
        self.sock.sendall((json.dumps(message) + "\n").encode())

    def events(self) -> Iterator[dict[str, Any]]:
        for line in self._lines:
            yield json.loads(line)

    def wait(self, event: str) -> dict[str, Any]:
        """Return the next event of the given kind."""
        for message in self.events():
            if message.get("ev") == event:
                return message
        raise ConnectionError("the Argus daemon closed the connection")

    def close(self) -> None:
        self._lines.close()
        self.sock.close()
