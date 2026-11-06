# berlin-gewerbe-map

POC: scrapes Berlin commercial real estate listings (Ladenflächen /
Gewerbeimmobilien) from [kleinanzeigen.de](https://www.kleinanzeigen.de)
(category `Gewerbeimmobilien > mieten`, offers only), enriches them with
OpenStreetMap data, and displays everything on an interactive map to help
evaluate locations (e.g. for a café or fitness studio).

## Files

- `scrape.py` — stdlib-only scraper. Parses list pages for title, price, area,
  PLZ/district and image; fetches each detail page for exact `og:latitude` /
  `og:longitude`. Writes `data/listings.json`.
- `enrich.py` — reads the Geofabrik Berlin GeoPackage (`osm/berlin.gpkg`,
  SQLite + WKB, stdlib only), exports POI layers to `data/layers/*.geojson`,
  and computes a **foot-traffic proxy score (0–100)** per listing.
- `index.html` — Leaflet + OpenStreetMap single-page app: score-colored
  markers, popups with nearby-POI breakdown, sidebar list with score sort,
  toggleable POI layers, legend.

## Usage

```sh
# 1) scrape listings
python3 scrape.py                  # 3 pages + detail fetch per listing
python3 scrape.py --retail-only    # only Einzelhandel/Kioske = Ladenflächen

# 2) enrich with OSM layers + foot-traffic score
#    (download once: https://download.geofabrik.de/europe/germany/berlin-latest-free.gpkg.zip
#     -> unzip into osm/berlin.gpkg)
python3 enrich.py

# 3) serve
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
transparent proxy computed in `enrich.py`:

```
raw = 3.0·transit + 2.0·retail + 1.5·gastro + 1.5·education + 1.0·culture
      (+15 if a pedestrian street is within 150 m)
score = 100 · log(1+raw) / log(1+max_raw)     # counts within 400 m
```

Each listing also stores `nearby` counts (incl. `cafes` and `fitness` within
400 m) shown in the popup — so for a café you want a high score but moderate
café competition, for a gym check the `fitness` count, etc.

Data volume: ~35 k POIs + 790 pedestrian ways for all of Berlin.

## Notes

- List-page location is PLZ + Ortsteil; exact coordinates come from
  `og:latitude`/`og:longitude` meta tags on detail pages.
- The scraper sends sequential requests with a delay and a browser
  User-Agent — POC scale only. Overpass/ohsome APIs are IP-blocked on this
  host, which is why enrichment reads a local Geofabrik extract instead.
- "VB" price = negotiable.
