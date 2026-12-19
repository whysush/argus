"""Offer to forward a request to a cloud model. Nothing is sent unless the user presses 'Send to ...'."""
from __future__ import annotations

from typing import Any, TYPE_CHECKING

from argus import cloud
from argus.registry import Result, Tool

if TYPE_CHECKING:
    from argus.session import Session


def payload(session: "Session") -> str:
    """The exact text that would be sent: up to four earlier messages, then the request."""
    turns = session.history()[-4:]
    request = session.messages[-1]["text"] if session.messages else ""
    parts = [f"{'User' if t['role'] == 'user' else 'Assistant'}: {t['text']}" for t in turns]
    return "\n\n".join([*parts, f"User: {request}"]) if parts else request


def escalate(session: "Session", args: dict[str, Any]) -> Result:
    if not session.cfg["cloud"]["fallback"]:
        return Result("cloud fallback is off in settings. answer as well as you can locally.", ok=False)
    text, keys = payload(session), cloud.key_status()
    choice = session.choose_cloud({
        "reason": args["reason"], "keys": keys, "payload": text,
        "selected": next((name for name, present in keys.items() if present), "claude"),
        "sends": f"sends: the text below ({len(text.encode()):,} bytes). nothing leaves this machine until you choose."})
    if not choice:
        return Result("the user chose to keep this local. answer it yourself as well as you can.", ok=False)
    try:
        reply = cloud.send(choice, text, session.cfg["cloud"], session.stop_token)
    except ValueError as error:
        return Result(str(error), ok=False)
    session.token(f"{reply}\n\n(answered by {cloud.PROVIDERS[choice]})")
    return Result(reply, final=True)


TOOLS = [Tool("escalate", "offer to send the request to Claude, ChatGPT or Gemini; only when the user asks for a cloud "
              "model, or the task is far too large or difficult for a small local model, such as refactoring a whole "
              "codebase", {"reason": {"type": "string", "description": "one sentence for the user"}}, "web", escalate)]
