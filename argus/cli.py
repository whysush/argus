"""Command line: argus chat | stop | status | eval | logs | ui | daemon."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys

from argus import config


def connect(role: str, timeout: float | None = None):
    from argus.client import DaemonClient
    try:
        return DaemonClient(role, timeout)
    except OSError:
        sys.exit("argus: the daemon is not running. start it with: systemctl --user start argus")


def ask(client, text: str) -> bool:
    """Send one request and print the answer as it streams. Questions are answered in the panel, not here."""
    client.send(cmd="ask", text=text)
    shown = last_state = ""
    for event in client.events():
        kind = event["ev"]
        if kind == "accepted" and not event["ok"]:
            print("argus is busy with another request. stop it with: argus stop")
            return False
        if kind == "view":
            state = event["view"]["state"]
            if state != last_state and state in ("confirm", "escalate"):
                print("[waiting for your decision in the panel]", flush=True)
            last_state = state
        elif kind == "token":
            shown += event["text"]
            print(event["text"], end="", flush=True)
        elif kind == "done":
            # Tools such as web search add a source list that was not streamed.
            final = event["text"]
            print(final[len(shown):] if final.startswith(shown) else "" if final in shown else final, end="")
            print()
            return event["ok"]
    return False


def chat(words: list[str]) -> int:
    client = connect("cli")
    if words:
        return 0 if ask(client, " ".join(words)) else 1
    while True:
        try:
            text = input("› ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if text:
            ask(client, text)


def main() -> None:
    if sys.argv[1:2] == ["ui"]:  # The UI has options of its own.
        from argus.ui.__main__ import main as ui_main
        return ui_main(sys.argv[2:])
    parser = argparse.ArgumentParser(prog="argus", description="Local-first desktop assistant")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("chat", help="ask one question, or start a chat").add_argument("text", nargs="*")
    commands.add_parser("stop", help="stop whatever Argus is doing")
    commands.add_parser("status", help="show the daemon's state")
    commands.add_parser("logs", help="show recent log lines").add_argument("-n", type=int, default=40)
    commands.add_parser("eval", help="run the evaluation").add_argument("rest", nargs=argparse.REMAINDER)
    commands.add_parser("ui", help="open the panel")
    commands.add_parser("key", help="store an API key in the system keyring").add_argument(
        "provider", choices=["claude", "chatgpt", "gemini"])
    commands.add_parser("learn", help="learn the installed programs: their menus, buttons and shortcuts").add_argument(
        "rest", nargs=argparse.REMAINDER, help="names of programs, or --again for all")
    commands.add_parser("check", help="show what device control can do on this computer")
    commands.add_parser("daemon", help="run the daemon in the foreground")
    args = parser.parse_args()
    if args.command == "chat":
        sys.exit(chat(args.text))
    elif args.command == "stop":
        client = connect("", timeout=3)
        client.send(cmd="stop")
        client.wait("stopped")
        print("stopped")
    elif args.command == "status":
        client = connect("", timeout=3)
        client.send(cmd="status")
        print(json.dumps(client.wait("status"), indent=2))
    elif args.command == "learn":
        from argus.learn import main as learn_main
        sys.exit(learn_main(args.rest))
    elif args.command == "check":
        from argus.doctor import main as check_main
        sys.exit(check_main())
    elif args.command == "logs":
        subprocess.run(["tail", "-n", str(args.n), str(config.DATA_DIR / "logs/argus.log")])
    elif args.command == "eval":
        from pathlib import Path
        sys.exit(subprocess.run([sys.executable, str(Path(__file__).parent.parent / "scripts/eval.py"),
                                 *args.rest]).returncode)
    elif args.command == "key":
        import getpass
        import keyring
        from argus.cloud import SERVICE
        keyring.set_password(SERVICE, args.provider, getpass.getpass(f"{args.provider} API key (not shown): "))
        print("stored in the system keyring")
    elif args.command == "daemon":
        from argus.daemon import main as daemon_main
        daemon_main()


if __name__ == "__main__":
    main()
