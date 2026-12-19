"""Compare base.en and small.en on known sentences. Piper says each sentence, and noise is added at 10 dB.
Prints the word error rate, the time per sentence and the memory in use."""
from __future__ import annotations

import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy  # noqa: E402

from argus import config  # noqa: E402
from argus.voice import Ears  # noqa: E402

SENTENCES = [
    "Open Firefox.", "What is eating my memory?", "Find the file with the word gearbox in it.",
    "Summarize the video that is playing.", "Delete the folder called old backups.", "Play solitaire for me.",
    "Write an essay about cats and save it as a Word document.", "How does nucleus sampling work?",
    "Open the report I downloaded yesterday.", "What does the error on my screen mean?",
    "Make a poster for the robotics club on Friday evening.", "Show me the running processes.",
    "Search the web for the latest kernel release.", "Explain the difference between a stack and a queue.",
    "Open the terminal and go to my projects folder.", "What is the derivative of the sine of x squared?",
    "Which window is on the left side of the screen?", "Remind me what we talked about this morning.",
    "Find every Python file that uses threading.", "How many grams of sugar are in a cup?"]


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def errors(want: list[str], got: list[str]) -> int:
    """Word edit distance."""
    row = list(range(len(got) + 1))
    for i, a in enumerate(want, 1):
        previous, row[0] = row[0], i
        for j, b in enumerate(got, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (a != b))
    return row[-1]


def main() -> None:
    from piper_tts import PiperVoice
    voice = PiperVoice.load(str(config.PKG_DIR.parent / "models/en_US-lessac-medium.onnx"))
    random, sounds = numpy.random.default_rng(1), []
    for sentence in SENTENCES:
        chunks = list(voice.synthesize(sentence))
        wave = numpy.concatenate([numpy.frombuffer(c.audio_int16_bytes, numpy.int16) for c in chunks]).astype(float)
        rate = chunks[0].sample_rate
        wave = numpy.interp(numpy.arange(0, len(wave), rate / 16000), numpy.arange(len(wave)), wave)
        wave = numpy.pad(wave, 4000)
        noise = random.normal(0, (wave ** 2).mean() ** .5 * 10 ** (-10 / 20), len(wave))
        sounds.append(numpy.clip(wave * .6 + noise * .6, -32768, 32767).astype(numpy.int16).tobytes())
    for model in ("base.en", "small.en"):
        ears = Ears()
        started = time.monotonic()
        ears.start(model)
        loaded, wrong, total, times = time.monotonic() - started, 0, 0, []
        for sentence, pcm in zip(SENTENCES, sounds):
            started = time.monotonic()
            got = ears.text(pcm, model)
            times.append(time.monotonic() - started)
            missed = errors(words(sentence), words(got))
            wrong, total = wrong + missed, total + len(words(sentence))
            if missed:
                print(f"  {model}: {sentence!r} -> {got!r}")
        assert ears.process
        rss = int(open(f"/proc/{ears.process.pid}/statm").read().split()[1]) * 4 // 1024
        print(f"{model}: word error rate {100 * wrong / total:.1f}%, median {sorted(times)[len(times) // 2]:.2f} s, "
              f"slowest {max(times):.2f} s, load {loaded:.2f} s, {rss} MB RSS", flush=True)
        ears.timer and ears.timer.cancel()
        ears.close()


if __name__ == "__main__":
    main()
