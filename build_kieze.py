#!/usr/bin/env python3
"""Build Berlin's 542 official Kiez (LOR Planungsräume) profiles & GeoJSON layer.

Integrates 5 official Senate open-data WFS 2.0 layers (dl-de-zero-2.0, EPSG:25833)
plus local OpenStreetMap POIs and active commercial listings:
  1. lor_2021:a_lor_plr_2021          542 Kiez boundaries & official names
  2. mss_2023:mss2023_indizes_542     Social Status Index (purchasing power) & Trend
  3. brw2026:brw2026_vector           2026 Official Land Values (Bodenrichtwerte €/m²)
  4. step_zen_2040:step_zen_2040_zh   81 Official Commercial/Retail Centers (+ 33 FMA)
  5. ua_einwohnerdichte_2023          Block-level population & age cohorts (cached)

Outputs:
  data/kieze.json               Rich metadata, vibe persona & opportunity scores per Kiez
  data/layers/kieze.geojson     Clickable WGS84 polygons for the 542-Kiez Explorer map
  data/city_spatial_cache.json  Parsed BRW + StEP centers for fast per-listing lookup
"""
from __future__ import annotations

import json
import math
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import berlin_wfs

HERE = Path(__file__).parent
DATA = HERE / "data"
CACHE = DATA / "cache" / "city"
LAYERS = DATA / "layers"

UA = {"User-Agent": "berlin-gewerbe-map/2.0 (open-data research)"}


def fetch_wfs_all(service: str, typename: str, cache_name: str, count: int = 3000) -> list[dict]:
    """Fetch a citywide WFS layer once and cache parsed attributes + EPSG:25833 rings."""
    CACHE.mkdir(parents=True, exist_ok=True)
    cpath = CACHE / f"{cache_name}.json"
    if cpath.exists():
        return json.loads(cpath.read_text(encoding="utf-8"))

    params = {
        "SERVICE": "WFS",
        "VERSION": "2.0.0",
        "REQUEST": "GetFeature",
        "TYPENAMES": typename,
        "COUNT": str(count),
    }
    url = f"https://gdi.berlin.de/services/wfs/{service}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers=UA)
    xml_text = urllib.request.urlopen(req, timeout=60).read().decode("utf-8")

    root = ET.fromstring(xml_text)
    target = typename.split(":")[-1]
    feats = []
    for member in root:
        for feature in member:
            if berlin_wfs._local(feature.tag) != target:
                continue
            attrs, geom = {}, None
            for ch in feature:
                name = berlin_wfs._local(ch.tag)
                if name == "geom":
                    geom = ch
                else:
                    attrs[name] = (ch.text or "").strip()
            if geom is not None:
                rings = list(berlin_wfs._rings(geom))
                if rings:
                    attrs["_rings"] = rings
                else:
                    # Point geometry (e.g. step_zen_2040)
                    for el in geom.iter():
                        if berlin_wfs._local(el.tag) == "pos" and el.text:
                            parts = [float(v) for v in el.text.split()]
                            if len(parts) >= 2:
                                attrs["_point"] = [parts[0], parts[1]]
                                break
            feats.append(attrs)

    cpath.write_text(json.dumps(feats, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"  fetched {typename}: {len(feats)} features -> {cpath.name}")
    return feats


def _simplify_ring(ring: list[tuple[float, float]], tolerance_m: float = 12.0) -> list[list[float]]:
    """Vertex-decimate a 25833 ring (keeping shape crisp) and project to [lon, lat]."""
    if len(ring) <= 6:
        pts = ring
    else:
        pts = [ring[0]]
        tol2 = tolerance_m * tolerance_m
        for p in ring[1:-1]:
            dx = p[0] - pts[-1][0]
            dy = p[1] - pts[-1][1]
            if dx * dx + dy * dy >= tol2:
                pts.append(p)
        pts.append(ring[0])
        if len(pts) < 4:
            pts = ring

    out = []
    for x, y in pts:
        lat, lon = berlin_wfs.epsg25833_to_wgs84(x, y)
        out.append([round(lon, 5), round(lat, 5)])
    if out and out[0] != out[-1]:
        out.append(out[0])
    return out


def _ring_centroid(ring: list[tuple[float, float]]) -> tuple[float, float]:
    n = max(1, len(ring) - 1)
    return (sum(p[0] for p in ring[:n]) / n, sum(p[1] for p in ring[:n]) / n)


def _median(vals: list[float]) -> float | None:
    s = sorted(v for v in vals if v is not None)
    if not s:
        return None
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2.0


def classify_vibe(
    *,
    cafes: int,
    bars_rest: int,
    retail: int,
    culture: int,
    schools: int,
    transit: int,
    density_km2: float,
    status_label: str,
    trend_label: str,
    brw_med: float | None,
    center_type: str | None,
    brw_g_share: float,
) -> dict:
    """Assign a human-friendly Berlin Kiez Style / Vibe persona."""
    if brw_g_share >= 0.45 and density_km2 < 4500:
        return {
            "id": "maker_industrial",
            "label": "Gewerbe- & Macher-Quartier",
            "emoji": "🏭",
            "summary": "Gewerblich geprägtes Umfeld mit wenig Wohnnachbarn — ideal für Fitness/CrossFit, Handwerk & Rösterei, wenig Laufkundschaft für klassische Straßencafés.",
            "fit": {
                "cafe": 32, "restaurant": 38, "bar": 45, "fitness_studio": 88,
                "gym_crossfit": 96, "yoga_pilates": 52, "retail": 35,
                "medical_practice": 45, "physiotherapy": 50, "beauty_salon": 35,
                "office": 78, "warehouse_storage": 95, "workshop": 96, "childcare": 25,
            },
        }
    if center_type in ("Zentrumsbereichskern", "Hauptzentrum") or (retail >= 45 and (brw_med or 0) >= 3500):
        return {
            "id": "commercial_hub",
            "label": "1A-Einkaufs- & Zentrumslage",
            "emoji": "🛍️",
            "summary": "Offizielles Berliner Geschäftszentrum mit hoher Passantenfrequenz, Shopping-Ankern und Touristenstrom — hohes Umsatzpotenzial bei gehobenem Mietniveau.",
            "fit": {
                "cafe": 90, "restaurant": 92, "bar": 84, "fitness_studio": 82,
                "gym_crossfit": 50, "yoga_pilates": 78, "retail": 96,
                "medical_practice": 82, "physiotherapy": 78, "beauty_salon": 92,
                "office": 88, "warehouse_storage": 18, "workshop": 25, "childcare": 48,
            },
        }
    if cafes + bars_rest >= 28 and density_km2 >= 9000:
        return {
            "id": "hip_gastro",
            "label": "Lebendiger Szene- & Gastro-Kiez",
            "emoji": "🎨",
            "summary": "Dichter Ausgeh-, Kultur- und Kiez-Alltag mit hoher Café-Affinität — stark für Specialty Coffee, Boutique-Sport und Konzeptläden (Differenzierung wichtig).",
            "fit": {
                "cafe": 92, "restaurant": 94, "bar": 95, "fitness_studio": 84,
                "gym_crossfit": 64, "yoga_pilates": 94, "retail": 88,
                "medical_practice": 76, "physiotherapy": 82, "beauty_salon": 90,
                "office": 82, "warehouse_storage": 20, "workshop": 38, "childcare": 72,
            },
        }
    if status_label in ("hoch", "mittel") and density_km2 >= 5500 and (schools >= 2 or cafes >= 3):
        return {
            "id": "affluent_residential",
            "label": "Kaufkraftstarker Wohn- & Familien-Kiez",
            "emoji": "🌳",
            "summary": "Stabile bis hohe lokale Kaufkraft, Familien & treue Stammkundschaft — erstklassig für Tagescafés, Bäckerei, Yoga/Pilates, Praxen und Nahversorgung.",
            "fit": {
                "cafe": 91, "restaurant": 84, "bar": 58, "fitness_studio": 82,
                "gym_crossfit": 55, "yoga_pilates": 95, "retail": 82,
                "medical_practice": 94, "physiotherapy": 94, "beauty_salon": 88,
                "office": 76, "warehouse_storage": 22, "workshop": 35, "childcare": 95,
            },
        }
    if transit >= 12 and (brw_med or 0) >= 2200 and density_km2 < 8500:
        return {
            "id": "business_commuter",
            "label": "Büro- & Pendler-Knotenpunkt",
            "emoji": "💼",
            "summary": "Starke ÖPNV-Anbindung und Tagesfrequenz durch Berufspendler — stark für Espresso-/Lunch-Konzepte, Praxen, Büros und After-Work-Fitness (Wochenenden ruhiger).",
            "fit": {
                "cafe": 82, "restaurant": 80, "bar": 68, "fitness_studio": 88,
                "gym_crossfit": 74, "yoga_pilates": 80, "retail": 76,
                "medical_practice": 88, "physiotherapy": 86, "beauty_salon": 78,
                "office": 95, "warehouse_storage": 42, "workshop": 48, "childcare": 64,
            },
        }
    return {
        "id": "neighborhood_local",
        "label": "Nachbarschafts- & Wohn-Kiez",
        "emoji": "🏘️",
        "summary": "Bodenständiges Wohnquartier mit wenig direkter Konkurrenz und moderaten Mieten — Chancen für Nahversorgung, Kiez-Treffpunkt, Praxis, Kita oder Studio mit Einzugsgebiet.",
        "fit": {
            "cafe": 68, "restaurant": 66, "bar": 48, "fitness_studio": 76,
            "gym_crossfit": 68, "yoga_pilates": 68, "retail": 65,
            "medical_practice": 84, "physiotherapy": 84, "beauty_salon": 74,
            "office": 66, "warehouse_storage": 52, "workshop": 64, "childcare": 88,
        },
    }


def _clamp(v: float) -> int:
    return max(0, min(100, round(v)))


def compute_kiez_opportunities(k: dict) -> dict[str, int]:
    """Compute a 0-100 Kiez Opportunity Score per major founder business type."""
    dens_norm = min(100.0, (k["density_per_km2"] / 18000.0) * 100.0)
    pp_score = {"hoch": 92, "mittel": 74, "niedrig": 48, "sehr niedrig": 34}.get(
        k["social_status_raw"], 65
    )
    trend_bonus = 8 if k["trend_raw"] == "positiv" else (-4 if k["trend_raw"] == "negativ" else 0)
    transit_norm = min(100.0, k["transit_count"] * 5.5)
    center_bonus = 12 if k.get("center_name") else 0

    # Competition gap: cafes per 5,000 residents
    pop = max(500, k["population"] or 2500)
    cafes_per_5k = (k["cafes_count"] + 0.5 * k["bakeries_count"]) / (pop / 5000.0)
    if cafes_per_5k == 0:
        cafe_gap = 68 if k["density_per_km2"] >= 5000 else 42
    elif cafes_per_5k <= 3.5:
        cafe_gap = 90
    elif cafes_per_5k <= 7.0:
        cafe_gap = 72
    else:
        cafe_gap = max(25, 68 - (cafes_per_5k - 7.0) * 4.5)

    fit_per_10k = k["fitness_count"] / (pop / 10000.0)
    fit_gap = 88 if fit_per_10k <= 1.2 else (72 if fit_per_10k <= 3.0 else 45)

    vibe_fit = k["vibe"]["fit"]
    out = {}
    for use_id, vf in vibe_fit.items():
        if use_id in ("cafe", "restaurant", "bar"):
            sc = 0.28 * dens_norm + 0.22 * pp_score + 0.22 * vf + 0.18 * cafe_gap + 0.10 * transit_norm + trend_bonus + center_bonus * 0.5
        elif use_id in ("fitness_studio", "gym_crossfit", "yoga_pilates"):
            sc = 0.25 * dens_norm + 0.20 * pp_score + 0.28 * vf + 0.17 * fit_gap + 0.10 * transit_norm + trend_bonus
        elif use_id == "retail":
            sc = 0.25 * dens_norm + 0.25 * pp_score + 0.28 * vf + 0.12 * transit_norm + center_bonus + trend_bonus
        else:
            sc = 0.30 * dens_norm + 0.22 * pp_score + 0.32 * vf + 0.16 * transit_norm + trend_bonus * 0.5
        out[use_id] = _clamp(sc)
    return out


def main() -> None:
    print("Fetching & joining Berlin official Kiez & spatial open data...")
    lor = fetch_wfs_all("lor_2021", "lor_2021:a_lor_plr_2021", "lor_2021", count=1000)
    mss = fetch_wfs_all("mss_2023", "mss_2023:mss2023_indizes_542", "mss_2023_indizes", count=1000)
    brw = fetch_wfs_all("brw2026", "brw2026:brw2026_vector", "brw_2026", count=3000)
    zen_zh = fetch_wfs_all("step_zen_2040", "step_zen_2040:step_zen_2040_zh", "step_zen_zh", count=500)
    zen_fma = fetch_wfs_all("step_zen_2040", "step_zen_2040:step_zen_2040_fma", "step_zen_fma", count=500)

    mss_by_id = {m.get("plr_id"): m for m in mss if m.get("plr_id")}

    # Precompute spatial bbox index for 542 LOR Kieze in EPSG:25833
    kiez_polys = []
    for k in lor:
        rings = k.get("_rings") or []
        if not rings:
            continue
        xs = [p[0] for r in rings for p in r]
        ys = [p[1] for r in rings for p in r]
        kiez_polys.append({
            "plr_id": k["plr_id"],
            "raw": k,
            "rings": rings,
            "bbox": (min(xs), min(ys), max(xs), max(ys)),
            "centroid": _ring_centroid(rings[0]),
        })

    def find_kiez_id(x: float, y: float) -> str | None:
        for kp in kiez_polys:
            bx0, by0, bx1, by1 = kp["bbox"]
            if bx0 <= x <= bx1 and by0 <= y <= by1:
                if any(berlin_wfs.point_in_ring(x, y, r) for r in kp["rings"]):
                    return kp["plr_id"]
        return None

    # Bin OSM POIs into the 542 Kieze
    poi_counts = {kp["plr_id"]: {
        "cafes": 0, "bakeries": 0, "bars_rest": 0, "retail": 0,
        "fitness": 0, "transit": 0, "schools": 0, "culture": 0,
    } for kp in kiez_polys}

    layer_map = [
        ("gastro", lambda cls, d: "cafes" if cls == "cafe" else "bars_rest"),
        ("retail", lambda cls, d: "bakeries" if cls == "bakery" else "retail"),
        ("fitness", lambda cls, d: "fitness"),
        ("transit", lambda cls, d: "transit"),
        ("education", lambda cls, d: "schools"),
        ("culture", lambda cls, d: "culture"),
    ]
    for lname, classify_fn in layer_map:
        p = LAYERS / f"{lname}.geojson"
        if not p.exists():
            continue
        gj = json.loads(p.read_text(encoding="utf-8"))
        for feat in gj.get("features", []):
            coords = (feat.get("geometry") or {}).get("coordinates") or []
            if len(coords) < 2:
                continue
            x, y = berlin_wfs.wgs84_to_25833(coords[1], coords[0])
            kid = find_kiez_id(x, y)
            if not kid:
                continue
            cls = (feat.get("properties") or {}).get("cls", "")
            bucket = classify_fn(cls, poi_counts[kid])
            poi_counts[kid][bucket] += 1
            if bucket == "bakeries":
                poi_counts[kid]["retail"] += 1

    # Map BRW polygons (by centroid) and StEP centers to Kieze
    brw_by_kiez: dict[str, list[tuple[float, str]]] = {kp["plr_id"]: [] for kp in kiez_polys}
    for b in brw:
        rings = b.get("_rings") or []
        if not rings:
            continue
        try:
            val = float((b.get("brw") or "").replace(",", "."))
        except ValueError:
            continue
        cx, cy = _ring_centroid(rings[0])
        kid = find_kiez_id(cx, cy)
        if kid:
            brw_by_kiez[kid].append((val, b.get("nutzung", "")))

    centers = []
    for z in zen_zh + zen_fma:
        pt = z.get("_point")
        if not pt and z.get("_rings"):
            pt = list(_ring_centroid(z["_rings"][0]))
        if pt:
            centers.append({
                "name": z.get("name", ""),
                "typ": z.get("typ", ""),
                "x": pt[0],
                "y": pt[1],
            })

    # Active rental listings per Kiez
    listings = json.loads((DATA / "listings.json").read_text(encoding="utf-8")) if (DATA / "listings.json").exists() else []
    eps_by_kiez: dict[str, list[float]] = {kp["plr_id"]: [] for kp in kiez_polys}
    ads_by_kiez: dict[str, int] = {kp["plr_id"]: 0 for kp in kiez_polys}
    for l in listings:
        if l.get("listing_type") != "rent" or l.get("lat") is None:
            continue
        x, y = berlin_wfs.wgs84_to_25833(l["lat"], l["lon"])
        kid = find_kiez_id(x, y)
        if kid:
            ads_by_kiez[kid] += 1
            if l.get("eur_per_sqm") is not None:
                eps_by_kiez[kid].append(l["eur_per_sqm"])

    # Assemble 542 Kiez profiles + GeoJSON features
    kieze_out = {}
    geo_features = []
    PP_DISPLAY = {
        "hoch": "Hoch",
        "mittel": "Solide / Mittel",
        "niedrig": "Preissensibel",
        "sehr niedrig": "Stark preissensibel",
    }
    TREND_DISPLAY = {
        "positiv": "Aufstrebend ↑",
        "stabil": "Stabil →",
        "negativ": "Rückläufig ↓",
    }

    for kp in kiez_polys:
        kid = kp["plr_id"]
        raw = kp["raw"]
        m = mss_by_id.get(kid, {})
        pc = poi_counts[kid]

        area_m2 = float(raw.get("finhalt") or 0) or 1.0
        area_km2 = area_m2 / 1_000_000.0
        pop = int(float(m["ew"])) if m.get("ew") and m["ew"].replace(".", "").isdigit() else 0
        density_km2 = round(pop / area_km2) if area_km2 > 0 else 0

        si_v = (m.get("si_v") or "").strip().lower()
        di_v = (m.get("di_v") or "").strip().lower()

        bvals = brw_by_kiez[kid]
        # Fallback: check Kiez centroid against BRW polygons if none had centroid inside
        cx, cy = kp["centroid"]
        if not bvals:
            for b in brw:
                if b.get("_rings") and any(berlin_wfs.point_in_ring(cx, cy, r) for r in b["_rings"]):
                    try:
                        bvals.append((float(b["brw"].replace(",", ".")), b.get("nutzung", "")))
                    except ValueError:
                        pass
        brw_med = _median([v for v, _ in bvals])
        brw_g_share = (
            sum(1 for _, n in bvals if n.startswith("G")) / len(bvals)
            if bvals else 0.0
        )

        # Nearest StEP commercial center within 650 m of Kiez centroid
        best_c, best_d = None, 650.0
        for c in centers:
            d = math.hypot(cx - c["x"], cy - c["y"])
            if d <= best_d:
                best_c, best_d = c, d

        vibe = classify_vibe(
            cafes=pc["cafes"],
            bars_rest=pc["bars_rest"],
            retail=pc["retail"],
            culture=pc["culture"],
            schools=pc["schools"],
            transit=pc["transit"],
            density_km2=density_km2,
            status_label=si_v,
            trend_label=di_v,
            brw_med=brw_med,
            center_type=best_c["typ"] if best_c else None,
            brw_g_share=brw_g_share,
        )

        clat, clon = berlin_wfs.epsg25833_to_wgs84(cx, cy)
        bez_raw = raw.get("bez", "")
        bez_clean = bez_raw.split("-", 1)[-1].strip() if "-" in bez_raw else bez_raw

        profile = {
            "plr_id": kid,
            "name": raw.get("plr_name") or kid,
            "bzr_name": raw.get("bzr_name") or "",
            "district": bez_clean,
            "stadtraum": raw.get("stadtraum_name") or "",
            "lat": round(clat, 5),
            "lon": round(clon, 5),
            "area_km2": round(area_km2, 2),
            "population": pop,
            "density_per_km2": density_km2,
            "social_status_raw": si_v or "unbekannt",
            "purchasing_power": PP_DISPLAY.get(si_v, "Durchschnitt"),
            "trend_raw": di_v or "stabil",
            "trend": TREND_DISPLAY.get(di_v, "Stabil →"),
            "brw_eur_sqm": round(brw_med) if brw_med is not None else None,
            "center_name": best_c["name"] if best_c else None,
            "center_type": best_c["typ"] if best_c else None,
            "cafes_count": pc["cafes"],
            "bakeries_count": pc["bakeries"],
            "bars_rest_count": pc["bars_rest"],
            "retail_count": pc["retail"],
            "fitness_count": pc["fitness"],
            "transit_count": pc["transit"],
            "schools_count": pc["schools"],
            "culture_count": pc["culture"],
            "cafes_per_5k": round(pc["cafes"] / max(0.2, pop / 5000.0), 1) if pop else None,
            "active_listings": ads_by_kiez[kid],
            "median_eps": round(_median(eps_by_kiez[kid]), 1) if eps_by_kiez[kid] else None,
            "vibe": vibe,
        }
        profile["opportunity"] = compute_kiez_opportunities(profile)
        kieze_out[kid] = profile

        simp_rings = [_simplify_ring(r, tolerance_m=14.0) for r in kp["rings"]]
        geom = (
            {"type": "Polygon", "coordinates": [simp_rings[0]]}
            if len(simp_rings) == 1
            else {"type": "MultiPolygon", "coordinates": [[r] for r in simp_rings]}
        )
        geo_features.append({
            "type": "Feature",
            "geometry": geom,
            "properties": {
                "plr_id": kid,
                "name": profile["name"],
                "district": bez_clean,
                "vibe_id": vibe["id"],
                "vibe_label": f"{vibe['emoji']} {vibe['label']}",
                "pp": profile["purchasing_power"],
                "dens": density_km2,
                "ads": ads_by_kiez[kid],
                "opp": profile["opportunity"],
            },
        })

    (DATA / "kieze.json").write_text(
        json.dumps(kieze_out, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    LAYERS.mkdir(parents=True, exist_ok=True)
    (LAYERS / "kieze.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": geo_features}, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    print(
        f"Wrote {len(kieze_out)} Kieze -> data/kieze.json ({(DATA / 'kieze.json').stat().st_size // 1024} KB) "
        f"+ data/layers/kieze.geojson ({(LAYERS / 'kieze.geojson').stat().st_size // 1024} KB)"
    )


if __name__ == "__main__":
    main()
