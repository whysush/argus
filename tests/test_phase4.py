"""Phase 4: every [n] maps to a fetched page, and a missing network is reported cleanly."""
from __future__ import annotations

import http.server
import json
import re
import threading

import pytest

from argus import browser
from argus.tools import web
from helpers import ask, start

PAGES = {"/a": "The Zorblax tower was finished in 1931 and is 381 metres tall, according to the city records office.",
         "/b": "Engineers measured the Zorblax tower again in 2019 and confirmed the height of 381 metres in their report."}


@pytest.fixture(scope="module")
def site():
    class Pages(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            found = self.path in PAGES
            self.send_response(200 if found else 404)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            text = PAGES.get(self.path, "missing")
            self.wfile.write(f"<title>page {self.path}</title><nav>menu menu</nav><main><p>{text}</p><p>{text[::-1]}</p>"
                             f"<p>{'filler words to make the page long enough. ' * 4}</p></main>".encode())

        def log_message(self, *args):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"


def test_citations_map_to_fetched_pages(site, monkeypatch):
    def found(query, searx_url=""):
        return [{"title": "gone", "url": site + "/missing"}, {"title": "a", "url": site + "/a"}, {"title": "b", "url": site + "/b"}]
    monkeypatch.setattr(browser, "search", found)
    monkeypatch.setattr(browser, "online", lambda host="": True)
    reply = {"sentences": [{"text": "The tower is 381 metres tall [7].", "sources": [2, 1]}, {"text": "It is from 1931", "sources": [1]},
                           {"text": "This has no valid source.", "sources": [9]}]}
    daemon = start(['{"tool": "web_search", "args": {"query": "zorblax tower height"}}', json.dumps(reply)])
    text = ask("how tall is it?")["text"].split("\n\nsources:")[0]
    assert text == "The tower is 381 metres tall [2][1]. It is from 1931 [1]."
    sources = {s["n"]: s["url"] for s in daemon.session.data["sources"]}
    assert daemon.session.state == "web" and sources == {1: site + "/b", 2: site + "/a"}  # Page b shares more words.
    assert {int(n) for n in re.findall(r"\[(\d+)\]", text)} <= set(sources)


def test_offline_is_reported(monkeypatch):
    monkeypatch.setattr(browser, "online", lambda host="": False)
    daemon = start(['{"tool": "web_search", "args": {"query": "x"}}', '{"tool": "answer", "args": {}}', "the web is unavailable."])
    ask("search x")
    prompt = daemon.session.client.calls[-1][0][-1]["content"]
    assert browser.OFFLINE in prompt


def test_permission_off_means_no_request(monkeypatch):
    monkeypatch.setattr(browser, "run", lambda *a: pytest.fail("the browser must not start"))
    start(['{"tool": "web_search", "args": {"query": "x"}}', '{"tool": "answer", "args": {}}', "web is off."], permissions={"web": False})
    assert ask("search x")["text"] == "web is off."


def test_excerpt_keeps_relevant_paragraphs():
    text = "\n".join(["cookies and privacy notice for all of our visitors here"] * 30 + ["the zorblax tower height is 381 metres in total today"])
    assert "381" in web.excerpt(text, "zorblax tower height", 300)
