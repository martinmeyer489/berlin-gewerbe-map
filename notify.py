#!/usr/bin/env python3
"""Send a short message to the owner's Telegram chat (stdlib only).

Reads TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID from the environment; when they are
not set, it re-runs itself through `agent-secret exec` (the shared key store),
so the token never appears in a command line, log or repo. Without either, the
message is only printed.

    python3 notify.py "text"
    echo "text" | python3 notify.py --stdin
"""
import json
import os
import shutil
import subprocess
import sys
import urllib.request


def send(text: str) -> bool:
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return False
    body = json.dumps({"chat_id": chat, "text": text[:4000],
                       "disable_web_page_preview": True}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage",
                                 data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status == 200
    except Exception as e:  # never print the URL: it contains the token
        print(f"telegram send failed: {type(e).__name__}", file=sys.stderr)
        return False


def main() -> int:
    text = sys.stdin.read() if "--stdin" in sys.argv else " ".join(a for a in sys.argv[1:])
    text = text.strip()
    if not text:
        return 0
    print(text)
    if os.environ.get("TELEGRAM_BOT_TOKEN"):
        return 0 if send(text) else 1
    if os.environ.get("NOTIFY_NO_REEXEC") or not shutil.which("agent-secret"):
        return 0
    env = dict(os.environ, NOTIFY_NO_REEXEC="1")
    r = subprocess.run(["agent-secret", "exec", "TELEGRAM_BOT_TOKEN,TELEGRAM_CHAT_ID", "--",
                        sys.executable, os.path.abspath(__file__), "--stdin"],
                       input=text, text=True, env=env, stdout=subprocess.DEVNULL)
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
