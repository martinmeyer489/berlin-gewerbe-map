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
import os
import threading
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
ALKIS_BLDG_WFS = "https://gdi.berlin.de/services/wfs/alkis_gebaeude"
ALKIS_BLDG_LAYER = "alkis_gebaeude:gebaeude"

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


def epsg25833_to_wgs84(x, y):
    """Inverse transverse Mercator: EPSG:25833 (UTM 33N) -> WGS84 (lat, lon)."""
    a = 6378137.0
    f = 1 / 298.257223563
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    k0 = 0.9996
    lon0 = math.radians(15.0)

    x_adj = x - 500000.0
    m = y / k0
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    mu = m / (a * (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256))

    phi1 = (
        mu
        + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu)
        + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu)
        + (151 * e1 ** 3 / 96) * math.sin(6 * mu)
        + (1097 * e1 ** 4 / 512) * math.sin(8 * mu)
    )
    sin_p = math.sin(phi1)
    cos_p = math.cos(phi1)
    tan_p = math.tan(phi1)
    n1 = a / math.sqrt(1 - e2 * sin_p ** 2)
    r1 = a * (1 - e2) / ((1 - e2 * sin_p ** 2) ** 1.5)
    t1 = tan_p ** 2
    c1 = ep2 * cos_p ** 2
    d = x_adj / (n1 * k0)

    lat = phi1 - (n1 * tan_p / r1) * (
        d ** 2 / 2
        - (5 + 3 * t1 + 10 * c1 - 4 * c1 ** 2 - 9 * ep2) * d ** 4 / 24
        + (61 + 90 * t1 + 298 * c1 + 45 * t1 ** 2 - 252 * ep2 - 3 * c1 ** 2) * d ** 6 / 720
    )
    lon = lon0 + (
        d
        - (1 + 2 * t1 + c1) * d ** 3 / 6
        + (5 - 2 * c1 + 28 * t1 - 3 * c1 ** 2 + 8 * ep2 + 24 * t1 ** 2) * d ** 5 / 120
    ) / cos_p
    return math.degrees(lat), math.degrees(lon)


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
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return parse_gml(r.read().decode("utf-8"), layer), url
        except (OSError, ET.ParseError):      # timeouts, 5xx, cut-off answers
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))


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

def read_cache(path):
    """Cached JSON, or None when the file is missing or damaged."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None


def write_cache(path, data, **kw):
    """Atomic write: threads looking up the same address never see half a file."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, **kw), encoding="utf-8")
    tmp.replace(path)


def lookup_cached(lat, lon, cache_dir):
    """Disk-cached wrapper: one JSON file per rounded position (~11 m)."""
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = f"{lat:.4f}_{lon:.4f}".replace("-", "m").replace(".", "p")
    path = cache_dir / f"{key}.json"
    data = read_cache(path)
    if data is not None:
        return data
    data = lookup_planning(lat, lon)
    data["retrieved_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    data["sources"] = {
        "fnp": {"service": FNP_WFS, "layer": FNP_LAYER,
                "dataset": FNP_DATASET_URL, "license": LICENSE},
        "bplan": {"service": BPLAN_WFS,
                  "layers": [BPLAN_FEST, BPLAN_LAUFEND],
                  "dataset": BPLAN_DATASET_URL, "license": LICENSE},
    }
    write_cache(path, data, indent=1)
    return data


def fetch_alkis_buildings_for_listings(listings, cache_dir, tile_m=500):
    """Fetch ALKIS building attributes (bezgfk, aog, shape_area) for listings using
    500m x 500m UTM tiles so ~1,500 listings require ~250 cached WFS requests."""
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)

    tiles = {}
    pts = {}
    for l in listings:
        if l.get("lat") is None or l.get("lon") is None:
            continue
        x, y = wgs84_to_25833(l["lat"], l["lon"])
        pts[l["id"]] = (x, y)
        tx, ty = int(x // tile_m), int(y // tile_m)
        tiles.setdefault((tx, ty), []).append(l["id"])

    def load_tile(key):
        tx, ty = key
        p = cache_dir / f"alkis_{tx}_{ty}.json"
        cached = read_cache(p)
        if cached is not None:
            return key, cached
        bbox = (tx * tile_m - 25, ty * tile_m - 25, (tx + 1) * tile_m + 25, (ty + 1) * tile_m + 25)
        try:
            feats, _ = get_features(ALKIS_BLDG_WFS, ALKIS_BLDG_LAYER, bbox, count=1500, timeout=30)
            slim = [
                {
                    "bezgfk": f.get("bezgfk", ""),
                    "gfk": f.get("gfk", ""),
                    "aog": int(f["aog"]) if str(f.get("aog", "")).isdigit() else None,
                    "shape_area": round(float(f["shape_area"]), 1) if f.get("shape_area") else None,
                    "_rings": f.get("_rings", []),
                }
                for f in feats if f.get("_rings")
            ]
        except Exception:
            return key, []      # don't cache a failed request: try again next run
        write_cache(p, slim, separators=(",", ":"))
        return key, slim

    from concurrent.futures import ThreadPoolExecutor
    out = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        for (tx, ty), bldgs in ex.map(load_tile, tiles.keys()):
            for lid in tiles[(tx, ty)]:
                x, y = pts[lid]
                hit = containing(bldgs, x, y)
                dist_m = 0.0
                if not hit:
                    b, d = nearest(bldgs, x, y)
                    if b and d is not None and d <= 35.0:
                        hit, dist_m = [b], round(d, 1)
                if hit:
                    b = hit[0]
                    out[lid] = {
                        "function": b.get("bezgfk") or None,
                        "floors": b.get("aog"),
                        "footprint_sqm": b.get("shape_area"),
                        "approx_m": dist_m,
                    }
    return out


if __name__ == "__main__":
    import sys
    lat, lon = float(sys.argv[1]), float(sys.argv[2])
    r = lookup_cached(lat, lon, Path(__file__).parent / "data" / "cache" / "planning")
    print(json.dumps(r, ensure_ascii=False, indent=1)[:4000])
