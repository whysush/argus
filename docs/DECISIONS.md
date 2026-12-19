# Decisions

1. **The bar is Dash to Panel in GNOME Shell.** The taskbar field is a small GNOME Shell extension, `argus-field@local`. It adds its widget at the end of the panel's right box, which puts it directly left of the date, and it reports its own position. The extension only draws the field and starts the UI process.
2. **GNOME replaces the bspwm tools.** The sxhkd stop binding becomes a GNOME custom shortcut that runs `argus stop`. There is no picom, so there are no picom rules.
3. **Tests run on private displays.** UI and device-control tests use Xvfb, with its own X server and D-Bus session. No test moves the real pointer or types into real windows. This is stricter than using an empty desktop.
4. **The running GNOME Shell is not restarted.** Restarting it could disturb open work. A new extension loads at the next login.
5. **Python 3.10 from `/usr/bin` in `.venv`,** because it carries PyGObject. The ROS `PYTHONPATH` and the user site directory are excluded so they cannot change Argus's imports.
6. **No root.** ripgrep, fd, ffmpeg, Xvfb and openbox are unpacked from Ubuntu packages into `~/.local/share/argus/pkgs`.
7. **Argus runs its own model server, `argus-ollama.service`, on 127.0.0.1:11435.** The Ollama snap's system service cannot see the GPU: the model ran on the CPU at 14 tokens per second with 5 s to the first token. The snap's program, started as a normal user process, uses the GPU: 56 tokens per second, 0.15 s to the first token, 4.0 GB of VRAM in total. It costs 36 MB of RAM when idle. Its model folder links to the snap's model files, so nothing is stored twice. Flash attention and the q8_0 KV cache are set in this unit, so no sudo is needed. The snap's service on port 11434 is unchanged.
8. **Playwright drives the installed Google Chrome** with a fresh temporary profile, which avoids a second browser download. It never uses the personal Chrome profile.
9. **Files of the older Argus are left alone.** The new config is `config.toml`; the old one is `argus.toml`.
10. **Text is anti-aliased; lines and fills are not.** The design PDF renders text this way, and 10 px type is hard to read without it.
11. **Dark mode only.** The user decided this on 2026-12-20. It overrides the light-mode screens in the design PDF and the "dark and light" lines in the build prompt. There is no theme setting.
12. **The UI uses Tk, not GTK 3.** The same two test windows measured 97.6 MB RSS in GTK 3 and 22.9 MB in Tk. The build prompt asks for the lighter toolkit when GTK exceeds about 60 MB, and Tk draws the design's font, weights and glyphs correctly.
13. **One interpreter, Python 3.13.14 from pyenv,** because it includes Tk, and GTK is no longer needed. This replaces decision 5. The ROS `PYTHONPATH` and the user site directory are still excluded.
14. **`● online` is shown only while a feature uses the network** (web answers and escalation). Argus does not probe the network.
