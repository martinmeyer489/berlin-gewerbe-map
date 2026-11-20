# berlin-gewerbe-map

POC: scrapes Berlin commercial real estate listings (Ladenflächen /
Gewerbeimmobilien) from [kleinanzeigen.de](https://www.kleinanzeigen.de)
(category `Gewerbeimmobilien > mieten`, offers only), enriches them with
OpenStreetMap data **and official Berlin planning data**, and displays
everything on an interactive map — including a preliminary
**business-use suitability assessment** ("Can I open X here?").

> ⚠️ The assessment is a preliminary orientation only — never a statement
> that a use is legally permitted. See "Limitations" below.

## Files

- `scrape.py` — stdlib-only scraper. Crawls all list pages (≈50 pages,
  ~1 300 ads) for title, price, area, PLZ/district and image; fetches each
  *new* ad's detail page for exact `og:latitude` / `og:longitude`.
  Incremental: known ads keep their coordinates and `first_seen` date, so
  re-runs only fetch what's new. Writes `data/listings.json`.
- `pipeline.sh` — one command for scrape → enrich → assess → D1 sync.
- `sync_d1.py` — pushes listings, price history and assessments into the
  **Cloudflare D1** database `berlin-gewerbe` (schema: `d1/schema.sql`,
  tests: `test_sync_d1.py`). Needs `CF_API_TOKEN` (D1 Edit); `--sql-out`
  writes the SQL batches instead.
- `normalize.py` — turns raw price/area strings into numbers
  (`price_eur`, `area_sqm`, `eur_per_sqm`) and classifies each ad as
  `rent` / `sale` (Kauf/Ablöse) / `virtual_office` / `other` (e.g. used
  steel halls, franchise calls). Runs automatically at the end of
  `scrape.py`; run standalone to upgrade an existing `listings.json`.
  Tests: `test_normalize.py`.
- `enrich.py` — reads the Geofabrik Berlin GeoPackage (`osm/berlin.gpkg`,
  SQLite + WKB, stdlib only), exports POI layers to `data/layers/*.geojson`,
  and computes a **foot-traffic proxy score (0–100)** per listing.
- `berlin_wfs.py` — stdlib WFS 2.0 client for the official Berlin geodata
  services (pure-python UTM transform, bbox query, GML/GeoJSON parsing,
  point-in-polygon + nearest-feature lookup).
- `assess.py` — suitability pipeline: spatial-joins every listing against
  the FNP land-use polygons and the B-Plan register, then scores each
  listing against every business use. Writes `data/assessments.json`;
  caches WFS responses in `data/cache/planning/` (not committed).
- `data/business_uses.json` — **data-driven catalog** of business uses:
  foot-traffic weights, BauNVO-informed zone-compatibility matrix,
  investigation checklists, status labels. Add a category = one JSON entry.
- `data/assess_summary.json` — generated: zone + status per business use
  for every listing (small; loaded up front by the map).
- `data/assess/<id>.json` — generated: full planning record (FNP category,
  covering/nearby parcels, B-Plans with PDF links, pending procedures) +
  one assessment per business use; fetched when a popup opens.
- `test_assess.py` — offline `unittest` suite for the pipeline (CRS
  transform, GML parsing, geometry, zone fallback, assessment rules).
- `docs/DATA_SOURCES.md` — endpoint/format/license/coverage documentation
  for every integrated planning dataset.
- `index.html` — Leaflet single-page app: keyless Esri light/dark canvas,
  satellite and OSM basemaps with automatic dark mode, marker clustering
  (bubble colour = median score), a **heatmap panel** (hexagons coloured by
  count, median €/m² or median score — quintile legend, hover details,
  click to zoom — plus a smooth density mode), POI dots from zoom 14, KPI chips
  (matches, median rent, median €/m², new this week), photo cards with
  infinite scroll, rich popups with nearby-POI bars, score-colored
  markers, business-use selector ("Was möchtest du eröffnen?"),
  per-card suitability dots + zone labels, popup with a full
  "Nutzungseignung" section (status, reasons, missing info, checklists,
  next steps, sources), "unsuitable" dimmer, toggleable POI layers,
  filters (offer type, max monthly rent, area range, Ortsteil), sorting by
  score / rent / €/m² / area, a per-browser **Merkliste** (★), and the
  whole view (use, filters, sort, selected listing) mirrored in the URL
  hash so it can be shared as a link.

## Usage

```sh
# 1) scrape listings
python3 scrape.py                  # 3 pages + detail fetch per listing
python3 scrape.py --retail-only    # only Einzelhandel/Kioske = Ladenflächen

#    (normalize.py runs automatically; `python3 normalize.py` upgrades old data)

# 2) enrich with OSM layers + foot-traffic score
#    (download once: https://download.geofabrik.de/europe/germany/berlin-latest-free.gpkg.zip
#     -> unzip into osm/berlin.gpkg)
python3 enrich.py

#    or everything at once:  ./pipeline.sh

# 3) suitability pipeline (parallel WFS requests; later runs reuse
#    data/cache/planning/ so identical positions are never re-downloaded)
python3 assess.py                # all listings, use cache
python3 assess.py --refresh      # force re-download

# 4) tests (offline fixtures only)
python3 test_assess.py
python3 test_normalize.py
python3 test_sync_d1.py
playwright python ui_check.py      # browser smoke test + screenshots (.shots/)

# 4b) push to Cloudflare D1 (database "berlin-gewerbe")
CF_API_TOKEN=... python3 sync_d1.py

# 5) serve
python3 -m http.server 8000        # http://localhost:8000
```

## Map layers (top-right toggles)

| Layer | Content | Why it matters |
|---|---|---|
| ÖPNV-Haltestellen | bus/tram/U-/S-Bahn stops | #1 footfall driver |
| Fußgängerzonen | pedestrian streets | prime retail pitch |
| Cafés & Gastro | cafés, restaurants, bars | competition / synergy |
| Einzelhandel | shops, supermarkets, malls | footfall anchors |
| Fitness & Sport | gyms, sports centres | competition for gyms |
| Schulen & Unis | education | catchment for gyms/cafés |
| Kultur & Freizeit | cinemas, theatres, museums | evening/weekend traffic |

## Foot-traffic score

OSM contains **no measured pedestrian counts** — the 0–100 score is a
transparent proxy computed in `enrich.py` and re-weighted per selected
business use in `index.html`:

```
raw = 3.0·transit + 2.0·retail + 1.5·gastro + 1.5·education + 1.0·culture
      (+15 if a pedestrian street is within 150 m)
score = 100 · log(1+raw) / log(1+max_raw)     # counts within 400 m
```

## Planning data & suitability (Phase 1)

`assess.py` queries two official WFS 2.0 services of the Berlin
Senatsverwaltung (Geoportal/GDI — the legacy FIS-Broker endpoints are
retired) at each listing position:

- **FNP `fnp_ak:fnp_ak_vektor`** — Flächennutzungsplan working map;
  per-polygon `nutzungsart` gives the land-use class (Wohnbaufläche,
  Gemischte Baufläche, Gewerbliche Baufläche, …). Primary zone signal.
- **B-Plan register `bplan:b_bp_fs` / `a_bp_iv`** — in-force development
  plans (binding, with `scan_www` plan-PDF + `grund_www` reasoning links)
  and plans currently in procedure.

License for both: Datenlizenz Deutschland – Zero – 2.0 (commercial use
allowed). Full source documentation: `docs/DATA_SOURCES.md`.

Each assessment contains: `status`, `zone_label`, `confidence`,
`reasons`, `evidence`, `missing`, `next_steps`, `sources`.
Statuses: `potentially_suitable`, `further_investigation_required`,
`potential_change_of_use_required`, `likely_unsuitable`,
`insufficient_information`.

## Cloudflare D1 database

Database `berlin-gewerbe` (id `c5355ef2-43e9-4911-afa4-2ecb82f0d529`,
region WEUR). Tables:

| Table | Content |
|---|---|
| `listings` | one row per ad, incl. normalized price/area, score, zone; `active=0` once an ad disappears (never deleted) |
| `price_history` | one row per observed price change → price drops |
| `assessments` | status/confidence/reasons per ad × business use |
| `business_uses` | use catalog labels |
| `scrape_runs` | per sync: active / new / gone counts |

Example queries:

```sql
-- cheapest active rentals per m² in Kreuzberg
SELECT title, price_eur, area_sqm, eur_per_sqm FROM listings
WHERE active=1 AND listing_type='rent' AND district='Kreuzberg' AND eur_per_sqm IS NOT NULL
ORDER BY eur_per_sqm LIMIT 10;

-- ads whose price dropped
SELECT l.title, h1.price_eur AS before, h2.price_eur AS now FROM price_history h1
JOIN price_history h2 ON h2.listing_id=h1.listing_id AND h2.seen_on>h1.seen_on
JOIN listings l ON l.id=h1.listing_id WHERE h2.price_eur < h1.price_eur;

-- café-suitable spaces with a high footfall score
SELECT l.title, l.foot_traffic FROM listings l JOIN assessments a ON a.listing_id=l.id
WHERE a.use_id='cafe' AND a.status='potentially_suitable' AND l.active=1
ORDER BY l.foot_traffic DESC LIMIT 20;
```

## Limitations (important)

- Listing coordinates are Kleinanzeigen approximations. Pins landing on
  traffic/water/green corridors are re-mapped to the **nearest land-use
  parcel** and flagged with `approx_m` distance — never treated as a
  negative finding.
- FNP is preparatory planning; a festgesetzter B-Plan prevails where one
  exists. Zone compatibility is a BauNVO-informed heuristic — it never
  claims a use is legally permitted.
- The **existing approved use of the unit**, **technical building
  suitability**, and the **operating permit** cannot be derived from
  open data — they are always listed under `missing`.
- No legal-advice framing; the popup shows the disclaimer on every
  assessment.

## Notes

- List-page location is PLZ + Ortsteil; exact coordinates come from
  `og:latitude`/`og:longitude` meta tags on detail pages.
- The scraper sends sequential requests with a delay and a browser
  User-Agent — POC scale only. Overpass/ohsome APIs are IP-blocked on this
  host, which is why enrichment reads a local Geofabrik extract instead.
- "VB" price = negotiable.
- Coworking/serviced offices (Regus, Design Offices, flex desks, ≤6 desks)
  are their own type: priced per seat, so they get no €/m² and are hidden by
  default.
- More listing sources: see `docs/LISTING_SOURCES.md`.
- Price interpretation is heuristic (`normalize.py`): ≥ 30 000 € or
  "zu verkaufen/Ablöse" in the title → purchase/Ablöse; a rent ≤ 60 € is
  read as €/m². Areas marked `*` in the UI were parsed from the ad title.
  By default the map shows rentals only — the filter panel re-enables
  sale and other ads.
