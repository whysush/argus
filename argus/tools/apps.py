"""Open applications by name, using .desktop entries and fuzzy matching."""
from __future__ import annotations

import configparser
import difflib
import os
import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TYPE_CHECKING

from argus.registry import Result, Tool

if TYPE_CHECKING:
    from argus.session import Session

HOME = Path.home()
FOLDERS = [HOME / ".local/share/applications", HOME / ".local/share/flatpak/exports/share/applications",
           Path("/var/lib/flatpak/exports/share/applications"), Path("/var/lib/snapd/desktop/applications"),
           Path("/usr/share/applications")]
# Everyday words mapped to words that appear in desktop entries.
ALIASES = {"browser": "firefox", "files": "nautilus", "file manager": "nautilus", "vs code": "visual studio code",
           "vscode": "visual studio code", "solitaire": "aisleriot", "clock": "clocks"}

# "open claude" means the website in the default browser (user decision, 2026-12-20), even if an app has the same name.
SITES = {"claude": ("Claude", "https://claude.ai"), "chatgpt": ("ChatGPT", "https://chatgpt.com"),
         "gemini": ("Gemini", "https://gemini.google.com")}


@dataclass
class App:
    desktop_id: str
    name: str
    command: str
    words: str


def load_apps(folders: list[Path] | None = None) -> list[App]:
    """Read every visible application. An entry in an earlier folder hides one with an equal id in a later folder."""
    found: dict[str, App] = {}
    for folder in folders or FOLDERS:
        for path in sorted(folder.glob("*.desktop")) if folder.is_dir() else []:
            if path.name in found:
                continue
            parser = configparser.RawConfigParser(strict=False, interpolation=None)
            try:
                parser.read(path, encoding="utf-8")
                entry = parser["Desktop Entry"]
            except (configparser.Error, KeyError, UnicodeDecodeError):
                continue
            if entry.get("NoDisplay", "").lower() == "true" or entry.get("Type") != "Application" or not entry.get("Exec"):
                continue
            words = f"{entry.get('GenericName', '')} {entry.get('Keywords', '')} {path.stem}".lower()
            found[path.name] = App(path.name, entry.get("Name", path.stem), entry["Exec"], words)
    return list(found.values())


def score(query: str, app: App) -> float:
    name = app.name.lower()
    if query == name:
        return 1.0
    if re.search(rf"\b{re.escape(query)}\b", name):
        return 0.9 - 0.001 * len(name)
    if re.search(rf"\b{re.escape(query)}\b", app.words):
        return 0.75
    if len(query) >= 4 and query in name:
        return 0.7
    return 0.8 * difflib.SequenceMatcher(None, query, name).ratio()


def find_app(name: str, apps: list[App] | None = None) -> App | None:
    query = re.sub(r"^(the|my)\s+|\s+app(lication)?$", "", name.lower().strip())
    pool = apps if apps is not None else load_apps()
    queries = [query] + ([ALIASES[query]] if query in ALIASES else [])
    best, value = None, 0.0
    for app in pool:
        rank = max(score(q, app) for q in queries)
        if rank > value:
            best, value = app, rank
    return best if value >= 0.55 else None


def find_site(name: str) -> tuple[str, str] | None:
    """Name and address when one of SITES is meant. Small typing mistakes such as "chatghpt" are accepted."""
    query = re.sub(r"^(the|my)\s+|\s+(app|ai|web ?site|web ?page|page)$|\.(ai|com)$", "", name.lower().strip())
    query = re.sub(r"[\s-]", "", query)
    close = difflib.get_close_matches(query, SITES, n=1, cutoff=0.83)
    return SITES[close[0]] if close else None


def launch_command(app: App) -> list[str]:
    """Exec line without the %-codes that stand for files and icons."""
    return [part for part in shlex.split(app.command) if not re.fullmatch(r"%[a-zA-Z]|@@u?", part)]


def is_chromium(command: list[str]) -> bool:
    """Chromium and Electron programs describe their controls only when a start option asks for it."""
    path = shutil.which(command[0]) if command else None
    if not path or Path(path).resolve() == Path("/usr/bin/snap"):
        return False
    folder = Path(path).resolve().parent
    return any((place / "icudtl.dat").exists() and (place / "resources.pak").exists() for place in (folder, folder.parent))


def launch(app: App) -> "subprocess.Popen[bytes]":
    """Start a program so that Argus can read its controls. Argus's own Python variables must not leak into it."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "ARGUS"))}
    env.update(QT_LINUX_ACCESSIBILITY_ALWAYS_ON="1", GNOME_ACCESSIBILITY="1")
    command = launch_command(app)
    if is_chromium(command):
        command.append("--force-renderer-accessibility")
    return subprocess.Popen(command, start_new_session=True, env=env, cwd=HOME, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_app(session: "Session", args: dict[str, Any]) -> Result:
    # Argus's own Python variables must not leak into other programs.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "ARGUS"))}
    if site := find_site(args["name"]):
        subprocess.Popen(["xdg-open", site[1]], start_new_session=True, env=env, cwd=HOME,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return Result(f"opened {site[0]} ({site[1]}) in the web browser.")
    app = find_app(args["name"])
    if not app:
        return Result(f"no installed application matches '{args['name']}'.", ok=False)
    launch(app)
    return Result(f"opened {app.name}.")


TOOLS = [Tool("open_app", "start an application the user needs or wants to run, e.g. firefox, terminal, calculator, a game",
              {"name": {"type": "string"}}, "shell", open_app)]
