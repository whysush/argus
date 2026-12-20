# Verify phase 10: evaluation, tuning, offline use and idle cost

| Command | Expected | Failure looks like |
|---|---|---|
| `scripts/test.sh` | eleven lines that start with `PASS`, about 30 s | `FAIL` and the traceback |
| `argus eval` | `"tool_selection": 96.2` (or close to it), `"valid_json": 100.0`, in under 3 minutes. No tool really runs | a value below 95 |
| `argus eval --split test --show` | the held-out half, with every wrong answer listed | |
| `scripts/offline_test.sh` | `network: blocked`, then five lines with `PASS`. It unloads the model first | `FAIL` or `the network is reachable` |
| `scripts/idle.sh` | daemon below 150 MB and about 0% CPU over 60 s | higher values |

The tasks are in `evals/tasks.jsonl` (219). The scores of each model are in `evals/*.json`. `scripts/eval_screens.py` takes the pictures of real applications again.
