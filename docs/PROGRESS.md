# Progress

- Done: phases 0 to 10, and the control of any program with `argus learn` (`docs/verify/apps.md`). The result is in `docs/REPORT.md`.

## Open problems

- The socket file `/tmp/.X11-unix/X0` is missing until the next login (decision 37).
- Solitaire with three-card deals is fixed on a private display (decision 49). It was not repeated on the real desktop.
- Program control: 21 of 24 test tasks were done in the last full run. Open after three rounds of fixes: choosing the smallest board in Mines, creating a playlist in Rhythmbox. Sometimes Argus does not notice that it has finished and goes on.
- Program control was tested on hidden desktops only, not in the real session, and not on Wayland or another laptop.
- The taskbar field was only tested in a private GNOME Shell. It loads in the real one at the next login.
- No real cloud request, real microphone or real person's voice was tested.
- Web search covers Wikipedia, Google News and Stack Overflow only (decision 21).
