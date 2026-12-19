"""Run a daemon inside the test process, with a scripted model or the real one."""
from __future__ import annotations

import os
import threading
import time
from typing import Any

from argus import config
from argus.client import DaemonClient
from argus.daemon import Daemon
from argus.testing import ScriptedClient


def start(replies: list[str] | None = None, **sections: dict[str, Any]) -> Daemon:
    """Serve on a fresh socket. `replies` scripts the model. Keyword arguments override config sections."""
    path = os.environ["ARGUS_SOCKET"] = f"{os.path.dirname(os.environ['ARGUS_CONFIG'])}/{time.monotonic_ns()}.sock"
    cfg = config.load()
    for name, values in sections.items():
        cfg[name].update(values)
    daemon = Daemon(cfg)
    if replies is not None:
        daemon.session.client = ScriptedClient(replies)  # type: ignore[assignment]
    threading.Thread(target=daemon.run, args=(path,), daemon=True).start()
    while not os.path.exists(path):
        time.sleep(0.005)
    time.sleep(0.02)
    return daemon


def ask(text: str, on_view: Any = None, timeout: float = 60) -> dict[str, Any]:
    """Ask and return the `done` event. `on_view(client, view)` may answer questions."""
    client = DaemonClient("test", timeout)
    client.send(cmd="ask", text=text)
    for event in client.events():
        if event["ev"] == "accepted":
            assert event["ok"]
        if event["ev"] == "view" and on_view:
            on_view(client, event["view"])
        if event["ev"] == "done":
            client.close()
            return event
    raise AssertionError("the daemon closed the connection")
