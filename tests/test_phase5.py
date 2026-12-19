"""Phase 5: screenshots and video notes. The model is scripted; scripts/live_screen.py uses the real one."""
from __future__ import annotations

import base64
import io
import json
import subprocess
import time

import pytest

from argus import browser
from argus.tools import screen
from helpers import ask, start

NOTE = json.dumps({"new": True, "note": "a note"})


@pytest.mark.parametrize("url,expected", [("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=3", "dQw4w9WgXcQ"),
                                          ("https://youtu.be/dQw4w9WgXcQ?si=x", "dQw4w9WgXcQ"), ("https://example.org", "")])
def test_video_id(url, expected):
    assert screen.video_id(url) == expected


def test_screenshot_is_downscaled_and_sent(display):
    from PIL import Image
    start_replies = ['{"tool": "look_at_screen", "args": {"question": "what is this?"}}', "a black screen."]
    daemon = start(start_replies, model={"image_edge": 1024})
    assert ask("what is on my screen?")["text"] == "a black screen."
    image = daemon.session.client.calls[-1][0][-1]["images"][0]
    assert Image.open(io.BytesIO(base64.b64decode(image))).size == (1024, 576)


def test_screen_permission_is_respected(display, monkeypatch):
    monkeypatch.setattr(screen, "grab", lambda *a: pytest.fail("no screenshot may be taken"))
    start(['{"tool": "look_at_screen", "args": {"question": "x"}}', '{"tool": "answer", "args": {}}', "off."], permissions={"screen": False})
    assert ask("look")["text"] == "off."


def test_transcript_path(monkeypatch, display):
    monkeypatch.setattr(browser, "online", lambda host="": True)
    monkeypatch.setattr(screen, "transcript", lambda identifier: [(i * 5.0, f"line {i}") for i in range(80)])
    daemon = start(['{"tool": "summarize_video", "args": {"url": "https://youtu.be/dQw4w9WgXcQ"}}', *[NOTE] * 8, "summary."])
    states = []
    event = ask("summarise it", lambda c, v: states.append((v["state"], v["data"].get("progress"), v["data"].get("mode"))))
    assert event["text"] == "summary." and len(daemon.session.client.calls) == 10
    assert ("watching", 1.0, "captions") in states


def test_frame_path_and_early_finish(monkeypatch, display):
    monkeypatch.setattr(browser, "online", lambda host="": False)
    start(['{"tool": "summarize_video", "args": {}}', NOTE, "summary."], limits={"watch_seconds": 30})
    began = time.monotonic()
    event = ask("summarise what is playing", lambda c, v: c.send(cmd="stop") if v["data"].get("notes") else None)
    assert event["text"] == "summary." and event["ok"] and time.monotonic() - began < 8


def test_still_picture_is_not_described_twice(monkeypatch, display):
    monkeypatch.setattr(browser, "online", lambda host="": False)
    daemon = start(['{"tool": "summarize_video", "args": {}}', NOTE, "summary."], limits={"watch_seconds": 9})
    assert ask("summarise what is playing")["text"] == "summary."
    assert len(daemon.session.client.calls) == 3


def test_link_in_the_request_never_falls_back_to_the_screen(monkeypatch, display):
    monkeypatch.setattr(browser, "online", lambda host="": True)
    monkeypatch.setattr(screen, "transcript", lambda identifier: [])
    monkeypatch.setattr(screen, "grab", lambda *a: pytest.fail("the screen must not be watched"))
    start(['{"tool": "summarize_video", "args": {}}', '{"tool": "answer", "args": {}}', "no captions."])
    assert ask("summarise https://youtu.be/dQw4w9WgXcQ")["text"] == "no captions."
