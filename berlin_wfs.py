#!/usr/bin/env python3
"""
Client for official Berlin planning geoservices (stdlib only).

Integrated services (Senatsverwaltung für Stadtentwicklung, Bauen und Wohnen):

  FNP_WFS   https://gdi.berlin.de/services/wfs/fnp_ak
            Flächennutzungsplan Berlin, aktuelle Arbeitskarte
            feature type fnp_ak:fnp_ak_vektor (polygons, EPSG:25833)
            license: Datenlizenz Deutschland – Zero – 2.0

  BPLAN_WFS https://gdi.berlin.de/services/wfs/bplan
            Bebauungsplanverfahren in Berlin
            bplan:b_bp_fs = festgesetzte (in-force) B-Plans
            bplan:a_bp_iv = B-Plans currently in procedure
            license: Datenlizenz Deutschland – Zero – 2.0

Both services use EPSG:25833 as native CRS; BBOX is expressed as
minx,miny,maxx,maxy,urn:ogc:def:crs:EPSG::25833.

All retrieval results are meant to be cached by the caller (see assess.py):
identical locations must never be re-downloaded.
"""

import json
import math
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

FNP_WFS = "https://gdi.berlin.de/services/wfs/fnp_ak"
FNP_LAYER = "fnp_ak:fnp_ak_vektor"
BPLAN_WFS = "https://gdi.berlin.de/services/wfs/bplan"
BPLAN_FEST = "bplan:b_bp_fs"   # festgesetzte Bebauungspläne (in force)
BPLAN_LAUFEND = "bplan:a_bp_iv"  # laufende Verfahren (in procedure)

FNP_DATASET_URL = "https://fbinter.stadt-berlin.de/fb/index.jsp?loginkey=showMap&mapId=fnp_ak@senstadt"
BPLAN_DATASET_URL = "https://fbinter.stadt-berlin.de/fb/index.jsp?loginkey=showMap&mapId=k_bplan@senstadt"
LICENSE = "Datenlizenz Deutschland – Zero – Version 2.0 (dl-de-zero-2.0)"

UA = {"User-Agent": "berlin-gewerbe-map research POC (contact: local dev)"}

NS = {
    "wfs": "http://www.opengis.net/wfs/2.0",
    "gml": "http://www.opengis.net/gml/3.2",
    "fnp_ak": "fnp_ak",
    "bplan": "bplan",
}


# ------------------------------------------------------------- CRS conversion
# WGS84 -> EPSG:25833 (UTM zone 33N on ETRS89 ≈ WGS84 ellipsoid).
# Standard transverse-Mercator series (USGS/NOAA formulation), accuracy ~mm.

def wgs84_to_25833(lat, lon):
    a = 6378137.0
    f = 1 / 298.257223563
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    k0 = 0.9996
    lon0 = math.radians(15.0)
    phi = math.radians(lat)
    lam = math.radians(lon)

    n = a / math.sqrt(1 - e2 * math.sin(phi) ** 2)
    t = math.tan(phi) ** 2
    c = ep2 * math.cos(phi) ** 2
    A = math.cos(phi) * (lam - lon0)

    m = a * (
        (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256) * phi
        - (3 * e2 / 8 + 3 * e2 ** 2 / 32 + 45 * e2 ** 3 / 1024) * math.sin(2 * phi)
        + (15 * e2 ** 2 / 256 + 45 * e2 ** 3 / 1024) * math.sin(4 * phi)
        - (35 * e2 ** 3 / 3072) * math.sin(6 * phi)
    )
    x = 500000.0 + k0 * n * (
        A + (1 - t + c) * A ** 3 / 6
        + (5 - 18 * t + t ** 2 + 72 * c - 58 * ep2) * A ** 5 / 120
    )
    y = k0 * (
        m + n * math.tan(phi) * (
            A ** 2 / 2 + (5 - t + 9 * c + 4 * c ** 2) * A ** 4 / 24
            + (61 - 58 * t + t ** 2 + 600 * c - 330 * ep2) * A ** 6 / 720
        )
    )
    return x, y


# ----------------------------------------------------------------- GML parse

def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _rings(geom_el):
    """Yield ring coordinate lists [(x,y),...] for the outer rings of a GML
    polygon/MultiSurface element (inner rings ignored — rare in FNP data)."""
    for ring in geom_el.iter():
        if _local(ring.tag) != "LinearRing":
            continue
        pos = None
        for ch in ring:
            if _local(ch.tag) == "posList":
                pos = ch.text
                break
        if pos:
            vals = [float(v) for v in pos.split()]
            yield list(zip(vals[0::2], vals[1::2]))


def parse_gml(xml_text, layer):
    """Parse a WFS 2.0 FeatureCollection into [{attrs, rings}] dicts."""
    root = ET.fromstring(xml_text)
    feats = []
    for member in root:
        for feature in member:
            if _local(feature.tag) != layer.split(":")[-1]:
                continue
            attrs, geom = {}, None
            for ch in feature:
                name = _local(ch.tag)
                if name == "geom":
                    geom = ch
                else:
                    attrs[name] = (ch.text or "").strip()
            if geom is not None:
                attrs["_rings"] = list(_rings(geom))
            feats.append(attrs)
    return feats


# ------------------------------------------------------------ point-in-poly

def point_in_ring(x, y, ring):
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def containing(feats, x, y):
    """Return features whose (first/outer) rings contain the point."""
    out = []
    for f in feats:
        for ring in f.get("_rings", []):
            if point_in_ring(x, y, ring):
                out.append(f)
                break
    return out


def _seg_dist2(px, py, ax, ay, bx, by):
    """Squared distance from point to segment (planar, same CRS units)."""
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return (px - ax) ** 2 + (py - ay) ** 2
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return (px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2


def nearest(feats, x, y, skip_containing=False):
    """Return (feature, distance_m) for the closest ring edge."""
    near = nearest_all(feats, x, y, skip_containing=skip_containing)
    return (near[0][0], near[0][1]) if near else (None, None)


def nearest_all(feats, x, y, skip_containing=False):
    """Return [(feature, distance_m), ...] sorted by edge distance.

    With skip_containing=True, polygons containing the point are ignored —
    used to find the nearest land-use parcels when the position itself lies
    on a transport corridor or similar non-parcel polygon.
    """
    out = []
    for f in feats:
        rings = f.get("_rings", [])
        if skip_containing and any(point_in_ring(x, y, r) for r in rings):
            continue
        best_d2 = float("inf")
        for ring in rings:
            for i in range(len(ring) - 1):
                d2 = _seg_dist2(x, y, *ring[i], *ring[i + 1])
                best_d2 = min(best_d2, d2)
        if best_d2 < float("inf"):
            out.append((f, math.sqrt(best_d2)))
    out.sort(key=lambda t: t[1])
    return out


# ------------------------------------------------------------------ fetching

def get_features(base, layer, bbox_25833, count=200, timeout=45):
    """GetFeature with EPSG:25833 BBOX. Returns parsed feature dicts."""
    params = {
        "SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature",
        "TYPENAMES": layer, "COUNT": str(count),
        "BBOX": "{},{},{},{},urn:ogc:def:crs:EPSG::25833".format(*bbox_25833),
    }
    url = base + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=UA)
    xml_text = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8")
    return parse_gml(xml_text, layer), url


def lookup_planning(lat, lon, radius_m=60):
    """Look up FNP land use + B-Plan coverage for one WGS84 position.

    Returns a dict describing everything found. Never raises on missing
    data — callers must check for None fields and treat them as 'unknown'.
    """
    x, y = wgs84_to_25833(lat, lon)
    result = {
        "position": {"lat": lat, "lon": lon, "e": round(x, 2), "n": round(y, 2)},
        "fnp": [],       # FNP polygons containing the point
        "fnp_nearby": [],   # non-containing FNP polygons + edge distance (m)
        "fnp_candidates": 0,
        "bplan_fest": [],    # in-force development plans covering the point
        "bplan_pending": [],  # plans in procedure covering the point
        "requests": [],
    }
    bbox = (x - radius_m, y - radius_m, x + radius_m, y + radius_m)

    feats, url = get_features(FNP_WFS, FNP_LAYER, bbox)
    result["requests"].append(url)
    result["fnp_candidates"] = len(feats)
    result["fnp"] = containing(feats, x, y)
    for nf, nd in nearest_all(feats, x, y, skip_containing=True)[:8]:
        nf = dict(nf)
        nf["_rings"] = None
        nf["distance_m"] = round(nd, 1)
        result["fnp_nearby"].append(nf)

    feats, url = get_features(BPLAN_WFS, BPLAN_FEST, bbox)
    result["requests"].append(url)
    result["bplan_fest"] = containing(feats, x, y)

    feats, url = get_features(BPLAN_WFS, BPLAN_LAUFEND, bbox)
    result["requests"].append(url)
    result["bplan_pending"] = containing(feats, x, y)

    # strip geometries (huge) — keep attributes only
    for section in ("fnp", "bplan_fest", "bplan_pending"):
        for f in result[section]:
            f.pop("_rings", None)
    return result


# ------------------------------------------------------------------ caching

def lookup_cached(lat, lon, cache_dir):
    """Disk-cached wrapper: one JSON file per rounded position (~11 m)."""
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = f"{lat:.4f}_{lon:.4f}".replace("-", "m").replace(".", "p")
    path = cache_dir / f"{key}.json"
    if path.exists():
        return json.loads(path.read_text())
    data = lookup_planning(lat, lon)
    data["retrieved_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    data["sources"] = {
        "fnp": {"service": FNP_WFS, "layer": FNP_LAYER,
                "dataset": FNP_DATASET_URL, "license": LICENSE},
        "bplan": {"service": BPLAN_WFS,
                  "layers": [BPLAN_FEST, BPLAN_LAUFEND],
                  "dataset": BPLAN_DATASET_URL, "license": LICENSE},
    }
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    return data


if __name__ == "__main__":
    import sys
    lat, lon = float(sys.argv[1]), float(sys.argv[2])
    r = lookup_cached(lat, lon, Path(__file__).parent / "data" / "cache" / "planning")
    print(json.dumps(r, ensure_ascii=False, indent=1)[:4000])
