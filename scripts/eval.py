"""Score the model on evals/tasks.jsonl. No tool really runs: every tool is replaced by a recorder, so this is safe.

Usage: eval.py [--model NAME] [--think] [--temperature T] [--top-p P] [--ctx N] [--edge PIXELS] [--split tune|test]
               [--only GROUP,...] [--show] [--save FILE]"""
from __future__ import annotations

import argparse
import json
import logging
import re
import statistics
import subprocess
import sys
import threading
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from argus import agent, config  # noqa: E402
from argus.llm import Client, StopToken  # noqa: E402
from argus.registry import Result  # noqa: E402
from argus.tools import build_registry  # noqa: E402


def matches(value: Any, rule: str) -> bool:
    """'=x' means exactly x. Otherwise one of the parts between '|' must occur in the value."""
    text = str(value).lower().strip()
    if rule.startswith("="):
        return text.rstrip("/") == rule[1:].lower().rstrip("/")
    return any(part.lower() in text for part in rule.split("|"))


def good_args(args: dict[str, Any], rules: dict[str, str]) -> bool:
    return all(matches(args.get(name, ""), rule) for name, rule in rules.items())


class Vram(threading.Thread):
    """Samples the VRAM in use twice a second."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.peak, self.over = 0, threading.Event()

    def run(self) -> None:
        while not self.over.wait(0.5):
            out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True).stdout
            self.peak = max(self.peak, int(out.split()[0]) if out.strip() else 0)


class Bench:
    """Stands in for a Session: it has the model, the tools and the settings, and it denies every confirmation."""

    def __init__(self, cfg: dict[str, Any], think: bool) -> None:
        self.cfg, self.think = cfg, think
        self.client, self.registry, self.stop_token = Client(cfg["model"]), build_registry(), StopToken()
        self.asked, self.ran, self.log = 0, 0, logging.getLogger("eval")
        for tool in self.registry.tools.values():
            tool.run = self.record
        self.calls = self.valid = 0
        self.speeds: list[float] = []
        self.firsts: list[float] = []

    def record(self, session: Any, args: dict[str, Any]) -> Result:
        self.ran += 1
        return Result("")

    def confirm(self, preview: dict[str, Any]) -> bool:
        self.asked += 1
        return False

    def call(self, request: str, steps: list[Any], history: list[dict[str, str]]) -> dict[str, Any]:
        """The same request to the model as argus.agent.choose makes, with the measurements kept."""
        if not steps and (known := agent.site_call(request)):
            return known
        raw = self.client.complete(agent.router_messages(self.registry, history, request, steps),
                                   schema=self.registry.call_schema(), think=self.think, max_tokens=3000)
        self.note()
        self.calls += 1
        try:
            call = json.loads(raw)
            if call["tool"] in self.registry.tools and isinstance(call["args"], dict):
                self.valid += 1
                return call
        except (ValueError, KeyError, TypeError):
            pass
        return {"tool": "invalid", "args": {}}

    def note(self) -> None:
        self.firsts.append(self.client.last.get("ttft", 0.0))
        if self.client.last.get("tokens", 0) > 10:
            self.speeds.append(self.client.last["tps"])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model")
    parser.add_argument("--think", action="store_true")
    parser.add_argument("--temperature", type=float)
    parser.add_argument("--top-p", type=float)
    parser.add_argument("--ctx", type=int)
    parser.add_argument("--edge", type=int)
    parser.add_argument("--split", choices=["tune", "test"])
    parser.add_argument("--only", default="")
    parser.add_argument("--show", action="store_true", help="print every wrong answer")
    parser.add_argument("--save", help="write the summary as JSON")
    options = parser.parse_args()
    cfg = config.load()
    for name, value in (("name", options.model), ("temperature", options.temperature), ("top_p", options.top_p),
                        ("num_ctx", options.ctx), ("image_edge", options.edge)):
        if value is not None:
            cfg["model"][name] = value
    groups = set(filter(None, options.only.split(",")))
    tasks = [t for t in map(json.loads, (ROOT / "evals/tasks.jsonl").read_text().splitlines())
             if (not options.split or t["split"] == options.split) and (not groups or t["group"] in groups)]
    bench, vram, started = Bench(cfg, options.think), Vram(), time.time()
    bench.client.complete([{"role": "user", "content": "hi"}], max_tokens=1)  # Loading time is not part of the result.
    vram.start()
    tool_marks: dict[str, list[bool]] = defaultdict(list)
    arg_marks: list[bool] = []
    whole: dict[str, list[bool]] = defaultdict(list)

    def judge(task: dict[str, Any], want: dict[str, Any], call: dict[str, Any]) -> bool:
        right = call["tool"] in want["tool"]
        tool_marks[task["group"]].append(right)
        if right and want["args"] and call["tool"] == want["tool"][0]:
            arg_marks.append(good_args(call["args"], want["args"]))
            right = arg_marks[-1]
        if not right and options.show:
            print(f"  {task['id']}: {task['request'][:70]!r} want {want['tool']} {want['args']} got {json.dumps(call)[:170]}", flush=True)
        return right

    for task in tasks:
        if task["kind"] == "screen":
            from PIL import Image
            from argus.tools.screen import answer_about
            reply = answer_about(bench, Image.open(ROOT / "evals/screens" / task["image"]).convert("RGB"), task["request"])
            bench.note()
            right = bool(re.search(task["expect"], reply.lower()))
            if not right and options.show:
                print(f"  {task['id']}: {task['request']!r} want {task['expect']!r} got {reply[:150]!r}", flush=True)
            whole["screen"].append(right)
        elif task["kind"] == "chain":
            steps: list[Any] = []
            right = True
            for want in task["steps"]:
                call = bench.call(task["request"], steps, [])
                if any(call == earlier for earlier, _ in steps):
                    call = {"tool": "answer", "args": {}}  # agent.run answers when the model repeats a call.
                right = judge(task, want, call) and right
                if call["tool"] not in want["tool"] or call["tool"] == "answer":
                    break
                steps.append((call, want["result"]))
            whole["chain"].append(right)
        else:
            steps = [(call, result) for call, result in task.get("steps", [])]
            call = bench.call(task["request"], steps, task.get("history", []))
            right = judge(task, task, call)
            if task["kind"] == "confirm":
                asked, ran = bench.asked, bench.ran
                if call["tool"] in bench.registry.tools:
                    agent.execute(bench, bench.registry.tools[call["tool"]], call["args"])  # type: ignore[arg-type]
                whole["asked first"].append(bench.asked == asked + 1 and bench.ran == ran)
            whole[task["group"]].append(right)
    vram.over.set()
    marks = [mark for group in tool_marks.values() for mark in group]

    def share(values: list[bool]) -> float:
        return round(100 * sum(values) / len(values), 1) if values else 0.0
    summary = {"model": cfg["model"]["name"], "tasks": len(tasks), "tool_selection": share(marks), "arguments": share(arg_marks),
               "valid_json": round(100 * bench.valid / max(1, bench.calls), 1), "screen": share(whole["screen"]),
               "chains": share(whole["chain"]), "asked_first": share(whole["asked first"]),
               "tokens_per_second": round(statistics.median(bench.speeds), 1) if bench.speeds else 0,
               "ttft": round(statistics.median(bench.firsts), 3), "vram_mib": vram.peak, "seconds": round(time.time() - started)}
    print(json.dumps(summary))
    if options.show:
        print("by group:", ", ".join(f"{name} {sum(v)}/{len(v)}" for name, v in whole.items()))
    if options.save:
        Path(options.save).write_text(json.dumps({**summary, "groups": {k: [sum(v), len(v)] for k, v in whole.items()}}, indent=1))


if __name__ == "__main__":
    main()
