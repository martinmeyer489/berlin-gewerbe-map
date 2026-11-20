# Shared Playwright on this host

Any CLI agent (Claude Code, opencode, Devin, …) can drive a real Chromium here.
The host has no node/pip — Playwright runs in Docker from the image
`playwright-runtime:1.65.2` (= jobs-assistant-applier + `chmod 711 /root`;
Playwright 1.65.2 Python, Chromium + headless shell, all system libs).

## 1. `playwright` command (on PATH: ~/.local/bin/playwright)

Runs in the current directory with host networking (http://127.0.0.1:<port> works),
output files owned by you.

    playwright screenshot --full-page --wait-for-timeout 3000 http://127.0.0.1:8095/ shot.png
    playwright pdf https://example.com out.pdf
    playwright python check.py          # any Python Playwright script

## 2. Persistent server: ws://127.0.0.1:3001/

Container `playwright-server` (restart unless-stopped, 1 GB RAM cap, localhost only).
Clients must be Playwright **1.65.x**:

    browser = p.chromium.connect("ws://127.0.0.1:3001/")      # Python
    const browser = await chromium.connect("ws://127.0.0.1:3001/");  // Node

## Notes
- The box has ~3.8 GB RAM and a small disk: close browsers, don't install another
  Playwright/Chromium copy — reuse this one.
- If `jobs-assistant-applier` is rebuilt, playwright-runtime keeps working (own tag).
- Rebuild/restore everything: `deploy/playwright/install.sh` in the berlin-gewerbe-map repo.
