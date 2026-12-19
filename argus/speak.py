"""Reads one sentence per line from standard input and says it with Piper. Started by argus.voice.Mouth."""
from __future__ import annotations

import subprocess
import sys

from argus import config


def main() -> None:
    from piper_tts import PiperVoice
    voice = PiperVoice.load(str(config.PKG_DIR.parent / "models/en_US-lessac-medium.onnx"))
    player: subprocess.Popen[bytes] | None = None
    for line in sys.stdin:
        for chunk in voice.synthesize(line.strip()):
            if player is None:
                player = subprocess.Popen(["pacat", "--playback", "--format=s16le", f"--rate={chunk.sample_rate}",
                                           f"--channels={chunk.sample_channels}", "--latency-msec=60",
                                           "--client-name=argus"], stdin=subprocess.PIPE)
            assert player.stdin is not None
            player.stdin.write(chunk.audio_int16_bytes + b"\0" * (chunk.sample_rate // 5 * 2))  # A short pause after it.
            player.stdin.flush()
    if player:
        assert player.stdin is not None
        player.stdin.close()
        player.wait()


if __name__ == "__main__":
    main()
