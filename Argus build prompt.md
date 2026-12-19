# Build "Argus" — autonomous build prompt for Claude Code

You are building **Argus**, an always-on, lightweight, local-first AI desktop agent for my Linux machine. You will run **every phase from 0 to 10 in order, without stopping to ask me**. I will not be at the keyboard. At the end of each phase you verify your own work with automated checks, write down how I can verify it later, commit, and move straight on to the next phase.

---

## 0. How to work (read this first, follow it the whole time)

**Run autonomously.**

- Do not stop for approval between phases. Do not ask me questions. When something is ambiguous, pick the option that is lighter on RAM/VRAM and easier to undo, write the decision and the reason into `docs/DECISIONS.md`, and continue.
- Stop only for a true hard blocker that no workaround can get past (for example, hardware that is physically missing). Before stopping, finish every other phase that does not depend on the blocker.

**Keep state on disk so you can resume.**

- The project lives in `~/argus` (a git repository you create). Keep `docs/PROGRESS.md` updated after every step: the current phase, what is done, what is next, and any open problems. If your context is reset or compacted, read `docs/PROGRESS.md`, `docs/PLAN.md` and `docs/DECISIONS.md` first, then continue from where the log says.
- Commit to the local git repository at the end of every phase with the message `phase N: <summary>`. Never push anywhere.

**Verify every phase yourself before moving on (the phase gate).**

1. Write automated tests for the phase in `tests/` (pytest). Run them. They must pass.
2. Run the phase's end-to-end check by hand in the shell (real commands against the real daemon) and compare the output with what you expected.
3. Write `docs/verify/phase-N.md` for me containing: the exact commands I can run, the expected output for each, and what a failure would look like.
4. If a check fails, fix and re-run. Make up to 3 fix attempts per failure. If a check still fails after 3 attempts, record the failure in `docs/PROGRESS.md` under "Open problems", mark the feature as degraded, and continue to the next phase. Do not loop forever.

**Things that need `sudo`.**

- Prefer installs that need no root: `uv` or `pip --user` for Python packages, binaries placed in `~/.local/bin`, whisper.cpp and Piper built or unpacked into `~/.local/share/argus/bin`, Playwright browsers in the user cache.
- If something really needs root (for example an `apt` package), first check whether `sudo -n true` succeeds. If it does, run the command and record it in `docs/DECISIONS.md`. If it does not, append the exact command to `scripts/needs-sudo.sh` (with a comment saying why each line is needed), use a fallback where one exists, and continue. List every line of that script in the final report.

**Safety rules while you build and test (these are not optional).**

- Never delete or overwrite anything outside `~/argus`, `~/Argus`, `~/.config/argus`, `~/.local/share/argus` and `~/.cache/argus`.
- Before you edit any of my existing config files (`sxhkdrc`, `bspwmrc`, polybar config, `picom.conf`), copy the original to `<file>.argus-backup-<date>`, put your additions inside a clearly marked block (`# >>> argus >>>` … `# <<< argus <<<`), and record the change in `docs/DECISIONS.md`.
- Device-control tests (phase 6) run only against AisleRiot Solitaire, on a bspwm desktop that you switch to and that has no other windows on it. Implement and test the kill switch before you run the control loop for the first time.
- Never send email or messages, never post anything, and never make purchases. During tests, the cloud escalation (phase 9) talks only to a local mock server. Never read, print or log my API keys.
- Every destructive action Argus takes (delete, overwrite, send, run a shell command) must go through the confirmation prompt in the panel, and tests must prove that it does.

---

## 1. My system (detect everything else yourself)

- ASUS TUF laptop, Ubuntu 22.04, X11, bspwm + sxhkd + picom. There is no GNOME panel.
- NVIDIA RTX 4050 Laptop GPU with 6 GB VRAM, 16 GB RAM.
- My bar is at the **bottom** of the screen. From left to right it shows app launchers (Firefox, VS Code, terminal, a clock app, files), and on the right the date and time (`Dec 20 00:23`), Wi-Fi, volume and battery. Detect which program draws it (polybar, tint2, or something else) by reading the running processes and their config files. Do not assume.
- Detect and record in `docs/SYSTEM.md`: Python version, NVIDIA driver and CUDA version (`nvidia-smi`), whether Ollama is installed and its version, which bar program runs and where its config is, whether `xdotool`, `fd`/`fdfind`, `plocate`, `rg`, `ffmpeg` and `wmctrl` are installed, the screen resolution and DPI (`xrandr`, `xdpyinfo`), the PulseAudio/PipeWire setup, and the free disk space.

---

## 2. Constraints

- **Local and offline by default.** Every feature except web search and browsing must work with the network unplugged. Write a test that runs the chat, file search, app opening and screen description with networking blocked (for example in a network namespace started with `unshare -rn`, or with the HTTP proxy pointed at a dead address) and checks that they still work.
- **Lightweight.** With no model loaded and the panel closed, the daemon stays under 150 MB RSS and about 0% CPU. Measure it, do not guess: `ps -o rss,pcpu` sampled over 60 s. Import heavy modules (Playwright, mss, PIL, docx, whisper bindings) lazily, inside the tool that needs them, never at daemon start-up. The Ollama server is a separate process: report its idle RSS separately.
- **Models load on demand and unload when idle.** Use Ollama's `keep_alive` (default 5 minutes, configurable) so VRAM is freed after inactivity.
- **Configurable endpoint.** The model endpoint is set in config (`http://127.0.0.1:11434` by default) so inference can later move to another machine on my network without code changes.

---

## 3. Models — the lightest setup that works, then tuned

**Default: one model for everything — `qwen3.5:4b` from the Ollama library (Q4_K_M, about 3.4 GB).**
Why this model:

- It is natively multimodal (it accepts images), supports tool calling, and has an optional thinking mode. One model covers chat, tool use and screen understanding, so Argus never swaps models and never needs two models in VRAM at once.
- About 3.4 GB of weights leaves roughly 2 GB of the 6 GB VRAM for the KV cache and the vision encoder.
- In independent 2026 tool-calling evaluations, the 4B Qwen3.5 model matched or beat models several times its size.

**Before you settle on it, check what is current.** Run `ollama list`, then do a web search for the Ollama library pages and recent small-model tool-calling benchmarks. If a newer model of 4B parameters or fewer with vision and tool support beats it on your own eval (below), use the newer one and record why in `docs/DECISIONS.md`.

**Fallbacks (record which ones you test):**

- `qwen3.5:2b`: an even lighter option. Use it if the 4B model does not fit alongside the display server's VRAM use, or for a fast "router" pass if you measure a real latency win.
- `qwen3.5:9b`: only on a remote endpoint (another machine), never locally. It does not fit in 6 GB with a useful context.

**Runtime settings for 6 GB VRAM (measure, then set):**

- Set `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0` in a systemd override for the Ollama service.
- Default `num_ctx` is 8192. Raise it only if `nvidia-smi` shows headroom while a screenshot is being processed.
- Send `think: false` for tool routing and short answers (fast). Send `think: true` only for hard multi-step reasoning, and let the agent loop decide which.
- Below 8B parameters, constrain tool-call output with a JSON schema (Ollama's `format` parameter), so a tool call is always valid JSON in the exact shape the registry expects.
- Downscale screenshots before sending them (for example to 1280 px on the long edge). Measure accuracy against VRAM and latency at 1024 / 1280 / 1600 px and record the results.

**Tune it to perfection (phase 10, and continuously):**

1. Build an eval set of at least 150 Argus tasks in `evals/` (JSON lines). Cover every tool: correct tool chosen, correct arguments, refusing to act without confirmation, multi-step chains (for example find a file → open it), screenshots of real windows with questions about them, and tasks the local model should escalate.
2. Write a harness (`scripts/eval.py`) that reports: tool-selection accuracy, argument accuracy, valid-JSON rate, tokens per second, time to first token, and peak VRAM.
3. Tune in this order, re-running the eval after each change: the system prompt and the tool descriptions → `think` on/off per task type → temperature and top-p → `num_ctx` → screenshot size.
4. **Only if** tool-selection accuracy is still below 95% after that tuning: fine-tune with QLoRA (Unsloth, 4-bit) on synthetic Argus tool-call traces. Generate the traces locally, keep them in `evals/train/`, and make sure no eval task leaks into the training data. Export to GGUF Q4_K_M, register it with Ollama as `argus-qwen3.5:4b`, and A/B test it against the base model on the held-out eval. Keep whichever scores higher, and record both scores. QLoRA on a 4B model fits in 6 GB with Unsloth. If it does not, reduce the batch size and sequence length before giving up.

---

## 4. UI — follow the attached Claude Design exactly

The design is in the PDF this prompt came with (and on my Claude Design canvas). Summary of the rules:

- **Colour:** only `#000000` and `#FFFFFF`. No greys, no alpha, no gradients, no shadows, no blur. Emphasis is shown by inverting black and white. Dark mode uses a black ground and white ink; light mode is the exact inverse.
- **Lines:** every rule is a hairline: one device pixel (0.75 px in the design at 1×; it snaps to 1 device pixel). Never anti-alias a line into grey: align lines to the pixel grid. The screen-edge indicator is 1.5 px (2 device pixels on a 1× screen).
- **Corners:** 0 radius everywhere. The only circles are the radio and status dots.
- **Type:** JetBrains Mono only (bundle the font in `~/.local/share/fonts` if it is missing). Sizes and weights: 16/700 (STOP), 14/700 (task titles), 12/400 (messages, rows, input), 11/400 (paths, meta), 10/700 uppercase with tracking (section labels: `› YOU`, `● ARGUS`, `PERMISSIONS`), 10/400 (status line, hints).
- **Glyphs as icons:** `● ○ ◉ ◎ ◇ ▸ › × – ≡ ⌕ ⚠ ■ ▶ ✓ ↖ ↗ ↙ ↘` and the block bars `▁▂▃▄▅▆▇█` for the waveform. No icon fonts and no images.

**Where Argus lives:**

- **The taskbar field** sits in my bottom bar, directly left of the date. It is 340×28, with a hairline border: a 28 px `●` cell, then the text area (`ask argus…`), then a short hint (`⌃␣`), then a 28 px `◉` mic cell.
    - Idle: outlined, with placeholder text.
    - Open: the `●` cell is inverted and the text area takes keyboard focus.
    - Listening: a small block-bar waveform plus `listening`, and the mic cell inverted.
    - Controlling: the whole field is inverted and reads `▶ CONTROLLING · <task>`, with a `■ STOP` cell.
- **How to build the field:** a bar program cannot host a real text box, so do this. The bar module draws the idle field as text (exact glyphs, spacing and label). Clicking it — or pressing the optional hotkey — spawns the UI process. The UI process places a borderless 340×28 input window exactly over the module's position, so the user types "in the taskbar", and opens the panel above it. If the detected bar cannot report the module's position, compute it from the bar's config and the screen geometry and record how in `docs/DECISIONS.md`. If no bar is detected, fall back to a tray icon.
- **The panel** is 380×560. Its right edge lines up with the field's right edge, and it sits 8 px above the bar. It is made of: a 36 px header (`● ARGUS` plus a state tag, and `≡ – ×` buttons), the body, and a 24 px status line (`<model> · <quant>` · `● online`/`○ offline` · `RAM x.x/16G`). There is no input inside the panel: the taskbar field is the input.
- **Panel states (all required, all in both modes):** thread, thinking (blinking block cursor), listening (block-bar waveform with live partial transcript), watching screen (title, source, thin progress line, notes streaming in), controlling (inverted banner, step log, full-width `■ STOP`), web answer (inline `[n]` citations and a numbered sources list), file search (filename, path, matched line with the match inverted; the selected row is inverted), file created (a card with `Open` / `Show in folder`), confirm (`DELETE`/`SEND`/`RUN` chips, the exact command in a bordered block, affected items, "undo: not possible", `Allow once` outlined and `Deny` filled — Enter means Deny), escalation (`Claude` / `ChatGPT` / `Gemini` radio rows with key status, what will be sent, `Send to …` / `Keep local` — never automatic), settings (local model, cloud fallback, voice input, spoken replies, panel corner `↖ ↗ ↙ ↘`, start on login, permissions: screen / input control / file access / web).
- **Screen-edge indicator:** while Argus controls the device, draw a 1.5 px white border around the whole display (an override-redirect, click-through X11 window on top of everything, which picom must not shadow or blur), plus an inverted label at top centre: `● ARGUS IS CONTROLLING THIS DEVICE   ESC ESC TO STOP`.
- **Motion:** the cursor blinks at 530 ms and the waveform animates. Respect a "reduce motion" setting by holding them still.

**Toolkit:** use **GTK 3 via PyGObject**, not GTK 4. GTK 4 removed the ability to position windows on X11, which the field overlay, the panel and the edge window all need. Keep the UI in a separate process that starts when the field is clicked and exits shortly after the panel closes, so it costs no RAM while idle. Measure its RSS while open. If it is above about 60 MB, try Tk with a bundled JetBrains Mono as the alternative, measure that too, and keep the lighter one that still matches the design pixel for pixel.

---

## 5. Features

**Core**

1. **Chat:** general questions, streamed token by token into the panel, with Markdown rendered as plain monospace text.
2. **See the screen:** screenshot with `mss`, downscale, and send it to the multimodal model. YouTube summary: use the video's transcript when one is available (this is web access). Otherwise sample frames (one every N seconds, adaptive), and optionally transcribe system audio locally with whisper.cpp from the PulseAudio monitor source. Show progress in the "watching" state.
3. **Control the device:** `xdotool` plus XTest (this is X11, so do not use ydotool). Run an observe → think → act loop with a step budget and a per-step timeout. Show the STOP control and the edge indicator while it runs. Global kill switch: pressing Esc twice within 600 ms, `argus stop` on the command line, and an sxhkd binding (added inside the marked block) all stop the loop within 200 ms and release any held keys and mouse buttons. Test case: learn and play AisleRiot Klondike.
4. **Web:** Playwright with Chromium, headless by default: search, fetch, extract readable text, then answer with numbered citations. Every claim in the answer maps to a source in the list.
5. **Open apps:** resolve `.desktop` entries by name, with fuzzy matching, from `/usr/share/applications`, `~/.local/share/applications` and Flatpak exports.
6. **Find files:** by name (`fd`/`fdfind`, then `plocate` for the whole disk) and by content (`rg`), for example "find the file with the word 'dawg' in it". Show results in the file-search state, with the match inverted.
7. **Escalation:** when the local model cannot handle a task (a context limit, low confidence, or the user asks), offer — never send automatically — to forward it to Claude, ChatGPT or Gemini. Keys live in the system keyring (`keyring` with the Secret Service backend). Show exactly what will be sent before sending.

**Extended**

8. **Create files:** `.docx` with python-docx, and posters as HTML/CSS rendered to PNG/PDF with Playwright. Save to `~/Argus/out`, and show the file-created card.
9. **Voice:** whisper.cpp for speech-to-text (the `base.en` or `small.en` model; measure both for speed against accuracy), and Piper for text-to-speech. Both run locally and sit behind the mic toggle. Voice is off by default.

---

## 6. Architecture

- A **Python daemon** run as a `systemd --user` service (`argus.service`, `Restart=on-failure`), plus the **UI process** described above, talking over a Unix socket at `$XDG_RUNTIME_DIR/argus.sock` using JSON lines. Also provide a CLI, `argus`, with the subcommands `chat`, `stop`, `status`, `eval` and `logs`.
- **Tool registry:** every capability is a tool with a name, a description, a JSON schema for its arguments, a permission class (`screen`, `input`, `files`, `web`, `shell`) and a `destructive` flag. The agent loop plans, calls tools, observes results, and stops on success, on the step budget, or on STOP.
- **Permissions:** checked per tool against the settings. A destructive action always raises the confirmation state in the panel and blocks until the user answers. The answer applies to that one action only.
- **Paths:** logs in `~/.local/share/argus/logs` (rotated), config in `~/.config/argus/config.toml` (commented defaults are written on first run), output files in `~/Argus/out`.
- **Code style:** comment explicitly. In every comment and doc, write each detail out in full instead of referring elsewhere — never "same as X" or "see above". Use type hints throughout. Keep each module small.

---

## 7. Phases (run them all, in order, with a gate after each)

| # | Phase | The gate must show |
|---|---|---|
| 0 | Inspect the system; write `docs/SYSTEM.md`, `docs/PLAN.md` and `docs/DECISIONS.md` (stack, models, VRAM budget table, toolkit choice with RAM numbers); install the base dependencies | Every detected fact recorded; Ollama responds; `qwen3.5:4b` pulled; the plan is written. **Do not wait for approval — continue.** |
| 1 | Daemon, model client, streamed text chat in the terminal (`argus chat`) | A streamed answer; the model unloads after `keep_alive`; idle RSS measured |
| 2 | UI: taskbar-field module, overlay input, panel, all states (fed with mock data where a later phase supplies the real data), dark and light | A screenshot of every state, compared against the design PDF; UI RSS measured |
| 3 | Open apps and file search | The "dawg" test: create a temporary file containing the word, find it, and show it in the file-search state |
| 4 | Web search and browsing with sources | An answer where every `[n]` maps to a fetched URL; offline mode reports cleanly that the web is unavailable |
| 5 | Screen understanding and the YouTube summary | A screenshot question answered correctly; the transcript path and the frame-sampling path both work |
| 6 | Device control, kill switch and edge indicator | The kill switch is tested first (stops within 200 ms); then Solitaire plays at least 20 valid moves |
| 7 | File creation | `cats.docx` and a poster PDF/PNG in `~/Argus/out`; the file card opens them |
| 8 | Voice | Mic toggle → transcript → answer → spoken reply; time to first word measured |
| 9 | Cloud escalation (mock server only) | The confirm state appears; nothing is sent without "Send"; keys are read from the keyring, never logged |
| 10 | Model tuning, resource tuning, final report | The eval scores before and after tuning; idle daemon RSS/CPU; Ollama idle RSS; peak VRAM per feature; `docs/REPORT.md` |

---

## 8. Final report (`docs/REPORT.md`) — the last thing you write

1. What works, with a pointer to each phase's verify file.
2. Measured numbers: idle RSS/CPU of the daemon, the UI's RSS while open, Ollama idle RSS, peak VRAM per feature, tokens/s, time to first token, eval accuracy before and after tuning, and whether fine-tuning was used.
3. Everything degraded or open, with the reason.
4. Every line of `scripts/needs-sudo.sh`, with why each is needed.
5. Every change made to my config files, and where each backup is.
6. Three concrete next steps.

Begin with phase 0 now, and do not stop until `docs/REPORT.md` is written.
