"""Small streaming client for the Ollama HTTP API. Standard library only."""
from __future__ import annotations

import http.client
import json
import socket
import threading
import time
from typing import Any, Iterator
from urllib.parse import urlparse


class Stopped(Exception):
    """The user pressed STOP or cancelled the request."""


class ModelError(Exception):
    """Ollama could not be reached or returned an error."""


class StopToken:
    """A flag that also runs callbacks, so blocking work ends at once instead of at its next poll."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._callbacks: list[Any] = []

    def set(self) -> None:
        with self._lock:
            self._event.set()
            callbacks, self._callbacks = self._callbacks, []
        for callback in callbacks:
            try:
                callback()
            except Exception:
                pass

    def on_set(self, callback: Any) -> None:
        with self._lock:
            if not self._event.is_set():
                self._callbacks.append(callback)
                return
        callback()

    def is_set(self) -> bool:
        return self._event.is_set()

    def wait(self, seconds: float) -> None:
        """Sleep for the given time, or raise Stopped as soon as the token is set."""
        if self._event.wait(seconds):
            raise Stopped()

    def check(self) -> None:
        if self._event.is_set():
            raise Stopped()


class Client:
    """One client per daemon. `last` holds the timing numbers of the most recent call."""

    def __init__(self, model_config: dict[str, Any]) -> None:
        self.cfg = model_config
        self.last: dict[str, float] = {}

    def _connect(self, timeout: float) -> http.client.HTTPConnection:
        url = urlparse(self.cfg["endpoint"])
        kind = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
        return kind(url.hostname or "127.0.0.1", url.port or 11434, timeout=timeout)

    def get(self, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        """One non-streaming request, for example /api/ps or /api/show."""
        conn = self._connect(10)
        try:
            conn.request("POST" if body else "GET", path, json.dumps(body) if body else None)
            return json.loads(conn.getresponse().read() or b"{}")
        except (OSError, ValueError, http.client.HTTPException) as error:
            raise ModelError(f"cannot reach the model server at {self.cfg['endpoint']}: {error}") from error
        finally:
            conn.close()

    def stream(self, messages: list[dict[str, Any]], *, schema: dict[str, Any] | None = None, think: bool = False,
               temperature: float | None = None, max_tokens: int = 1024, stop: StopToken | None = None,
               timeout: float = 180) -> Iterator[str]:
        """Yield answer text as it is generated. `schema` constrains the output to valid JSON of that shape."""
        options = {"num_ctx": self.cfg["num_ctx"], "top_p": self.cfg["top_p"], "num_predict": max_tokens,
                   "temperature": self.cfg["temperature"] if temperature is None else temperature}
        body: dict[str, Any] = {"model": self.cfg["name"], "messages": messages, "stream": True, "think": think,
                                "keep_alive": self.cfg["keep_alive"], "options": options}
        if schema:
            body["format"] = schema
        conn = self._connect(timeout)
        started, first = time.monotonic(), 0.0

        def abort() -> None:
            # Shutting the socket down makes the blocked read return now, and Ollama then stops generating.
            if conn.sock:
                conn.sock.shutdown(socket.SHUT_RDWR)

        try:
            conn.request("POST", "/api/chat", json.dumps(body), {"Content-Type": "application/json"})
            if stop:
                stop.on_set(abort)
            response = conn.getresponse()
            if response.status != 200:
                raise ModelError(response.read().decode(errors="replace")[:300])
            for line in response:
                if stop:
                    stop.check()
                chunk = json.loads(line)
                if chunk.get("error"):
                    raise ModelError(chunk["error"])
                text = chunk.get("message", {}).get("content", "")
                if text:
                    first = first or time.monotonic()
                    yield text
                if chunk.get("done"):
                    self.last = {"ttft": (first or time.monotonic()) - started,
                                 "total": time.monotonic() - started,
                                 "load": chunk.get("load_duration", 0) / 1e9,
                                 "prompt_tokens": chunk.get("prompt_eval_count", 0),
                                 "tokens": chunk.get("eval_count", 0),
                                 "tps": chunk.get("eval_count", 0) / max(chunk.get("eval_duration", 1) / 1e9, 1e-6)}
                    return
            if stop:
                stop.check()
            raise ModelError("the model server closed the connection early")
        except (OSError, ValueError, http.client.HTTPException) as error:
            if stop and stop.is_set():
                raise Stopped() from error
            raise ModelError(f"model request failed at {self.cfg['endpoint']}: {error}") from error
        finally:
            conn.close()

    def complete(self, messages: list[dict[str, Any]], **options: Any) -> str:
        return "".join(self.stream(messages, **options))
