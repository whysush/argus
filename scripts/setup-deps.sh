#!/bin/bash
# Fetch everything Argus needs, without root. Parts that are already complete are skipped, so it can be run again safely.
set -eu
unset PYTHONPATH
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SHARE="$HOME/.local/share/argus"
mkdir -p "$SHARE/pkgs" "$SHARE/models" "$SHARE/bin" "$SHARE/src"

# 1. Python packages. The interpreter needs Tk; Python 3.11 or newer is required for tomllib.
if [ ! -x "$ROOT/.venv/bin/python" ]; then "${PYTHON:-python3}" -m venv "$ROOT/.venv"; fi
PYTHONNOUSERSITE=1 "$ROOT/.venv/bin/python" -m pip install -q -r "$ROOT/requirements.txt"

# 2. Helper programs. On Debian and Ubuntu the packages are unpacked into the user's folder, so root is not needed. Other systems have to
# install them; `argus check` then prints the command for their package manager.
unpack() {  # unpack FOLDER PROGRAM PACKAGE...
    local folder="$SHARE/pkgs/$1" program="$2" box; shift 2
    if [ -d "$folder/usr" ] || command -v "$program" >/dev/null; then return; fi
    if ! command -v apt-get >/dev/null; then echo "missing: $program (see: argus check)" >&2; return; fi
    box="$(mktemp -d)"
    (cd "$box" && apt-get download "$@" >/dev/null && for deb in *.deb; do dpkg -x "$deb" "$folder"; done)
    rm -r "$box"
}
unpack xvfb Xvfb xvfb
unpack ripgrep rg ripgrep
unpack fd-find fdfind fd-find
unpack ffmpeg ffmpeg ffmpeg
unpack openbox openbox openbox libobrender32v5 libobt2v5

# 3. Speech models. A wrong checksum means an incomplete file, which is then continued or fetched again.
model() {  # model FILE SHA256 URL
    local file="$SHARE/models/$1"
    for attempt in 1 2 3; do
        if [ -f "$file" ] && echo "$2  $file" | sha256sum -c --status; then echo "ok: $1"; return; fi
        curl -L --fail -sS -C - -o "$file" "$3" || rm -f "$file"
    done
    echo "failed: $1" >&2; return 1
}
WHISPER=https://huggingface.co/ggerganov/whisper.cpp/resolve/main
PIPER=https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium
model ggml-base.en.bin a03779c86df3323075f5e796cb2ce5029f00ec8869eee3fdfb897afe36c6d002 $WHISPER/ggml-base.en.bin
model ggml-small.en.bin c6138d6d58ecc8322097e0f987c32f1be8bb0a18532a3f88f734d1bbf9c41e5d $WHISPER/ggml-small.en.bin
model en_US-lessac-medium.onnx 5efe09e69902187827af646e1a6e9d269dee769f9877d17b16b1b46eeaaf019f $PIPER/en_US-lessac-medium.onnx
[ -s "$SHARE/models/en_US-lessac-medium.onnx.json" ] || curl -L --fail -sS -o "$SHARE/models/en_US-lessac-medium.onnx.json" $PIPER/en_US-lessac-medium.onnx.json

# 4. whisper.cpp, built for the CPU.
if [ ! -x "$SHARE/bin/whisper-server" ]; then
    [ -d "$SHARE/src/whisper.cpp" ] || git clone -q https://github.com/ggml-org/whisper.cpp "$SHARE/src/whisper.cpp"
    (cd "$SHARE/src/whisper.cpp" && git checkout -q c331e9c && cmake -B build -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF >/dev/null \
        && cmake --build build -j 6 --target whisper-cli whisper-server >/dev/null \
        && cp build/bin/whisper-cli build/bin/whisper-server "$SHARE/bin/")
fi
echo "dependencies ready. next: scripts/install.sh"
