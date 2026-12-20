# Operations — State & Runbook

Last updated: 2026-12-20. Shared operational reference for maintainers and coding agents.

## Architecture & Deployment

| Component | Details |
|---|---|
| Canonical repo | `github.com/martinmeyer489/berlin-gewerbe-map` (`main`) |
| Map server | Docker container `gewerbe-map` (`caddy:2-alpine`) → `127.0.0.1:8095`, serving `web/out/` + `seo_out/current/` + `data/` (see `deploy/README.md`) |
| Public URL | `https://gewerbe.martin-agent.win` via Cloudflare Tunnel (`http://127.0.0.1:8095`) |
| System of record | Cloudflare D1 `berlin-gewerbe` (WEUR; `d1/schema.sql`, only written by `store.py`) |
| Raw pages + backups | R2 bucket `berlin-gewerbe-raw`: `<source>/<date>/<list or detail>/…html.gz` (off by default, 90 days), `backups/<date>/` (kept) |
| Cloudflare token (not in git) | `agent-secret exec CLOUDFLARE_API_TOKEN -- …`; `CF_API_TOKEN` and `~/.config/berlin-gewerbe/cf-api-token` also work (D1 Edit + R2 Edit) |
| OSM extract (not in git) | `osm/berlin.gpkg` (Geofabrik Berlin GeoPackage; `enrich.py` falls back automatically to `data/layers/*.geojson` when omitted) |
| WFS & Geocode cache (not in git) | `data/cache/planning/`, `data/cache/alkis/`, `data/cache/kieze/`, `data/cache/geocode.json` |

## Host Constraints

- Constrained Linux VPS (~3.8 GB RAM, no swap): cap build containers (`--memory 1200m`).
- Check free disk (`df -h /`) before downloading Geofabrik extracts (`osm/berlin.gpkg` is ~310 MB).
- Node.js builds run inside `node:22-slim` Docker (`--network host`).

## Runbook

```sh
agent-secret exec CLOUDFLARE_API_TOKEN -- ./pipeline.sh   # scrape -> D1 -> export -> enrich -> assess -> D1 -> insights
./pipeline.sh --no-store            # without Cloudflare: files only, no history
python3 test_normalize.py && python3 test_sources.py && python3 test_assess.py && python3 test_store.py && python3 test_insights.py && python3 test_seo.py
python3 seo.py                      # search-engine pages only (seconds, no network)
docker run --rm --network host --memory 1200m -u "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$PWD/web":/app -w /app node:22-slim sh -c "npx tsc --noEmit && npm run build"
playwright python ui_check.py       # browser smoke test (desktop, heatmaps, inspector, mobile)
```

## Search-engine pages

`seo.py` renders into `seo_out/` (git-ignored); see `docs/SEO.md`. Check after a deploy: `/robots.txt`,
`/sitemap.xml` and `/gewerbemieten-berlin` return 200, an unknown path returns 404. `seo_out/current` must
exist before Caddy loads the new `deploy/Caddyfile`, otherwise these paths are 404.

Open items:
- First deploy (steps in `deploy/README.md`), then submit the sitemap in Google Search Console.
- Impressum and Datenschutz need the owner's details (`legal/README.md`).
- Add `python3 test_seo.py` to `.github/workflows` (the push token can't change workflows).

## History store

All commands run as `agent-secret exec CLOUDFLARE_API_TOKEN -- python3 store.py <command>`;
each one takes `--dry-run`, and `--memory` rehearses on an empty in-memory database.

| Command | What it does |
|---|---|
| `migrate` | Create or extend the schema. Additive, repeatable |
| `backfill-git` | Replay the git revisions of `data/listings.json`. Run once after `migrate`; repeatable |
| `stats` | Ads, events, recent runs (read only) |
| `export` | Rewrite `data/listings.json`. Refuses to drop more than half of the ads without `--force` |
| `flush` | Record crawls waiting in `data/pending/` (every scrape does this first anyway) |
| `ingest-enriched` | Store Kiez, zoning and scores after `assess.py` |
| `backup` / `restore DATE` | All tables as gzipped JSONL in R2 (`deploy/daily.sh` does it on Sundays) |
| `lifecycle` | Set the 90-day expiry for raw pages |

**Run status** (`runs.status`): `ok`; `partial` (not a full crawl, see `runs.error` for the reason); `failed`; `suspect` (complete, but
below 60 % of the expected number). Only `ok` runs mark ads as gone. Expected = median of the last
7 ok runs or the last ok run, whichever is higher; with fewer than 3 ok runs also the ads online in D1.

**Pipeline exit codes** (shown in the Telegram summary; systemd lists non-zero runs as failed)

| Code | Meaning | Do |
|---|---|---|
| 10 | Map refreshed, but a source is `suspect` or `failed`, or none was crawled; or `seo.py` failed ("WARNING" in the log, the old pages stay online) | Open the source's site. Parser broken: fix it. Drop is real: nothing (three similar days in a row are accepted) or run once with `STORE_ACCEPT_LOW=<source>`. Zero ads are only accepted that way |
| 3 | D1 unreachable. The crawl is in `data/pending/`; the map was not changed | Nothing, the next run records it; or `store.py flush` |
| other | A step crashed | See `data/logs/run-<date>.log` |

**Pausing a source.** A source that is not crawled is left alone: none of its ads is marked gone. After
3 days they are exported with `stale: true` (shown as "Zuletzt gesehen am …"), and the summary and
`store.py stats` count them. Set
`KLEINANZEIGEN_PAUSED=1` to pause Kleinanzeigen. Landlords are switched off in
`ADAPTERS` (`sources/state_landlords.py`).

**Raw pages are not kept by default.** Set `RAW_ARCHIVE_SOURCES=<source>[,<source>]` to archive a
source, only if its terms allow copies. An adapter must call `cloudflare.ARCHIVE.page(source, url, html)`
for this to have an effect; only the Kleinanzeigen fetcher does so far.

**90-day expiry of raw pages.** `store.py lifecycle --dry-run` prints the rules, `store.py lifecycle`
sets them. There is one rule per source prefix (`kleinanzeigen/`, `wbm/`, …), so `backups/` never
expires. Add a new source to `SOURCES` in `store.py` and run it again. It replaces all rules of the
bucket. Never add a delete rule with an empty prefix.

### Restore

1. **Bad write within the last days:** D1 Time Travel (7 days on the free plan, 30 on paid), in place:
   `npx wrangler d1 time-travel restore berlin-gewerbe --timestamp=<RFC3339>`. It
   overwrites the database in place. Stop the timer first. There is no node on this host: run it in
   `node:22-slim` or use another machine.
2. **Older, or database lost:** create an empty D1 database, then with `D1_DATABASE_ID=<new id>` set:
   `store.py migrate`, `store.py restore <date>`, `store.py stats`. Restore only adds missing rows, so it
   can be repeated, and it can also refill rows missing from the existing database. The frozen per-use
   tables alone are 42 000 rows plus two index entries each, so a full restore exceeds the free plan's
   100 000 writes per day. The history tables are loaded first; run it again after 00:00 UTC for the rest.
   Then change `DEFAULT_DB_ID` in `cloudflare.py`.
3. `store.py export`, then `./pipeline.sh --no-scrape`.

## Market insights

`agent-secret exec CLOUDFLARE_API_TOKEN -- python3 insights.py` reads D1 (SELECT only) and replaces
`data/insights/` as a whole (git-ignored, about 2 500 small files, 10 MB on disk). `pipeline.sh` runs it last; if it fails, the
log has a WARNING, the old files stay and the exit code does not change. It prints the rows it read: about
9 000 with 2 270 ads, growing with the number of ads ever seen (free plan: 5 million per day).

| Shown | From when |
|---|---|
| First seen, price changes, "Zuletzt gesehen am …" | always |
| "Seit N Tagen online" | ads that appeared after the first `ok` run of their source, crawls at most 3 days apart |
| Median and range of comparables | 5 offers: same category, area ±30 %, same Kiez or 1 km, else 2.5 km, last 12 months |
| Price indicator | 8 such offers whose middle half spans less than factor 3. Outside the middle half = low/high; under half the median = "Auffällig niedrig" |
| Median €/m² of a Kiez or Ortsteil | 5 offers |
| New / gone / price cuts per week | 2 finished weeks (Mon–Sun) with at least 5 `ok` runs of every main source (≥ 10 % of the ads) |
| Median time online | 28 days of observation and 10 measured endings (5 among comparables); Kaplan-Meier, so running ads count |
| Cheap past offers that went quickly | 5 of them, start and end measured, offline within 14 days |

**Open item (2026-12-20):** the first full Kleinanzeigen run ended `partial` ("results capped at page 50").
While that is so, none of its ads is marked gone, and weekly figures, time online and the past-offers list
stay empty. It needs query splitting (ROADMAP, Phase 3, item 1). Check with `store.py stats`.
