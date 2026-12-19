"""The agent loop: choose one tool call at a time, run it, observe the result, then answer."""
from __future__ import annotations

import json
import os
import time
from typing import Any, TYPE_CHECKING

from argus.llm import ModelError
from argus.registry import Registry, Result, Tool

if TYPE_CHECKING:
    from argus.session import Session

ROUTER_PROMPT = """You are Argus, an assistant that controls a Linux desktop. Choose the next tool call.
Reply with one JSON object: {{"tool": name, "args": {{...}}}}.

Tools:
{tools}

Rules:
- Use "answer" for conversation, explanations, writing shown in chat, maths, and general knowledge.
- Use a tool only when the request needs this computer, the screen, files or the web.
- Destructive tools are safe to choose: the user is always asked to confirm first. Never choose "answer" to ask for permission.
- Do only what the user asked. Once the results in the conversation complete the request, choose "answer".
- For a request with several steps, choose the first step that is not done yet.
- Copy file names, paths, commands and quoted words exactly as given. Use paths from earlier results in full.
Home directory: {home}. Date: {date}."""

CHAT_PROMPT = """You are Argus, a concise assistant on the user's Linux desktop. Answer directly in plain text,
without headings or tables. Keep it short unless the user asks for detail. Tool results show what
you, Argus, have just done on this computer: report them as your own actions, and never claim an action that no result shows. Date: {date}."""

HARD_WORDS = ("prove", "step by step", "puzzle", "derive", "solve", "how many", "riddle", "optimise", "optimize")


def needs_thinking(text: str) -> bool:
    """Thinking is slow, so it is used only for requests that look like multi-step reasoning."""
    low = text.lower()
    return len(text) > 40 and any(word in low for word in HARD_WORDS)


def router_messages(registry: Registry, history: list[dict[str, str]], request: str,
                    steps: list[tuple[dict[str, Any], str]]) -> list[dict[str, Any]]:
    """Build the routing conversation: system prompt, recent chat, the request, then each call with its result."""
    system = ROUTER_PROMPT.format(tools=registry.describe(), home=os.path.expanduser("~"),
                                  date=time.strftime("%A %d %B %Y"))
    messages: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for turn in history[-6:]:
        messages.append({"role": turn["role"], "content": turn["text"][:600]})
    messages.append({"role": "user", "content": request})
    for call, observation in steps:
        messages.append({"role": "assistant", "content": json.dumps(call)})
        messages.append({"role": "user", "content": f"Result of {call['tool']}: {observation[:1800]}\n"
                                                    f"Original request: {request}\nChoose the next tool call."})
    return messages


def choose(session: "Session", request: str, steps: list[tuple[dict[str, Any], str]]) -> dict[str, Any]:
    """Ask the model for the next call. The JSON schema guarantees a known tool name and argument names."""
    raw = session.client.complete(router_messages(session.registry, session.history(), request, steps),
                                  schema=session.registry.call_schema(), think=False, max_tokens=1500,
                                  stop=session.stop_token, timeout=session.cfg["limits"]["step_timeout"])
    try:
        call = json.loads(raw)
        if call["tool"] in session.registry.tools and isinstance(call["args"], dict):
            return call
    except (ValueError, KeyError, TypeError):
        pass
    raise ModelError("the model returned an incomplete tool call")


def execute(session: "Session", tool: Tool, args: dict[str, Any]) -> Result:
    """Check the permission, ask for confirmation when the tool is destructive, then run it."""
    if tool.permission != "shell" and not session.cfg["permissions"].get(tool.permission, False):
        return Result(f"permission '{tool.permission}' is off in settings, so {tool.name} did not run.", ok=False)
    try:
        if tool.destructive:
            assert tool.preview is not None
            if not session.confirm(tool.preview(args)):
                return Result("the user denied this action. it did not run.", ok=False)
        session.stop_token.check()
        return tool.run(session, args)
    except (OSError, ValueError, RuntimeError) as error:
        session.log.warning("tool %s failed: %s", tool.name, error)
        return Result(f"{tool.name} failed: {error}", ok=False)


def answer(session: "Session", request: str, steps: list[tuple[dict[str, Any], str]]) -> str:
    """Stream the written reply into the thread."""
    messages: list[dict[str, Any]] = [{"role": "system",
                                       "content": CHAT_PROMPT.format(date=time.strftime("%A %d %B %Y"))}]
    for turn in session.history()[-8:]:
        messages.append({"role": turn["role"], "content": turn["text"][:2000]})
    content = request
    if steps:
        content += "\n\nTool results:\n" + "\n".join(f"{c['tool']}: {o[:3000]}" for c, o in steps)
    messages.append({"role": "user", "content": content})
    think = not steps and needs_thinking(request)
    pieces = []
    for piece in session.client.stream(messages, think=think, temperature=session.cfg["model"]["chat_temperature"],
                                       max_tokens=3000 if think else 1200, stop=session.stop_token):
        pieces.append(piece)
        session.token(piece)
    return "".join(pieces)


def run(session: "Session", request: str) -> str:
    """Handle one request from start to finish and return the final text."""
    steps: list[tuple[dict[str, Any], str]] = []
    # About 3.5 characters make one token. Part of the window is needed for the tool list and the answer.
    if len(request) / 3.5 > session.cfg["model"]["num_ctx"] - 2500 and "escalate" in session.registry.tools:
        result = execute(session, session.registry.tools["escalate"], {
            "reason": f"this request is about {len(request) / 3500:.0f}k tokens long, more than the local model's "
                      f"{session.cfg['model']['num_ctx'] // 1024}k window can hold."})
        if result.final:
            return result.text
        request = request[:int((session.cfg["model"]["num_ctx"] - 3000) * 3)]
    for _ in range(session.cfg["limits"]["steps"]):
        session.stop_token.check()
        call = choose(session, request, steps)
        session.log.info("tool=%s", call["tool"])
        if call["tool"] == "answer":
            break
        if any(call == earlier for earlier, _ in steps):
            break  # The same call again would change nothing.
        result = execute(session, session.registry.tools[call["tool"]], call["args"])
        steps.append((call, result.text))
        if result.final:
            return result.text
    return answer(session, request, steps)
