# Verify phase 6: device control, kill switch and edge indicator

All of these commands run on a private display. The real pointer and keyboard are not touched.

| Command | Expected | Failure looks like |
|---|---|---|
| `scripts/test.sh tests/test_phase6.py` | `PASS ... 23 passed` | `FAIL` and the traceback |
| `env -u PYTHONPATH .venv/bin/python scripts/live_control.py solitaire` | a list of moves, then `played solitaire: N valid card moves` in 1 to 3 minutes. N depends on the deal: when a game is stuck before 20 moves, up to two more are dealt | `(not accepted)` after many moves, or `the card table is not visible` |
| `env -u PYTHONPATH .venv/bin/python scripts/live_control.py stop` | `request ended N ms after the second Escape` with N below 200, then `stopped.` | the moves continue |
| `env -u PYTHONPATH .venv/bin/python scripts/live_control.py menu` | the Statistics window of the game is open in `end.png` | `could not finish` |

On the real desktop: open AisleRiot, type `play solitaire for me` in the Argus field, and press Escape twice to stop.

Measured on 2026-12-20:

- Solitaire: 60 of 60 card moves accepted in each of two games in the final version (limit: 60 moves per task). An earlier version had 4 of 60 wrongly counted as rejected and one crash; both causes are fixed.
- Later runs with the final prompt: 11 (one game, before re-dealing was added), 20 and 29 valid moves until no useful move was left.
- Reading cards: 31 of 31 correct in a separate check, 0.5 s per new card. One game asks the model 51 or 52 times.
- Kill switch: a drag stops 13 ms after the second Escape.

![Argus playing Solitaire](../screens/phase6-control.png)
