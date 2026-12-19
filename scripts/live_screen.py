"""Ask the real model about a known window on a private display, at three image sizes. Prints accuracy, time and VRAM."""
from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from argus import config  # noqa: E402
from argus.llm import Client  # noqa: E402
from argus.testing import Xvfb  # noqa: E402

QUESTIONS = [("What is the total on the invoice?", "1,284"), ("What is the invoice number?", "ax-2207"), ("Who is the invoice for?", "mira"),
             ("What error does the terminal window show?", "refused"), ("Which port is in the error message?", "5432"),
             ("What time is the dentist appointment?", "16:40"), ("How many unread messages are there?", "7"), ("What is the battery level?", "83")]


def windows() -> tk.Tk:
    """Four small windows with ordinary 13 px interface text on a 1920x1200 screen."""
    root = tk.Tk()
    root.geometry("1920x1200+0+0")
    root.overrideredirect(True)
    root.configure(bg="#2b3a4a")
    for x, y, title, text, back, ink in (
            (80, 90, "Invoice - LibreOffice", "INVOICE AX-2207\n\nBill to: Mira Kapoor\nConsulting  12 h   1,140.00\nTravel             144.00\nTotal            1,284.00 EUR", "#ffffff", "#222222"),
            (950, 130, "Terminal", "$ psql -h db.local\npsql: error: connection to server at \"db.local\"\nport 5432 failed: Connection refused\n$ _", "#101010", "#d0d0d0"),
            (140, 660, "Calendar", "Sunday 20 December\n10:00  Call with Jonas\n16:40  Dentist, Dr. Rao\n19:30  Dinner", "#fafafa", "#333333"),
            (1000, 700, "Mail (7 unread)", "Inbox  7 unread\nLandlord: December rent\nArXiv digest\nBattery 83%   Wi-Fi: home", "#f2f2f2", "#333333")):
        tk.Label(root, text=title, font=("DejaVu Sans", -13, "bold"), bg="#c8c8c8", fg="#111111", width=66, anchor="w").place(x=x, y=y)
        tk.Label(root, text=text, font=("DejaVu Sans Mono", -13), bg=back, fg=ink, justify="left", anchor="nw", width=66, height=14).place(x=x, y=y + 22)
    for _ in range(5):
        root.update()
    return root


def main() -> None:
    from argus.tools import screen
    client = Client(config.load()["model"])
    with Xvfb("1920x1200x24") as display:
        os.environ["DISPLAY"] = display.name
        root = windows()
        picture = screen.grab()
        for edge in [int(v) for v in sys.argv[1:]] or [1024, 1280, 1600]:
            data, right, first, peak = screen.encode(picture, edge), 0, [], 0
            for question, expected in QUESTIONS:
                reply = client.complete([{"role": "user", "content": question + " Answer briefly.", "images": [data]}], max_tokens=80, temperature=0.0)
                right += expected in reply.lower()
                first.append(client.last["ttft"])
                used = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout
                peak = max(peak, int(used))
            print(f"{edge} px: {right}/{len(QUESTIONS)} correct, first token {sum(first) / len(first):.2f} s on average, "
                  f"{client.last['prompt_tokens']} prompt tokens, VRAM {peak} MiB", flush=True)
        root.destroy()


if __name__ == "__main__":
    main()
