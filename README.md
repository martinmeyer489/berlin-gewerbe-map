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

- `scrape.py` — stdlib-only scraper. Parses list pages for title, price, area,
  PLZ/district and image; fetches each detail page for exact `og:latitude` /
  `og:longitude`. Writes `data/listings.json`.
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
- `data/assessments.json` — generated output: per listing, the planning
  record (FNP category, covering/nearby parcels, B-Plans with PDF links,
  pending procedures) + one assessment per business use.
- `test_assess.py` — offline `unittest` suite for the pipeline (CRS
  transform, GML parsing, geometry, zone fallback, assessment rules).
- `docs/DATA_SOURCES.md` — endpoint/format/license/coverage documentation
  for every integrated planning dataset.
- `index.html` — Leaflet + OpenStreetMap single-page app: score-colored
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

# 3) suitability pipeline (parallel WFS requests; later runs reuse
#    data/cache/planning/ so identical positions are never re-downloaded)
python3 assess.py                # all listings, use cache
python3 assess.py --refresh      # force re-download

# 4) tests (offline fixtures only)
python3 test_assess.py
python3 test_normalize.py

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
- Price interpretation is heuristic (`normalize.py`): ≥ 30 000 € or
  "zu verkaufen/Ablöse" in the title → purchase/Ablöse; a rent ≤ 60 € is
  read as €/m². Areas marked `*` in the UI were parsed from the ad title.
  By default the map shows rentals only — the filter panel re-enables
  sale and other ads.
