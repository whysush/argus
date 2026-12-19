# Verify phase 1: daemon and chat

| Command | Expected | Failure looks like |
|---|---|---|
| `scripts/test.sh tests/test_phase1.py` | `PASS ... 9 passed` | `FAIL` and the traceback |
| `argus chat "what is a hash map?"` | an answer that appears word by word | `the daemon is not running` |
| `argus status` | JSON with `"busy": false` | a connection error |
| `scripts/idle.sh` (takes 60 s) | daemon about 22 MB RSS and 0% CPU; model server about 36 MB | RSS above 150 MB |
| `nvidia-smi` 5 minutes after the last question | about 154 MiB used | about 4000 MiB: the model did not unload |
