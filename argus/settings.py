"""Settings shown in the panel, and the code that applies a change."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from argus import config

# Panel key -> (config section, config key). Only these keys can be changed from the panel.
KEYS: dict[str, tuple[str, str]] = {
    "model": ("model", "name"), "cloud": ("cloud", "fallback"), "voice_input": ("voice", "input"),
    "spoken_replies": ("voice", "replies"), "corner": ("ui", "corner"),
    "perm_screen": ("permissions", "screen"), "perm_input": ("permissions", "input"),
    "perm_files": ("permissions", "files"), "perm_web": ("permissions", "web")}
UNIT = Path.home() / ".config/systemd/user/argus.service"
WANTS = Path.home() / ".config/systemd/user/default.target.wants/argus.service"


def settings_view(cfg: dict[str, Any]) -> dict[str, Any]:
    values = {key: cfg[section][name] for key, (section, name) in KEYS.items()}
    from argus.learn import counts
    known = counts()
    return {**values, "apps_known": known["known"], "apps_total": known["total"], "start_on_login": WANTS.is_symlink()}


def installed_models(cfg: dict[str, Any]) -> list[str]:
    from argus.llm import Client, ModelError
    try:
        return sorted(m["name"] for m in Client(cfg["model"]).get("/api/tags").get("models", []))
    except ModelError:
        return []


def apply(cfg: dict[str, Any], key: str, value: Any) -> None:
    """Change one setting in memory and on disk. `model` moves to the next installed model."""
    if key == "start_on_login":
        if value and UNIT.exists():
            WANTS.parent.mkdir(parents=True, exist_ok=True)
            if not WANTS.is_symlink():
                WANTS.symlink_to(UNIT)
        elif not value and WANTS.is_symlink():
            WANTS.unlink()
        return
    if key not in KEYS:
        raise ValueError(f"unknown setting {key!r}")
    section, name = KEYS[key]
    if key == "model" and value == "next":
        models = installed_models(cfg)
        if not models:
            return
        current = cfg["model"]["name"]
        value = models[(models.index(current) + 1) % len(models)] if current in models else models[0]
    if key == "corner" and value not in ("tl", "tr", "bl", "br"):
        raise ValueError("corner must be tl, tr, bl or br")
    if isinstance(cfg[section][name], bool) and not isinstance(value, bool):
        raise ValueError(f"{key} must be true or false")
    cfg[section][name] = value
    if key == "perm_input" and not value:
        from argus.operate import disconnect
        disconnect()
    config.save_value(section, name, value)
