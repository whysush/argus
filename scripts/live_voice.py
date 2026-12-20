"""Ask questions by voice with the real model on a private sound server, and time each stage from the moment of sending.
The real microphone and speakers are not used."""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, f"{ROOT}/tests"]
os.environ["ARGUS_CONFIG"] = tempfile.mkdtemp(prefix="argus-voice-") + "/config.toml"
os.environ["ARGUS_NO_UI"] = "1"

from argus import voice  # noqa: E402
from argus.testing import PrivateAudio, say  # noqa: E402

QUESTIONS = ["What is the capital of Japan?", "What is the difference between a stack and a queue?", "Why is the sky blue?"]


def main() -> None:
    import helpers
    sounds = [say(question) for question in QUESTIONS]
    with PrivateAudio() as audio:
        session = helpers.start(voice={"input": True, "replies": True}).session
        session.client.complete([{"role": "user", "content": "hi"}], max_tokens=1)  # Load the model first.
        for pcm in sounds:
            session.messages.clear()
            marks: dict[str, float] = {}
            voice.command(session, "mic")
            time.sleep(0.4)
            audio.talk(pcm)
            time.sleep(0.5)
            ear = voice.record("speaker.monitor")

            def hear() -> None:
                assert ear.stdout is not None
                while piece := ear.stdout.read(640):
                    if voice.loudness(piece) and "first spoken word" not in marks:
                        marks["first spoken word"] = time.monotonic()
            threading.Thread(target=hear, daemon=True).start()
            time.sleep(0.2)
            sent = time.monotonic()
            session.emit = lambda event: drafts.append(event["text"]) if event["ev"] == "draft" else None
            drafts: list[str] = []
            voice.command(session, "mic_done")
            while not drafts and time.monotonic() - sent < 20:
                time.sleep(0.01)
            print(f"text box filled after {time.monotonic() - sent:.2f} s")
            sent = time.monotonic()
            session.ask(drafts[0])  # What Enter does.
            while not (marks.get("first spoken word") and not session.busy):
                if len(session.messages) > 1 and "first written word" not in marks:
                    marks["first written word"] = time.monotonic()
                time.sleep(0.01)
                if time.monotonic() - sent > 30:
                    break
            print(f"{session.messages[0]['text']!r} -> {session.messages[-1]['text'][:70]!r}")
            print("   " + ", ".join(f"{name} {at - sent:.2f} s" for name, at in marks.items()), flush=True)
            session.hush()
            ear.terminate()
    voice.ears.close()


if __name__ == "__main__":
    main()
