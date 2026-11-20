# Deployment

## Map server (`gewerbe-map` container)

Static Caddy server for the map, independent of Paperclip. It serves this
checkout live (read-only mount), so `git pull` updates the site, and it
exposes only `index.html` and `data/`. `.git`, `osm/` and the sources stay
private (see `Caddyfile`).

```sh
docker run -d --name gewerbe-map --restart unless-stopped --memory 64m \
  -p 127.0.0.1:8095:8095 \
  -v "$PWD":/srv:ro -v "$PWD/deploy/Caddyfile":/etc/caddy/Caddyfile:ro \
  caddy:2-alpine
curl -sI http://127.0.0.1:8095/ | head -1        # 200
```

Public URL: `gewerbe.martin-agent.win` through the Cloudflare tunnel
(`paperclip-cloudflared-1`, host network). The tunnel's public-hostname
service must be **`http://127.0.0.1:8095`**. See `docs/OPERATIONS.md` for the
current state.

## Shared Playwright (`deploy/playwright/`)

One Playwright + Chromium for every CLI agent on the host:
`deploy/playwright/install.sh` (re)creates the image, the
`ws://127.0.0.1:3001/` server, the `playwright` wrapper and the agent pointers.
Usage: `deploy/playwright/README.md`. Browser smoke test for the map:
`playwright python ui_check.py`.

## Shared Graphify (`deploy/graphify/`)

Code knowledge graph for every agent: `deploy/graphify/install.sh` builds the
`graphify-runtime` image, installs the `graphify`/`graphify-python` commands and
registers the skill with every agent. Usage: `deploy/graphify/README.md`.
