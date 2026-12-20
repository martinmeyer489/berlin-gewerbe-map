#!/usr/bin/env python3
"""
Suitability assessment pipeline (deterministic, stdlib only).

For every listing in data/listings.json:
  1. planning lookup via berlin_wfs (FNP land use + B-Plan coverage, cached
     under data/cache/planning/ — identical positions are never re-downloaded)
  2. zone classification from the FNP 'nutzungsart' text
  3. per business-use assessment using the compatibility matrix in
     data/business_uses.json

Output: data/assess_summary.json (map list/markers) + data/assess/<id>.json
(full record per listing, fetched lazily by index.html, read by store.py).

IMPORTANT — legal framing (see issue spec):
  The result is a *preliminary orientation*. FNP (vorbereitende Bauleitplanung)
  is only indicative where a festgesetzter B-Plan exists; the officially
  approved use of the unit and technical building suitability are separate
  questions we mostly cannot answer from listings. Nothing here is a permit
  decision or legal advice.
"""

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import berlin_wfs
import cafe_decision
import decision_engine

HERE = Path(__file__).parent
DATA = HERE / "data"
LISTINGS = DATA / "listings.json"
USES_FILE = DATA / "business_uses.json"
KIEZE_FILE = DATA / "kieze.json"
CITY_CACHE = DATA / "cache" / "city"
ALKIS_CACHE = DATA / "cache" / "alkis"
CACHE_DIR = DATA / "cache" / "planning"
SUMMARY = DATA / "assess_summary.json"
BENCHMARKS = DATA / "benchmarks.json"
DETAIL_DIR = DATA / "assess"

DISCLAIMER = (
    "Vorläufige automatische Einschätzung — keine Rechtsberatung und kein "
    "Genehmigungsbescheid. Planungsrechtliche Verträglichkeit, bestehende "
    "genehmigte Nutzung der Einheit, bauliche Eignung und Betriebserlaubnis "
    "sind verschiedene Dinge."
)

NEXT_STEPS = {
    "potentially_suitable": [
        "Bestehende genehmigte Nutzung der Einheit beim Vermieter erfragen",
        "Festgesetzten B-Plan (falls vorhanden) auf Nutzungsart und Maß prüfen",
        "Technische Anforderungen (siehe Checkliste) mit Besichtigung klären",
    ],
    "further_investigation_required": [
        "Festgesetzten B-Plan bzw. Umgebungsbebauung (§ 34 BauGB) prüfen",
        "Baurechtsamt des Bezirks wegen Zulässigkeit der Nutzung befragen",
        "Bestehende genehmigte Nutzung beim Vermieter erfragen",
        "Technische Anforderungen (Checkliste) bei Besichtigung prüfen",
    ],
    "potential_change_of_use_required": [
        "Möglichkeit einer Nutzungsänderung mit Bezirksamt/Bauherr*in klären",
        "Kosten und Genehmigungsfähigkeit der Umnutzung prüfen lassen",
    ],
    "likely_unsuitable": [
        "Standortwahl überdenken — planungsrechtlich wenig aussichtsreich",
        "Bei besonderem Interesse: Bezirksamt zu Ausnahmemöglichkeiten befragen",
    ],
    "insufficient_information": [
        "Planungslage manuell prüfen (FIS-Broker Berlin, B-Plan-Verzeichnis des Bezirks)",
        "Exakte Grundstückslage beim Anbieter verifizieren",
    ],
}

BASE_MISSING = [
    "Bestehende baurechtlich genehmigte Nutzung der Einheit unbekannt",
    "Geschosslage, Deckenhöhe, Tragfähigkeit aus dem Inserat nicht ersichtlich",
]


# ------------------------------------------------------------ zone handling

def classify_zone(nutzungsart, zone_classes):
    """Map an FNP nutzungsart text to a zone class key, or None."""
    if not nutzungsart:
        return None
    for cls, spec in zone_classes.items():
        if any(nutzungsart.startswith(p) for p in spec["match"]):
            return cls
    return None


def primary_zone(planning, zone_classes):
    """Pick the primary FNP zone at the position.

    Returns dict: {cls, label, approx_m, containing_label}
    'approx_m' > 0 means the pin lay on a transport/water/green corridor or
    an unmapped polygon and the nearest real land-use parcel was used.
    """
    GAP = ("TRAFFIC", "WATER", "GREEN", "SYMBOL")  # pin-in-gap candidates
    feats = planning.get("fnp") or []
    classified = [
        (classify_zone(f.get("nutzungsart", ""), zone_classes), f) for f in feats
    ]
    containing_label = classified[0][1].get("nutzungsart", "") if classified else None
    # 1) containing polygon that is a real land-use zone
    for cls, f in classified:
        if cls and cls not in GAP:
            return {"cls": cls, "label": f.get("nutzungsart", ""),
                    "approx_m": 0.0, "containing_label": containing_label}
    # 2) position on transport/water/green corridor or unmapped polygon:
    #    listing pins are often approximate — take the nearest real-zone
    #    parcel instead, flagged with its distance
    for f in planning.get("fnp_nearby") or []:
        cls = classify_zone(f.get("nutzungsart", ""), zone_classes)
        if cls and cls not in GAP:
            return {"cls": cls, "label": f.get("nutzungsart", ""),
                    "approx_m": f.get("distance_m"),
                    "containing_label": containing_label}
    # 3) whatever contains the point (genuinely transport/green/symbol area)
    if classified:
        cls, f = classified[0]
        return {"cls": cls, "label": f.get("nutzungsart", ""),
                "approx_m": 0.0, "containing_label": containing_label}
    return {"cls": None, "label": None, "approx_m": None,
            "containing_label": containing_label}


# ---------------------------------------------------------------- assessment

def assess_use(use, zone_cls, planning, catalog, approx_m=None):
    """Build the assessment dict for one (listing, use) pair."""
    zoning = use.get("zoning", {})
    reasons, evidence, sources, missing = [], [], [], list(BASE_MISSING)
    missing.extend(f"Technische Anforderung offen: {r}" for r in use["requirements"])

    sources.append(catalog_source("fnp", planning))
    sources.append(catalog_source("bplan", planning))

    if zone_cls is None:
        return {
            "use_id": use["id"], "status": "insufficient_information",
            "zone_class": None, "zone_label": None, "confidence": "low",
            "reasons": ["Keine FNP-Planinformation an der Inserat-Position gefunden."],
            "evidence": evidence, "sources": sources,
            "missing": missing + ["FNP-Nutzungsart an der Position nicht ermittelbar"],
            "next_steps": NEXT_STEPS["insufficient_information"],
        }

    if zone_cls in zoning:
        status, reason = zoning[zone_cls]
    else:
        fb = catalog["zone_fallback"]
        status, reason = fb["status"], fb["reason"]

    zone_label = planning.get("_zone_label") or zone_cls
    if approx_m:
        on = planning.get("_containing_label") or "zwischen FNP-Flächen"
        evidence.append(
            f"Inserat-Position liegt auf \u201e{on}\u201c; "
            f"nächstliegende Baufläche in ~{approx_m:.0f} m: {zone_label}"
        )
        reasons.append("Zonen-Zuordnung approximativ (Position liegt auf keiner FNP-Baufläche).")
    else:
        evidence.append(f"FNP-Nutzungsart an der Position: {zone_label}")
    reasons.append(reason)

    # confidence + B-Plan overlay ------------------------------------------
    confidence = "high"
    fest = planning.get("bplan_fest") or []
    pend = planning.get("bplan_pending") or []

    if fest:
        confidence = "medium"
        reasons.append(catalog["bplan_note"])
        for bp in fest:
            evidence.append(
                f"Festgesetzter B-Plan {bp.get('planname','?')} "
                f"({bp.get('planartname','')}, {bp.get('bezirk','')}, "
                f"{bp.get('bp_rechtsstand','')})"
            )
            if bp.get("scan_www"):
                evidence.append(f"Planzeichnung: {bp['scan_www']}")
            if bp.get("grund_www"):
                evidence.append(f"Begründung: {bp['grund_www']}")
            if bp.get("inhalt"):
                evidence.append(f"Planinhalt laut Verfahrensregister: {bp['inhalt']}")
    else:
        missing.append(
            "Kein festgesetzter B-Plan an der Position gefunden — "
            "bei Innenlagen gilt ggf. § 34 BauGB (Einfügen in die Umgebungsbebauung)"
        )
    if pend:
        confidence = "medium"
        for bp in pend:
            evidence.append(
                f"B-Plan-Verfahren läuft: {bp.get('planname','?')} "
                f"({bp.get('planartname','')}, {bp.get('bezirk','')})"
            )

    if approx_m and confidence == "high":
        confidence = "medium"
    if zone_cls == "SONDER" and status == "further_investigation_required":
        confidence = "low"
        zb = [f.get("zweckbestimmung") for f in planning.get("fnp", []) if f.get("zweckbestimmung")]
        if zb:
            evidence.append(f"Zweckbestimmung (FNP): {', '.join(zb)}")
    if status == "insufficient_information":
        confidence = "low"

    return {
        "use_id": use["id"], "status": status,
        "zone_class": zone_cls, "zone_label": zone_label,
        "confidence": confidence,
        "reasons": reasons, "evidence": evidence, "sources": sources,
        "missing": missing, "next_steps": NEXT_STEPS[status],
    }


def catalog_source(kind, planning):
    src = (planning.get("sources") or {}).get(kind) or {}
    return {
        "name": "Flächennutzungsplan (Arbeitskarte)" if kind == "fnp"
                else "Bebauungsplanverfahren",
        "service": src.get("service"), "dataset": src.get("dataset"),
        "license": src.get("license"),
        "retrieved_at": planning.get("retrieved_at"),
    }


# -------------------------------------------------------------------- main

def fetch_planning(listings, refresh=False, workers=4):
    """Populate planning lookups for all listings (cached on disk)."""
    def job(l):
        if refresh:
            key = f"{l['lat']:.4f}_{l['lon']:.4f}".replace("-", "m").replace(".", "p")
            (CACHE_DIR / f"{key}.json").unlink(missing_ok=True)
        try:
            return l["id"], berlin_wfs.lookup_cached(l["lat"], l["lon"], CACHE_DIR)
        except (OSError, berlin_wfs.ET.ParseError) as e:   # WFS down: "unknown", retried next run
            print(f"  planning lookup failed for {l['id']}: {type(e).__name__}", file=sys.stderr)
            return l["id"], None

    pts = [l for l in listings if l.get("lat") is not None]
    out = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for i, (lid, data) in enumerate(ex.map(job, pts), 1):
            if data is not None:
                out[lid] = data
            if i % 10 == 0:
                print(f"  planning lookups {i}/{len(pts)}", flush=True)
    return out


def _build_city_lookup():
    """Load cached LOR Kieze & 2026 Bodenrichtwerte polygons for fast local lookup."""
    kieze = json.loads(KIEZE_FILE.read_text(encoding="utf-8")) if KIEZE_FILE.exists() else {}
    lor_path = CITY_CACHE / "lor_2021.json"
    brw_path = CITY_CACHE / "brw_2026.json"
    lor_polys, brw_polys = [], []

    if lor_path.exists():
        for k in json.loads(lor_path.read_text(encoding="utf-8")):
            rings = k.get("_rings") or []
            if rings and k.get("plr_id"):
                xs = [p[0] for r in rings for p in r]
                ys = [p[1] for r in rings for p in r]
                lor_polys.append((min(xs), min(ys), max(xs), max(ys), k["plr_id"], rings))

    if brw_path.exists():
        for b in json.loads(brw_path.read_text(encoding="utf-8")):
            rings = b.get("_rings") or []
            if rings and b.get("brw"):
                try:
                    val = round(float(b["brw"].replace(",", ".")))
                except ValueError:
                    continue
                xs = [p[0] for r in rings for p in r]
                ys = [p[1] for r in rings for p in r]
                brw_polys.append((min(xs), min(ys), max(xs), max(ys), {
                    "eur_sqm": val,
                    "nutzung": b.get("nutzung", ""),
                    "gfz": b.get("gfz", ""),
                }, rings))

    def lookup(lat, lon):
        if lat is None or lon is None:
            return None, None
        x, y = berlin_wfs.wgs84_to_25833(lat, lon)
        kiez_hit, brw_hit = None, None
        for x0, y0, x1, y1, pid, rings in lor_polys:
            if x0 <= x <= x1 and y0 <= y <= y1 and any(berlin_wfs.point_in_ring(x, y, r) for r in rings):
                kiez_hit = kieze.get(pid)
                break
        for x0, y0, x1, y1, binfo, rings in brw_polys:
            if x0 <= x <= x1 and y0 <= y <= y1 and any(berlin_wfs.point_in_ring(x, y, r) for r in rings):
                brw_hit = binfo
                break
        return kiez_hit, brw_hit

    return lookup


def build_assessments(listings, planning_map, catalog, alkis_map=None, city_lookup=None):
    zone_classes = catalog["zone_classes"]
    benchmarks = cafe_decision.compute_district_benchmarks(listings)
    alkis_map = alkis_map or {}
    result = {"_meta": {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "disclaimer": DISCLAIMER,
        "status_labels": catalog["status_labels"],
        "uses": [{"id": u["id"], "label": u["label"], "requirements": u["requirements"]}
                 for u in catalog["uses"]],
    }, "benchmarks": benchmarks, "listings": {}}

    for l in listings:
        if l.get("lat") is None or l["id"] not in planning_map:
            planning = {"fnp": [], "bplan_fest": [], "bplan_pending": [],
                        "sources": {}, "retrieved_at": None}
        else:
            planning = planning_map[l["id"]]

        pz = primary_zone(planning, zone_classes)
        zone_cls, zone_label = pz["cls"], pz["label"]
        planning["_zone_label"] = zone_label
        planning["_containing_label"] = pz["containing_label"]

        assessments = {
            u["id"]: assess_use(u, zone_cls, planning, catalog,
                               approx_m=pz["approx_m"])
            for u in catalog["uses"]
        }
        kiez_prof, brw_info = city_lookup(l.get("lat"), l.get("lon")) if city_lookup else (None, None)
        bldg = alkis_map.get(l["id"])

        cafe_dec = cafe_decision.evaluate_cafe(
            l, planning, assessments.get("cafe"), benchmarks
        )
        founder_decisions = {
            u["id"]: decision_engine.evaluate_for_use(
                u["id"], l, assessments.get(u["id"]), kiez_prof, bldg, benchmarks
            )
            for u in catalog["uses"]
        }

        # compact planning summary for the UI (attributes already small)
        for k in ("_zone_label", "_containing_label"):
            planning.pop(k, None)

        kiez_summary = {
            "plr_id": kiez_prof["plr_id"],
            "name": kiez_prof["name"],
            "bzr_name": kiez_prof.get("bzr_name", ""),
            "vibe_id": kiez_prof["vibe"]["id"],
            "vibe_label": f"{kiez_prof['vibe']['emoji']} {kiez_prof['vibe']['label']}",
            "vibe_summary": kiez_prof["vibe"]["summary"],
            "purchasing_power": kiez_prof["purchasing_power"],
            "trend": kiez_prof["trend"],
            "density_per_km2": kiez_prof["density_per_km2"],
            "population": kiez_prof["population"],
            "center_name": kiez_prof.get("center_name"),
        } if kiez_prof else None

        result["listings"][l["id"]] = {
            "zone_class": zone_cls, "zone_label": zone_label,
            "kiez": kiez_summary, "building": bldg, "brw_2026": brw_info,
            "planning": planning, "assessments": assessments,
            "cafe_decision": cafe_dec,
            "founder_decisions": founder_decisions,
        }
    return result


def write_outputs(result):
    """Three outputs so the map stays fast with >1000 listings:

    data/assess_summary.json   zone + Kiez + building + 4-pillar fit for every use
    data/benchmarks.json       district rent/area/competition benchmarks
    data/assess/<id>.json      full record for one listing (fetched lazily
                               when its popup/inspector opens; read by store.py)
    """
    DETAIL_DIR.mkdir(parents=True, exist_ok=True)
    keep = set()
    for lid, rec in result["listings"].items():
        rec["planning"].pop("requests", None)          # debug-only, large
        f = DETAIL_DIR / f"{lid}.json"
        f.write_text(json.dumps(rec, ensure_ascii=False, separators=(",", ":")))
        keep.add(f.name)
    for f in DETAIL_DIR.glob("*.json"):                # ads that are gone
        if f.name not in keep:
            f.unlink()
    if "benchmarks" in result:
        BENCHMARKS.write_text(
            json.dumps(result["benchmarks"], ensure_ascii=False, separators=(",", ":"))
        )
    summary = {"_meta": result["_meta"], "listings": {
        lid: {
            "zone_class": rec["zone_class"],
            "zone_label": rec["zone_label"],
            "kiez": {
                "id": rec["kiez"]["plr_id"],
                "name": rec["kiez"]["name"],
                "vibe_id": rec["kiez"]["vibe_id"],
                "vibe": rec["kiez"]["vibe_label"],
                "pp": rec["kiez"]["purchasing_power"],
                "trend": rec["kiez"]["trend"],
            } if rec.get("kiez") else None,
            "brw": rec["brw_2026"]["eur_sqm"] if rec.get("brw_2026") else None,
            "bldg": rec["building"]["function"] if rec.get("building") else None,
            "status": {u: a["status"] for u, a in rec["assessments"].items()},
            "fit": {
                u: decision_engine.compact_tuple(ev)
                for u, ev in (rec.get("founder_decisions") or {}).items()
            },
            "cafe": {
                "score": rec["cafe_decision"]["score"],
                "verdict": rec["cafe_decision"]["verdict"],
                "eps_vs_district_pct": rec["cafe_decision"]["metrics"]["eps_vs_district_pct"],
                "coffees_per_day_breakeven": rec["cafe_decision"]["metrics"]["coffees_per_day_breakeven"],
                "competition_density": rec["cafe_decision"]["metrics"]["competition_density"],
            } if rec.get("cafe_decision") else None,
        }
        for lid, rec in result["listings"].items()}}
    SUMMARY.write_text(json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
    print(f"wrote {SUMMARY} ({SUMMARY.stat().st_size // 1024} KB) "
          f"+ {BENCHMARKS.name} + {len(keep)} detail files in {DETAIL_DIR}/")


def main():
    refresh = "--refresh" in sys.argv
    listings = json.loads(LISTINGS.read_text())
    catalog = json.loads(USES_FILE.read_text())
    print(f"{len(listings)} listings, {len(catalog['uses'])} business uses")

    planning_map = fetch_planning(listings, refresh=refresh)
    print("  fetching/loading ALKIS building footprints (500m tiles)...", flush=True)
    alkis_map = berlin_wfs.fetch_alkis_buildings_for_listings(listings, ALKIS_CACHE)
    print(f"  ALKIS buildings matched: {len(alkis_map)}/{len(listings)}", flush=True)
    city_lookup = _build_city_lookup()
    result = build_assessments(
        listings, planning_map, catalog,
        alkis_map=alkis_map, city_lookup=city_lookup,
    )

    write_outputs(result)
    from collections import Counter
    c = Counter(
        a["status"]
        for l in result["listings"].values() for a in l["assessments"].values()
    )
    zc = Counter(l["zone_class"] or "none" for l in result["listings"].values())
    print("zone classes:", dict(zc))
    print("statuses:", dict(c))


if __name__ == "__main__":
    main()
