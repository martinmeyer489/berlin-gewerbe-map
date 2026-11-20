# Operations — state & runbook

Last updated: 2026-11-20. Update this file when infrastructure changes. It is the
shared memory for humans and agents.

## Where things are

| What | Where |
|---|---|
| Canonical code | GitHub `martinmeyer489/berlin-gewerbe-map` (private), branch `main` |
| Working clone on the VPS | `~/berlin-gewerbe-map-git` (served live by `gewerbe-map`) |
| Stale copies — don't edit | `~/berlin-gewerbe-map` (old, pre-GitHub); Paperclip's clone under `~/paperclip/data/instances/default/projects/…/berlin-gewerbe-map` (Paperclip serves it on `172.18.0.2:8095` while running) |
| Map server | container `gewerbe-map` (Caddy) → `127.0.0.1:8095`, see `deploy/README.md` |
| Public URL | `gewerbe.martin-agent.win` via Cloudflare tunnel (`paperclip-cloudflared-1`, remote-managed config) |
| Database | Cloudflare D1 `berlin-gewerbe`, id `c5355ef2-43e9-4911-afa4-2ecb82f0d529`, WEUR |
| Cloudflare token (not in git) | `~/.config/berlin-gewerbe/cf-api-token` — needs D1 Edit (+ Cloudflare Tunnel Edit to change routes) |
| OSM extract (not in git) | `osm/berlin.gpkg`, re-download: see `osm/README` (deleted 2026-11-20 to free disk — fetch again before `enrich.py`) |
| WFS cache (not in git) | `data/cache/planning/` |
| Shared Playwright | `deploy/playwright/` → `playwright` command + `ws://127.0.0.1:3001/` |
| Shared Graphify | `deploy/graphify/` → `graphify` command (Docker image `graphify-runtime:0.9.113`), skills for Claude Code/opencode/Devin/Antigravity/~/.agents |

Tunnel ingress (as of 2026-11-20): `paperclip` → `localhost:8000`, `energy` → `localhost:8090`,
`slotschmiede` → `172.18.0.2:8322`, `gewerbe` → `172.18.0.2:8095`, `martin` → `172.18.0.2:8096`.
The `172.18.0.2` routes only work while the Paperclip container runs.

## Open items

1. **gewerbe.martin-agent.win returns 502.** Paperclip was stopped on 2026-11-20 (clean
   `docker compose stop`, not caused by this project). Fix either way:
   - Cloudflare dashboard → Zero Trust → Networks → Tunnels → Public Hostname →
     `gewerbe` → service `http://127.0.0.1:8095` (preferred: independent of Paperclip), or
   - restart Paperclip (`cd ~/paperclip && docker compose start`) after updating its clone.
     **Ask the owner first** — Paperclip is their main platform.
2. **D1 is empty** (schema only). Once the token file exists: `python3 sync_d1.py`.
3. **More listing sources:** plan in `docs/LISTING_SOURCES.md` (start with degewo).

## Host constraints

- ~3.8 GB RAM, no swap; Paperclip + Postgres use ~3 GB when running. Cap containers (`--memory`).
- Small disk (38 GB, often > 90 % full; other projects' Docker builds fill it).
  Check `df -h /` before large downloads. `osm/berlin.gpkg` is 310 MB.
- No node or pip on the host. Use Docker images (`playwright-runtime`, `graphify-runtime`, `paperclip-devin` has node 24).
  Installing binaries straight onto the host is blocked by the agent permission policy, so wrap tools in Docker.
- Docker's default bridge network has **no DNS**: use `--network host` for `docker build`/`run` that need the internet.
- The Cloudflare MCP connector covers D1/KV/R2/Hyperdrive/Workers only — no tunnel/DNS tools.

## Runbook

```sh
./pipeline.sh                       # scrape → enrich → assess → D1 sync (resumable)
python3 test_normalize.py && python3 test_assess.py && python3 test_sync_d1.py
playwright python ui_check.py       # browser smoke test, screenshots in .shots/
graphify query "<question>"         # code graph (auto-rebuilt by git hooks)
git push origin main                # gewerbe-map serves the checkout live
```
