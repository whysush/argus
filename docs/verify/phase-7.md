# Verify phase 7: documents and posters

| Command | Expected | Failure looks like |
|---|---|---|
| `scripts/test.sh tests/test_phase7.py` | `PASS ... 5 passed` | `FAIL` and the traceback |
| `argus chat "write an essay about cats and save it as cats.docx"` | `created ~/Argus/out/cats.docx with N words` in about 12 s. If the file exists, the new one is `cats-2.docx` | `create_document failed` |
| `argus chat "make a poster for our open evening on Friday at 18:00 in lab B12, call it robotics-poster"` | a PNG (1080 x 1440) and a one-page PDF in `~/Argus/out` | `create_poster failed` |
| `env -u PYTHONPATH .venv/bin/python scripts/live_open.py ~/Argus/out/*` | one window title per file, then `PASS`. It uses the same command as the Open button, on a private display | `FAIL: no window for ...` |

In the panel, the file card shows Open and Show in folder.
