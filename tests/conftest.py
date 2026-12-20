"""Shared fixtures. Every test uses its own config, data folder and socket, and a private X display."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
_box = tempfile.mkdtemp(prefix="argus-test-")
os.environ.update(ARGUS_CONFIG=f"{_box}/config.toml", ARGUS_DATA=f"{_box}/data", ARGUS_OUT=f"{_box}/out",
                  ARGUS_SOCKET=f"{_box}/argus.sock", ARGUS_NO_UI="1",
                  DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent/bus")  # No test may reach the user's programs.

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def display():
    """A private Xvfb display, so no test can touch the real screen, mouse or keyboard."""
    from argus.testing import Xvfb
    with Xvfb() as server:
        old = os.environ.get("DISPLAY")
        os.environ["DISPLAY"] = server.name
        yield server
        if old is not None:
            os.environ["DISPLAY"] = old


@pytest.fixture
def box(tmp_path: Path) -> Path:
    return tmp_path
