"""Phase 8: microphone to transcript to answer to voice, on a private sound server."""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time

import pytest

from argus import voice
from argus.client import DaemonClient
from argus.testing import PrivateAudio, say
from helpers import ask, start

ANSWER = json.dumps({"tool": "answer", "args": {}})


@pytest.fixture(scope="module")
def audio():
    with PrivateAudio() as server:
        yield server
    voice.ears.close()


@pytest.fixture(scope="module")
def question():
    return say("What is the capital of France?")


def wait_for(check, seconds=8.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


def recorders():
    return subprocess.run(["pactl", "list", "short", "source-outputs"], capture_output=True, text=True).stdout.strip()


def test_voice_is_off_by_default_and_the_mic_says_how_to_turn_it_on(audio):
    daemon = start([])
    assert daemon.cfg["voice"] == {"input": False, "replies": False, "stt_model": "base.en"}
    voice.command(daemon.session, "mic")
    assert daemon.session.messages[-1]["text"] == voice.OFF and not recorders()


def test_question_is_heard_shown_live_and_answered_aloud(audio, question):
    daemon = start([ANSWER, "The capital of France is Paris. It lies on the river Seine [1]."],
                   voice={"input": True, "replies": True})
    session, partials, client = daemon.session, [], DaemonClient("test", 30)

    def watch():
        for event in client.events():
            view = event.get("view", {})
            if view.get("state") == "listening":
                partials.append((view["data"]["partial"], max(view["data"]["levels"])))
    threading.Thread(target=watch, daemon=True).start()
    heard, sound = voice.record("speaker.monitor"), []
    reader = threading.Thread(target=lambda: sound.append(heard.stdout.read()))  # The pipe holds only two seconds.
    reader.start()
    voice.command(session, "mic")
    assert wait_for(recorders) and session.state == "listening"
    audio.talk(question)
    assert wait_for(lambda: any("France" in text for text, _ in partials)), partials  # Shown before it is sent.
    voice.command(session, "mic_send")
    assert wait_for(lambda: len(session.messages) == 2 and not session.busy)
    assert re.sub(r"\W", "", session.messages[0]["text"].lower()) == "whatisthecapitaloffrance"
    assert max(level for _, level in partials) >= 3
    assert wait_for(lambda: session.mouth and not session.mouth.speaking, 15)
    heard.terminate()
    reader.join()
    spoken = voice.ears.text(sound[0], "base.en").lower()
    assert "paris" in spoken and "river" in spoken and "one" not in spoken
    assert not recorders()


@pytest.mark.parametrize("how", ["mic_cancel", "view"])
def test_recording_ends_without_a_request(audio, how):
    session = start([], voice={"input": True}).session
    voice.command(session, "mic")
    assert wait_for(recorders)
    voice.command(session, "mic_cancel") if how == "mic_cancel" else session.show("settings")
    assert wait_for(lambda: not recorders()) and not session.messages


def test_silence_sends_nothing(audio):
    session = start([], voice={"input": True}).session
    voice.command(session, "mic")
    time.sleep(1.5)
    voice.command(session, "mic_send")
    assert wait_for(lambda: session.messages) and session.messages[-1]["text"] == "i heard no words."


def test_noise_is_not_speech_but_quiet_speech_is(question):
    import numpy
    random = numpy.random.default_rng(3)
    for loud in (0, 30, 120, 400, 1500):
        for seconds in (0.6, 1.5, 5):
            noise = random.normal(0, loud, int(16000 * seconds)).astype(numpy.int16)
            assert not voice.has_speech(noise.tobytes())
    speech = numpy.frombuffer(question, numpy.int16)
    for share in (1.0, 0.3, 0.1):
        noisy = speech * share + random.normal(0, 400 * share, len(speech))
        assert voice.has_speech(noisy.astype(numpy.int16).tobytes())


def test_stop_silences_the_voice(audio):
    daemon = start([ANSWER, "This is a long sentence that takes a while to say. " * 8], voice={"replies": True})
    ask("talk")
    playing = lambda: subprocess.run(["pactl", "list", "short", "sink-inputs"], capture_output=True, text=True).stdout  # noqa: E731
    assert wait_for(playing)
    begun = time.monotonic()
    daemon.session.stop()
    assert wait_for(lambda: not playing(), 2) and time.monotonic() - begun < 0.5


def test_system_audio_is_heard(audio, question):
    session = start([]).session
    talk = threading.Timer(0.3, audio.talk, (question, "speaker"))
    talk.start()
    assert "France" in voice.hear_system_audio(session, 3.5)
    talk.join()
    assert voice.hear_system_audio(session, 0.6) == ""


def test_spoken_text_has_no_marks_or_links():
    assert voice.speakable("**Bold** [2] see https://a.b/c `x`\n```py\ncode\n```") == "Bold see x"
