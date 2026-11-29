# Operations — State & Runbook

Last updated: 2026-11-29. Shared operational reference for maintainers and coding agents.

## Architecture & Deployment

| Component | Details |
|---|---|
| Canonical repo | `github.com/martinmeyer489/berlin-gewerbe-map` (`main`) |
| Map server | Docker container `gewerbe-map` (`caddy:2-alpine`) → `127.0.0.1:8095`, serving `web/out/` + `data/` (see `deploy/README.md`) |
| Public URL | `https://gewerbe.martin-agent.win` via Cloudflare Tunnel (`http://127.0.0.1:8095`) |
| Analytical DB | Cloudflare D1 `berlin-gewerbe` (SQLite edge database, WEUR; schema in `d1/schema.sql`, incl. `kiez_profiles` + `founder_evaluations`) |
| Cloudflare token (not in git) | `~/.config/berlin-gewerbe/cf-api-token` or `CF_API_TOKEN` env var (`D1: Edit` scope) |
| OSM extract (not in git) | `osm/berlin.gpkg` (Geofabrik Berlin GeoPackage; `enrich.py` falls back automatically to `data/layers/*.geojson` when omitted) |
| WFS & Geocode cache (not in git) | `data/cache/planning/`, `data/cache/alkis/`, `data/cache/kieze/`, `data/cache/geocode.json` |

## Host Constraints

- Constrained Linux VPS (~3.8 GB RAM, no swap): cap build containers (`--memory 1200m`).
- Check free disk (`df -h /`) before downloading Geofabrik extracts (`osm/berlin.gpkg` is ~310 MB).
- Node.js builds run inside `node:22-slim` Docker (`--network host`).

## Runbook

```sh
./pipeline.sh                       # scrape -> normalize -> enrich -> assess -> D1 sync (resumable)
python3 test_normalize.py && python3 test_assess.py && python3 test_sync_d1.py
docker run --rm --network host --memory 1200m -u "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$PWD/web":/app -w /app node:22-slim sh -c "npx tsc --noEmit && npm run build"
playwright python ui_check.py       # browser smoke test (desktop, heatmaps, inspector, mobile)
```
