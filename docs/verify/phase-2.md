# Verify phase 2: taskbar field, panel, states

The taskbar field appears after the next login, because GNOME loads new extensions only at login. Before that, Ctrl+Space opens the panel at a computed position.

| Command | Expected | Failure looks like |
|---|---|---|
| `scripts/test.sh tests/test_phase2.py` | `PASS ... 12 passed` | `FAIL` and the traceback |
| `cd ~/argus && env -u PYTHONPATH .venv/bin/python scripts/gallery.py` then open `docs/screens/all.png` | 11 black-and-white panels that match the design PDF | missing states or colours |
| Press Ctrl+Space, type a question, press Enter | the answer streams into the panel | nothing opens: run `argus ui` in a terminal and read the message |
| Click the field in the taskbar, then click its ● cell | the panel opens, then closes | no field after login: `gnome-extensions info argus-field@local` |

`docs/screens/shell-open.png` shows the field and panel inside a private GNOME Shell with Dash to Panel.

Layout correlation with the design PDF (both images blurred by 5 px, 1.0 is identical): thread 0.88, thinking 0.90, listening 0.98, watching 0.87, controlling 1.00, web 0.83, files 0.99, created 0.93, confirm 0.98, escalate 0.99, settings 0.96. The lower numbers come from lines that wrap at a different word.
