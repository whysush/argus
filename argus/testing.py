"""Private X displays and a scripted model, for the tests and the scripts."""
from __future__ import annotations

import os
import subprocess
from typing import Any, Iterator

from argus.config import binary


class Xvfb:
    """An off-screen X server. It picks a free display number by itself."""

    def __init__(self, size: str = "1920x1080x24") -> None:
        self.size = size

    def __enter__(self) -> "Xvfb":
        read, write = os.pipe()
        self.process = subprocess.Popen([binary("Xvfb", "xvfb"), "-displayfd", str(write), "-screen", "0", self.size,
                                         "-nolisten", "tcp"], pass_fds=[write], stderr=subprocess.DEVNULL)
        os.close(write)
        with os.fdopen(read) as handle:
            number = handle.readline().strip()
        if not number:
            raise RuntimeError("Xvfb did not start")
        self.name = f":{number}"
        return self

    def __exit__(self, *details: Any) -> None:
        self.process.terminate()
        self.process.wait()


class ScriptedClient:
    """Stands in for the model client and returns prepared replies in order."""

    def __init__(self, replies: list[str]) -> None:
        self.replies, self.last, self.calls = list(replies), {}, []  # type: ignore[var-annotated]

    def stream(self, messages: list[dict[str, Any]], **options: Any) -> Iterator[str]:
        self.calls.append((messages, options))
        yield self.replies.pop(0)

    def complete(self, messages: list[dict[str, Any]], **options: Any) -> str:
        return "".join(self.stream(messages, **options))
