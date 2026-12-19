#!/bin/bash
# Run a command inside a private GNOME Shell with Dash to Panel and the Argus field, on an off-screen display.
# Usage: scripts/private-shell.sh <command>. The real session is never touched.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; REAL="$HOME"; BOX=$(mktemp -d /tmp/argus-shell.XXXX); mkdir -m 700 "$BOX/rt"
XVFB=$(command -v Xvfb || echo "$REAL/.local/share/argus/pkgs/xvfb/usr/bin/Xvfb")
mkfifo "$BOX/num"
# A fixed high number, so that Xvfb can never take the number of the real display.
N=90; while [ -e "/tmp/.X$N-lock" ] || [ -e "/tmp/.X11-unix/X$N" ]; do N=$((N + 1)); done
"$XVFB" ":$N" -displayfd 9 -screen 0 1920x1080x24 -nolisten tcp -noreset 9>"$BOX/num" 2>/dev/null & XPID=$!
read -r NUM <"$BOX/num"
mkdir -p "$BOX/home/.local/share/gnome-shell/extensions" "$BOX/home/.local/bin" "$BOX/home/.config/argus"
ln -s "$REAL/.local/share/gnome-shell/extensions/dash-to-panel@jderose9.github.com" "$BOX/home/.local/share/gnome-shell/extensions/"
ln -s "$ROOT/extension/argus-field@local" "$BOX/home/.local/share/gnome-shell/extensions/"
ln -s "$REAL/.local/share/fonts" "$BOX/home/.local/share/fonts"
sed "s#^export.*#export PYTHONPATH=$ROOT ARGUS_DATA=$BOX/data#" "$REAL/.local/bin/argus" >"$BOX/home/.local/bin/argus"; chmod +x "$BOX/home/.local/bin/argus"
cat >"$BOX/dconf" <<'D'
[org/gnome/shell]
enabled-extensions=['dash-to-panel@jderose9.github.com', 'argus-field@local']
welcome-dialog-last-shown-version='42.9'
favorite-apps=['org.gnome.Terminal.desktop', 'org.gnome.clocks.desktop', 'org.gnome.Nautilus.desktop']
[org/gnome/desktop/interface]
enable-animations=false
D
DCONF_PROFILE= ; D2P=$(dconf dump /org/gnome/shell/extensions/dash-to-panel/ 2>/dev/null | sed 1d)
printf '[org/gnome/shell/extensions/dash-to-panel]\n%s\n' "$D2P" | sed '/available-monitors/d;/primary-monitor/d' >>"$BOX/dconf"
cat >"$BOX/run.sh" <<'R'
dconf load / <"$BOX/dconf"
gnome-shell --x11 >"$BOX/shell.log" 2>&1 & SHELL_PID=$!
argus daemon >"$BOX/daemon.log" 2>&1 & DPID=$!
for _ in $(seq 60); do [ -f "$XDG_RUNTIME_DIR/argus-field.json" ] && break; sleep 0.25; done
bash -c "$CMD"; kill $DPID $SHELL_PID 2>/dev/null
R
env -i PATH="$BOX/home/.local/bin:/usr/bin:/bin" HOME="$BOX/home" BOX="$BOX" CMD="$1" DISPLAY=":$NUM" LANG=C.UTF-8 \
  XDG_RUNTIME_DIR="$BOX/rt" XDG_SESSION_TYPE=x11 XDG_CURRENT_DESKTOP=ubuntu:GNOME GNOME_SHELL_SESSION_MODE=ubuntu \
  LIBGL_ALWAYS_SOFTWARE=1 OUT="${OUT:-$ROOT/docs/screens}" ROOT="$ROOT" \
  timeout 50 dbus-run-session -- bash "$BOX/run.sh" 2>"$BOX/err.log"
grep -iE 'argus|JS ERROR' "$BOX/shell.log" | head -8
kill $XPID; echo "logs: $BOX"
