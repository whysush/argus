"""Tiny helpers shared by the daemon and the UI process. Imports nothing heavy."""
from __future__ import annotations

from math import ceil


def ram_text() -> str:
    """Used and total RAM for the status line, for example '6.1/16G'."""
    with open("/proc/meminfo") as handle:
        info = {line.split(":")[0]: int(line.split()[1]) for line in handle}
    used = (info["MemTotal"] - info["MemAvailable"]) / 2**20
    return f"{used:.1f}/{ceil(info['MemTotal'] / 2**20)}G"


def clock(seconds: float) -> str:
    """Minutes and seconds, for example '02:17'."""
    whole = max(0, int(seconds))
    return f"{whole // 60:02d}:{whole % 60:02d}"
