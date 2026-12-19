"""Tool registry: every capability is a Tool with a JSON schema, a permission class and a destructive flag."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, TYPE_CHECKING

if TYPE_CHECKING:
    from argus.session import Session

PERMISSIONS = ("screen", "input", "files", "web", "shell")


@dataclass
class Result:
    """`text` goes back to the model. `final` ends the request, because the tool already showed its own answer."""
    text: str
    final: bool = False
    ok: bool = True
    denied: bool = False  # The user refused it in the confirm panel. The request ends there.


@dataclass
class Tool:
    name: str
    description: str
    params: dict[str, dict[str, Any]]
    permission: str
    run: Callable[["Session", dict[str, Any]], Result]
    destructive: bool = False
    optional: tuple[str, ...] = ()
    # Builds the confirm panel's contents: chip, intro, command, affects, undo.
    preview: Callable[[dict[str, Any]], dict[str, Any]] | None = None

    def schema(self) -> dict[str, Any]:
        """JSON schema of one complete call, in the shape the agent loop parses."""
        return {"type": "object", "additionalProperties": False, "required": ["tool", "args"], "properties": {
            "tool": {"type": "string", "enum": [self.name]},
            "args": {"type": "object", "additionalProperties": False, "properties": self.params,
                     "required": [p for p in self.params if p not in self.optional]}}}


@dataclass
class Registry:
    tools: dict[str, Tool] = field(default_factory=dict)

    def add(self, tool: Tool) -> None:
        if tool.permission not in PERMISSIONS:
            raise ValueError(f"unknown permission class {tool.permission!r}")
        if tool.destructive and not tool.preview:
            raise ValueError(f"destructive tool {tool.name!r} has no confirmation preview")
        self.tools[tool.name] = tool

    def call_schema(self) -> dict[str, Any]:
        return {"anyOf": [tool.schema() for tool in self.tools.values()]}

    def describe(self) -> str:
        """The tool list as it appears in the system prompt."""
        lines = []
        for tool in self.tools.values():
            args = ", ".join(p + ("?" if p in tool.optional else "") for p in tool.params)
            lines.append(f"- {tool.name}({args}): {tool.description}")
        return "\n".join(lines)
