#!/bin/bash
# Run chat, file search, app opening and screen description without any network. `unshare -rn` gives this script an
# empty network: only its own loopback address exists. A second model server runs inside it.
cd "$(dirname "$0")/.."; ROOT=$PWD; unset PYTHONPATH; export PYTHONNOUSERSITE=1
if [ "${1:-}" != inside ]; then
    curl -s 127.0.0.1:11435/api/generate -d '{"model":"qwen3.5:4b","keep_alive":0}' >/dev/null  # Free the VRAM first.
    sleep 1; exec unshare -rn bash "$0" inside
fi
ip link set lo up
if curl -s -m 3 https://1.1.1.1 >/dev/null; then echo "FAIL: the network is reachable"; exit 1; fi
echo "network: blocked"
env $(grep -oP '^Environment="?\K[^"]+' systemd/argus-ollama.service | sed "s#%h#$HOME#g" | tr '\n' ' ') OLLAMA_NOPRUNE=1 \
    /snap/ollama/current/bin/ollama serve >/dev/null 2>&1 & SERVER=$!
trap 'kill $SERVER' EXIT
for _ in $(seq 50); do curl -s 127.0.0.1:11435/api/version >/dev/null && break; sleep 0.2; done
# The private bus and everything it starts must not see the real runtime folder, which holds the keyring's sockets.
BOX=$(mktemp -d "$HOME/.cache/argus-offline-XXXXXX"); mkdir -m 700 "$BOX/rt"
XDG_RUNTIME_DIR="$BOX/rt" ARGUS_BOX="$BOX" SSH_AUTH_SOCK= DISPLAY= GIO_USE_VFS=local dbus-run-session -- \
    .venv/bin/python scripts/offline_checks.py 2>/dev/null
STATUS=$?; rm -rf "$BOX"; exit $STATUS
