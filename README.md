# Argus

Argus is an AI assistant for the Linux desktop that runs on your own computer. It lives in a small panel, answers questions, finds files, looks at your screen, and operates your programs for you. The language model runs locally through [Ollama](https://ollama.com), and a request goes to a cloud model only when you press "Send".

| Operating a program | Finding files | Asking before it acts | Settings |
|---|---|---|---|
| ![The panel while Argus plays Solitaire](docs/screens/control.png) | ![Search results in the panel](docs/screens/files.png) | ![The confirm panel](docs/screens/confirm.png) | ![The settings panel](docs/screens/settings.png) |

The pictures show the real interface with example content.

> **Status:** an early personal project, built and tested on one laptop (Ubuntu 22.04, GNOME 42 on X11, RTX 4050 with 6 GB). Watch it when it works on something important.

## What you can ask

- "switch the calculator to programming mode", "create a folder called Invoices in Files"
- "find my notes about pid gains", "open VS Code"
- "what does this error mean?" (it looks at the screen)
- "summarise this video" with a YouTube link
- "write a short piece about cats and save it as a doc"
- "play solitaire for me"

Speech input and spoken replies are available too. They are off until you turn them on in the settings.

## How it operates programs

Argus reads the buttons, menus and fields of a program through the desktop's accessibility system and uses them by name. Programs that do not describe their controls, such as many games, are operated from screenshots, which is slower and less exact.

`argus learn` opens each installed program once on a hidden desktop, without network or your files, and notes its menus, shortcuts and common tasks. On the test laptop this took 7 minutes for 90 programs: 60 are operated by their controls, 9 by picture, and the other 21 are learned when first used.

In the last full test, Argus completed 21 of 24 tasks in 17 programs on hidden desktops, and it never reported a success that had not happened. Tasks with many steps fail more often.

## Safety

- Deleting, sending, running commands and replacing text in a document open a confirm panel first.
- Pressing Escape twice stops everything at once. So does `argus stop`.
- Argus never fills in passwords, and a task stops when a program asks for one.
- Screen, input, files and web access can each be turned off in the settings.

A small model can still misunderstand a request, so read the confirm panel before you allow something.

## Requirements

- Linux with an X11 session. On Wayland, Argus can press buttons and fill in fields, but it cannot send keys or mouse clicks. This is untested.
- An NVIDIA GPU with 6 GB. The default model, `qwen3.5:4b`, uses about 4.2 GB of VRAM.
- Python with Tk. It was only tested with 3.13.
- The Ollama snap. The service file uses its path; for another Ollama installation, change `ExecStart` in `systemd/argus-ollama.service`.
- Google Chrome, for web answers.
- `git`, `curl`, `cmake` and a C++ compiler, to build the speech recognition.
- `xdotool`, `wmctrl`, `xprop`, `xwininfo` and `bwrap`. `argus check` lists what is missing and how to install it.
- The font JetBrainsMono Nerd Font, for the look shown above.

## Installation

The services expect the repository in `~/argus`. Argus itself installs without root. On Ubuntu:

```bash
sudo snap install ollama
sudo apt install git curl cmake g++ xdotool wmctrl x11-utils bubblewrap

git clone https://github.com/whysush/argus.git ~/argus
cd ~/argus
scripts/setup-deps.sh             # Python packages, helper programs, speech models
scripts/install.sh --no-learn     # services and the argus command

OLLAMA_HOST=127.0.0.1:11435 ollama pull qwen3.5:4b
~/.local/bin/argus learn          # learn your programs; you can keep working
```

If your Python is not called `python3`, start the setup with `PYTHON=/path/to/python scripts/setup-deps.sh`.

On GNOME 42 with Dash to Panel, `scripts/desktop.sh install` adds a field to the taskbar and the shortcuts Ctrl+Space (open) and Super+Shift+Escape (stop). Log in again to see the field. `scripts/desktop.sh remove` undoes it.

These steps have not been tried on a second computer yet.

## Commands

| Command | What it does |
|---|---|
| `argus ui` | open the panel |
| `argus chat "..."` | ask in the terminal |
| `argus stop` | stop whatever Argus is doing |
| `argus learn` | learn new or updated programs |
| `argus check` | show what works on this computer |
| `argus key claude` | store a cloud API key in the system keyring (also `chatgpt`, `gemini`) |
| `argus status`, `argus logs` | state and recent log lines |

Settings are in `~/.config/argus/config.toml`, with a comment for each one.

## What goes online

Web answers, video links, downloads and cloud requests use the network. Everything else works offline. Before a cloud request, the panel shows the exact text that would be sent. The cloud part has only been tested against a mock server.

## Known limits

- Web answers draw on Wikipedia, Google News and Stack Overflow only, unless you set the address of a SearXNG server (`searx_url`).
- Argus sometimes does not notice that a task is finished and goes on for a few steps.
- The interface is dark only.

## Development

```bash
scripts/test.sh           # all tests, on private displays
argus eval                # does the model choose the right tool? 219 tasks
scripts/eval_apps.py      # 24 tasks in real programs on hidden desktops
```

[docs/REPORT.md](docs/REPORT.md) has the measurements and open problems, [docs/DECISIONS.md](docs/DECISIONS.md) the reasons behind the design, and [docs/verify/](docs/verify/) how to check each part.
