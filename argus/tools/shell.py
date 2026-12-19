"""System facts, and shell commands that always need confirmation."""
from __future__ import annotations

import collections
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path
from typing import Any, TYPE_CHECKING

from argus.registry import Result, Tool
from argus.util import ram_text

if TYPE_CHECKING:
    from argus.session import Session


def memory_by_program(limit: int = 6) -> list[tuple[str, float]]:
    """Resident memory in GB per program name, largest first."""
    totals: collections.Counter[str] = collections.Counter()
    out = subprocess.run(["ps", "-eo", "rss=,comm="], capture_output=True, text=True).stdout
    for line in out.splitlines():
        rss, name = line.split(None, 1)
        totals[name] += int(rss)
    return [(name, kb / 2**20) for name, kb in totals.most_common(limit)]


def system_info(session: "Session", args: dict[str, Any]) -> Result:
    disk = shutil.disk_usage("/")
    lines = [f"RAM used/total: {ram_text()}",
             "largest programs: " + ", ".join(f"{n} {gb:.1f} GB" for n, gb in memory_by_program()),
             f"CPU load: {os.getloadavg()[0]:.1f} on {os.cpu_count()} threads",
             f"disk free: {disk.free / 1e9:.0f} of {disk.total / 1e9:.0f} GB",
             f"uptime: {float(open('/proc/uptime').read().split()[0]) / 3600:.1f} h",
             f"time: {time.strftime('%H:%M, %A %d %B %Y')}"]
    for battery in Path("/sys/class/power_supply").glob("BAT*"):
        lines.append(f"battery: {(battery / 'capacity').read_text().strip()}%, {(battery / 'status').read_text().strip()}")
    return Result("\n".join(lines))


def run_preview(args: dict[str, Any]) -> dict[str, Any]:
    if len(args["command"]) > 1200:
        raise ValueError("the command is too long to show in full, so it cannot be confirmed")
    return {"chip": "RUN", "intro": "argus wants to run this command in ~:", "command": args["command"],
            "affects": "whatever the command changes", "undo": "not possible"}


def run_command(session: "Session", args: dict[str, Any]) -> Result:
    """Run in its own process group, so that STOP also ends child processes."""
    process = subprocess.Popen(["bash", "-c", args["command"]], cwd=Path.home(), stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)

    def kill() -> None:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    session.stop_token.on_set(kill)
    try:
        out, _ = process.communicate(timeout=session.cfg["limits"]["step_timeout"])
    except subprocess.TimeoutExpired:
        kill()
        return Result("the command ran out of time and was ended.", ok=False)
    session.stop_token.check()
    return Result(f"exit code {process.returncode}. output:\n{out[-3000:] or '(none)'}", ok=process.returncode == 0)


TOOLS = [Tool("system_info", "RAM, CPU, disk, battery, uptime and the current time (you do not know the time yourself), and which programs use "
              "the most memory", {}, "shell", system_info),
         Tool("run_command", "run a shell command; for anything on this computer that no other tool covers",
              {"command": {"type": "string"}}, "shell", run_command, destructive=True, preview=run_preview)]
