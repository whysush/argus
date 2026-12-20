# Verify phase 8: voice

Voice is off by default. Turn on "voice input" and "spoken replies" in settings (≡), press the mic button, speak, and press space. The text appears in the text box, where it can be edited. Enter sends it.

| Command | Expected | Failure looks like |
|---|---|---|
| `scripts/setup-deps.sh` | `ok:` for three models, then `dependencies ready` | `failed:` and the file name |
| `scripts/test.sh tests/test_phase8.py` | `PASS ... 11 passed`. Uses a private sound server, not the real microphone | `FAIL` and the traceback |
| `env -u PYTHONPATH .venv/bin/python scripts/live_voice.py` | three questions with their times | no `first spoken word` |
| `env -u PYTHONPATH .venv/bin/python scripts/voice_bench.py` | word error rate and speed of both speech models | an error rate above 15% |

Measured on 2026-12-20 with the language model loaded, from sending the question:

| Question | Transcript | First written word | First spoken word |
|---|---|---|---|
| capital of Japan | 0.73 s | 1.51 s | 1.82 s |
| stack and queue | 0.68 s | 1.28 s | 1.97 s |
| blue sky | 0.89 s | 1.52 s | 1.96 s |

Speech models on 20 synthetic sentences with added noise, on the CPU:

| Model | Word error rate | Median time | Memory |
|---|---|---|---|
| base.en (default) | 4.1% and 1.4% in two runs (6.8% without the vocabulary hint) | 0.46 s | 275 MB |
| small.en | 2.7% and 0.0% in two runs (2.0% without the hint) | 1.70 s | 670 MB |

The sentences were spoken by Piper, not by a person, so real error rates will differ. Some hint words also occur in the test sentences, which favours the hint.
