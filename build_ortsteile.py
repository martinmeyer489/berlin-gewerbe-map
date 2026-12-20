#!/usr/bin/env python3
"""Assign each of the 542 Kieze (LOR Planungsräume) to its Ortsteil -> data/kiez_ortsteil.json.

Run only when the Kiez boundaries change (last: LOR 2021); the result is committed.
Source: "ALKIS Berlin Ortsteile", https://gdi.berlin.de/services/wfs/alkis_ortsteile
(Datenlizenz Deutschland - Zero - 2.0). A Kiez belongs to the Ortsteil that holds most
of its area, measured on a grid of sample points.

    python3 build_ortsteile.py
"""
import json
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

from seo import AreaIndex, in_geometry

DATA = Path(__file__).parent / "data"
WFS = "https://gdi.berlin.de/services/wfs/alkis_ortsteile?" + urllib.parse.urlencode({
    "SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature",
    "TYPENAMES": "alkis_ortsteile:ortsteile", "OUTPUTFORMAT": "application/json",
    "SRSNAME": "EPSG:4326"})
GRID = 12


def main() -> None:
    with urllib.request.urlopen(WFS, timeout=60) as r:
        ortsteile = AreaIndex(json.load(r)["features"], "nam")
    kieze = json.loads((DATA / "layers" / "kieze.geojson").read_text(encoding="utf-8"))["features"]
    out = {}
    for k in kieze:
        geo = k["geometry"]
        polys = geo["coordinates"] if geo["type"] == "MultiPolygon" else [geo["coordinates"]]
        xs = [p[0] for poly in polys for p in poly[0]]
        ys = [p[1] for poly in polys for p in poly[0]]
        votes = Counter()
        for i in range(GRID):
            for j in range(GRID):
                x = min(xs) + (i + .5) / GRID * (max(xs) - min(xs))
                y = min(ys) + (j + .5) / GRID * (max(ys) - min(ys))
                if in_geometry(x, y, geo):
                    votes[ortsteile.find(y, x)] += 1
        votes.pop(None, None)
        out[k["properties"]["plr_id"]] = votes.most_common(1)[0][0]
    (DATA / "kiez_ortsteil.json").write_text(
        json.dumps(dict(sorted(out.items())), ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    print(len(out), "Kieze,", len(set(out.values())), "Ortsteile")


if __name__ == "__main__":
    main()
