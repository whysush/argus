#!/bin/bash
# Install Argus for this user. Needs no root and can be run again safely. It only writes files that belong to Argus.
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
UNITS="$HOME/.config/systemd/user"
mkdir -p "$UNITS" "$HOME/.local/bin" "$HOME/Argus/out"
cp "$ROOT/systemd/argus.service" "$ROOT/systemd/argus-ollama.service" "$UNITS/"
cat > "$HOME/.local/bin/argus" <<EOF
#!/bin/sh
# Argus command line. The ROS PYTHONPATH is removed so that it cannot change Argus's imports.
unset PYTHONPATH
export PYTHONNOUSERSITE=1 PYTHONPATH="$ROOT"
exec "$ROOT/.venv/bin/python" -m argus.cli "\$@"
EOF
chmod +x "$HOME/.local/bin/argus"
systemctl --user daemon-reload
systemctl --user enable --now argus-ollama.service argus.service
echo "argus installed"
