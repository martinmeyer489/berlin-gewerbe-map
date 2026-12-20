"""BIM Berliner Immobilienmanagement (space owned by the State of Berlin):
https://www.bim-berlin.de/landesimmobilien/angebote/vermietungsobjekte

One static page, grouped by site. No rents are published. The cards call the
m² "Grundstücksfläche", but the detail pages describe the same figure as the
lettable area (checked by hand for two offers).
Checked 2026-12-20: no robots.txt (the URL returns the home page); the Impressum
has no clause on automated access or reuse.
"""
from __future__ import annotations

import re

from .common import LANDLORDS, ParseError, PartialCrawl, fetch, find, geocodable, geocode_berlin_address, plz_of

BASE = "https://www.bim-berlin.de"
URL = BASE + "/landesimmobilien/angebote/vermietungsobjekte"


def parse(html: str) -> tuple[list[dict], int]:
    """Return (listings without coordinates, number of offers the page announces)."""
    if 'id="offersList"' not in html:
        raise ParseError("BIM: offer list not found")
    total = sum(int(n) for n in re.findall(r'm-offerlist__group-count"[^>]*>\s*(\d+)', html))
    out = {}
    for card in re.findall(r'<article class="m-offer m-offer--property"(.*?)</article>', html, re.S):
        url = find(r'm-offer__actions">\s*<a href="([^"]+)"', card)
        name = find(r'm-offer__title"[^>]*>(.*?)</h4>', card)
        address = find(r'm-offer__address">(.*?)</p>', card)
        if not url or not address:
            continue
        slug = url.rstrip("/").rsplit("/", 1)[-1]
        street = address.split(",")[0]
        out[slug] = {
            "id": f"bim_{slug}",
            "source": "bim",
            "source_label": LANDLORDS["bim"],
            "commission_free": True,
            "url": url if url.startswith("http") else BASE + url,
            "title": f"Gewerbefläche {street}" + ("" if name == street else f" – {name}"),
            "description": f"Landeseigene Immobilie (BIM) · Adresse: {address}. Miete auf Anfrage.",
            "image": find(r'<img[^>]+src="([^"]+)"', card),
            "plz": plz_of(address),
            "district": "",
            "address": address,
            "price": "",
            "area_m2": find(r'm-offer__lead">[^<]*?([\d.,]+)\s*m²', card),
            "objektart": "Gewerbe",
            "lat": None,
            "lon": None,
        }
    return list(out.values()), total


def fetch_bim(cache: dict) -> list[dict]:
    items, total = parse(fetch(URL))
    for l in items:
        l["lat"], l["lon"], l["district"] = geocode_berlin_address(geocodable(l["address"]), cache)
    if len(items) != total:
        raise PartialCrawl(f"read {len(items)} of {total} announced offers", items)
    return items
