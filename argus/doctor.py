"""`argus check`: what device control can do on this computer, and what is missing. Argus is meant to work on any Linux laptop, and the
desktops differ in what they allow."""
from __future__ import annotations

import os
import shutil
import subprocess

from argus.config import binary

# Program: what it is for, and its package on Debian/Ubuntu, Fedora, Arch and openSUSE.
TOOLS = {"xdotool": ("typing and finding the focused window", "xdotool", "xdotool", "xdotool", "xdotool"),
         "wmctrl": ("switching between windows", "wmctrl", "wmctrl", "wmctrl", "wmctrl"),
         "xprop": ("recognising programs", "x11-utils", "xprop", "xorg-xprop", "xprop"),
         "xwininfo": ("the position of windows", "x11-utils", "xwininfo", "xorg-xwininfo", "xwininfo"),
         "Xvfb": ("the hidden desktop for learning", "xvfb", "xorg-x11-server-Xvfb", "xorg-server-xvfb", "xorg-x11-server-Xvfb"),
         "openbox": ("the hidden desktop for learning", "openbox", "openbox", "openbox", "openbox"),
         "bwrap": ("shutting programs in while learning", "bubblewrap", "bubblewrap", "bubblewrap", "bubblewrap")}
MANAGERS = (("apt", "sudo apt install", 1), ("dnf", "sudo dnf install", 2), ("pacman", "sudo pacman -S", 3), ("zypper", "sudo zypper install", 4))


def missing() -> list[str]:
    return [name for name in TOOLS if not shutil.which(binary(name, name.lower()))]


def report() -> list[tuple[bool, str]]:
    """Lines of (works, text)."""
    out: list[tuple[bool, str]] = []
    wayland = os.environ.get("XDG_SESSION_TYPE") == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))
    out.append((not wayland, f"desktop: {os.environ.get('XDG_CURRENT_DESKTOP', 'unknown')} on {'wayland' if wayland else 'x11'}"))
    if wayland:
        out.append((False, "wayland does not let programs send keys or mouse clicks to other programs. argus can still press buttons and menu "
                    "entries and fill in fields by name. games and programs that describe no controls need an x11 (xorg) session."))
    try:
        from argus.access import Access
        access = Access()
        windows = access.windows()
        access.close()
        out.append((True, f"accessibility service: ok, {len({w.program for w in windows})} running programs describe their controls"))
    except Exception as error:
        out.append((False, f"accessibility service: not available ({error}). install at-spi2-core. until then argus works by picture only"))
    absent = missing()
    for name in absent:
        out.append((False, f"{name} is missing. it is needed for {TOOLS[name][0]}"))
    manager = next((m for m in MANAGERS if shutil.which(m[0])), None)
    if absent and manager:
        out.append((False, "install them with: " + manager[1] + " " + " ".join(dict.fromkeys(TOOLS[n][manager[2]] for n in absent))))
    if not absent:
        out.append((True, "all helper programs are installed"))
    if "bwrap" not in absent:
        good = subprocess.run(["bwrap", "--ro-bind", "/", "/", "--unshare-net", "true"], capture_output=True).returncode == 0
        out.append((good, "programs can be shut in while learning" if good else
                    "this system does not allow bubblewrap for users, so programs are learned when you first use them"))
    from argus import learn
    from argus.tools.apps import load_apps
    count = learn.counts()
    out.append((count["known"] > 0, f"programs learned: {count['known']} of {len(load_apps())}" + ("" if count["known"] else ". start with: argus learn")))
    return out


def main() -> int:
    lines = report()
    for good, text in lines:
        print(("ok    " if good else "note  ") + text)
    return 0
