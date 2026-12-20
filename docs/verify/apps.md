# Verify: control of any program, and learning

| Command | Expected | Failure looks like |
|---|---|---|
| `scripts/test.sh tests/test_apps.py` | `PASS ... 30 passed` in about 15 s | `FAIL` and the traceback |
| `argus check` | lines that start with `ok`, and what is missing on this computer | `note` and what to install |
| `argus learn` | one line per program, then `learned 90 programs in 432 s`. The second run takes seconds and ends with `every program is known already` | the same program is learned at each run |
| `argus learn krita` | `Krita: 477 controls, 8 tasks` | `learned when you first use it` with the reason |
| `scripts/eval_apps.py` | about 8 minutes, 24 tasks in 17 programs on hidden desktops, `21 of 24 tasks done` (changes by a few from run to run) | a task with `"good": false` and `"said": "finished..."`, which is a false claim |
| `scripts/eval_apps.py gedit -v` | the same for the tasks with that word in their name, with every step | |

`scripts/eval_apps.py` measures from outside, by files and by the programs' own controls. The ten tasks that begin with `new-` were written after the loop worked. Their first result was 6 of 10. I then fixed general mistakes that they showed, so they are no longer unseen.

The tests prove that:

- a document is edited and saved by its controls, and replacing its text asks first,
- "done" without visible proof is refused,
- programs of another desktop are never touched, and password fields are neither read nor filled in,
- programs on the hidden desktop cannot write to the real home folder, see `/run` or use the network.
