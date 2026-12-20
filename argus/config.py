"""Load and save ~/.config/argus/config.toml. Standard library only, because the idle daemon imports it."""
from __future__ import annotations

import copy
import os
import re
import tomllib
from pathlib import Path
from typing import Any

HOME = Path.home()
CONFIG_PATH = Path(os.environ.get("ARGUS_CONFIG", HOME / ".config/argus/config.toml"))
DATA_DIR = Path(os.environ.get("ARGUS_DATA", HOME / ".local/share/argus"))
OUT_DIR = Path(os.environ.get("ARGUS_OUT", HOME / "Argus/out"))
PKG_DIR = HOME / ".local/share/argus/pkgs"

DEFAULT_TOML = '''# Argus configuration. Delete this file to get the commented defaults back.

[model]
endpoint = "http://127.0.0.1:11435"  # Ollama server; may be another machine on the network
name = "qwen3.5:4b"                  # one model for chat, tools and screenshots
keep_alive = "5m"                    # VRAM is freed after this much inactivity
num_ctx = 16384                      # context window in tokens
temperature = 0.0                    # used for tool routing; 0 gives the same choice every time
chat_temperature = 0.6               # used for written answers
top_p = 0.9
image_edge = 1280                    # long edge of a screenshot sent to the model, in pixels

[ui]
corner = "br"                        # panel corner: tl, tr, bl, br
reduce_motion = false                # true holds the cursor and the waveform still

[voice]
input = false                        # microphone button
replies = false                      # spoken replies
stt_model = "base.en"                # base.en or small.en

[cloud]
fallback = true                      # offer (never send automatically) to forward hard tasks
claude_url = "https://api.anthropic.com/v1/messages"
claude_model = "claude-sonnet-5-5"
chatgpt_url = "https://api.openai.com/v1/chat/completions"
chatgpt_model = "gpt-5"
gemini_url = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
gemini_model = "gemini-2.5-pro"

[web]
searx_url = ""                       # address of a SearXNG server for full web search; empty uses open sources

[permissions]
screen = true                        # take screenshots
input = true                         # control mouse and keyboard
files = true                         # search, open and create files under the home directory
web = true                           # web search and page fetches

[limits]
steps = 8                            # tool calls per request
control_steps = 60                   # actions per device-control task
watch_seconds = 600                  # longest time to watch a video on the screen
step_timeout = 60                    # seconds per step
'''


def load() -> dict[str, Any]:
    """Return the defaults overlaid with the user's file. The first run writes the commented defaults."""
    defaults = tomllib.loads(DEFAULT_TOML)
    if not CONFIG_PATH.exists():
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(DEFAULT_TOML)
        return defaults
    merged = copy.deepcopy(defaults)
    for section, values in tomllib.loads(CONFIG_PATH.read_text()).items():
        merged.setdefault(section, {}).update(values)
    return merged


def save_value(section: str, key: str, value: bool | int | str) -> None:
    """Change one value in the file and keep every comment."""
    text = CONFIG_PATH.read_text() if CONFIG_PATH.exists() else DEFAULT_TOML
    if isinstance(value, bool):
        literal = "true" if value else "false"
    elif isinstance(value, int):
        literal = str(value)
    else:
        literal = '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'
    head = re.search(rf"^\[{re.escape(section)}\]\n", text, re.M)
    if not head:
        text += f"\n[{section}]\n{key} = {literal}\n"
    else:
        nxt = re.search(r"^\[", text[head.end():], re.M)
        end = head.end() + nxt.start() if nxt else len(text)
        body = text[head.end():end]
        pattern = re.compile(rf'^({re.escape(key)}\s*=\s*)("(?:[^"\\]|\\.)*"|[^\s#]+)', re.M)
        if pattern.search(body):
            body = pattern.sub(lambda m: m.group(1) + literal, body, count=1)
        else:
            body = f"{key} = {literal}\n" + body
        text = text[:head.end()] + body + text[end:]
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(text)


def socket_path() -> str:
    """Unix socket shared by the daemon, the UI process and the CLI."""
    return os.environ.get("ARGUS_SOCKET") or os.path.join(
        os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"), "argus.sock")


def binary(name: str, package: str) -> str:
    """Prefer a system binary; otherwise use the copy unpacked in ~/.local/share/argus/pkgs/<package>."""
    import shutil
    other = {"fdfind": "fd"}.get(name, name)  # Debian calls fd "fdfind". Other systems do not.
    return shutil.which(name) or shutil.which(other) or str(PKG_DIR / package / "usr/bin" / name)
