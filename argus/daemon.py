"""The Argus daemon: serves the Unix socket, owns the session, and starts the UI process when it is needed."""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
import socket
import subprocess
import sys
import threading
from typing import Any

from argus import config
from argus.registry import Registry
from argus.session import Session
from argus.tools import build_registry


class Connection:
    """One connected program: the UI process, the CLI, or a test."""

    def __init__(self, sock: socket.socket) -> None:
        self.sock, self.role, self.subscribed = sock, "", False
        self._lock = threading.Lock()

    def send(self, message: dict[str, Any]) -> bool:
        data = (json.dumps(message, ensure_ascii=False) + "\n").encode()
        try:
            with self._lock:
                self.sock.sendall(data)
            return True
        except OSError:
            return False


class Daemon:
    def __init__(self, cfg: dict[str, Any], registry: Registry | None = None) -> None:
        self.cfg = cfg
        self.log = logging.getLogger("argus")
        self.connections: list[Connection] = []
        self._lock = threading.Lock()
        self.session = Session(cfg, registry or build_registry(), self.broadcast, self.ensure_ui)
        self._ui: subprocess.Popen[bytes] | None = None
        self._learn: subprocess.Popen[bytes] | None = None

    def broadcast(self, message: dict[str, Any]) -> None:
        with self._lock:
            targets = [c for c in self.connections if c.subscribed]
        for connection in targets:
            if not connection.send(message):
                self._drop(connection)

    def _drop(self, connection: Connection) -> None:
        with self._lock:
            if connection in self.connections:
                self.connections.remove(connection)

    def ensure_ui(self) -> None:
        """Start the UI process if none is connected, because a question needs the panel."""
        if os.environ.get("ARGUS_NO_UI") or any(c.role == "ui" for c in self.connections):
            return
        if self._ui and self._ui.poll() is None:
            return
        self._ui = subprocess.Popen([sys.executable, "-m", "argus.ui"], start_new_session=True,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def learning(self) -> bool:
        return bool(self._learn and self._learn.poll() is None)

    def learn(self, on: bool) -> None:
        """Start or stop learning the installed programs, in a process of its own. The settings view shows the progress."""
        if not on and self._learn:
            self._learn.terminate()
            self._learn.wait(10)
        elif on and not self.learning():
            self._learn = subprocess.Popen([sys.executable, "-m", "argus.learn"], start_new_session=True,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            threading.Thread(target=self._watch_learning, args=(self._learn,), daemon=True).start()
        if self.session.state == "settings":
            self.session.update(learning=self.learning())

    def _watch_learning(self, process: "subprocess.Popen[bytes]") -> None:
        from argus.learn import counts
        while True:
            try:
                process.wait(4)
            except subprocess.TimeoutExpired:
                pass
            if self.session.state == "settings":
                self.session.update(learning=self.learning(), apps_known=counts()["known"])
            if process.poll() is not None:
                return

    def handle(self, connection: Connection, message: dict[str, Any]) -> None:
        """Run one command from a client."""
        session, command = self.session, message.get("cmd")
        if command == "hello":
            connection.role, connection.subscribed = str(message.get("role", "")), True
            connection.send({"ev": "view", "view": session.view()})
        elif command == "ui_open":
            others = [c for c in self.connections if c.role == "ui"]
            for other in others:
                click = message.get("click")
                other.send({"ev": "click", "x": 60 if click is None else click})
            connection.send({"ev": "ui_open", "first": not others})
            if not others:
                connection.role = "ui"  # It subscribes with "hello" once its windows exist.
        elif command == "ask":
            connection.send({"ev": "accepted", "ok": session.ask(str(message.get("text", "")))})
        elif command == "stop":
            session.stop()
            connection.send({"ev": "stopped"})
        elif command == "answer":
            connection.send({"ev": "answered", "ok": session.reply(str(message.get("id", "")), message.get("value"))})
        elif command == "status":
            connection.send({"ev": "status", "pid": os.getpid(), "busy": session.busy, "state": session.state,
                             "model": self.cfg["model"]["name"], "endpoint": self.cfg["model"]["endpoint"],
                             "last": session.client.last})
        elif command == "new":
            if not session.busy:
                session.messages.clear()
                session.show("thread")
        elif command == "thread":
            if not session.busy:
                session.show("thread")
        elif command == "settings":
            if not session.busy:
                from argus.settings import settings_view
                session.show("settings", **settings_view(self.cfg), learning=self.learning())
        elif command == "learn":
            self.learn(bool(message.get("value", True)))
        elif command == "set":
            from argus.settings import apply, settings_view
            apply(self.cfg, str(message.get("key", "")), message.get("value"))
            if session.state == "settings":
                session.show("settings", **settings_view(self.cfg), learning=self.learning())
        elif command in ("open", "reveal"):
            from argus.tools.files import open_path
            open_path(str(message.get("path", "")), reveal=command == "reveal")
        elif command in ("mic", "mic_done", "mic_cancel"):
            from argus import voice
            voice.command(session, command)
        else:
            connection.send({"ev": "error", "text": f"unknown command {command!r}"})

    def _serve(self, connection: Connection) -> None:
        with connection.sock.makefile("r", encoding="utf-8") as lines:
            try:
                for line in lines:
                    try:
                        self.handle(connection, json.loads(line))
                    except Exception as error:  # A bad message from one client must not stop the others.
                        self.log.exception("command failed")
                        connection.send({"ev": "error", "text": str(error)})
            except (OSError, ValueError):
                pass
        self._drop(connection)
        connection.sock.close()
        if connection.role == "ui":  # Closing the panel ends the recording and the voice.
            self.session.hush()
            if self.session.state == "listening":
                from argus import voice
                voice.command(self.session, "mic_cancel")

    def run(self, path: str) -> None:
        if os.path.exists(path):
            probe = socket.socket(socket.AF_UNIX)
            try:
                probe.connect(path)
                raise SystemExit(f"another Argus daemon already listens on {path}")
            except (ConnectionRefusedError, FileNotFoundError):
                os.unlink(path)  # Left behind by a daemon that was killed.
            finally:
                probe.close()
        server = socket.socket(socket.AF_UNIX)
        old_mask = os.umask(0o177)  # Only this user may connect.
        server.bind(path)
        os.umask(old_mask)
        server.listen(8)
        self.log.info("listening on %s", path)
        while True:
            sock, _ = server.accept()
            connection = Connection(sock)
            with self._lock:
                self.connections.append(connection)
            threading.Thread(target=self._serve, args=(connection,), daemon=True).start()


def setup_logging() -> None:
    folder = config.DATA_DIR / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(folder / "argus.log", maxBytes=1_000_000, backupCount=3)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    root = logging.getLogger("argus")
    root.setLevel(logging.INFO)
    root.addHandler(handler)


def main() -> None:
    threading.stack_size(512 * 1024)
    setup_logging()
    Daemon(config.load()).run(config.socket_path())


if __name__ == "__main__":
    main()
