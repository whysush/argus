"""Local voice: the microphone to text with whisper.cpp, and replies read aloud with Piper. Both run as separate processes
that start on demand, so the idle daemon stays small."""
from __future__ import annotations

import array
import http.client
import io
import json
import logging
import os
import re
import socket
import subprocess
import sys
import threading
import time
import wave
from typing import Any, TYPE_CHECKING

from argus import config

if TYPE_CHECKING:
    from argus.session import Session

RATE = 16000
BARS = 22
MAX_SECONDS = 90
# Words that Argus users say often. Whisper prefers them when a sound is unclear.
VOCABULARY = "Argus, open Firefox, find the file, play solitaire, search the web, screenshot, poster, Word document, terminal."
OFF = "voice input is off. turn it on in settings (≡), then press the mic again."


# ---- speech to text ------------------------------------------------------------------------------------------------
class Ears:
    """Keeps one whisper-server process. It ends after two minutes without use."""
    IDLE_SECONDS = 120

    def __init__(self) -> None:
        self.process: subprocess.Popen[bytes] | None = None
        self.model, self.port = "", 0
        self.lock = threading.Lock()
        self.timer: threading.Timer | None = None

    def start(self, model: str) -> None:
        """Start the server for this model, unless it already runs."""
        with self.lock:
            if self.process and self.process.poll() is None and self.model == model:
                return
            self._end()
            path = config.PKG_DIR.parent / "models" / f"ggml-{model}.bin"
            if not path.exists():
                raise OSError(f"the speech model {path.name} is missing. run scripts/setup-deps.sh")
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                self.port = probe.getsockname()[1]
            self.model = model
            self.process = subprocess.Popen(
                [str(config.PKG_DIR.parent / "bin/whisper-server"), "-m", str(path), "--host", "127.0.0.1", "--port",
                 str(self.port), "-t", "6", "-nt", "-sns"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline and self.process.poll() is None:
                try:
                    socket.create_connection(("127.0.0.1", self.port), 0.2).close()
                    return
                except OSError:
                    time.sleep(0.03)
            raise OSError("the speech recogniser did not start")

    def text(self, pcm: bytes, model: str) -> str:
        """Transcribe 16 kHz mono 16-bit audio."""
        if len(pcm) < RATE or not has_speech(pcm):  # Less than half a second, or nobody speaks.
            return ""
        self.start(model)
        if self.timer:
            self.timer.cancel()
        sound = io.BytesIO()
        with wave.open(sound, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(RATE)
            out.writeframes(pcm)
        edge = "argusboundary7d1f"
        fields = "".join(f'--{edge}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
                         for name, value in (("response_format", "json"), ("temperature", "0"),
                                              ("prompt", VOCABULARY)))
        body = (fields + f'--{edge}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n'
                         "Content-Type: audio/wav\r\n\r\n").encode() + sound.getvalue() + f"\r\n--{edge}--\r\n".encode()
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        try:
            connection.request("POST", "/inference", body, {"Content-Type": f"multipart/form-data; boundary={edge}"})
            answer = json.loads(connection.getresponse().read())
        finally:
            connection.close()
            self.timer = threading.Timer(self.IDLE_SECONDS, self.close)
            self.timer.daemon = True
            self.timer.start()
        # Whisper writes sounds as [BLANK_AUDIO] or (music). They are not speech.
        words = re.sub(r"\s+", " ", re.sub(r"\[[^\]]*\]|\([^)]*\)|♪", "", answer.get("text", ""))).strip()
        return words if re.search(r"\w", words) else ""

    def _end(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()
            self.process.wait()
        self.process = None

    def close(self) -> None:
        with self.lock:
            self._end()


ears = Ears()


def record(device: str) -> "subprocess.Popen[bytes]":
    """Raw audio from a PulseAudio source on the process's standard output."""
    return subprocess.Popen(["parec", f"--device={device}", "--format=s16le", f"--rate={RATE}", "--channels=1",
                             "--latency-msec=40", "--client-name=argus"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)


def loudness(pcm: bytes) -> int:
    """0 to 6 blocks for the waveform."""
    samples = array.array("h", pcm[:len(pcm) // 2 * 2])
    if not samples:
        return 0
    level = (sum(s * s for s in samples[::4]) / len(samples[::4])) ** 0.5
    return next((6 - index for index, limit in enumerate((6000, 3000, 1500, 750, 350, 150)) if level > limit), 0)


def has_speech(pcm: bytes) -> bool:
    """Whether at least 0.3 s stands out from the background. Whisper invents words when it gets silence or plain noise."""
    frame, levels = RATE * 2 // 10, []
    for start in range(0, len(pcm) - frame + 1, frame):
        samples = array.array("h", pcm[start:start + frame])[::4]
        levels.append((sum(s * s for s in samples) / len(samples)) ** 0.5)
    if not levels:
        return False
    floor = sorted(levels)[len(levels) // 5]
    return sum(level > max(120.0, 2.2 * floor) for level in levels) >= 3


class Listener:
    """One press of the microphone button: record and show a live transcript in the field. At the end the text goes into the
    text box, where the user can edit it. It is never sent by itself."""

    def __init__(self, session: "Session") -> None:
        self.session = session
        self.pcm = bytearray()
        self.over = threading.Event()
        self.send = False
        self.recorder = record("@DEFAULT_SOURCE@")
        self.threads = [threading.Thread(target=work, daemon=True, name=work.__name__) for work in (self._record, self._write)]
        self.behind = {"state": session.state, "data": session.data}  # The panel keeps showing this.
        session.show("listening", started=time.time(), partial="", levels=[0] * BARS, finishing=False, behind=self.behind)
        for thread in self.threads:
            thread.start()

    def _record(self) -> None:
        levels = [0] * BARS
        assert self.recorder.stdout is not None
        while not self.over.is_set():
            piece = self.recorder.stdout.read(RATE * 2 // 10)  # A tenth of a second.
            if not piece:
                break
            self.pcm += piece
            levels = [*levels[1:], loudness(piece)]
            if self.session.state != "listening":  # Another view was opened. Never record without showing it.
                self.end(False)
            elif not self.over.is_set():
                self.session.update(levels=levels)
            if len(self.pcm) > MAX_SECONDS * RATE * 2:
                self.end(True)
        if not self.over.is_set():
            self._report("the microphone could not be opened.")
            self.end(False)

    def _write(self) -> None:
        """Transcribe everything so far again and again, then once more after the end."""
        model, done = self.session.cfg["voice"]["stt_model"], 0
        try:
            ears.start(model)
            while not self.over.wait(0.25):
                if len(self.pcm) - done > RATE:  # At least half a second of new sound.
                    done = len(self.pcm)
                    partial = ears.text(bytes(self.pcm), model)
                    if self.session.state == "listening" and not self.over.is_set():
                        self.session.update(partial=partial)
            if self.send:
                if text := ears.text(bytes(self.pcm), model):
                    self._back()
                    self.session.emit({"ev": "draft", "text": text})
                else:
                    self._report("i heard no words.")
        except (OSError, ValueError) as error:
            logging.getLogger("argus").warning("speech recognition failed: %s", error)
            self._report(f"voice input failed: {error}")
            self.over.set()
        finally:
            self.recorder.terminate()
            self.recorder.wait()
            self._back()

    def _back(self) -> None:
        """Show again what was on the panel before."""
        if self.session.state == "listening":
            self.session.show(self.behind["state"], **self.behind["data"])

    def _report(self, text: str) -> None:
        self.session.messages.append({"role": "assistant", "text": text, "time": time.strftime("%H:%M")})
        self.behind = {"state": "thread", "data": {}}
        self._back()
        self.session.emit({"ev": "open_panel"})

    def end(self, send: bool) -> None:
        """Stop recording. With `send`, the text goes to the text box of the field."""
        self.send = send
        if send and self.session.state == "listening":
            self.session.update(finishing=True)
        self.over.set()
        self.recorder.terminate()


_listener: Listener | None = None


def command(session: "Session", name: str) -> None:
    """`mic` starts listening, or ends it when it already listens. `mic_done` puts the text into the text box and
    `mic_cancel` throws it away."""
    global _listener
    active = _listener is not None and not _listener.over.is_set()
    if active:
        assert _listener is not None
        _listener.end(name != "mic_cancel")
    elif name == "mic" and not session.busy and not (_listener and _listener.threads[1].is_alive()):
        session.hush()
        if not session.cfg["voice"]["input"]:
            session.messages.append({"role": "assistant", "text": OFF, "time": time.strftime("%H:%M")})
            session.show("thread")
            session.emit({"ev": "open_panel"})
            return
        _listener = Listener(session)


def hear_system_audio(session: "Session", seconds: float) -> str:
    """Transcribe what the computer plays during the next seconds."""
    recorder, pcm = record("@DEFAULT_MONITOR@"), b""

    def collect() -> None:
        nonlocal pcm
        assert recorder.stdout is not None
        pcm = recorder.stdout.read()
    thread = threading.Thread(target=collect, daemon=True)
    thread.start()
    try:
        end = time.monotonic() + seconds
        while time.monotonic() < end and not session.finish.is_set():
            session.stop_token.wait(0.1)
    finally:
        recorder.terminate()
        recorder.wait()
        thread.join(2)
    return ears.text(pcm, session.cfg["voice"]["stt_model"])


# ---- text to speech ------------------------------------------------------------------------------------------------
def speakable(text: str) -> str:
    """Text without links, citation numbers, code fences and Markdown marks."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"https?://\S+", "", re.sub(r"\[\d+\]", "", text))
    return re.sub(r"\s+", " ", re.sub(r"[*_`#>|]", "", text)).strip()


class Mouth:
    """Sends finished sentences to a Piper process while the reply is still being written."""

    def __init__(self) -> None:
        env = {**os.environ, "PYTHONPATH": str(config.Path(__file__).parent.parent)}
        self.process = subprocess.Popen([sys.executable, "-m", "argus.speak"], stdin=subprocess.PIPE, env=env,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        self.waiting = ""

    def add(self, text: str) -> None:
        self.waiting += text
        while match := re.search(r"(?<=[.!?:])\s+|\n+", self.waiting):
            sentence, self.waiting = self.waiting[:match.start()], self.waiting[match.end():]
            self._say(sentence)

    def _say(self, sentence: str) -> None:
        if words := speakable(sentence):
            try:
                assert self.process.stdin is not None
                self.process.stdin.write(words.encode() + b"\n")
                self.process.stdin.flush()
            except OSError:  # It was stopped.
                pass

    def finish(self) -> None:
        """No more text will come. The process reads out what it has and then ends."""
        self._say(self.waiting)
        self.waiting = ""
        try:
            assert self.process.stdin is not None
            self.process.stdin.close()
        except OSError:
            pass
        threading.Thread(target=self.process.wait, daemon=True).start()

    @property
    def speaking(self) -> bool:
        return self.process.poll() is None

    def stop(self) -> None:
        if self.speaking:
            os.killpg(self.process.pid, 9)
            self.process.wait()
