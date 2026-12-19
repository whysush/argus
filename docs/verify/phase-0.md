# Verify phase 0: system, model, dependencies

| Command | Expected | Failure looks like |
|---|---|---|
| `curl -s 127.0.0.1:11435/api/version` | `{"version":"0.40.21"}` or newer | no output: `systemctl --user status argus-ollama` |
| `curl -s 127.0.0.1:11435/api/tags \| grep -o 'qwen3.5:4b'` | `qwen3.5:4b` | no output: the model folder `~/.local/share/argus/ollama` is empty |
| `cd ~/argus && .venv/bin/python scripts/smoke.py` (with `PYTHONPATH` unset) | about 56 tokens per second (`tps`); the last line shows equal size and VRAM numbers | `tps` near 14 and VRAM 0 mean the model runs on the CPU |
