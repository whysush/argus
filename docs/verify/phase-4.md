# Verify phase 4: web answers

| Command | Expected | Failure looks like |
|---|---|---|
| `scripts/test.sh tests/test_phase4.py` | `PASS ... 4 passed` | `FAIL` and the traceback |
| `argus chat "search the web: latest stable Linux kernel"` | an answer in about 10 s where every sentence ends in `[n]`, then a numbered source list | a sentence without `[n]`, or a number missing from the list |
| turn Wi-Fi off, then run the command above | the answer says that the web is unavailable | a traceback or a long wait |
