"""Private X displays and a scripted model, for the tests and the scripts."""
from __future__ import annotations

import os
import subprocess
from typing import Any, Iterator

from argus.config import binary


class Xvfb:
    """An off-screen X server. Its number is 90 or higher and it never takes a number whose files exist. Letting Xvfb pick
    is not safe: inside a network namespace it cannot see the real display :0, takes that number and removes its socket."""

    def __init__(self, size: str = "1920x1080x24") -> None:
        self.size = size

    def __enter__(self) -> "Xvfb":
        for number in range(90, 400):
            if os.path.lexists(f"/tmp/.X{number}-lock") or os.path.lexists(f"/tmp/.X11-unix/X{number}"):
                continue
            read, write = os.pipe()
            self.process = subprocess.Popen([binary("Xvfb", "xvfb"), f":{number}", "-displayfd", str(write), "-screen", "0",
                                             self.size, "-nolisten", "tcp", "-noreset"], pass_fds=[write], stderr=subprocess.DEVNULL)
            os.close(write)
            with os.fdopen(read) as handle:
                ready = handle.readline().strip()
            if ready == str(number):
                self.name = f":{number}"
                return self
            self.process.kill()  # Another test took this number at the same moment.
            self.process.wait()
        raise RuntimeError("Xvfb did not start")

    def __exit__(self, *details: Any) -> None:
        self.process.terminate()
        self.process.wait()


class ScriptedClient:
    """Stands in for the model client and returns prepared replies in order."""

    def __init__(self, replies: list[str]) -> None:
        self.replies, self.last, self.calls = list(replies), {}, []  # type: ignore[var-annotated]

    def stream(self, messages: list[dict[str, Any]], **options: Any) -> Iterator[str]:
        self.calls.append((messages, options))
        yield self.replies.pop(0)

    def complete(self, messages: list[dict[str, Any]], **options: Any) -> str:
        return "".join(self.stream(messages, **options))


class PrivateGame:
    """AisleRiot Klondike on its own display, with its own D-Bus session, home folder and runtime folder."""

    def __init__(self, size: str = "1280x900x24") -> None:
        self.screen = Xvfb(size)

    def __enter__(self) -> "PrivateGame":
        import tempfile
        import time
        self.folder = tempfile.mkdtemp(prefix="argus-game-")
        os.mkdir(f"{self.folder}/rt", 0o700)
        self.screen.__enter__()
        self.name = self.screen.name
        openbox = config_pkg("openbox")
        script = (f'LD_LIBRARY_PATH={openbox}/usr/lib/x86_64-linux-gnu XDG_DATA_DIRS={openbox}/usr/share:/usr/share '
                  f'{openbox}/usr/bin/openbox --config-file {openbox}/etc/xdg/openbox/rc.xml & exec /usr/games/sol')
        env = {"PATH": "/usr/bin:/bin", "HOME": self.folder, "XDG_RUNTIME_DIR": f"{self.folder}/rt", "DISPLAY": self.name,
               "LANG": "C.UTF-8", "NO_AT_BRIDGE": "1", "GIO_USE_VFS": "local", "GSETTINGS_BACKEND": "memory"}
        self.process = subprocess.Popen(["dbus-run-session", "--", "bash", "-c", script], env=env, start_new_session=True,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            time.sleep(0.15)
            if b"Klondike" in subprocess.run(["wmctrl", "-l"], env=env, capture_output=True).stdout:
                time.sleep(1.2)
                return self
        raise RuntimeError("AisleRiot did not open")

    def __exit__(self, *details: Any) -> None:
        import shutil
        import signal
        os.killpg(self.process.pid, signal.SIGTERM)
        self.process.wait()
        self.screen.__exit__()
        shutil.rmtree(self.folder, ignore_errors=True)


def config_pkg(name: str) -> str:
    from argus.config import PKG_DIR
    return str(PKG_DIR / name)


class PrivateAudio:
    """A PulseAudio server of its own with a pretend microphone and a pretend speaker. The real ones are not used."""

    def __enter__(self) -> "PrivateAudio":
        import tempfile
        import time
        self.folder = tempfile.mkdtemp(prefix="argus-audio-")
        self.server = f"unix:{self.folder}/native"
        env = {"PATH": "/usr/bin:/bin", "HOME": self.folder, "XDG_RUNTIME_DIR": self.folder, "LANG": "C.UTF-8"}
        self.process = subprocess.Popen(
            ["pulseaudio", "-n", "--daemonize=no", "--exit-idle-time=-1", "--use-pid-file=no", "--disable-shm=yes",
             "--load=module-null-sink sink_name=mic rate=16000 channels=1",
             "--load=module-null-sink sink_name=speaker rate=22050 channels=1",
             f"--load=module-native-protocol-unix socket={self.folder}/native auth-anonymous=1"],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.old = os.environ.get("PULSE_SERVER")
        os.environ["PULSE_SERVER"] = self.server
        for _ in range(100):
            time.sleep(0.05)
            if subprocess.run(["pactl", "set-default-sink", "speaker"], capture_output=True).returncode == 0:
                subprocess.run(["pactl", "set-default-source", "mic.monitor"], check=True)
                return self
        raise RuntimeError("the private PulseAudio server did not start")

    def talk(self, pcm: bytes, device: str = "mic") -> None:
        """Play 16 kHz mono audio into the pretend microphone."""
        subprocess.run(["pacat", "--playback", f"--device={device}", "--format=s16le", "--rate=16000", "--channels=1"],
                       input=pcm, check=True)

    def __exit__(self, *details: Any) -> None:
        import shutil
        self.process.terminate()
        self.process.wait()
        if self.old is None:
            os.environ.pop("PULSE_SERVER", None)
        else:
            os.environ["PULSE_SERVER"] = self.old
        shutil.rmtree(self.folder, ignore_errors=True)


def say(text: str) -> bytes:
    """Piper's voice as 16 kHz mono 16-bit audio."""
    import numpy
    from piper_tts import PiperVoice
    from argus.config import PKG_DIR
    voice = PiperVoice.load(str(PKG_DIR.parent / "models/en_US-lessac-medium.onnx"))
    chunks = list(voice.synthesize(text))
    wave = numpy.concatenate([numpy.frombuffer(c.audio_int16_bytes, numpy.int16) for c in chunks])
    wave = numpy.interp(numpy.arange(0, len(wave), chunks[0].sample_rate / 16000), numpy.arange(len(wave)), wave)
    return numpy.pad(wave, 3000).astype(numpy.int16).tobytes()
