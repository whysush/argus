"""A hidden desktop: its own X display, window manager, D-Bus session and empty home folder. Programs can be opened and
examined here while the user keeps working. Nothing in it reaches the real screen, mouse or keyring. With bubblewrap (part of
Flatpak, present on most desktops) the whole file system is read-only for these programs, apart from their own empty home."""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from argus.config import PKG_DIR
from argus.testing import Xvfb


def wrapper(home: Path, network: bool, readonly: bool) -> list[str]:
    """The command that shuts a program in. Empty when this computer cannot do it."""
    if not readonly:
        # For programs with an AppArmor profile, such as LibreOffice, which cannot reach the screen from a changed file system.
        plain = ["unshare", "--map-current-user", "--net", "--"]
        return plain if subprocess.run([*plain, "true"], capture_output=True).returncode == 0 else []
    hidden = ["--tmpfs", str(Path.home() / ".ssh")] if (Path.home() / ".ssh").is_dir() else []
    bwrap = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp", "--tmpfs", "/run", *hidden,
             "--ro-bind", "/tmp/.X11-unix", "/tmp/.X11-unix", "--bind", str(home), str(home), "--die-with-parent",
             *([] if network else ["--unshare-net"]), "--"]
    if shutil.which("bwrap") and subprocess.run([*bwrap, "true"], capture_output=True).returncode == 0:
        return bwrap
    return []


class Sandbox:
    def __init__(self, size: str = "1600x1000x24", network: bool = False, readonly: bool = True) -> None:
        self.screen, self.network, self.readonly = Xvfb(size), network, readonly
        self.groups: list[subprocess.Popen[bytes]] = []

    def __enter__(self) -> "Sandbox":
        self.home = Path(tempfile.mkdtemp(prefix="argus-box-"))
        (self.home / "rt").mkdir(mode=0o700)
        self.screen.__enter__()
        self.env = {"PATH": "/usr/local/bin:/usr/bin:/bin:/usr/games", "HOME": str(self.home), "DISPLAY": self.screen.name,
                    "XDG_RUNTIME_DIR": str(self.home / "rt"), "LANG": "C.UTF-8", "XDG_SESSION_TYPE": "x11",
                    "XDG_CURRENT_DESKTOP": "GNOME", "GSETTINGS_BACKEND": "memory", "GIO_USE_VFS": "local",
                    "PULSE_SERVER": "none",
                    # No system services: a settings program in here must not be able to change the real Wi-Fi. Some programs
                    # crash when there is no system bus at all, so they get the private, empty one.
                    "DBUS_SYSTEM_BUS_ADDRESS": f"unix:path={self.home}/rt/bus", "LIBGL_ALWAYS_SOFTWARE": "1",
                    # Ask each toolkit to describe its controls.
                    "QT_LINUX_ACCESSIBILITY_ALWAYS_ON": "1", "QT_ACCESSIBILITY": "1", "GNOME_ACCESSIBILITY": "1",
                    "ACCESSIBILITY_ENABLED": "1", "GTK_MODULES": "gail:atk-bridge"}
        # A socket file, because programs without network cannot reach the abstract socket that is the default.
        self.wrap = wrapper(self.home, self.network, self.readonly)
        self.closed = bool(self.wrap)  # Whether programs are really shut in.
        # The bus starts programs as well, so it is shut in too.
        bus = subprocess.Popen([*self.wrap, "dbus-daemon", "--session", "--nofork", "--print-address=1",
                                f"--address=unix:path={self.home}/rt/bus"], env=self.env,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
        self.groups.append(bus)
        assert bus.stdout is not None
        self.bus = self.env["DBUS_SESSION_BUS_ADDRESS"] = bus.stdout.readline().decode().strip()
        box = PKG_DIR / "openbox"
        if not shutil.which("openbox") and box.exists():
            self.run([str(box / "usr/bin/openbox"), "--config-file", str(box / "etc/xdg/openbox/rc.xml")], network=True,
                     LD_LIBRARY_PATH=str(box / "usr/lib/x86_64-linux-gnu"), XDG_DATA_DIRS=f"{box}/usr/share:/usr/share")
        else:
            self.run(["openbox"], network=True)
        time.sleep(0.4)
        return self

    def run(self, command: list[str], network: bool | None = None, **extra: str) -> "subprocess.Popen[bytes]":
        """Start a program. The window manager needs no network rule, so `network` skips the wrapper."""
        process = subprocess.Popen(command if network else [*self.wrap, *command], env={**self.env, **extra}, cwd=self.home, start_new_session=True,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.groups.append(process)
        return process

    def __exit__(self, *details: Any) -> None:
        for process in reversed(self.groups):
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        time.sleep(0.2)
        for process in self.groups:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
        self.screen.__exit__()
        for _ in range(20):  # Helper processes of a killed program may still write for a moment.
            shutil.rmtree(self.home, ignore_errors=True)
            if not self.home.exists():
                break
            time.sleep(0.1)
