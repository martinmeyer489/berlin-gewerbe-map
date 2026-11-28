#!/usr/bin/env python3
"""
Enrich listings with OSM data (Geofabrik Berlin GeoPackage, stdlib only).

Outputs:
  data/layers/<key>.geojson   - POI layers for the map (lazy-loaded by frontend)
  data/listings.json          - adds foot_traffic score + nearby counts

OSM has no measured pedestrian counts, so the score is a *proxy* built from
footfall drivers within 400 m: transit stops, shops, gastro, education,
entertainment, plus a bonus for nearby pedestrian zones.
"""

import json
import math
import sqlite3
import struct
import sys
from pathlib import Path

HERE = Path(__file__).parent
GPKG = HERE / "osm" / "berlin.gpkg"
LISTINGS = HERE / "data" / "listings.json"
LAYERS_DIR = HERE / "data" / "layers"

RADIUS_M = 400          # catchment radius for scoring
PED_ZONE_RADIUS_M = 150 # distance to pedestrian street that gives a bonus

# ---------------------------------------------------------------- WKB parsing

def _wkb_geometries(buf: bytes):
    """Yield (geom_type, coords) for a GeoPackageBinary blob or raw WKB.

    coords: Point -> (x,y); LineString -> [(x,y),...];
            Polygon -> [[ring],...]; Multi* -> list of parts.
    """
    if buf[:2] == b"GP":
        flags = buf[3]
        env_code = (flags >> 1) & 0x07
        env_len = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}[env_code]
        buf = buf[8 + env_len :]
    endian = "<" if buf[0] == 1 else ">"
    gtype = struct.unpack(endian + "I", buf[1:5])[0] % 1000
    yield from _parse_geom(buf, 5, endian, gtype)


def _parse_geom(buf, off, endian, gtype):
    if gtype == 1:  # Point
        x, y = struct.unpack(endian + "2d", buf[off : off + 16])
        yield ("point", (x, y))
    elif gtype == 2:  # LineString
        n = struct.unpack(endian + "I", buf[off : off + 4])[0]
        pts = struct.unpack(endian + f"{2*n}d", buf[off + 4 : off + 4 + 16 * n])
        yield ("line", list(zip(pts[0::2], pts[1::2])))
    elif gtype == 3:  # Polygon -> rings
        n = struct.unpack(endian + "I", buf[off : off + 4])[0]
        off += 4
        rings = []
        for _ in range(n):
            m = struct.unpack(endian + "I", buf[off : off + 4])[0]
            pts = struct.unpack(endian + f"{2*m}d", buf[off + 4 : off + 4 + 16 * m])
            rings.append(list(zip(pts[0::2], pts[1::2])))
            off += 4 + 16 * m
        yield ("polygon", rings)
    elif gtype in (4, 5, 6, 7):  # Multi*/GeometryCollection
        n = struct.unpack(endian + "I", buf[off : off + 4])[0]
        off += 4
        for _ in range(n):
            sub_endian = "<" if buf[off] == 1 else ">"
            sub_type = struct.unpack(sub_endian + "I", buf[off + 1 : off + 5])[0] % 1000
            # find end of subgeometry by scanning (sizes differ) -> reparse nested
            for res in _parse_geom(buf, off + 5, sub_endian, sub_type):
                yield res
            # advance: recompute size of this subgeom
            off = _geom_size(buf, off, sub_endian, sub_type)


def _geom_size(buf, off, endian, gtype):
    """Return offset just past the geometry starting at off (incl. wkb header)."""
    off += 5
    if gtype == 1:
        return off + 16
    if gtype == 2:
        n = struct.unpack(endian + "I", buf[off : off + 4])[0]
        return off + 4 + 16 * n
    if gtype == 3:
        n = struct.unpack(endian + "I", buf[off : off + 4])[0]
        off += 4
        for _ in range(n):
            m = struct.unpack(endian + "I", buf[off : off + 4])[0]
            off += 4 + 16 * m
        return off
    n = struct.unpack(endian + "I", buf[off : off + 4])[0]
    off += 4
    for _ in range(n):
        se = "<" if buf[off] == 1 else ">"
        st = struct.unpack(se + "I", buf[off + 1 : off + 5])[0] % 1000
        off = _geom_size(buf, off, se, st)
    return off


def point_coords(blob):
    """Extract a representative (lon, lat) for point-ish tables."""
    for gtype, coords in _wkb_geometries(blob):
        if gtype == "point":
            return coords
        if gtype == "polygon":  # centroid of outer ring
            ring = coords[0]
            return (
                sum(p[0] for p in ring) / len(ring),
                sum(p[1] for p in ring) / len(ring),
            )
        if gtype == "line":
            return coords[len(coords) // 2]
    return None


def line_coords_list(blob):
    return [c for t, c in _wkb_geometries(blob) if t == "line"]


# ------------------------------------------------------------------- layers

# key -> (table, fclasses, human label)
POINT_LAYERS = {
    "transit": (
        "gis_osm_transport_free",
        ["bus_stop", "tram_stop", "railway_station", "railway_halt"],
        "ÖPNV-Haltestellen",
    ),
    "gastro": (
        "gis_osm_pois_free",
        ["cafe", "restaurant", "fast_food", "bar", "pub", "biergarten",
         "food_court", "nightclub", "ice_cream"],
        "Cafés & Gastronomie",
    ),
    "fitness": (
        "gis_osm_pois_free",
        ["fitness_centre", "sports_centre", "sports_hall", "swimming_pool"],
        "Fitness & Sport",
    ),
    "retail": (
        "gis_osm_pois_free",
        ["supermarket", "mall", "department_store", "bakery", "butcher",
         "convenience", "greengrocer", "kiosk", "clothes", "shoe_shop",
         "chemist", "pharmacy", "beverages", "florist", "bookshop",
         "hairdresser", "beauty_shop", "jeweller", "marketplace",
         "mobile_phone_shop", "optician", "stationery", "gift_shop",
         "toy_shop", "sports_shop", "bicycle_shop", "furniture_shop",
         "computer_shop", "doityourself", "newsagent", "laundry"],
        "Einzelhandel & Shops",
    ),
    "education": (
        "gis_osm_pois_free",
        ["school", "university", "college", "kindergarten"],
        "Schulen & Unis",
    ),
    "culture": (
        "gis_osm_pois_free",
        ["cinema", "theatre", "museum", "arts_centre", "attraction", "library"],
        "Kultur & Freizeit",
    ),
}

GASTRO = ["cafe", "restaurant", "fast_food", "bar", "pub", "biergarten",
          "food_court", "nightclub", "ice_cream"]
CAFE_ONLY = ["cafe"]
FITNESS = ["fitness_centre", "sports_centre", "sports_hall", "swimming_pool"]


def load_points(con, table, classes):
    q = ",".join("?" * len(classes))
    rows = con.execute(
        f'SELECT geom, name, fclass FROM "{table}" WHERE fclass IN ({q})', classes
    ).fetchall()
    out = []
    for blob, name, fclass in rows:
        p = point_coords(blob)
        if p:
            out.append({"lon": p[0], "lat": p[1], "name": name or "", "cls": fclass})
    return out


def write_geojson(path, features):
    feats = [
        {
            "type": "Feature",
            "geometry": f["geometry"],
            "properties": f["properties"],
        }
        for f in features
    ]
    path.write_text(
        json.dumps({"type": "FeatureCollection", "features": feats},
                   ensure_ascii=False, separators=(",", ":"))
    )


# ------------------------------------------------------------------ scoring

def haversine_m(lat1, lon1, lat2, lon2):
    dy = (lat2 - lat1) * 111_320
    dx = (lon2 - lon1) * 111_320 * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(dx, dy)


class Grid:
    """Bucketing for fast radius lookups."""

    def __init__(self, cell_m=100):
        self.cell_m = cell_m
        self.buckets = {}

    def _cell(self, lat, lon):
        return (
            int(lat * 111_320 // self.cell_m),
            int(lon * 111_320 // self.cell_m),
        )

    def add(self, lat, lon, item):
        self.buckets.setdefault(self._cell(lat, lon), []).append((lat, lon, item))

    def within(self, lat, lon, radius_m):
        r_cells = int(radius_m // self.cell_m) + 1
        cy, cx = self._cell(lat, lon)
        for dy in range(-r_cells, r_cells + 1):
            for dx in range(-r_cells, r_cells + 1):
                for plat, plon, item in self.buckets.get((cy + dy, cx + dx), ()):  # noqa
                    if haversine_m(lat, lon, plat, plon) <= radius_m:
                        yield item

    def nearest_dist_m(self, lat, lon, max_radius_m=2500):
        """Return distance in metres (rounded int) to closest item, or None."""
        best = None
        r_cells = int(max_radius_m // self.cell_m) + 1
        cy, cx = self._cell(lat, lon)
        for dy in range(-r_cells, r_cells + 1):
            for dx in range(-r_cells, r_cells + 1):
                for plat, plon, _ in self.buckets.get((cy + dy, cx + dx), ()):
                    d = haversine_m(lat, lon, plat, plon)
                    if d <= max_radius_m and (best is None or d < best):
                        best = d
        return round(best) if best is not None else None


def load_from_geojson():
    """Load point layers and pedestrian coordinates from existing data/layers/*.geojson."""
    layer_points = {}
    for key in POINT_LAYERS:
        gj = json.loads((LAYERS_DIR / f"{key}.geojson").read_text(encoding="utf-8"))
        pts = []
        for feat in gj.get("features", []):
            coords = feat.get("geometry", {}).get("coordinates") or []
            if len(coords) >= 2:
                props = feat.get("properties") or {}
                pts.append({
                    "lon": coords[0], "lat": coords[1],
                    "name": props.get("name", ""), "cls": props.get("cls", ""),
                })
        layer_points[key] = pts
    ped_gj = json.loads((LAYERS_DIR / "pedestrian.geojson").read_text(encoding="utf-8"))
    ped_pts = []
    for feat in ped_gj.get("features", []):
        for pt in feat.get("geometry", {}).get("coordinates") or []:
            if len(pt) >= 2:
                ped_pts.append((pt[0], pt[1]))
    return layer_points, ped_pts


def extract_from_gpkg():
    """Extract POI layers from Geofabrik Berlin GeoPackage and write GeoJSON files."""
    con = sqlite3.connect(GPKG)
    LAYERS_DIR.mkdir(parents=True, exist_ok=True)
    layer_points = {}
    for key, (table, classes, label) in POINT_LAYERS.items():
        pts = load_points(con, table, classes)
        layer_points[key] = pts
        write_geojson(
            LAYERS_DIR / f"{key}.geojson",
            [
                {
                    "geometry": {"type": "Point", "coordinates": [p["lon"], p["lat"]]},
                    "properties": {"name": p["name"], "cls": p["cls"]},
                }
                for p in pts
            ],
        )
        print(f"{key:10s} {len(pts):6d} points")

    ped_rows = con.execute(
        'SELECT geom, name FROM gis_osm_roads_free WHERE fclass = "pedestrian"'
    ).fetchall()
    ped_features, ped_pts = [], []
    for blob, name in ped_rows:
        for line in line_coords_list(blob):
            ped_features.append(
                {
                    "geometry": {"type": "LineString",
                                 "coordinates": [[x, y] for x, y in line]},
                    "properties": {"name": name or ""},
                }
            )
            ped_pts.extend(line)
    write_geojson(LAYERS_DIR / "pedestrian.geojson", ped_features)
    print(f"pedestrian {len(ped_features):6d} ways")
    return layer_points, ped_pts


def build_subgrids(layer_points):
    """Build specialized spatial grids for café & retail decision features."""
    def make_grid(pts, classes=None):
        g = Grid()
        for p in pts:
            if classes is None or p["cls"] in classes:
                g.add(p["lat"], p["lon"], p)
        return g

    return {
        "cafes": make_grid(layer_points["gastro"], set(CAFE_ONLY)),
        "fitness": make_grid(layer_points["fitness"], set(FITNESS)),
        "rail": make_grid(layer_points["transit"], {"railway_station", "railway_halt"}),
        "tram": make_grid(layer_points["transit"], {"tram_stop"}),
        "bus": make_grid(layer_points["transit"], {"bus_stop"}),
        "bakeries": make_grid(layer_points["retail"], {"bakery"}),
        "supermarkets": make_grid(layer_points["retail"], {"supermarket", "mall", "department_store"}),
        "restaurants_bars": make_grid(
            layer_points["gastro"],
            {"restaurant", "bar", "pub", "biergarten", "ice_cream", "fast_food", "food_court", "nightclub"},
        ),
        "unis_colleges": make_grid(layer_points["education"], {"university", "college"}),
        "schools_kitas": make_grid(layer_points["education"], {"school", "kindergarten"}),
    }


def main():
    from_layers = "--from-layers" in sys.argv or not GPKG.exists()
    if from_layers:
        if not (LAYERS_DIR / "transit.geojson").exists():
            sys.exit(f"Neither {GPKG} nor {LAYERS_DIR}/transit.geojson found.")
        print(f"enriching from existing GeoJSON layers in {LAYERS_DIR}/")
        layer_points, ped_pts = load_from_geojson()
    else:
        layer_points, ped_pts = extract_from_gpkg()

    # 2) score listings ---------------------------------------------------------
    listings = json.loads(LISTINGS.read_text())

    # weights per category for the footfall proxy
    weights = {"transit": 3.0, "retail": 2.0, "gastro": 1.5,
               "education": 1.5, "culture": 1.0}

    grids = {}
    for key, pts in layer_points.items():
        g = Grid()
        for p in pts:
            g.add(p["lat"], p["lon"], p)
        grids[key] = g
    ped_grid = Grid()
    for x, y in ped_pts:
        ped_grid.add(y, x, True)

    sub = build_subgrids(layer_points)

    raws = []
    for l in listings:
        if l.get("lat") is None:
            continue
        lat, lon = l["lat"], l["lon"]
        nearby = {}
        raw = 0.0
        for key, w in weights.items():
            n = sum(1 for _ in grids[key].within(lat, lon, RADIUS_M))
            nearby[key] = n
            raw += w * n
        nearby["cafes"] = sum(1 for _ in sub["cafes"].within(lat, lon, RADIUS_M))
        nearby["cafes_150m"] = sum(1 for _ in sub["cafes"].within(lat, lon, 150))
        nearby["bakeries"] = sum(1 for _ in sub["bakeries"].within(lat, lon, RADIUS_M))
        nearby["restaurants_bars"] = sum(1 for _ in sub["restaurants_bars"].within(lat, lon, RADIUS_M))
        nearby["fitness"] = sum(1 for _ in sub["fitness"].within(lat, lon, RADIUS_M))
        nearby["rail_stations"] = sum(1 for _ in sub["rail"].within(lat, lon, 500))
        nearby["tram_stops"] = sum(1 for _ in sub["tram"].within(lat, lon, RADIUS_M))
        nearby["bus_stops"] = sum(1 for _ in sub["bus"].within(lat, lon, RADIUS_M))
        nearby["supermarkets"] = sum(1 for _ in sub["supermarkets"].within(lat, lon, RADIUS_M))
        nearby["unis_colleges"] = sum(1 for _ in sub["unis_colleges"].within(lat, lon, 600))
        nearby["schools_kitas"] = sum(1 for _ in sub["schools_kitas"].within(lat, lon, RADIUS_M))

        ped_near = any(ped_grid.within(lat, lon, PED_ZONE_RADIUS_M))
        l["nearby"] = nearby
        l["distances"] = {
            "nearest_rail_m": sub["rail"].nearest_dist_m(lat, lon, 2500),
            "nearest_cafe_m": sub["cafes"].nearest_dist_m(lat, lon, 2000),
            "nearest_pedestrian_m": ped_grid.nearest_dist_m(lat, lon, 1500),
        }
        l["pedestrian_zone"] = ped_near
        if ped_near:
            raw += 15
        l["_raw"] = raw
        raws.append(raw)

    max_raw = max(raws) if raws else 1
    for l in listings:
        raw = l.pop("_raw", None)
        l["foot_traffic"] = (
            round(100 * math.log1p(raw) / math.log1p(max_raw)) if raw is not None else None
        )

    LISTINGS.write_text(
        json.dumps(listings, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    scored = [l["foot_traffic"] for l in listings if l.get("foot_traffic") is not None]
    print(f"scored {len(scored)} listings; top={max(scored)} median={sorted(scored)[len(scored)//2]}")


if __name__ == "__main__":
    main()
