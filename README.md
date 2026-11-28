<div align="center">

# 🏙️ Berlin Gewerbe Map

**Geospatial commercial real-estate intelligence & Café lease decision engine — fusing live Berlin listings, OpenStreetMap footfall drivers, and official Senate WFS zoning data into a Next.js + Cloudflare D1 stack.**

[![Live Demo](https://img.shields.io/badge/Live_Demo-gewerbe.martin--agent.win-6366f1?style=for-the-badge&logo=nextdotjs&logoColor=white)](https://gewerbe.martin-agent.win)
[![CI](https://img.shields.io/github/actions/workflow/status/martinmeyer489/berlin-gewerbe-map/ci.yml?branch=main&style=for-the-badge&label=Tests)](https://github.com/martinmeyer489/berlin-gewerbe-map/actions)
[![Python Stdlib Pipeline](https://img.shields.io/badge/Pipeline-Python_3.10%2B_Stdlib-10b981?style=for-the-badge&logo=python&logoColor=white)](#data--spatial-pipeline)
[![Next.js + shadcn/ui](https://img.shields.io/badge/UI-Next.js_15_%2B_shadcn%2Fui-0f172a?style=for-the-badge&logo=react&logoColor=white)](#frontend-web)
[![License: MIT](https://img.shields.io/badge/License-MIT-94a3b8?style=for-the-badge)](LICENSE)

<br>

![Berlin Gewerbe Map — Café Decision Inspector & Geospatial Explorer](docs/screenshots/cafe-inspector.png)

</div>

---

## Why This Exists (The Operational Problem)

Evaluating a commercial unit in Berlin — especially for high-capex hospitality uses like opening an independent **café** — requires joining three disconnected worlds:
1. **Noisy Marketplace Listings:** Raw classifieds mix true ground-floor retail leases with coworking desks, virtual-office addresses, warehouses, business transfers (*Ablöse*), and `"1 € VB"` placeholder prices.
2. **Micro-Location Economics:** Footfall depends on rapid-transit catchment (S-/U-Bahn vs. bus stops), pedestrian corridors, daytime anchors, and local café/bakery saturation — while fair `€/m²` varies sharply by *Ortsteil*.
3. **German Planning & Zoning Law (*Bauplanungsrecht*):** Whether a unit can legally host gastronomy or fitness depends on Berlin's preparatory land-use plan (**FNP**) and binding development plans (**Bebauungspläne / B-Plan** under §§ 3–9 BauNVO) — published only on separate OGC WFS 2.0 geoservices in UTM `EPSG:25833`.

**Berlin Gewerbe Map** automates that due-diligence triage end-to-end with a zero-dependency Python spatial pipeline, an analytical **Cloudflare D1** database, and a fast **Next.js 15 + shadcn/ui** explorer.

> ⚠️ **Legal Disclaimer:** All zoning and suitability outputs are preliminary automated orientations — **never legal advice or permit determinations**. Preparatory FNP classifications yield to binding *Bebauungspläne* or § 34 BauGB, and unit-specific building permits / exhaust approvals must always be verified with the landlord and *Bezirksamt*.

---

## Visual Tour

<table>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/heatmap-eps.png" alt="Hexagon median rent per sqm heatmap" />
      <br><sub><b>True Per-Hexagon Medians</b> — Dynamic EPSG:3857 axial hex-binning showing per-cell median <code>€/m²</code>, Café score, or density (avoiding kernel-sum distortion).</sub>
    </td>
    <td width="50%">
      <img src="docs/screenshots/district-benchmarks.png" alt="Berlin district rent and café benchmarks" />
      <br><sub><b>District Market Benchmarks</b> — Compare active rentals across 39 Berlin districts: median <code>€/m²</code>, P25–P75 interquartile range, footfall, and café density.</sub>
    </td>
  </tr>
</table>

---

## Architecture

```mermaid
flowchart LR
  subgraph Sources["External Data Sources"]
    KA["Kleinanzeigen<br/>Commercial Ads (~1,270)"]
    OSM["Geofabrik Berlin<br/>OSM GeoPackage (WKB)"]
    WFS["Berlin GDI WFS 2.0<br/>FNP + B-Plan (EPSG:25833)"]
  end

  subgraph Pipeline["Deterministic Python Pipeline (Stdlib Only)"]
    Scrape["scrape.py<br/>Incremental + Checkpoints"]
    Norm["normalize.py<br/>Price/Area + NLP Signals"]
    Enrich["enrich.py<br/>Spatial Grid + Distances"]
    Assess["assess.py + cafe_decision.py<br/>UTM PIP Join + 5-Pillar Model"]
  end

  subgraph Serve["Storage & Serving"]
    D1[("Cloudflare D1<br/>SQLite + Price History")]
    JSON["Static JSON Shards<br/>summary + lazy details"]
    Web["Next.js 15 + shadcn/ui<br/>Leaflet Explorer (web/)"]
  end

  KA --> Scrape --> Norm --> Enrich --> Assess
  OSM --> Enrich
  WFS --> Assess
  Assess --> D1
  Assess --> JSON --> Web
```

---

## Key Engineering Highlights

### 1. Pure-Python Geospatial & OGC WFS 2.0 Engine (`berlin_wfs.py`, `enrich.py`)
- **Custom Transverse-Mercator Projection:** Converts WGS84 `(lat, lon)` to `EPSG:25833` (ETRS89 / UTM Zone 33N) to millimeter accuracy in pure Python, queries official Berlin Senate WFS 2.0 endpoints (`fnp_ak:fnp_ak_vektor`, `bplan:b_bp_fs`, `bplan:a_bp_iv`), parses GML 3.2 polygon rings, and runs local ray-casting point-in-polygon + segment-distance spatial joins.
- **Pin-in-Corridor Recovery:** Marketplace pins frequently land on street centerlines or rail corridors; `assess.primary_zone()` detects non-parcel polygons (`TRAFFIC`, `WATER`, `GREEN`) and snaps to the nearest buildable FNP zone while flagging exact approximation distance (`approx_m`) and adjusting confidence.
- **Binary GeoPackage WKB Parser:** `enrich.py` parses SQLite GeoPackage binary geometries (`GP` header + little/big-endian WKB points, linestrings, polygons) without GDAL/GEOS, indexing 36,900+ Berlin POIs in a spatial hash grid.

### 2. Multi-Factor Café Lease Decision Engine (`cafe_decision.py`, `normalize.py`)
Evaluates every listing across **5 transparent pillars** (`0–100`) to separate viable ground-floor café candidates from upper-floor offices and overpriced traps:

| Pillar | Weight | Signals Used |
|---|---|---|
| **Demand & Catchment** | `30%` | S-/U-Bahn station count & exact meter distance (`nearest_rail_m`), tram/bus stops, pedestrian zone proximity, grocery anchors, universities, schools, cultural venues |
| **Space & Gastro Readiness** | `25%` | NLP extraction of retail/gastro vs. office/warehouse wording, ground-floor (`EG`/shopfront) vs. upper-floor hints, existing gastronomy/exhaust (*Abluft*)/terrace mentions (filtering false positives like office *Teeküchen*), ideal 35–160 m² footprint |
| **Competition Balance** | `15%` | Non-linear saturation curve over cafés (150 m / 400 m) + bakeries (`0.6×` morning-coffee weight): rewards proven Kiez demand (1–4 peers) while penalizing hyper-saturated blocks |
| **Rent Economics** | `15%` | Listing `€/m²` vs. district median (`eps_vs_district_pct`), cold-rent daily burden, orientation coffee break-even (`~4.20 €` avg ticket), and negotiation leverage (`VB` + days on market) |
| **Planning & Zoning** | `15%` | FNP compatibility under §§ 3–9 BauNVO (`MI`/`MK` vs. `W`/`GE`) + in-force B-Plan overlay links (`Planzeichnung` & `Begründung` PDFs) |

### 3. Historical Analytical Schema on Cloudflare D1 (`d1/schema.sql`, `sync_d1.py`)
Idempotent batched SQL sync (`< 90 KB` per D1 HTTP statement batch) preserving longitudinal market dynamics:
- `listings` & `price_history`: tracks `first_seen`, `last_seen`, `active` lifecycle, and records a new row whenever an asking rent drops.
- `listing_signals`, `cafe_evaluations`, `assessments`, `district_benchmarks`, `scrape_runs`: structured queryable tables for cross-district analytics.

```sql
-- Top recommended café candidates priced below their district median €/m²
SELECT l.district, l.title, l.area_sqm, l.eur_per_sqm,
       c.score AS cafe_score, c.eps_vs_district_pct, s.nearest_rail_m
FROM listings l
JOIN cafe_evaluations c ON c.listing_id = l.id
JOIN listing_signals s  ON s.listing_id = l.id
WHERE l.active = 1 AND l.listing_type = 'rent'
  AND c.verdict = 'recommended' AND c.eps_vs_district_pct < 0
ORDER BY c.score DESC LIMIT 15;
```

### 4. Split-Payload Static Frontend (`web/`)
- **Next.js 15 + TypeScript + Tailwind CSS + shadcn/ui** compiled to a zero-runtime-memory static export (`output: 'export'`), served by Caddy alongside live pipeline data (`data/`).
- Keeps initial load fast at 1,200+ listings by loading compact summaries (`assess_summary.json` + `benchmarks.json`) up front and lazy-fetching per-listing planning/B-Plan records (`data/assess/<id>.json`) and GeoJSON POI layers on demand.

---

## Quick Start

```bash
# 1. Run the Python pipeline (stdlib only — Python 3.10+)
./pipeline.sh --no-scrape          # normalize -> enrich -> assess -> D1 sync

# 2. Run offline unit tests (CRS math, GML parser, NLP classifier, Café engine, D1 SQLite)
python3 test_normalize.py && python3 test_assess.py && python3 test_sync_d1.py

# 3. Build & serve the Next.js + shadcn/ui frontend
cd web && npm install && npm run build && cd ..
# Serve web/out/ + data/ via Caddy (deploy/Caddyfile) on http://127.0.0.1:8095
```

---

## Data Sources & Licenses

- **Planning & Zoning:** Senatsverwaltung für Stadtentwicklung, Bauen und Wohnen Berlin — [FNP Arbeitskarte (`fnp_ak`)](https://gdi.berlin.de/services/wfs/fnp_ak) & [Bebauungsplanverfahren (`bplan`)](https://gdi.berlin.de/services/wfs/bplan), licensed under **Datenlizenz Deutschland – Zero – Version 2.0 (`dl-de-zero-2.0`)** (see [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md)).
- **POIs & Pedestrian Network:** OpenStreetMap contributors via Geofabrik Berlin extract (**ODbL 1.0**).
- **Code:** MIT — see [LICENSE](LICENSE).
