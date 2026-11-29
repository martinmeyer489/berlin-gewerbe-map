# Data sources — Berlin planning data

All planning data comes from official services of the
**Senatsverwaltung für Stadtentwicklung, Bauen und Wohnen Berlin**
(Geoportal Berlin / FIS-Broker successor on gdi.berlin.de).
Both services speak OGC WFS 2.0.0, native CRS **EPSG:25833** (BBOX param
`minx,miny,maxx,maxy,urn:ogc:def:crs:EPSG::25833`).

## 1. FNP — Flächennutzungsplan Berlin, aktuelle Arbeitskarte

| | |
|---|---|
| Endpoint | `https://gdi.berlin.de/services/wfs/fnp_ak` |
| Feature type | `fnp_ak:fnp_ak_vektor` (multi-surface polygons, whole city) |
| Key attributes | `nutzungsart` (land-use class text, e.g. "Wohnbaufläche, W2 (GFZ bis 1,5)"), `os` (category code), `zweckbestimmung` (special-purpose designation, sparse) |
| Update | maintained continuously; the legally binding FNP is the printed version (Neubekanntmachung 07.02.2025, Abl. S. 441) plus published amendments |
| Coverage | entire state of Berlin |
| License | Datenlizenz Deutschland – Zero – Version 2.0 (dl-de-zero-2.0) — **commercial use allowed**, no conditions |
| Discovery page | `https://fbinter.stadt-berlin.de/fb/index.jsp?loginkey=showMap&mapId=fnp_ak@senstadt` |

Role in the pipeline: the `nutzungsart` of the polygon containing (or nearest
to) the listing position is classified into a zone class (Wohnbaufläche,
Gemischte Baufläche, Gewerbliche Baufläche, …) which drives the compatibility
matrix in `data/business_uses.json`.

**Important:** the FNP is *vorbereitende Bauleitplanung* (preparatory land-use
plan). Where a festgesetzter Bebauungsplan exists, its Festsetzungen prevail.
Where none exists in an inner-city context, § 34 BauGB (Einfügen in die
Umgebungsbebauung) applies. The FNP alone never proves what a unit may be
used for.

## 2. Bebauungsplanverfahren (B-Plan register)

| | |
|---|---|
| Endpoint | `https://gdi.berlin.de/services/wfs/bplan` |
| Feature types | `bplan:b_bp_fs` — festgesetzte (in-force) B-Plans; `bplan:a_bp_iv` — plans in procedure; `bplan:c_bp_ak` — expired/superseded |
| Key attributes | `planname`, `planartname`, `bezirk`, `bp_rechtsstand`, `festsg_am`, `inhalt` (content summary), `scan_www` (plan drawing PDF), `grund_www` (reasoning PDF), `url_www` (procedure page) |
| Update | fortnightly (per GeoNetwork metadata) |
| Coverage | all Berlin districts |
| License | Datenlizenz Deutschland – Zero – Version 2.0 (dl-de-zero-2.0) — **commercial use allowed** |
| Metadata | `https://gdi.berlin.de/geonetwork/srv/api/records/4f574ea7-5f67-3efb-a920-1669221ded48` |

Role in the pipeline: tells the user *which* development plan (if any)
governs the location and links directly to the plan drawing and reasoning
PDFs — the documents a real due-diligence would start from.

## 3. Additional Integrated Berlin Open Geodata Services (`dl-de-zero-2.0`)

All services below speak OGC WFS 2.0.0 in native CRS `EPSG:25833` on `https://gdi.berlin.de/services/wfs/` and permit commercial reuse without restrictions:

| Service | Layer(s) | Signals Integrated |
|---|---|---|
| **LOR Planungsräume (`lor_2021`)** | `lor_2021:a_lor_plr_2021` | Official boundaries, names, and inner/outer-city classification for all **542 Berlin Kieze** (`build_kieze.py`). |
| **Monitoring Soziale Stadtentwicklung (`mss_2023`)** | `mss_2023:mss2023_indizes_542` | Official resident population (`ew`), **Social Status Index** (`si_v`, purchasing-power proxy), and **Dynamic Trend** (`di_v`, rising/stable/declining neighborhood) per Kiez. |
| **Bodenrichtwerte 2026 (`brw2026`)** | `brw2026:brw2026_vector` | Official 01.01.2026 land value zones (`€/m²`), land-use class (`nutzung`), and floor-space index (`gfz`). |
| **StEP Zentren 2040 (`step_zen_2040`)** | `step_zen_2040:step_zen_2040_zh`, `step_zen_2040_fma` | Official retail & commercial center hierarchy (*Zentrumsbereichskern*, *Hauptzentrum*, *Stadtteilzentrum*, *Fachmarktagglomeration*). |
| **ALKIS Gebäude (`alkis_gebaeude`)** | `alkis_gebaeude:gebaeude` | Official building function (`bezgfk`: *Wohngebäude*, *Wohn- und Geschäftsgebäude*, *Geschäftsgebäude*, *Industrie- und Gewerbegebäude*), floor count (`aog`), and footprint area (`shape_area`). |

## Retrieval & caching

`berlin_wfs.py` converts listing lat/lon (WGS84) → EPSG:25833 (pure-python
UTM transform), issues a ±60 m BBOX `GetFeature` per dataset, and runs
point-in-polygon locally. Results are stored per position in
`data/cache/planning/*.json` — **identical positions are never re-fetched**.
`python3 assess.py --refresh` forces re-download.

## What is deliberately NOT integrated (yet)

- **B-Plan document parsing** (text extraction from `scan_www`/`grund_www`
  PDFs) — Phase 2.
- **ALKIS parcel/building data** (liegenschaftliche Einheiten) — would give
  exact parcel boundaries; available as separate WFS (`gdi.berlin.de`,
  e.g. "ALKIS" download services) but not needed for the Phase-1 point lookup.
- **Building permits / existing approved use of the unit** — not open data;
  must be obtained from landlord/Bezirksamt. Always listed as missing info.

## Limitations

- Listing coordinates come from Kleinanzeigen meta tags and are often
  street-level or PLZ-level approximations. Pins that land on traffic
  corridors, water or green polygons are re-mapped to the nearest land-use
  parcel and flagged as approximate (see `assess.primary_zone`).
- Zone → use compatibility is a heuristic informed by §§ 3–9 BauNVO; it is
  not a legal determination. The assessment never claims a use is permitted.
- WFS availability depends on the Senatsverwaltung; `data/cache/planning/`
  keeps the app working offline after first retrieval.
