# Agent guide — berlin-gewerbe-map

Shared project memory for every coding agent (Claude Code reads it through
`CLAUDE.md`). Keep it short and current. Infra state lives in
`docs/OPERATIONS.md`, listing-source plans in `docs/LISTING_SOURCES.md`, and the
history/scheduling/insights plan in `docs/ROADMAP.md`.

## What this is

A commercial site-selection & founder decision platform for Berlin: combines multi-source
listings (Kleinanzeigen + direct landlords Gewobag, WBM, GSG and BIM; see
`docs/LISTING_SOURCES.md` for terms and status), OpenStreetMap POI catchment grids, and **7 official Berlin Senate
WFS 2.0 geodata layers** (`fnp_ak`, `bplan`, `lor_2021` 542 Kieze, `mss_2023` socio-economic
index & trend, `brw2026` land values, `step_zen_2040` retail centers, `alkis_gebaeude`
building cadastre) into a universal 4-pillar Founder Decision Engine (`decision_engine.py`).
Next.js 15 + shadcn/ui static frontend (`web/`, exported to `web/out/`) and a stdlib-only
Python pipeline:

`scrape.py` (`sources/` adapters, `normalize.py`) → `store.py` (records history in
Cloudflare D1, exports `data/listings.json` through `dedupe.py`) → `enrich.py` →
`build_kieze.py` → `assess.py` → `seo.py` (search-engine pages) → `store.py ingest-enriched` →
`insights.py` (all via `./pipeline.sh`).

## Navigating the code: Graphify

A code knowledge graph lives in `graphify-out/` (git-ignored, rebuilt by the git
hooks on every commit/checkout/merge; manual: `graphify update .`). Prefer it over grepping:
`graphify query "<question>"`, `graphify explain "<symbol>"`,
`graphify path A B --undirected`, overview in `graphify-out/GRAPH_REPORT.md`.
`.graphifyignore` keeps `data/` and `osm/` out. Tool setup: MartinAgent `toolkit/` (`~/.agent-toolkit`).

## Conventions & decisions

- **Python: stdlib only** (no pip on the host). Tests are plain `unittest`:
  `test_normalize.py`, `test_sources.py`, `test_assess.py`, `test_store.py`,
  `test_insights.py`, `test_seo.py`. Run them after changes.
- **Frontend: Next.js + shadcn/ui (`web/`, static export `web/out/`)**, Leaflet 1.9.4 +
  markercluster + leaflet.heat via npm. Basemaps must be **keyless** (Esri canvas/OSM).
  CARTO now needs an API key, so don't use it. Build inside `node:22-slim` Docker with
  `--memory 1200m` (no node on host).
- **Check UI changes in a real browser**: `playwright python ui_check.py`
  (shared Playwright, skill `browser-check`). Don't install another Playwright.
- Listing types (`normalize.py`): `rent`, `sale` (≥30 k€ or Verkauf/Ablöse wording),
  `coworking` (Regus/Design Offices/desks, no €/m²), `virtual_office`, `other`.
  Rentals ≤ 2 € (e.g. `"1 € VB"`) are treated as `"Preis auf Anfrage"`, not `€/m²`.
  The map shows `rent` by default. Watch out for "Verkaufsfläche", which is a rental.
- `price_source` / `area_source` say where a number came from; `title` and `description` mean
  it was read from text. Ranges ("40-150 m²", "ab 15 €/m²") give no €/m²: leave it empty, don't guess.
- `sources.common.CRAWL_STATUS` gives each source's crawl status. Only `complete` allows marking ads as gone.
- Heatmap: hexagon bins with a real per-cell median (count / €/m² / score / café score), not
  kernel sums, because a kernel heatmap of a value only shows density. Sequential
  blue ramp, reversed in dark mode.
- Assessments: `data/assess_summary.json` (loaded up front) + `data/benchmarks.json` +
  `data/assess/<id>.json` (lazy, per inspector). Never go back to one big file (~50 MB at 1 300 ads).
- `scrape.py` is incremental and checkpoints every 25 detail pages
  (`data/cache/scrape_checkpoint.json`), so a rerun resumes.
- **History store** (`store.py` + `cloudflare.py`): D1 is the system of record and `store.py` its
  only writer. `data/listings.json` is an export; never edit it by hand. An ad is online while
  `listings.gone_on IS NULL` (`active` is a mirror). Rows are never deleted.
- Ads are recorded **before** dedupe, each under its own id; merging happens only on export. So a
  cross-posted ad can't look gone. `properties` links ads for the same unit.
- **Only a complete crawl may mark ads gone.** The crawler reports each source in
  `sources.common.CRAWL_STATUS`; see "THE CRAWLER CONTRACT" in `store.py`. A source that is skipped
  or has no entry is left alone: its ads stay and are exported with `stale: true` after 3 days.
- The R2 raw archive is **off by default**. Opt in per source (`RAW_ARCHIVE_SOURCES=gsg,…`) and only
  where the terms allow keeping copies.
- **Insights** (`insights.py` → `data/insights/`, lazy per ad / Kiez / Ortsteil): only reads D1. A start or
  end date counts as measured only with a complete crawl at most 3 days before it, so November 2026 never
  yields a duration. Below the thresholds at the top of the file it writes the sample size and no figure.
  Gone ads: aggregates and plain facts only, never text, image, id or link. Say "offline", not "vermietet".
- Saved searches live in the visitor's `localStorage` (`web/src/lib/savedSearches.ts`); no backend.
- D1 free tier: 100 000 rows written per day, and every index counts. Write only what changed and
  send rows through `cloudflare.bulk()`. Never store one row per ad × business use again
  (the old `assessments` / `founder_evaluations` tables are frozen; use the `v_*` views).
- **Search-engine pages** (`seo.py`, rules in `docs/SEO.md`): aggregates and sourced facts only. Never ad
  texts, images or contact data, never a page per listing, no figure below its minimum sample.
- The suitability check is **never legal advice**. Keep the disclaimers.

## Don'ts

- Don't restart or modify Paperclip (`~/paperclip`) without the owner's OK.
- Don't commit secrets: the Cloudflare token lives in the shared store
  (`agent-secret exec CLOUDFLARE_API_TOKEN -- ...`).
- Don't scrape portals whose ToS forbid it (ImmoScout24, Immowelt). Use official APIs only.
- **Kleinanzeigen and WBM forbid scraping in their terms.** The owner knows and keeps both running for
  this personal project (2026-12-20). Keep the slow pace, never work around a block, and don't add
  further sources whose terms forbid it without asking. Pause with `KLEINANZEIGEN_PAUSED=1`.
- Don't run browsers or big downloads without checking free RAM/disk (`free -m`, `df -h /`).

## Commits

Commit straight to `main` (solo repo), small focused commits, push after tests pass.
The map server serves the checkout live, so a pushed + pulled `main` is deployed.
