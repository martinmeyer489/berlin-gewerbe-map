<div align="center">

# 🏙️ Berlin Gewerbe Map

**Geospatial commercial site-selection & Founder decision platform — fusing multi-source Berlin listings (Kleinanzeigen + commission-free state landlords), OpenStreetMap catchment grids, and 7 official Senate WFS 2.0 geodata layers (542 Kieze, Socio-Economic Index, 2026 Land Values, ALKIS Buildings, FNP & B-Plans) into a Next.js 15 + Cloudflare D1 stack.**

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
      <img src="docs/screenshots/kieze-542.png" alt="542 Berlin Kieze Opportunity Choropleth" />
      <br><sub><b>542 Official Berlin Kieze</b> — Live choropleth across all 542 LOR <i>Planungsräume</i>, scored per concept using Socio-Economic Status (<code>mss_2023</code>), resident density, Vibe fit, and rival white-space.</sub>
    </td>
    <td width="50%">
      <img src="docs/screenshots/compare-dialog.png" alt="Side-by-side Founder Shortlist Comparison" />
      <br><sub><b>Side-by-Side Founder Shortlist</b> — Compare starred spaces across Neighborhood, Vibe Match, Competition, ALKIS building type, 2026 <i>Bodenrichtwert</i>, and Break-Even.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/screenshots/heatmap-eps.png" alt="Hexagon median rent per sqm heatmap" />
      <br><sub><b>True Per-Hexagon Medians</b> — Dynamic EPSG:3857 axial hex-binning showing per-cell median <code>€/m²</code>, match score, or density (avoiding kernel-sum distortion).</sub>
    </td>
    <td width="50%">
      <img src="docs/screenshots/district-benchmarks.png" alt="Berlin district rent and café benchmarks" />
      <br><sub><b>District Market Benchmarks</b> — Compare active rentals across Berlin districts: median <code>€/m²</code>, P25–P75 interquartile range, footfall, and rival density.</sub>
    </td>
  </tr>
</table>

---

## Architecture

```mermaid
flowchart LR
  subgraph Sources["Multi-Source Listings & Open Geodata"]
    KA["Kleinanzeigen Subcategories<br/>+ State Landlords (Gewobag, WBM, GESOBAU)"]
    OSM["Geofabrik Berlin<br/>OSM GeoPackage (WKB)"]
    WFS["7 Berlin GDI WFS 2.0 Layers<br/>LOR 542 Kieze · MSS · BRW 2026 · StEP<br/>ALKIS Buildings · FNP · B-Plan"]
  end

  subgraph Pipeline["Deterministic Python Pipeline (Stdlib Only)"]
    Scrape["scrape.py + dedupe.py<br/>Adapters + 38m Deduplication"]
    Norm["normalize.py<br/>Price/Area + NLP Signals"]
    Kiez["enrich.py + build_kieze.py<br/>542 Kiez Vibe Personas & Grids"]
    Assess["assess.py + decision_engine.py<br/>Universal 4-Pillar Founder Scoring"]
  end

  subgraph Serve["Storage & Serving"]
    D1[("Cloudflare D1<br/>SQLite + Kiez & Eval Tables")]
    JSON["Split JSON + GeoJSON<br/>542 Kieze + Lazy Details"]
    Web["Next.js 15 + shadcn/ui<br/>Founder Presets + Compare"]
  end

  KA --> Scrape --> Norm --> Kiez --> Assess
  OSM --> Kiez
  WFS --> Kiez & Assess
  Assess --> D1
  Assess --> JSON --> Web
```

---

## Key Engineering Highlights

### 1. Pure-Python Geospatial & OGC WFS 2.0 Engine (`berlin_wfs.py`, `enrich.py`)
- **Custom Transverse-Mercator Projection:** Converts WGS84 `(lat, lon)` to `EPSG:25833` (ETRS89 / UTM Zone 33N) to millimeter accuracy in pure Python, queries official Berlin Senate WFS 2.0 endpoints (`fnp_ak:fnp_ak_vektor`, `bplan:b_bp_fs`, `bplan:a_bp_iv`), parses GML 3.2 polygon rings, and runs local ray-casting point-in-polygon + segment-distance spatial joins.
- **Pin-in-Corridor Recovery:** Marketplace pins frequently land on street centerlines or rail corridors; `assess.primary_zone()` detects non-parcel polygons (`TRAFFIC`, `WATER`, `GREEN`) and snaps to the nearest buildable FNP zone while flagging exact approximation distance (`approx_m`) and adjusting confidence.
- **Binary GeoPackage WKB Parser:** `enrich.py` parses SQLite GeoPackage binary geometries (`GP` header + little/big-endian WKB points, linestrings, polygons) without GDAL/GEOS, indexing 36,900+ Berlin POIs in a spatial hash grid.

### 2. Universal 4-Pillar Founder Decision Engine (`decision_engine.py`, `build_kieze.py`)
Rates every listing (`0–100`) across **all 14 business concepts** (**Café**, **Fitness Studio**, **CrossFit/Strength**, **Yoga/Pilates**, **Restaurant**, **Bar**, **Retail Shop**, **Medical/Physio Practice**, **Beauty/Salon**, **Childcare**, **Office**, **Workshop**, **Storage**):

| Pillar | Weight | Signals Integrated |
|---|---|---|
| **🏘️ Neighborhood (*Nachbarschaft*)** | `30%` | Official Kiez population density (`lor_2021`), **Social Status / Purchasing Power Index** & **Dynamic Trend** (`mss_2023`), official commercial center hierarchy (`step_zen_2040`), S-/U-Bahn distance & retail anchors |
| **✨ Style / Vibe Fit (*Kiez-Stil Match*)** | `20%` | Auto-classified Kiez persona (*🎨 Trend & Gastro Kiez*, *🌳 Affluent Family Kiez*, *🛍️ 1A Shopping Hub*, *💼 Office/Commuter Hub*, *🏭 Maker/Industrial Park*, *🏘️ Local Residential*) matched against target concept |
| **⚔️ Competition (*Wettbewerb & Lücke*)** | `18%` | Sub-sector rival counts (`150 m` / `400 m`) + **per-capita white-space ratio** (rivals per 5,000 residents) |
| **🏗️ Space Capability (*Fläche, Haus & Miete*)** | `32%` | Official **ALKIS building cadastre** (`Wohngebäude` vibration/exhaust check vs. `Geschäfts-/Gewerbegebäude`), structured floor & `m²` sweet spot, FNP/B-Plan zoning, **commission-free state-landlord bonus**, 2026 **Bodenrichtwert**, and use-specific break-even (`~N coffees/day` vs. `~N gym members/mo`) |

### 3. Historical Analytical Schema on Cloudflare D1 (`d1/schema.sql`, `store.py`)
Every scrape is recorded idempotently; nothing is ever deleted:
- `listings`: one row per ad with `first_seen`, `last_seen`, `gone_on`, the scraped record and the latest scores (kept after the ad goes offline).
- `events` (new, price drop/rise, gone, relisted, edited), `observations` (the facts, whenever they change), `runs` (per source, with a 60 % sanity guard) and `properties` (the same unit across portals and time).
- `listing_signals`, `cafe_evaluations`, `district_benchmarks`, `kiez_profiles` and the views `v_assessments` / `v_founder_evaluations` for cross-district analytics.

```sql
-- Top recommended café candidates priced below their district median €/m²
SELECT l.district, l.title, l.area_sqm, l.eur_per_sqm,
       c.score AS cafe_score, c.eps_vs_district_pct, s.nearest_rail_m
FROM listings l
JOIN cafe_evaluations c ON c.listing_id = l.id
JOIN listing_signals s  ON s.listing_id = l.id
WHERE l.gone_on IS NULL AND l.listing_type = 'rent'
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
./pipeline.sh --no-scrape --no-store   # enrich -> assess, files only (no Cloudflare account needed)

# 2. Run offline unit tests (CRS math, GML parser, NLP classifier, Café engine, D1 SQLite)
python3 test_normalize.py && python3 test_assess.py && python3 test_store.py && python3 test_insights.py

# 3. Build & serve the Next.js + shadcn/ui frontend
cd web && npm install && npm run build && cd ..
# Serve web/out/ + data/ via Caddy (deploy/Caddyfile) on http://127.0.0.1:8095
```

---

## Data Sources & Licenses

- **Planning & Zoning:** Senatsverwaltung für Stadtentwicklung, Bauen und Wohnen Berlin — [FNP Arbeitskarte (`fnp_ak`)](https://gdi.berlin.de/services/wfs/fnp_ak) & [Bebauungsplanverfahren (`bplan`)](https://gdi.berlin.de/services/wfs/bplan), licensed under **Datenlizenz Deutschland – Zero – Version 2.0 (`dl-de-zero-2.0`)** (see [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md)).
- **POIs & Pedestrian Network:** OpenStreetMap contributors via Geofabrik Berlin extract (**ODbL 1.0**).
- **Code:** MIT — see [LICENSE](LICENSE).
