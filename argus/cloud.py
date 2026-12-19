"""Send one prompt to Claude, ChatGPT or Gemini. It is called only after the user pressed 'Send to ...'.
API keys live in the system keyring under the service name 'argus'. They are never printed or logged."""
from __future__ import annotations

import http.client
import json
import socket
from typing import Any, TYPE_CHECKING
from urllib.parse import urlparse

if TYPE_CHECKING:
    from argus.llm import StopToken

SERVICE = "argus"
PROVIDERS = {"claude": "Claude", "chatgpt": "ChatGPT", "gemini": "Gemini"}


def key_status() -> dict[str, bool]:
    """Which providers have a key. With the Secret Service this looks up the entry without reading the key itself."""
    import keyring
    status = dict.fromkeys(PROVIDERS, False)
    try:
        if type(keyring.get_keyring()).__module__.endswith("SecretService"):
            import secretstorage
            connection = secretstorage.dbus_init()
            for name in PROVIDERS:
                found = secretstorage.search_items(connection, {"service": SERVICE, "username": name})
                status[name] = next(iter(found), None) is not None
            connection.close()
        else:
            for name in PROVIDERS:
                status[name] = keyring.get_password(SERVICE, name) is not None
    except Exception:  # A locked or missing keyring means that no key can be used.
        pass
    return status


def send(provider: str, prompt: str, cfg: dict[str, Any], stop: "StopToken") -> str:
    """POST the prompt and return the reply text. STOP ends the request at once."""
    import keyring
    key = keyring.get_password(SERVICE, provider)
    if not key:
        raise ValueError(f"no key is stored for {PROVIDERS[provider]}. add one with: argus key {provider}")
    url, model = urlparse(cfg[f"{provider}_url"]), cfg[f"{provider}_model"]
    body: dict[str, Any] = {"model": model, "messages": [{"role": "user", "content": prompt}]}
    headers = {"Content-Type": "application/json"}
    if provider == "claude":
        body["max_tokens"] = 4096
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
    else:
        headers["Authorization"] = f"Bearer {key}"
    local = url.hostname in ("127.0.0.1", "localhost")
    if url.scheme != "https" and not local:
        raise ValueError("cloud addresses must use https")
    kind = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
    connection = kind(url.hostname or "", url.port, timeout=120)

    def abort() -> None:
        if connection.sock:
            connection.sock.shutdown(socket.SHUT_RDWR)
    stop.on_set(abort)
    try:
        stop.check()
        connection.request("POST", url.path, json.dumps(body), headers)
        response = connection.getresponse()
        reply = response.read()
    except (OSError, http.client.HTTPException) as error:
        stop.check()
        raise ValueError(f"{PROVIDERS[provider]} could not be reached: {error}") from None
    finally:
        connection.close()
    if response.status != 200:
        raise ValueError(f"{PROVIDERS[provider]} answered with status {response.status}")
    data = json.loads(reply)
    if provider == "claude":
        return "".join(block.get("text", "") for block in data["content"])
    return data["choices"][0]["message"]["content"]
