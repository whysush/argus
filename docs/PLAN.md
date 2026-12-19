# Plan

- **Stack:** Python 3.10 daemon (standard library at idle), GTK 3 + cairo UI process, GNOME Shell extension for the taskbar field, Ollama for inference.
- **Processes:** `argus.service` (daemon) and an on-demand UI process, joined by JSON lines on `$XDG_RUNTIME_DIR/argus.sock`.
- **Model:** `qwen3.5:4b` for chat, tools and vision. `qwen3.5:2b` is the lighter comparison.

| VRAM item | Budget (MiB of 6141) |
|---|---|
| Desktop at idle (measured) | 154 |
| Weights, `qwen3.5:4b` Q4_K_M | about 3400 |
| KV cache, vision encoder, compute buffers | about 2000 |
| Headroom | about 580 |

Phases 0 to 10 run in the order given in the build prompt. Each ends with tests, `docs/verify/phase-N.md` and a commit.
