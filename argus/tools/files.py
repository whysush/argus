"""Find files by name or content, open them, read them, and move them to the trash."""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any, TYPE_CHECKING

from argus.config import binary
from argus.registry import Result, Tool

if TYPE_CHECKING:
    from argus.session import Session

HOME = Path.home()
SKIP = ["node_modules", ".git", "__pycache__", ".venv", "venv", "snap", ".cache"]
TEXT_LIMIT = 6000


def short(path: str | Path) -> str:
    text = str(path)
    return "~" + text[len(str(HOME)):] if text == str(HOME) or text.startswith(str(HOME) + "/") else text


def resolve(path: str) -> Path:
    """Absolute path inside the home directory or /tmp. Anything else is refused ('~/ only' in settings)."""
    full = Path(os.path.expanduser(path))
    full = (full if full.is_absolute() else HOME / full).resolve()
    if not any(full == root or root in full.parents for root in (HOME, Path("/tmp"))):
        raise ValueError(f"{path} is outside the home directory")
    return full


def by_name(name: str, folder: Path, limit: int = 30) -> list[str]:
    """fd searches the folder. plocate covers files that fd skips, limited to the folder."""
    skips = [part for skip in SKIP for part in ("-E", skip)]
    out = subprocess.run([binary("fdfind", "fd-find"), "-i", "-F", "-a", "--max-results", "200", *skips, name,
                          str(folder)], capture_output=True, text=True, timeout=20).stdout.splitlines()
    if not out:
        located = subprocess.run(["plocate", "-i", "-b", "-l", "400", name], capture_output=True, text=True,
                                 timeout=10).stdout.splitlines()
        out = [p for p in located if p.startswith(str(folder) + "/") and "/." not in p and os.path.exists(p)]

    def rank(path: str) -> tuple[bool, int, int]:
        base = os.path.basename(path).lower()
        return (name.lower() not in (base, os.path.splitext(base)[0]), path.count("/"), len(base))
    return sorted((p.rstrip("/") for p in out), key=rank)[:limit]


def by_content(text: str, folder: Path, limit: int = 30) -> tuple[list[dict[str, Any]], int]:
    """First matching line per file, and the number of files searched."""
    skips = [part for skip in SKIP for part in ("-g", f"!{skip}/")]
    process = subprocess.run([binary("rg", "ripgrep"), "--json", "-i", "-F", "-m", "1", "--max-filesize", "5M", *skips,
                              "--", text, str(folder)], capture_output=True, text=True, timeout=45, errors="replace")
    hits, searched = [], 0
    for line in process.stdout.splitlines():
        event = json.loads(line)
        if event["type"] == "match" and len(hits) < limit:
            data = event["data"]
            row = data["lines"].get("text", "").rstrip("\n")
            # ripgrep reports byte offsets; convert them to character offsets.
            raw, match = row.encode(), data["submatches"][0]
            start, end = len(raw[:match["start"]].decode(errors="replace")), len(raw[:match["end"]].decode(errors="replace"))
            cut = max(0, start - 18)
            hits.append({"path": data["path"].get("text", ""), "line": data["line_number"],
                         "text": row[cut:cut + 90], "start": start - cut, "end": end - cut})
        elif event["type"] == "summary":
            searched = event["data"]["stats"]["searches"]
    return hits, searched


def show_rows(session: "Session", query: str, folder: Path, rows: list[dict[str, Any]], searched: int,
              seconds: float) -> None:
    session.show("files", query=query, folder=short(folder), rows=[
        {**row, "name": os.path.basename(row["path"]), "folder": short(os.path.dirname(row["path"])) + "/"}
        for row in rows], searched=searched, seconds=round(seconds, 2), selected=0)


def find_files(session: "Session", args: dict[str, Any]) -> Result:
    folder, started = resolve(args.get("folder") or "~"), time.monotonic()
    paths = by_name(args["name"], folder)
    show_rows(session, args["name"], folder, [{"path": p} for p in paths], 0, time.monotonic() - started)
    if not paths:
        return Result(f"no file named like '{args['name']}' in {short(folder)}.")
    return Result(f"{len(paths)} found, best match first:\n" + "\n".join(short(p) for p in paths[:10]))


def search_content(session: "Session", args: dict[str, Any]) -> Result:
    folder, started = resolve(args.get("folder") or "~"), time.monotonic()
    hits, searched = by_content(args["text"], folder)
    show_rows(session, args["text"], folder, hits, searched, time.monotonic() - started)
    if not hits:
        return Result(f"no file in {short(folder)} contains '{args['text']}'.")
    return Result(f"{len(hits)} files contain '{args['text']}':\n" +
                  "\n".join(f"{short(h['path'])} line {h['line']}: {h['text'].strip()}" for h in hits[:10]))


def open_path(path: str, reveal: bool = False) -> None:
    """Open with the default program, or show the file in the file manager."""
    full = resolve(path)
    if not full.exists():
        raise ValueError(f"{short(full)} does not exist")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "ARGUS"))}
    command = ["xdg-open", str(full)]
    if reveal:
        command = ["gdbus", "call", "--session", "--dest", "org.freedesktop.FileManager1", "--object-path",
                   "/org/freedesktop/FileManager1", "--method", "org.freedesktop.FileManager1.ShowItems",
                   f"['{full.as_uri()}']", ""]
    subprocess.Popen(command, start_new_session=True, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_file(session: "Session", args: dict[str, Any]) -> Result:
    open_path(args["path"])
    return Result(f"opened {short(resolve(args['path']))}.")


def read_file(session: "Session", args: dict[str, Any]) -> Result:
    full = resolve(args["path"])
    if full.suffix.lower() == ".docx":
        import docx
        text = "\n".join(p.text for p in docx.Document(str(full)).paragraphs)
    elif full.suffix.lower() == ".pdf":
        text = subprocess.run(["pdftotext", "-l", "10", str(full), "-"], capture_output=True, text=True, timeout=20).stdout
    else:
        with open(full, "rb") as handle:
            raw = handle.read(TEXT_LIMIT * 4)
        if b"\0" in raw:
            return Result(f"{short(full)} is not a text file.", ok=False)
        text = raw.decode(errors="replace")
    return Result(f"contents of {short(full)}:\n{text[:TEXT_LIMIT]}")


def delete_preview(args: dict[str, Any]) -> dict[str, Any]:
    full = resolve(args["path"])
    if not full.exists():
        affects = "nothing: the file does not exist"
    elif full.is_dir():
        affects = f"folder with {sum(1 for _ in full.iterdir())} items"
    else:
        affects = f"1 file · {size(full.stat().st_size)}"
    return {"chip": "DELETE", "intro": "argus wants to move this to the trash:", "command": f"trash {short(full)}",
            "affects": affects, "undo": "restore it from the trash"}


def size(count: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if count < 1000 or unit == "GB":
            return f"{count:.0f} {unit}" if unit in ("B", "KB") else f"{count:.1f} {unit}"
        count /= 1000
    return ""


def delete_file(session: "Session", args: dict[str, Any]) -> Result:
    full = resolve(args["path"])
    if full == HOME or not full.exists():
        return Result(f"cannot delete {short(full)}.", ok=False)
    done = subprocess.run(["gio", "trash", str(full)], capture_output=True, text=True)
    return Result(f"moved {short(full)} to the trash." if done.returncode == 0 else f"failed: {done.stderr.strip()}",
                  ok=done.returncode == 0)


FOLDER = {"type": "string", "description": "folder to search"}
TOOLS = [
    Tool("find_files", "find files or folders by file name", {"name": {"type": "string"}, "folder": FOLDER}, "files",
         find_files, optional=("folder",)),
    Tool("search_content", "find files that contain a word or phrase inside them",
         {"text": {"type": "string"}, "folder": FOLDER}, "files", search_content, optional=("folder",)),
    Tool("open_file", "open or play an existing file or folder, in its default program", {"path": {"type": "string"}}, "files",
         open_file),
    Tool("read_file", "read a text, PDF or Word file to answer a question about it or summarise it",
         {"path": {"type": "string"}}, "files", read_file),
    Tool("delete_file", "delete one file or folder", {"path": {"type": "string"}}, "files", delete_file,
         destructive=True, preview=delete_preview)]
