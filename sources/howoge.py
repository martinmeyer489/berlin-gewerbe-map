"""HOWOGE: https://www.howoge.de/immobiliensuche/gewerberaumsuche.html

NOT REGISTERED, so never run. robots.txt allows the page, but the Impressum
(checked 2026-12-20) only permits copying excerpts for private, non-commercial
use and forbids republication. Get HOWOGE's written consent first, then move
"howoge" from BLOCKED_BY_TERMS to ADAPTERS in state_landlords.py.

The page has one static table (41 rows on 2026-12-20, some of them in Panketal
outside Berlin). It links to ImmoScout24; we keep the link but never fetch it.
"""
from __future__ import annotations

import re

from .common import LANDLORDS, ParseError, clean, fetch, geocode_berlin_address

URL = "https://www.howoge.de/immobiliensuche/gewerberaumsuche.html"


def parse(html: str) -> list[dict]:
    table = re.search(r"<table[^>]*>(?:(?!</table>).)*?Gewerbeart.*?</table>", html, re.S)
    if not table:
        raise ParseError("HOWOGE: table not found")
    out = {}
    for row in re.findall(r"<tr>(.*?)</tr>", table.group(0), re.S):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        if len(cells) != 6:
            continue
        kind, street, plz, area, rent = (clean(c) for c in cells[:5])
        link = re.search(r'href="([^"#]+)', cells[5])
        if not link or not "10115" <= plz <= "14199" or re.search(r"stellplatz|garage", kind, re.I):
            continue
        ext_id = link.group(1).rstrip("/").rsplit("/", 1)[-1]
        address = f"{street}, {plz} Berlin"
        out[ext_id] = {
            "id": f"howoge_{ext_id}",
            "source": "howoge",
            "source_label": LANDLORDS["howoge"],
            "commission_free": True,
            "url": link.group(1),
            "title": f"{kind} {street}",
            "description": f"Landeseigener Vermieter (HOWOGE) · {kind} · Adresse: {address}.",
            "image": "",
            "plz": plz,
            "district": "",
            "address": address,
            "price": rent.replace("/m²", "").strip(),
            "area_m2": area,
            "objektart": kind,
            "lat": None,
            "lon": None,
        }
    return list(out.values())


def fetch_howoge(cache: dict) -> list[dict]:
    items = parse(fetch(URL))
    for l in items:
        l["lat"], l["lon"], l["district"] = geocode_berlin_address(l["address"], cache)
    return items
