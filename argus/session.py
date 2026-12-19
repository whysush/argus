"""One running Argus session: the conversation, the current panel view, and the questions put to the user."""
from __future__ import annotations

import contextlib
import logging
import queue
import threading
import time
from typing import Any, Callable, Iterator

from argus import agent
from argus.llm import Client, ModelError, StopToken, Stopped
from argus.registry import Registry
from argus.util import ram_text

Emit = Callable[[dict[str, Any]], None]


class Session:
    def __init__(self, cfg: dict[str, Any], registry: Registry, emit: Emit, ensure_ui: Callable[[], None]) -> None:
        self.cfg, self.registry, self.emit, self.ensure_ui = cfg, registry, emit, ensure_ui
        self.client = Client(cfg["model"])
        self.log = logging.getLogger("argus")
        self.stop_token = StopToken()
        self.finish = threading.Event()  # Ends a video session early, but still writes its summary.
        self.messages: list[dict[str, Any]] = []
        self.state: str = "thread"
        self.data: dict[str, Any] = {}
        self.busy = False
        self._lock = threading.RLock()
        self._answers: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._question_id = ""
        self._worker: threading.Thread | None = None
        self.mouth: Any = None  # An argus.voice.Mouth while a reply is read aloud.

    # ---- panel view -------------------------------------------------------------------------------------------
    def view(self) -> dict[str, Any]:
        """Everything the UI needs to draw the panel and the field."""
        name = self.cfg["model"]["name"]
        return {"state": self.state, "data": self.data, "messages": self.messages[-40:], "busy": self.busy,
                "model": name.replace(":", "-"), "quant": "q4", "ram": ram_text(),
                "online": self.state in ("web", "escalate"),
                "corner": self.cfg["ui"]["corner"], "reduce_motion": self.cfg["ui"]["reduce_motion"],
                "voice": self.cfg["voice"]["input"], "speaking": bool(self.mouth and self.mouth.speaking)}

    def show(self, state: str, **data: Any) -> None:
        with self._lock:
            self.state, self.data = state, data
        self.emit({"ev": "view", "view": self.view()})

    def update(self, **data: Any) -> None:
        with self._lock:
            self.data.update(data)
        self.emit({"ev": "view", "view": self.view()})

    def token(self, text: str) -> None:
        """Append streamed text to the current Argus message, and read it aloud when spoken replies are on."""
        if self.mouth:
            self.mouth.add(text)
        with self._lock:
            if not self.messages or self.messages[-1]["role"] != "assistant":
                self.messages.append({"role": "assistant", "text": "", "time": time.strftime("%H:%M")})
                new = True
            else:
                new = False
            self.messages[-1]["text"] += text
            if self.state == "thinking":
                self.state = "thread"
                new = True
        self.emit({"ev": "view", "view": self.view()} if new else {"ev": "token", "text": text})
        if new:
            self.emit({"ev": "token", "text": text, "included": True})

    def history(self) -> list[dict[str, str]]:
        """Finished turns, without the request that is being handled."""
        turns = [m for m in self.messages if m["text"]]
        return turns[:-1] if turns and turns[-1]["role"] == "user" else turns

    @contextlib.contextmanager
    def panel_hidden(self) -> Iterator[None]:
        """Hide the panel for a moment, so it does not cover what the screenshot should show."""
        self.emit({"ev": "capture", "on": True})
        time.sleep(0.15)
        try:
            yield
        finally:
            self.emit({"ev": "capture", "on": False})

    # ---- requests ---------------------------------------------------------------------------------------------
    def ask(self, text: str) -> bool:
        """Start a request in the background. Returns False when another one is still running."""
        text = text.strip()
        with self._lock:
            if self.busy or not text:
                return False
            self.busy = True
            self.stop_token = StopToken()
            self.messages.append({"role": "user", "text": text, "time": time.strftime("%H:%M")})
        self.show("thinking", started=time.time())
        self._worker = threading.Thread(target=self._run, args=(text,), daemon=True, name="request")
        self._worker.start()
        return True

    def hush(self) -> None:
        """Stop reading aloud."""
        if self.mouth:
            self.mouth.stop()
            self.mouth = None

    def _run(self, text: str) -> None:
        final, error = "", ""
        self.hush()
        try:
            if self.cfg["voice"]["replies"]:
                from argus import voice
                self.mouth = voice.Mouth()  # Started now, so the voice is loaded when the first sentence is ready.
            final = agent.run(self, text)
        except Stopped:
            error = "stopped."
        except ModelError as failure:
            error = str(failure)
        except Exception as failure:  # One failed request must not take the daemon down.
            self.log.exception("request failed")
            error = f"something went wrong: {failure}"
        if self.mouth:
            self.mouth.finish()
        with self._lock:
            self.busy = False
            if error:
                self.messages.append({"role": "assistant", "text": error, "time": time.strftime("%H:%M")})
            if self.state in ("thinking", "confirm", "escalate", "control", "watching") or error:
                self.state, self.data = "thread", {}
        self.emit({"ev": "view", "view": self.view()})
        self.emit({"ev": "done", "text": final or error, "ok": not error})

    def stop(self) -> None:
        """Stop the running request now. Any open question counts as a refusal. While a video is being watched, the first
        STOP ends the watching and lets the summary finish."""
        if self.state == "watching" and not self.finish.is_set():
            self.finish.set()
            return
        self.stop_token.set()
        self.hush()
        self._answers.put(("stop", None))

    # ---- questions to the user --------------------------------------------------------------------------------
    def _question(self, state: str, data: dict[str, Any]) -> Any:
        """Show a question and block until the user answers it or presses STOP."""
        while not self._answers.empty():
            self._answers.get_nowait()
        self.stop_token.check()  # STOP may have been pressed before the question opened.
        question_id = f"{state}-{time.monotonic_ns()}"
        self._question_id = question_id
        before, before_data = self.state, self.data  # During device control the control view comes back afterwards.
        self.show(state, id=question_id, **data)
        self.ensure_ui()
        try:
            while True:
                answered_id, value = self._answers.get()
                self.stop_token.check()
                if answered_id == question_id:
                    return value
        finally:
            self._question_id = ""
            if before == "control":
                self.show(before, **before_data)
            else:
                self.show("thinking", started=time.time())

    def reply(self, question_id: str, value: Any) -> bool:
        """Deliver the user's answer. It counts only for the question that is open now."""
        if not question_id or question_id != self._question_id:
            return False
        self._answers.put((question_id, value))
        return True

    def confirm(self, preview: dict[str, Any]) -> bool:
        asked = next((m for m in reversed(self.messages) if m["role"] == "user"), {"time": "", "text": ""})
        return self._question("confirm", {**preview, "asked_by": f'you, {asked["time"]}: "{asked["text"]}"'}) is True

    def choose_cloud(self, data: dict[str, Any]) -> str | None:
        """Return 'claude', 'chatgpt' or 'gemini', or None for Keep local."""
        choice = self._question("escalate", data)
        return choice if choice in ("claude", "chatgpt", "gemini") else None
