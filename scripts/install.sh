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
"$HOME/.local/bin/argus" check
if [ "${1:-}" != "--no-learn" ]; then
    echo "argus now learns your programs on a hidden desktop. you can keep working. ctrl+c stops it, and 'argus learn' continues later."
    "$HOME/.local/bin/argus" learn || true
fi
