# System facts (detected 2026-12-20)

| Fact | Value | Source |
|---|---|---|
| OS | Ubuntu 22.04.5, kernel 6.8.0-149 | `lsb_release`, `uname` |
| Session | X11, GNOME Shell 42.9, custom login "Matrix" (`~/.local/bin/rice-session`, dconf profile `~/.config/dconf/rice.profile`) | `ps`, `/usr/share/xsessions` |
| bspwm, sxhkd, picom, polybar, tint2 | **none installed and none running** | `which`, `ps` |
| Bar | **Dash to Panel v56**, a GNOME Shell extension; bottom, 38 px high, on both monitors | `gnome-extensions info`, `dconf dump` |
| Bar config | dconf `/org/gnome/shell/extensions/dash-to-panel/` | `dconf dump` |
| Bar order, right side | centerBox, rightBox, dateMenu, systemMenu. The end of rightBox is directly left of the date | `panel-element-positions` |
| Displays | eDP-1 1920x1200+0+0 (primary), HDMI-1-0 1440x900+1920+0; root 3360x1200, 96 DPI | `xrandr`, `xdpyinfo` |
| CPU, RAM | Intel Core 5 210H, 12 threads; 15.6 GB RAM | `lscpu`, `free` |
| GPU | RTX 4050 Laptop, 6141 MiB; 154 MiB used at idle | `nvidia-smi` |
| NVIDIA driver, CUDA | 595.112.07, CUDA 13.2 | `nvidia-smi` |
| Python | `python3` on PATH is pyenv 3.13.14; `/usr/bin/python3` is 3.10.12 and has PyGObject with GTK 3.24 | `which -a` |
| Ollama | snap, 0.40.21, system service on 127.0.0.1:11434; that service runs models on the CPU only | `snap list`, API |
| Audio | PulseAudio 15.99.1 (PipeWire also runs, with pipewire-media-session); default device is a USB audio adapter | `pactl info`, `ps` |
| Installed | xdotool, plocate, wmctrl, aisleriot (`/usr/games/sol`), Google Chrome, Xephyr, cmake, gcc | `which`, `dpkg` |
| Not installed | fd/fdfind, rg, ffmpeg, python3-venv, Xvfb | `which`, `dpkg` |
| Disk | 92 GB free of 196 GB | `df` |
| sudo | needs a password, so it was not used | `sudo -n true` |
| JetBrains Mono | Nerd Font build present in `~/.local/share/fonts` | `fc-list` |

## Differences from the build prompt

The prompt describes bspwm, sxhkd and picom with no GNOME panel. The running desktop is GNOME Shell with Forge tiling and Dash to Panel. `docs/DECISIONS.md` lists what replaces each item.

## Leftovers of an older Argus (not touched)

`~/.config/argus/argus.toml`, `~/.local/state/argus/`, `~/.local/bin/argusctl` (a broken link), the user units `argus-core`, `argus-hud` and `argus-llm` (inactive; their programs no longer exist), and the GNOME shortcut `argus-copilot`, which calls a deleted program.
