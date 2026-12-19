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


class PrivateGame:
    """AisleRiot Klondike on its own display, with its own D-Bus session, home folder and runtime folder."""

    def __init__(self, size: str = "1280x900x24") -> None:
        self.screen = Xvfb(size)

    def __enter__(self) -> "PrivateGame":
        import tempfile
        import time
        self.folder = tempfile.mkdtemp(prefix="argus-game-")
        os.mkdir(f"{self.folder}/rt", 0o700)
        self.screen.__enter__()
        self.name = self.screen.name
        openbox = config_pkg("openbox")
        script = (f'LD_LIBRARY_PATH={openbox}/usr/lib/x86_64-linux-gnu XDG_DATA_DIRS={openbox}/usr/share:/usr/share '
                  f'{openbox}/usr/bin/openbox --config-file {openbox}/etc/xdg/openbox/rc.xml & exec /usr/games/sol')
        env = {"PATH": "/usr/bin:/bin", "HOME": self.folder, "XDG_RUNTIME_DIR": f"{self.folder}/rt", "DISPLAY": self.name,
               "LANG": "C.UTF-8", "NO_AT_BRIDGE": "1", "GIO_USE_VFS": "local", "GSETTINGS_BACKEND": "memory"}
        self.process = subprocess.Popen(["dbus-run-session", "--", "bash", "-c", script], env=env, start_new_session=True,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            time.sleep(0.15)
            if b"Klondike" in subprocess.run(["wmctrl", "-l"], env=env, capture_output=True).stdout:
                time.sleep(1.2)
                return self
        raise RuntimeError("AisleRiot did not open")

    def __exit__(self, *details: Any) -> None:
        import shutil
        import signal
        os.killpg(self.process.pid, signal.SIGTERM)
        self.process.wait()
        self.screen.__exit__()
        shutil.rmtree(self.folder, ignore_errors=True)


def config_pkg(name: str) -> str:
    from argus.config import PKG_DIR
    return str(PKG_DIR / name)
