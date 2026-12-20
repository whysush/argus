"""The design PDF's example content for every state. Used by the tests and by scripts/gallery.py."""
from __future__ import annotations

import time
from typing import Any


def said(role: str, text: str, at: str = "") -> dict[str, str]:
    return {"role": role, "text": text, "time": at}


THREAD = [said("user", "what's eating my ram?", "00:12"),
          said("assistant", "firefox is using 2.1 GB across 14 tabs; code is at 1.4 GB. 9 tabs haven't been touched in 2 "
               "days. close them?"), said("user", "yes, keep the docs tabs", "00:13"),
          said("assistant", "closed 6 tabs, kept 3 docs tabs. freed 840 MB. ram is now 6.1 / 16 GB.")]


def views() -> dict[str, dict[str, Any]]:
    now = time.time()
    states: dict[str, tuple[list[dict[str, str]], dict[str, Any]]] = {
        "thread": (THREAD, {}),
        "thinking": ([said("user", "summarise my unread mail", "00:14"),
                      said("assistant", "3 unread. your landlord asks when december rent will come in; the other two are "
                           "newsletters."), said("user", "draft a reply: i'll pay on the 5th", "00:15")],
                     {"started": now - 1.8}),
        "listening": ([], {"started": now - 4, "partial": "open the pdf i downloaded yester",
                           "levels": [1, 3, 5, 6, 3, 1, 1, 0, 2, 4, 3, 1, 3, 5, 6, 6, 3, 0, 2, 2, 1, 2]}),
        "watching": ([], {"title": "summarising YouTube video…", "started": now - 41, "progress": 0.62,
                          "source": "youtube.com · lecture 7: model predictive control · 48:12",
                          "progress_text": "62% · 29:40 / 48:12", "mode": "captions + frames",
                          "notes": ["mpc re-solves a finite-horizon problem every step",
                                    "only the first input of each plan is applied",
                                    "constraints go straight into the optimiser"]}),
        "control": ([], {"task": "playing Solitaire", "detail": "aisleriot · klondike · move 23", "started": now - 137,
                         "steps": [{"text": "opened aisleriot"}, {"text": "dealt a new game"}, {"text": "7♠ → 8♥"},
                                   {"text": "A♦ → foundation"}, {"text": "scanning tableau", "done": False}]}),
        "web": ([said("user", "how does nucleus sampling work?", "00:15"),
                 said("assistant", "it keeps the smallest set of tokens whose probabilities add up to p (say 0.9), "
                      "renormalises, and samples from that set [1]. the set grows when the model is unsure and shrinks "
                      "when it is confident, unlike top-k's fixed size [2][3].")],
                {"sources": [{"n": 1, "site": "arxiv.org", "title": "the curious case of neural text degeneration", "url": "https://arxiv.org"},
                             {"n": 2, "site": "huggingface.co", "title": "how to generate text: decoding methods", "url": "https://huggingface.co"},
                             {"n": 3, "site": "en.wikipedia.org", "title": "top-p sampling", "url": "https://en.wikipedia.org"}]}),
        "files": ([], {"query": "pid gains", "folder": "~/", "searched": 1204, "seconds": 0.21, "selected": 0, "rows": [
            {"path": "/h/pid_tuning.md", "name": "pid_tuning.md", "folder": "~/notes/mh5101/", "line": 42,
             "text": "kp = 1.8  # pid gains from step test", "start": 12, "end": 21},
            {"path": "/h/servo.yaml", "name": "servo.yaml", "folder": "~/projects/pan-tilt/config/", "line": 7,
             "text": "# pid gains for pan axis", "start": 2, "end": 11},
            {"path": "/h/lab-report-3.docx", "name": "lab-report-3.docx", "folder": "~/Documents/", "line": 4,
             "text": "table 2: PID gains after tuning", "start": 9, "end": 18}]}),
        "created": ([said("user", "write a short piece about cats and save it as a doc", "00:15"),
                     said("assistant", "done. 412 words, saved to Documents.")],
                    {"name": "cats.docx", "path": "/h/cats.docx", "folder": "~/Documents/", "size": "12 KB", "kind": "docx"}),
        "confirm": ([], {"id": "x", "chip": "RUN", "intro": "argus wants to run this command in ~/Downloads:",
                         "command": "rm -v ~/Downloads/*.part", "affects": "14 files · 2.3 GB", "undo": "not possible",
                         "asked_by": 'you, 00:15: "clear failed downloads"'}),
        "escalate": ([], {"id": "x", "selected": "claude", "keys": {"claude": True, "chatgpt": True, "gemini": False},
                          "reason": "refactoring 3 files in ~/argus/agent (1,840 lines) needs more context than the local "
                                    "model's 32k window.",
                          "sends": "sends: prompt + 3 files (61 KB). nothing leaves this machine until you choose."}),
        "settings": ([], {"model": "qwen3.5:4b", "apps_known": 64, "apps_total": 90, "learning": False, "cloud": True, "voice_input": True, "spoken_replies": False,
                          "corner": "br", "start_on_login": True, "perm_screen": True, "perm_input": True,
                          "perm_files": True, "perm_web": False})}
    return {state: {"state": state, "messages": messages, "data": data, "busy": False, "model": "qwen3.5-4b",
                    "quant": "q4", "online": state in ("web", "escalate"), "corner": "br", "reduce_motion": True,
                    "voice": True} for state, (messages, data) in states.items()}
