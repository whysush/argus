"""Load the model, then print speed, VRAM and a routing sample. Usage: smoke.py [endpoint] [model]"""
import json, subprocess, sys
sys.path.insert(0, ".")
from argus import config
from argus.llm import Client
from argus.agent import router_messages
from argus.registry import Registry
from argus.tools import apps, files, shell
cfg = config.load()["model"]
if len(sys.argv) > 1: cfg["endpoint"] = sys.argv[1]
if len(sys.argv) > 2: cfg["name"] = sys.argv[2]
c, r = Client(cfg), Registry()
for m in (apps, files, shell):
    for t in m.TOOLS: r.add(t)
print(c.complete([{"role": "user", "content": "Say hello in five words."}])[:80], c.last)
for q in ("open firefox", "what's eating my ram?", "find the file with the word 'dawg' in it", "delete ~/Downloads/a.txt"):
    print(q, "->", c.complete(router_messages(r, [], q, []), schema=r.call_schema()), {k: round(v, 2) for k, v in c.last.items()})
print(subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader"], capture_output=True, text=True).stdout.strip())
print([(m["name"], m["size"] >> 20, m["size_vram"] >> 20) for m in c.get("/api/ps")["models"]])
