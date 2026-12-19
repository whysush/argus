#!/bin/bash
# Add Argus to the GNOME desktop, or remove it. Usage: scripts/desktop.sh install|remove
# Only three dconf lists change. Their old values are saved first.
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; UUID=argus-field@local
EXT="$HOME/.local/share/gnome-shell/extensions/$UUID"
KEYS=org.gnome.settings-daemon.plugins.media-keys
BASE=/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings
edit() { # edit <schema> <key> add|drop <item>
  gsettings get "$1" "$2" | python3 -c '
import ast, sys
items = ast.literal_eval(sys.stdin.read().replace("@as ", ""))
items = [i for i in items if i != sys.argv[2]] + ([sys.argv[2]] if sys.argv[1] == "add" else [])
print(items)' "$3" "$4" | xargs -0 -I{} gsettings set "$1" "$2" "{}"
}
bind() { # bind <id> <name> <keys> <command>
  edit $KEYS custom-keybindings add "$BASE/$1/"
  gsettings set "$KEYS.custom-keybinding:$BASE/$1/" name "$2"
  gsettings set "$KEYS.custom-keybinding:$BASE/$1/" binding "$3"
  gsettings set "$KEYS.custom-keybinding:$BASE/$1/" command "$4"
}
case "${1:-}" in
install)
  SAVE="$HOME/.config/argus/backup"; mkdir -p "$SAVE"; FILE="$SAVE/dconf.argus-backup-$(date +%Y%m%d-%H%M%S)"
  { echo "enabled-extensions: $(gsettings get org.gnome.shell enabled-extensions)"
    echo "custom-keybindings: $(gsettings get $KEYS custom-keybindings)"; } >"$FILE"
  mkdir -p "$EXT"; cp "$ROOT/extension/$UUID/"* "$EXT/"
  edit org.gnome.shell enabled-extensions add $UUID
  bind argus-open "Argus: open" "<Control>space" "$HOME/.local/bin/argus ui"
  bind argus-stop "Argus: stop" "<Super><Shift>Escape" "$HOME/.local/bin/argus stop"
  echo "installed. old values: $FILE. the taskbar field appears after the next login." ;;
remove)
  edit org.gnome.shell enabled-extensions drop $UUID
  for id in argus-open argus-stop; do
    edit $KEYS custom-keybindings drop "$BASE/$id/"; gsettings reset-recursively "$KEYS.custom-keybinding:$BASE/$id/"
  done
  rm -rf "$EXT"; echo "removed" ;;
*) echo "usage: $0 install|remove"; exit 2 ;;
esac
