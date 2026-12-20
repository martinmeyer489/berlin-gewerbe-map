# Deployment

## Map server (`gewerbe-map` container)

Static Caddy server for the map, independent of Paperclip. It serves the
Next.js static export (`web/out/`), the search-engine pages (`seo_out/current/`,
written by `seo.py`) plus live pipeline data (`data/`) from this
checkout (read-only mount). `.git`, `osm/`, `web/src/` and the Python sources
stay private (see `Caddyfile`).

Rebuild the frontend with Docker (`node:22-slim`, no node on host):

```sh
docker run --rm --memory 1200m -u "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$PWD/web":/app -w /app node:22-slim npm run build
```

```sh
docker run -d --name gewerbe-map --restart unless-stopped --memory 64m \
  -p 127.0.0.1:8095:8095 \
  -v "$PWD":/srv:ro -v "$PWD/deploy/Caddyfile":/etc/caddy/Caddyfile:ro \
  caddy:2-alpine
curl -sI http://127.0.0.1:8095/ | head -1        # 200
```

A changed `Caddyfile` needs `docker restart gewerbe-map`: git replaces the file, and the container keeps
the old one until it restarts. First deploy of the search-engine pages, in this order: build the
frontend, `python3 seo.py`, then restart.

Public URL: `gewerbe.martin-agent.win` through the Cloudflare tunnel
(`paperclip-cloudflared-1`, host network). The tunnel's public-hostname
service must be **`http://127.0.0.1:8095`**. See `docs/OPERATIONS.md` for the
current state.

## Shared agent tools

Playwright, Graphify, the agent guard/brief hooks and the shared skills are not part of
this repo. They live in the **MartinAgent** repo (`toolkit/`), installed for every agent
at `~/.agent-toolkit` (`toolkit/install.sh`, `--check` to verify). Browser smoke test for
the map: `playwright python ui_check.py`.
