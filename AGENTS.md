# Agent guide — berlin-gewerbe-map

Shared project memory for every coding agent (Claude Code reads it through
`CLAUDE.md`). Keep it short and current. Infra state lives in
`docs/OPERATIONS.md`, and listing-source plans in `docs/LISTING_SOURCES.md`.

## What this is

A commercial site-selection & founder decision platform for Berlin: combines multi-source
listings (Kleinanzeigen + direct landlords Gewobag, WBM, GSG and BIM; see
`docs/LISTING_SOURCES.md` for terms and status), OpenStreetMap POI catchment grids, and **7 official Berlin Senate
WFS 2.0 geodata layers** (`fnp_ak`, `bplan`, `lor_2021` 542 Kieze, `mss_2023` socio-economic
index & trend, `brw2026` land values, `step_zen_2040` retail centers, `alkis_gebaeude`
building cadastre) into a universal 4-pillar Founder Decision Engine (`decision_engine.py`).
Next.js 15 + shadcn/ui static frontend (`web/`, exported to `web/out/`) and a stdlib-only
Python pipeline:

`scrape.py` (`sources/` adapters + `dedupe.py`) → `normalize.py` → `enrich.py` →
`build_kieze.py` → `assess.py` → `sync_d1.py` (all via `./pipeline.sh`).

## Navigating the code: Graphify

A code knowledge graph lives in `graphify-out/` (git-ignored, rebuilt by the git
hooks on every commit/checkout/merge; manual: `graphify update .`). Prefer it over grepping:
`graphify query "<question>"`, `graphify explain "<symbol>"`,
`graphify path A B --undirected`, overview in `graphify-out/GRAPH_REPORT.md`.
`.graphifyignore` keeps `data/` and `osm/` out. Tool setup: MartinAgent `toolkit/` (`~/.agent-toolkit`).

## Conventions & decisions

- **Python: stdlib only** (no pip on the host). Tests are plain `unittest`:
  `test_normalize.py`, `test_sources.py`, `test_assess.py`, `test_sync_d1.py`. Run them after changes.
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
- `scrape.py` is incremental and checkpoints every 25 detail pages, so a rerun resumes.
- The suitability check is **never legal advice**. Keep the disclaimers.

## Don'ts

- Don't restart or modify Paperclip (`~/paperclip`) without the owner's OK.
- Don't commit secrets: the Cloudflare token lives in `~/.config/berlin-gewerbe/`.
- Don't scrape portals whose ToS forbid it (ImmoScout24, Immowelt). Use official APIs only.
- **Open owner decision:** the Kleinanzeigen and WBM terms also forbid scraping (found 2026-12-20).
  Don't expand either crawl; details in `docs/LISTING_SOURCES.md`.
- Don't run browsers or big downloads without checking free RAM/disk (`free -m`, `df -h /`).

## Commits

Commit straight to `main` (solo repo), small focused commits, push after tests pass.
The map server serves the checkout live, so a pushed + pulled `main` is deployed.
