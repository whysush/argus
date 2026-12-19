# Verify phase 9: cloud escalation, tested against a mock server only

| Command | Expected | Failure looks like |
|---|---|---|
| `scripts/test.sh tests/test_phase9.py` | `PASS ... 13 passed` | `FAIL` and the traceback |
| `env -u PYTHONPATH .venv/bin/python scripts/live_cloud.py` | `answer None: 0 requests received`, then `answer 'claude': 1 requests received` | an `AssertionError` |

What the tests prove:

- Nothing is sent before "Send to ..." is pressed. Enter, Escape, Keep local, STOP and any unknown answer send nothing.
- The text that is sent is exactly the text shown in the panel.
- The key comes from the keyring. It does not appear in the panel data, the chat or the log.
- Plain HTTP is refused for every host except this machine.

To use it for real, store a key with `argus key claude` (or `chatgpt`, `gemini`). No real cloud service was contacted during the build, so the first real request is untested.
