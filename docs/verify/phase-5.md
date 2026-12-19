# Verify phase 5: screen questions and video summaries

| Command | Expected | Failure looks like |
|---|---|---|
| `scripts/test.sh tests/test_phase5.py` | `PASS ... 9 passed` | `FAIL` and the traceback |
| `argus chat "what is on my screen?"` | a short, correct description | `permission 'screen' is off` |
| `argus chat "summarise this video https://www.youtube.com/watch?v=aircAruvnKk"` | a summary about neural networks in about 20 s | a message that the captions could not be read |
| `env -u PYTHONPATH .venv/bin/python scripts/live_frames.py` | three notes about honey bees, then a summary | an empty note list |
| `env -u PYTHONPATH .venv/bin/python scripts/live_screen.py` | at least 7 of 8 correct at every image size | fewer correct answers |

Measured on 2026-12-20: 1024 px 8/8, 1280 px 7/8 with 0.82 s to the first token, 1600 px 8/8 with 1.37 s. VRAM in use: 4069, 4081 and 4100 MiB.
