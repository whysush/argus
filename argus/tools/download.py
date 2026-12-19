"""Install applications from Flathub and download files. Both need one confirmation and no root password."""
from __future__ import annotations

import os
import re
import shlex
import shutil
import signal
import subprocess
from pathlib import Path
from typing import Any, TYPE_CHECKING
from urllib.parse import unquote, urlsplit

from argus.registry import Result, Tool
from argus.tools.apps import ALIASES, load_apps

if TYPE_CHECKING:
    from argus.session import Session

DOWNLOADS = Path(os.environ.get("ARGUS_DOWNLOADS", Path.home() / "Downloads"))
INSTALL_TIMEOUT = 1800  # seconds; a first install may also fetch a large runtime
KEEP_FREE = 2 * 10**9  # bytes of disk space that a download must leave free

# What the user saw in the confirm panel, so that exactly this application is installed.
_resolved: dict[str, tuple[str, str]] = {}


def clean(name: str) -> str:
    query = re.sub(r"^(the|my)\s+|\s+app(lication)?$", "", name.lower().strip())
    return ALIASES.get(query, query)


def installed(query: str) -> str | None:
    """Name of an installed application that is exactly this one. Similar names do not count."""
    for app in load_apps():
        if query == app.name.lower() or query in re.split(r"[._]", app.desktop_id.lower()):
            return app.name
    return None


def resolve(name: str) -> tuple[str, str]:
    """Find the one Flathub application with this name. Returns its id and its display name."""
    query = clean(name)
    if not query:
        raise ValueError("no application name was given")
    present = installed(query)
    if present:
        raise ValueError(f"{present} is already installed, so nothing was downloaded")
    if not shutil.which("flatpak"):
        raise ValueError("flatpak is not installed, so applications cannot be downloaded")
    out = subprocess.run(["flatpak", "search", "--user", "--columns=application,name,remotes", "--", query],
                         capture_output=True, text=True, timeout=60)
    if out.returncode:
        raise ValueError(f"Flathub could not be searched: {out.stderr.strip()[-300:]}")
    rows = [line.split("\t") for line in out.stdout.splitlines()]
    found = [(row[0], row[1]) for row in rows if len(row) >= 3 and "flathub" in row[2].split(",")]
    exact = ([f for f in found if f[1].lower() == query]
             or [f for f in found if f[0].lower().rsplit(".", 1)[-1] == query.replace(" ", "")])
    if len(exact) == 1:
        present = installed(exact[0][1].lower())
        if present:
            raise ValueError(f"{present} is already installed, so nothing was downloaded")
        return exact[0]
    if not found:
        raise ValueError(f"Flathub has no application called '{name}'")
    choices = ", ".join(title for _, title in (exact or found)[:5])
    raise ValueError(f"no single application is called '{name}'. Ask the user which one they mean: {choices}")


def install_command(app_id: str) -> list[str]:
    return ["flatpak", "install", "--user", "--noninteractive", "--", "flathub", app_id]


def install_preview(args: dict[str, Any]) -> dict[str, Any]:
    app_id, title = _resolved[args["name"]] = resolve(args["name"])
    return {"chip": "RUN", "intro": f"argus wants to install {title}:", "command": shlex.join(install_command(app_id)),
            "affects": "your own flatpak apps and disk space", "undo": f"flatpak uninstall --user {app_id}"}


def install_app(session: "Session", args: dict[str, Any]) -> Result:
    app_id, title = _resolved.pop(args["name"])
    process = subprocess.Popen(install_command(app_id), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, start_new_session=True)

    def kill() -> None:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    session.stop_token.on_set(kill)
    try:
        out, _ = process.communicate(timeout=INSTALL_TIMEOUT)
    except subprocess.TimeoutExpired:
        kill()
        return Result(f"installing {title} took over {INSTALL_TIMEOUT // 60} minutes and was ended.", ok=False)
    session.stop_token.check()
    if process.returncode:
        return Result(f"{title} was not installed: {out.strip()[-600:]}", ok=False)
    return Result(f"installed {title}. It can be opened now.")


def check_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("only full http and https addresses can be downloaded")
    if len(url) > 1200:
        raise ValueError("the address is too long to show in full, so it cannot be confirmed")
    return url


def file_name(url: str, header: str | None) -> str:
    """A plain name without folders or a leading dot, from the server's suggestion or else the address."""
    raw = header or unquote(urlsplit(url).path)
    name = re.sub(r"[\x00-\x1f\x7f]", "", raw.replace("\\", "/").rsplit("/", 1)[-1]).strip().lstrip(".")
    return name[-150:] or "download"


def claim(folder: Path, name: str) -> Path:
    """Create a new empty file. An existing file is never overwritten: the new one gets a number."""
    folder.mkdir(parents=True, exist_ok=True)
    stem, suffix = os.path.splitext(name)
    for number in range(1000):
        path = folder / (f"{stem} ({number}){suffix}" if number else name)
        try:
            path.touch(exist_ok=False)
            return path
        except FileExistsError:
            continue
    raise ValueError(f"too many files are called {name}")


def download_preview(args: dict[str, Any]) -> dict[str, Any]:
    return {"chip": "RUN", "intro": "argus wants to download this file:", "command": f"download {check_url(args['url'])}",
            "affects": f"adds one file to {DOWNLOADS}", "undo": "delete the file"}


def download_file(session: "Session", args: dict[str, Any]) -> Result:
    import urllib.request
    url = check_url(args["url"])
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=session.cfg["limits"]["step_timeout"]) as reply:
        check_url(reply.url)  # A redirect must also end at a web address.
        expected, size = int(reply.headers.get("Content-Length") or 0), 0
        path = claim(DOWNLOADS, file_name(reply.url, reply.headers.get_filename()))
        try:
            with path.open("wb") as handle:
                while block := reply.read1(1 << 18):
                    session.stop_token.check()
                    size += len(block)
                    if shutil.disk_usage(path.parent).free - max(expected - size, 0) < KEEP_FREE:
                        raise ValueError("the disk does not have enough free space")
                    handle.write(block)
            if size < expected:
                raise ValueError("the connection closed before the file was complete")
        except BaseException:
            path.unlink(missing_ok=True)  # Never leave a partial file that looks complete.
            raise
    return Result(f"downloaded {path} ({size / 1e6:.1f} MB). It was not opened or run.")


TOOLS = [Tool("install_app", "download and install an application by name, e.g. 'download firefox', 'get me vlc'",
              {"name": {"type": "string"}}, "web", install_app, destructive=True, preview=install_preview),
         Tool("download_file", "save a file from a full http(s) address to the Downloads folder; only for an address the "
              "user gave or an earlier result shows", {"url": {"type": "string"}}, "web", download_file,
              destructive=True, preview=download_preview)]
