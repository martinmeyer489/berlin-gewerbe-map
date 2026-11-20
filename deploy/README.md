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

## Shared agent tools

Playwright, Graphify, the agent guard/brief hooks and the shared skills are not part of
this repo. They live in the **MartinAgent** repo (`toolkit/`), installed for every agent
at `~/.agent-toolkit` (`toolkit/install.sh`, `--check` to verify). Browser smoke test for
the map: `playwright python ui_check.py`.
