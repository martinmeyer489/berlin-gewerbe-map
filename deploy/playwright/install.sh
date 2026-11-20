#!/usr/bin/env bash
# (Re)create the shared Playwright setup on this host — idempotent.
#   1. image playwright-runtime:1.65.2 (jobs-assistant-applier + chmod 711 /root)
#   2. container playwright-server on ws://127.0.0.1:3001/
#   3. ~/.local/bin/playwright wrapper + ~/PLAYWRIGHT.md
#   4. pointer for agents in ~/.claude/CLAUDE.md and ~/.config/opencode/AGENTS.md
set -euo pipefail
cd "$(dirname "$0")"
IMG=playwright-runtime:1.65.2

docker build -q -t "$IMG" . >/dev/null
docker rm -f playwright-server >/dev/null 2>&1 || true
docker run -d --name playwright-server --restart unless-stopped --network host \
  --memory 1g --shm-size 512m -u "$(id -u):$(id -g)" -e HOME=/tmp \
  -e PLAYWRIGHT_BROWSERS_PATH=/root/.cache/ms-playwright \
  --entrypoint python "$IMG" -m playwright run-server --host 127.0.0.1 --port 3001 >/dev/null

install -m 755 playwright "$HOME/.local/bin/playwright"
cp README.md "$HOME/PLAYWRIGHT.md"

POINTER='## Browser automation
Shared Playwright + Chromium is installed for all agents — read ~/PLAYWRIGHT.md before
installing anything. Use the `playwright` command (e.g. `playwright screenshot URL out.png`,
`playwright python script.py`) or connect to ws://127.0.0.1:3001/ (Playwright 1.65.x).'
for f in "$HOME/.claude/CLAUDE.md" "$HOME/.config/opencode/AGENTS.md"; do
  mkdir -p "$(dirname "$f")"
  grep -q "^## Browser automation" "$f" 2>/dev/null || printf '\n%s\n' "$POINTER" >> "$f"
done
echo "playwright-server: $(docker inspect -f '{{.State.Status}}' playwright-server) on ws://127.0.0.1:3001/"
