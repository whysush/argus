"""Installing applications and downloading files. A fake flatpak and a local web server stand in for the network."""
from __future__ import annotations

import http.server
import json
import threading

import pytest

from argus.tools import download
from argus.tools.apps import App
from helpers import ask, start

ANSWER = '{"tool": "answer", "args": {}}'


@pytest.fixture
def flatpak(box, monkeypatch):
    """Records installs in a log and knows four applications."""
    log = box / "log"
    script = box / "flatpak"
    script.write_text(f"""#!/bin/bash
if [ "$1" = search ]; then
  printf 'org.mozilla.firefox\\tFirefox\\tflathub\\norg.x.Plugin.firefox_dark\\tDark for Firefox\\tflathub\\n'
  printf 'a.b.Twin\\tTwin\\tflathub\\nc.d.Twin\\tTwin\\tflathub\\ne.f.Other\\tOther\\tsomewhere\\n'
else echo "$@" >> {log}; [ ! -e {box}/broken ] || {{ echo no network; exit 1; }}; fi
""")
    script.chmod(0o755)
    monkeypatch.setenv("PATH", str(box), prepend=":")
    monkeypatch.setattr(download, "load_apps", lambda: [App("vlc_vlc.desktop", "VLC media player", "vlc", "")])
    return log


def call(tool, **args):
    return json.dumps({"tool": tool, "args": args})


def decide(value, seen=None):
    def on_view(client, view):
        if view["state"] == "confirm":
            if seen is not None:
                seen.append(view["data"])
            client.send(cmd="answer", id=view["data"]["id"], value=value)
    return on_view


def test_install_runs_only_after_allow(flatpak):
    for value in (False, True):
        start([call("install_app", name="Firefox"), ANSWER, "ok"])
        seen = []
        ask("download firefox", decide(value, seen))
        assert seen[0]["command"].endswith("flathub org.mozilla.firefox")
        assert flatpak.exists() is value
    assert flatpak.read_text() == "install --user --noninteractive -- flathub org.mozilla.firefox\n"


def test_failed_install_is_reported(flatpak, box):
    (box / "broken").touch()
    daemon = start([call("install_app", name="firefox"), ANSWER, "ok"])
    ask("download firefox", decide(True))
    assert "was not installed: no network" in str(daemon.session.client.calls[1])


@pytest.mark.parametrize("name, message", [("vlc", "already installed"), ("twin", "which one"),
                                           ("other", "no single"), (" ", "no application name")])
def test_unclear_or_present_apps_are_not_installed(flatpak, name, message):
    with pytest.raises(ValueError, match=message):
        download.resolve(name)


class Files(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", "99" if self.path == "/short" else "5")
        if self.path == "/evil":
            self.send_header("Content-Disposition", 'attachment; filename="../../.bashrc"')
        self.end_headers()
        self.wfile.write(b"hello")

    def log_message(self, *a):
        pass


@pytest.fixture
def web(box, monkeypatch):
    monkeypatch.setattr(download, "DOWNLOADS", box / "dl")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Files)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def fetch(url, value=True):
    start([call("download_file", url=url), ANSWER, "ok"])
    ask("get it", decide(value))


def test_download_needs_allow_and_never_overwrites(web, box):
    fetch(web + "/a.txt", False)
    assert not (box / "dl").exists()
    fetch(web + "/a.txt")
    fetch(web + "/a.txt")
    assert sorted(p.name for p in (box / "dl").iterdir()) == ["a (1).txt", "a.txt"]
    assert (box / "dl/a.txt").read_text() == "hello"


def test_server_cannot_choose_the_folder_and_partial_files_are_removed(web, box):
    fetch(web + "/evil")
    fetch(web + "/short")
    assert [p.name for p in box.rglob("*") if p.is_file()] == ["bashrc"]


def test_web_permission_off_blocks_both(flatpak):
    for tool in (call("install_app", name="firefox"), call("download_file", url="http://127.0.0.1:9/x")):
        daemon = start([tool, ANSWER, "no"], permissions={"web": False})
        ask("x")
        assert "is off in settings" in str(daemon.session.client.calls[1])


def test_only_web_addresses():
    for url in ("file:///etc/passwd", "ftp://x/y", "firefox"):
        with pytest.raises(ValueError):
            download.check_url(url)
