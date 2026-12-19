"""Builds the registry. Heavy libraries are imported inside the tools, not here."""
from __future__ import annotations

from argus.registry import Registry, Result, Tool


def build_registry() -> Registry:
    from argus.tools import apps, control, create, download, escalate, files, screen, shell, web
    registry = Registry()
    registry.add(Tool("answer", "reply in text; no action on the computer", {}, "shell",
                      lambda session, args: Result("")))
    for module in (apps, download, files, shell, screen, web, control, create, escalate):
        for tool in module.TOOLS:
            registry.add(tool)
    return registry
